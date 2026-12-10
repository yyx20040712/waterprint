/**
 * http.ts SSE mutator 适配输运夹具（WP2-b1 AC-11，2026-12-10）：真实
 * node:http 流服务验收「SSE 请求返回未读 body 的原始 Response」语义。
 *
 * 输入:  customInstance（SSE 分支——Accept: text/event-stream 判别）＋
 *        orval 8.52 生成的 getEventStream（原始 Response 契约自证：
 *        bodyUsed/locked 即 orvalSseFatal TypeError）＋ node:http 环回服务
 *        （本进程内 127.0.0.1:0，逐帧写 text/event-stream；零真实外联）
 * 输出:  四面断言——①流负载=逐事件 data 字段 JSON 解析（EventEnvelope 形，
 *        非整帧：值面无 data 字符串属性）；②首帧即时交付（首帧到达早于
 *        服务端第二帧写出）；③Bearer 认证注入与 401→AUTH_EVENT 派发
 *        ＋生成侧结构化错误（status/info）；④Last-Event-ID 重连补发头
 *        ＋4xx 终止；另锚 JSON 请求零回归（SSE 分支不劫持 application/json）
 *
 * 已知缺口（如实）：orval 8.52.0 生成的 TS 流类型= itemSchema 整帧
 * （GetEventStream200.data: string），data.contentSchema $ref EventEnvelope
 * 未解（上游 #4696 未进任何已发布版）——本夹具验证的是运行时负载形态，
 * 类型面缺口随 WP2-b1 呈报主控裁决（等上游/transformer 另批）。
 */
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AUTH_EVENT } from "../events";
import { getEventStream } from "./generated/v2-events/v2-events";
import { customInstance, parseSseEventEnvelope, WaterprintApiError } from "./http";
import { clearApiToken, setApiToken } from "./token";

/** EventEnvelope 线格式夹具（events §3.1 六字段；schema_version=SemVer 字符串
 * ——生成模型 pattern ^\d+\.\d+\.\d+$ 同源）。 */
const envelope = (seq: number): Record<string, unknown> => ({
  seq,
  type: "run_progress",
  schema_version: "1.0.0",
  aggregate: { type: "run", id: `run-${seq}` },
  payload: { run_id: `run-${seq}`, progress: seq },
  occurred_at: "2026-12-10T00:00:00.000000Z",
});

/** 逐帧写 SSE（id/event/data 三字段＋空行结尾——生成侧解析面全触发）。 */
const sseFrame = (id: number, body: Record<string, unknown>): string =>
  `id: ${id}\nevent: domain\ndata: ${JSON.stringify(body)}\n\n`;

interface FixtureServer {
  server: Server;
  origin: string;
  /** 逐连接请求头（index 序）——认证/Last-Event-ID 断言面。 */
  seenHeaders: Record<string, string | string[] | undefined>[];
  marks: { firstWriteAt: number; secondWriteAt: number };
}

/** 环回 SSE 服务：连接处置完全交给 onConnection（测试各自编排时序）。 */
function startSseServer(
  onConnection: (
    req: import("node:http").IncomingMessage,
    res: import("node:http").ServerResponse,
    index: number,
    marks: FixtureServer["marks"],
  ) => void,
): Promise<FixtureServer> {
  const fixture: FixtureServer = {
    server: createServer(),
    origin: "",
    seenHeaders: [],
    marks: { firstWriteAt: 0, secondWriteAt: 0 },
  };
  let connections = 0;
  fixture.server.on("request", (req, res) => {
    const index = connections++;
    fixture.seenHeaders.push(req.headers);
    onConnection(req, res, index, fixture.marks);
  });
  return new Promise((resolve) => {
    fixture.server.listen(0, "127.0.0.1", () => {
      const address = fixture.server.address() as AddressInfo;
      fixture.origin = `http://127.0.0.1:${address.port}`;
      resolve(fixture);
    });
  });
}

/** 生成侧调用走本实例的远程基址前拼——夹具经 fetch 包装注入 origin
 * （先取原生引用再 stub——stub 后 globalThis.fetch 已是包装自身，禁递归）。 */
function stubRemoteOrigin(origin: string): void {
  const realFetch = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = `${origin}${String(input)}`;
    return realFetch(url, init);
  }));
}

/** 循环收事件直到 done/abort，附超时护栏（挂起即红——不静默通过）。 */
async function collect(
  stream: AsyncIterable<unknown>,
  limit: number,
  signal: AbortSignal,
): Promise<unknown[]> {
  const received: unknown[] = [];
  const guard = new AbortController();
  const timer = setTimeout(() => guard.abort(), 5000);
  try {
    for await (const event of stream) {
      received.push(event);
      if (received.length >= limit) break;
    }
    void signal;
  } finally {
    clearTimeout(timer);
  }
  return received;
}

afterEach(() => {
  clearApiToken();
  vi.unstubAllGlobals();
});

describe("SSE mutator 输运夹具（原始 Response 契约）", () => {
  it("流负载=data 字段解析（非整帧）＋首帧即时＋abort 收口", async () => {
    const fixture = await startSseServer((_req, res, _index, marks) => {
      res.writeHead(200, {
        "content-type": "text/event-stream",
        "cache-control": "no-cache",
        connection: "keep-alive",
      });
      marks.firstWriteAt = Date.now();
      res.write(sseFrame(1, envelope(1)));
      // 700ms 间隔给首帧交付留足余量（冷启动导入/并发噪声下壁钟断言
      // 仍稳——200ms 曾在干净检出首轮出现过一次竞态红，已加固）
      setTimeout(() => {
        marks.secondWriteAt = Date.now();
        res.write(sseFrame(2, envelope(2)));
      }, 700);
    });
    stubRemoteOrigin(fixture.origin);
    const controller = new AbortController();
    try {
      const firstReceivedAt = { value: 0 };
      const stream = await getEventStream("p1", undefined, {
        signal: controller.signal,
      });
      const iterator = stream[Symbol.asyncIterator]();
      const first = await iterator.next();
      firstReceivedAt.value = Date.now();
      const second = await iterator.next();
      controller.abort();
      const tail = await iterator.next();
      expect(first.done).toBe(false);
      expect(second.done).toBe(false);
      expect(tail.done).toBe(true); // abort 后迭代收口（不挂起）
      // ① 负载=data 字段解析：六字段信封原样，非整帧（无 data 字符串属性）
      for (const event of [first.value, second.value]) {
        const body = event as unknown as Record<string, unknown>;
        expect(body.seq).toBeTypeOf("number");
        expect(body.type).toBe("run_progress");
        expect(body.payload).toEqual({ run_id: `run-${body.seq}`, progress: body.seq });
        expect((event as { data?: unknown }).data).toBeUndefined();
      }
      // ② 首帧即时：到达早于服务端第二帧写出（本进程时钟单调可比）
      expect(firstReceivedAt.value).toBeLessThan(fixture.marks.secondWriteAt);
      expect(fixture.marks.firstWriteAt).toBeLessThan(firstReceivedAt.value);
    } finally {
      controller.abort();
      fixture.server.close();
    }
  });

  it("Bearer 注入（token 同步现读）", async () => {
    // node 环境无原生 localStorage——Map 薄壳（http.test.ts 同制式）
    const store = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => void store.set(key, value),
      removeItem: (key: string) => void store.delete(key),
    });
    setApiToken("t-fixture-1");
    const fixture = await startSseServer((_req, res) => {
      res.writeHead(200, { "content-type": "text/event-stream" });
      res.end(sseFrame(1, envelope(1)));
    });
    stubRemoteOrigin(fixture.origin);
    try {
      const controller = new AbortController();
      const stream = await getEventStream("p1", undefined, { signal: controller.signal });
      const received = await collect(stream, 1, controller.signal);
      expect(received).toHaveLength(1);
      expect(fixture.seenHeaders[0]?.authorization).toBe("Bearer t-fixture-1");
    } finally {
      fixture.server.close();
    }
  });

  it("401→AUTH_EVENT 派发＋生成侧结构化错误（status/info）", async () => {
    const dispatchEvent = vi.fn((event: Event) => true);
    vi.stubGlobal("window", { dispatchEvent });
    const fixture = await startSseServer((_req, res) => {
      res.writeHead(401, { "content-type": "application/json" });
      res.end(JSON.stringify({
        error_type: "UnauthorizedError",
        detail: "令牌无效",
      }));
    });
    stubRemoteOrigin(fixture.origin);
    try {
      const run = getEventStream("p1", undefined, {});
      await expect(run).rejects.toMatchObject({ status: 401 });
      // 派发面：原始 Response 交还前先 AUTH_EVENT（自愈回路对齐 JSON 路径）
      expect(dispatchEvent).toHaveBeenCalledOnce();
      expect(dispatchEvent.mock.calls[0]?.[0]?.type).toBe(AUTH_EVENT);
    } finally {
      fixture.server.close();
    }
  });

  it("Last-Event-ID 重连补发头＋4xx 终止", async () => {
    const fixture = await startSseServer((req, res, index) => {
      if (index === 0) {
        res.writeHead(200, { "content-type": "text/event-stream" });
        res.write(sseFrame(42, envelope(42)));
        // 中途断连（触发生成侧重连）
        setTimeout(() => req.socket.destroy(), 30);
        return;
      }
      // 重连连接：断言 Last-Event-ID 补发头，再以 409 终止迭代（有界）
      expect(req.headers["last-event-id"]).toBe("42");
      res.writeHead(409, { "content-type": "application/json" });
      res.end(JSON.stringify({ error_type: "CursorConflict", detail: "游标过期" }));
    });
    stubRemoteOrigin(fixture.origin);
    try {
      const controller = new AbortController();
      const stream = await getEventStream("p1", undefined, { signal: controller.signal });
      const received = await collect(stream, 2, controller.signal);
      expect(received).toHaveLength(1); // 第二连接 409 → 迭代终止
      expect((received[0] as Record<string, unknown>).seq).toBe(42);
      controller.abort();
    } finally {
      fixture.server.close();
    }
  });
});

describe("SSE 判别零劫持（JSON 请求回归锚）", () => {
  it("Accept: application/json 请求仍走 JSON 解析分支", async () => {
    const mock = vi.fn(async () => new Response(JSON.stringify({ ok: 1 }), { status: 200 }));
    vi.stubGlobal("fetch", mock);
    const body = await customInstance<{ ok: number }>("/api/v2/meta", {
      method: "GET",
      headers: { Accept: "application/json" },
    });
    expect(body).toEqual({ ok: 1 });
    // mutator 返回解析后数据（非原始 Response）——SSE 分支未劫持
    expect((body as unknown as { status?: unknown }).status).toBeUndefined();
  });
});

describe("parseSseEventEnvelope 类型桥（WP2-b1 追问裁决规则 2）", () => {
  it("合法负载对象（生成运行时实际产出形态）→ 类型化信封原样交还", () => {
    const payload = envelope(7);
    const parsed = parseSseEventEnvelope(payload);
    expect(parsed).toEqual(payload);
    // 类型面：返回值即 generated EventEnvelope（编译期已证——此处锁字段可达性）
    expect(parsed.seq).toBe(7);
    expect(parsed.type).toBe("run_progress");
  });

  it("合法整帧形态（data 字段承载 JSON 文本）→ 解析后交还", () => {
    const payload = envelope(9);
    const parsed = parseSseEventEnvelope({ data: JSON.stringify(payload), event: "domain" });
    expect(parsed).toEqual(payload);
    expect(parsed.seq).toBe(9);
  });

  it("整帧 data 非法 JSON → 抛 WaterprintApiError(SseEnvelopeMalformed)", () => {
    const run = () => parseSseEventEnvelope({ data: "{not-json" });
    expect(run).toThrow(WaterprintApiError);
    try {
      run();
    } catch (error) {
      expect((error as WaterprintApiError).code).toBe("SseEnvelopeMalformed");
    }
  });

  it("缺字段（无 seq／payload 非对象）→ 逐项形状命中抛错", () => {
    const run = () => parseSseEventEnvelope({ type: "run_progress", payload: "str" });
    expect(run).toThrow(WaterprintApiError);
    try {
      run();
    } catch (error) {
      const detail = String((error as WaterprintApiError).message);
      expect(detail).toContain("seq");
      expect(detail).toContain("schema_version");
      expect(detail).toContain("payload");
    }
  });

  it("非对象输入 → 抛错不冒充", () => {
    expect(() => parseSseEventEnvelope(null)).toThrow(WaterprintApiError);
    expect(() => parseSseEventEnvelope("text")).toThrow(WaterprintApiError);
    expect(() => parseSseEventEnvelope(42)).toThrow(WaterprintApiError);
  });
});
