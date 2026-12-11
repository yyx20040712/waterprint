/**
 * http.ts WP2-b2 输运与协议面测试：请求级元数据接收器＋Q7 双信封＋
 * 协议头通道（与 editRepresentation.wp2b2.test.ts 分件——行数预算
 * 拆分，断言面互补不重叠）。
 *
 * 输入:  customInstance（onResponse 接收器/大小写归一合并/双信封归一）
 *        ＋orval 生成的 registerRunOptions/updateRuntimeSettings/
 *        publishDesignRevision＋node:http 环回服务（本进程内
 *        127.0.0.1:0，零真实外联）
 * 输出:  十一面断言——①接收器成功面恰一次回交（status/媒体/选定头/成功
 *        体，两次请求各自回交=无全局缓存）②onResponse 进 fetch 前剔除
 *        ③接收器错误面（与 throw 同一实例）④v2 信封 {code,message,
 *        details,request_id,retryable} 字段映射 ⑤legacy {error_type,
 *        detail} 原样 ⑥Retry-After 十进制整秒保留/HTTP-date 不合成
 *        ⑦同名异写去重合并 ⑧Authorization 注入去重 ⑨Idempotency-Key 经
 *        options.headers 透传 ⑩键一次生成并保留（mutator 不重生）
 *        ⑪完整 If-Match 原样透传
 *
 * 规格说明（WP2-b2 design §3/§4）：协议头一律调用方经 options.headers
 *   传入（mutator 不重生键、不为补头另写 fetch）；写秘密走生成的普通
 *   命令函数（不入 useMutation 持久缓存——⑩⑪经 updateRuntimeSettings/
 *   publishDesignRevision 通道面锁定）。
 */
import { createServer, type IncomingMessage, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { afterEach, describe, expect, it, vi } from "vitest";

import { publishDesignRevision } from "./generated/v2-process-designs/v2-process-designs";
import { registerRunOptions } from "./generated/v2-runs/v2-runs";
import { updateRuntimeSettings } from "./generated/v2-settings/v2-settings";
import type { DesignRevisionCreateRequest } from "./generated/model";
import type { RegisterRunOptionsRequest } from "./generated/model";
import type { SettingsWriteRequest } from "./generated/model";
import {
  WaterprintApiError,
  customInstance,
  type WaterprintResponseMeta,
} from "./http";
import { clearApiToken, setApiToken } from "./token";

/** 通用环回夹具：请求处置交给 onRequest（测试各自编排响应面）。 */
interface FixtureServer {
  server: Server;
  origin: string;
  /** 逐连接请求头（node 已小写键）——协议头断言面。 */
  seenHeaders: IncomingMessage["headers"][];
  /** 逐连接原始请求体——JSON 体断言面。 */
  bodies: string[];
}

function startFixture(
  onRequest: (req: IncomingMessage, res: import("node:http").ServerResponse, index: number) => void,
): Promise<FixtureServer> {
  const fixture: FixtureServer = { server: createServer(), origin: "", seenHeaders: [], bodies: [] };
  let connections = 0;
  fixture.server.on("request", (req, res) => {
    const index = connections++;
    fixture.seenHeaders.push(req.headers);
    const chunks: Buffer[] = [];
    req.on("data", (chunk: Buffer) => chunks.push(chunk));
    req.on("end", () => {
      fixture.bodies.push(Buffer.concat(chunks).toString("utf8"));
      onRequest(req, res, index);
    });
  });
  return new Promise((resolve) => {
    fixture.server.listen(0, "127.0.0.1", () => {
      const address = fixture.server.address() as AddressInfo;
      fixture.origin = `http://127.0.0.1:${address.port}`;
      resolve(fixture);
    });
  });
}

/** 生成侧调用走本实例的远程基址前拼（http.sse.test.ts 同制式——先取
 * 原生引用再 stub，禁递归）。 */
function stubRemoteOrigin(origin: string): void {
  const realFetch = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = `${origin}${String(input)}`;
    return realFetch(url, init);
  }));
}

afterEach(() => {
  clearApiToken();
  vi.unstubAllGlobals();
});

describe("请求级元数据接收器（WP2-b2 design §4）", () => {
  it("成功面：一次请求恰一次回交 status/媒体/选定头/成功体；两次请求各自回交（无全局缓存）", async () => {
    const mock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
      new Response(JSON.stringify({ ok: 1 }), {
        status: 200,
        headers: { "content-type": "application/json", "x-request-id": "req-1" },
      }),
    );
    vi.stubGlobal("fetch", mock);
    const first: WaterprintResponseMeta[] = [];
    const second: WaterprintResponseMeta[] = [];
    const body1 = await customInstance<{ ok: number }>("/api/v2/meta", {
      method: "GET",
      onResponse: (meta) => void first.push(meta),
    });
    const body2 = await customInstance<{ ok: number }>("/api/v2/meta", {
      method: "GET",
      onResponse: (meta) => void second.push(meta),
    });
    expect(body1).toEqual({ ok: 1 });
    expect(body2).toEqual({ ok: 1 });
    expect(first).toHaveLength(1);
    expect(second).toHaveLength(1);
    const meta = first[0]!;
    expect(meta.status).toBe(200);
    expect(meta.ok).toBe(true);
    expect(meta.mediaType).toBe("application/json");
    expect(meta.headers["x-request-id"]).toBe("req-1");
    expect(meta.body).toEqual({ ok: 1 });
    expect(meta.error).toBeUndefined();
    // 无全局缓存：第二请求回交自身元数据（x-request-id 同值仅因 mock 固定——
    // 各自恰一次接收器记录即逐请求路由证明）
    expect(second[0]!.status).toBe(200);
    expect(second[0]!.body).toEqual({ ok: 1 });
    // 冻结只读头副本
    expect(Object.isFrozen(first[0]!.headers)).toBe(true);
  });

  it("onResponse 进 fetch 前剔除（fetch init 无内部参数）", async () => {
    const mock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
      new Response("{}", { status: 200 }),
    );
    vi.stubGlobal("fetch", mock);
    await customInstance<unknown>("/api/v2/meta", {
      method: "GET",
      onResponse: () => undefined,
    });
    const init = mock.mock.calls[0]?.[1] as RequestInit;
    expect("onResponse" in init).toBe(false);
  });

  it("错误面：结构化错误回交（与 throw 同一实例）＋非 401 零派发", async () => {
    const order: string[] = [];
    const dispatchEvent = vi.fn((_event: CustomEvent): boolean => {
      order.push("dispatch");
      return true;
    });
    vi.stubGlobal("window", { dispatchEvent });
    const mock = vi.fn(async () =>
      new Response(
        JSON.stringify({
          code: "permission_denied",
          message: "无设置管理权限",
          details: { subject: "u-1" },
          request_id: "req-403",
          retryable: false,
        }),
        { status: 403, headers: { "content-type": "application/json", "x-request-id": "req-403" } },
      ),
    );
    vi.stubGlobal("fetch", mock);
    const received: WaterprintResponseMeta[] = [];
    const caught = await customInstance<unknown>("/api/v2/settings", {
      method: "GET",
      onResponse: (meta) => void received.push(meta),
    }).then(
      () => null,
      (error: unknown) => {
        order.push("throw");
        return error;
      },
    );
    expect(order).toEqual(["throw"]); // 归一化 throw 面不变
    expect(dispatchEvent).not.toHaveBeenCalled(); // 非 401 零派发（通知面不扩大——既有口径）
    expect(caught).toBeInstanceOf(WaterprintApiError);
    expect(received).toHaveLength(1);
    expect(received[0]!.status).toBe(403);
    expect(received[0]!.ok).toBe(false);
    expect(received[0]!.error).toBe(caught); // 与 throw 同一实例
    expect(received[0]!.body).toBeUndefined();
    expect(received[0]!.headers["x-request-id"]).toBe("req-403");
  });
});

describe("Q7 双信封错误归一（v2/legacy）", () => {
  it("v2 信封 {code,message,details,request_id,retryable} → 字段映射", async () => {
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response(
        JSON.stringify({
          code: "rate_limited",
          message: "新意图超限",
          details: { scope: "register_run_options" },
          request_id: "req-429",
          retryable: true,
        }),
        { status: 429, headers: { "content-type": "application/json", "retry-after": "7" } },
      ),
    ));
    const caught = await customInstance<unknown>("/api/v2/projects/p/run-options", {
      method: "POST",
    }).then(
      () => null,
      (error: unknown) => error,
    );
    expect(caught).toBeInstanceOf(WaterprintApiError);
    const apiError = caught as WaterprintApiError;
    expect(apiError.code).toBe("rate_limited");
    expect(apiError.message).toBe("新意图超限");
    expect(apiError.detail).toEqual({ scope: "register_run_options" });
    expect(apiError.requestId).toBe("req-429");
    expect(apiError.retryable).toBe(true);
    expect(apiError.retryAfterSeconds).toBe(7); // Retry-After 保留（Q7 十进制整秒）
  });

  it("legacy {error_type,detail} 原样保留（旧消费面零行为变化）", async () => {
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response(
        JSON.stringify({ detail: "项目不存在", error_type: "ProjectNotFoundError" }),
        { status: 404 },
      ),
    ));
    const caught = await customInstance<unknown>("/api/scene/x", { method: "GET" }).then(
      () => null,
      (error: unknown) => error,
    );
    expect(caught).toBeInstanceOf(WaterprintApiError);
    const apiError = caught as WaterprintApiError;
    expect(apiError.code).toBe("ProjectNotFoundError");
    expect(apiError.message).toContain("项目不存在");
    expect(apiError.retryAfterSeconds).toBeUndefined();
    expect(apiError.retryable).toBeUndefined();
  });

  it("Retry-After：十进制整秒保留；HTTP-date 非整秒不合成", async () => {
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response(JSON.stringify({ code: "service_reconciling", message: "对账中" }), {
        status: 503,
        headers: {
          "content-type": "application/json",
          "retry-after": "Wed, 21 Oct 2026 07:28:00 GMT",
        },
      }),
    ));
    const caught = await customInstance<unknown>("/api/v2/settings", { method: "GET" }).then(
      () => null,
      (error: unknown) => error,
    );
    expect((caught as WaterprintApiError).retryAfterSeconds).toBeUndefined();
    // 收发两面：十进制整秒（ receivers 面见上例 headers 断言——此处错误对象面）
    expect((caught as WaterprintApiError).code).toBe("service_reconciling");
  });
});

describe("Retry-After 全串十进制数字文法（WP2-b2 整改 M2——非前缀解析）", () => {
  /** 环回面：给定 Retry-After 头值的 503 v2 错误 → 抓取归一化错误对象。 */
  async function retryAfterError(headerValue: string): Promise<WaterprintApiError> {
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response(JSON.stringify({ code: "service_reconciling", message: "对账中" }), {
        status: 503,
        headers: { "content-type": "application/json", "retry-after": headerValue },
      }),
    ));
    const caught = await customInstance<unknown>("/api/v2/settings", { method: "GET" }).then(
      () => null,
      (error: unknown) => error,
    );
    expect(caught).toBeInstanceOf(WaterprintApiError);
    return caught as WaterprintApiError;
  }

  it("正控：\"7\"→7；\"007\"→7（delay-seconds 文法允许前导零）", async () => {
    expect((await retryAfterError("7")).retryAfterSeconds).toBe(7);
    expect((await retryAfterError("007")).retryAfterSeconds).toBe(7);
  });

  it.each([
    "1.5",
    "1abc",
    "1e3",
    "2026-12-11",
    "0x10",
    "+7",
    "",
    "0",
    "9007199254740993",
  ])("Retry-After %j（全串数字文法外／非正整数／超安全整数）→ 不合成 undefined", async (value) => {
    expect((await retryAfterError(value)).retryAfterSeconds).toBeUndefined();
  });
  // 「 7」（前导空格）经 undici Headers 归一化为 "7"（探针在档 rework/tools/
  // probe-undici-header.mjs），输运面不可观测；实现面全串文法校验拒之，
  // 语义由 http.ts 函数注释承载（此处只登记不可观测事实）。
});

describe("请求头大小写归一与协议头通道", () => {
  it("同名异写去重合并（后者覆盖前者，赢家键名原样上 wire）", async () => {
    const mock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
      new Response("{}", { status: 200 }),
    );
    vi.stubGlobal("fetch", mock);
    // 同一 headers 对象两个异写键（JS 对象键面共存）——归一后恰一
    await customInstance<unknown>("/api/v2/meta", {
      method: "GET",
      headers: { "Idempotency-Key": "k1", "IDEMPOTENCY-KEY": "k2" },
    });
    const sent = (mock.mock.calls[0]?.[1] as RequestInit).headers as Record<string, string>;
    const keys = Object.keys(sent).filter((key) => key.toLowerCase() === "idempotency-key");
    expect(keys).toHaveLength(1);
    expect(keys[0]).toBe("IDEMPOTENCY-KEY"); // 赢家（后者）原始键名
    expect(sent[keys[0]!]).toBe("k2");
  });

  it("Authorization 注入去重（调用方小写 authorization 不与注入双写）", async () => {
    const store = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => void store.set(key, value),
      removeItem: (key: string) => void store.delete(key),
    });
    setApiToken("t-dedupe");
    const mock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
      new Response("{}", { status: 200 }),
    );
    vi.stubGlobal("fetch", mock);
    await customInstance<unknown>("/api/v2/meta", {
      method: "GET",
      headers: { authorization: "Bearer caller-side" },
    });
    const sent = (mock.mock.calls[0]?.[1] as RequestInit).headers as Record<string, string>;
    const keys = Object.keys(sent).filter((key) => key.toLowerCase() === "authorization");
    expect(keys).toHaveLength(1);
    expect(sent[keys[0]!]).toBe("Bearer t-dedupe"); // token 运行期真相胜出
  });

  it("registerRunOptions 经 options.headers 传 Idempotency-Key（生成函数协议头通道）", async () => {
    const store = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => void store.set(key, value),
      removeItem: (key: string) => void store.delete(key),
    });
    setApiToken("t-run-options");
    const optionsBody: RegisterRunOptionsRequest = {
      kind: "spatial",
      schema_version: "1.0.0",
      layout_ref: { layout_hash: "a".repeat(64), layout_id: "0f8e5c7a-1b2c-4d3e-8f9a-0b1c2d3e4f50", revision: 1 },
      projection_rule_set: { spec_hash: "b".repeat(64), spec_key: "projection", version: "1.0.0" },
      checks: ["geometry_projection", "unit_consistency"],
    };
    const fixture = await startFixture((_req, res) => {
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify({ content_digest: "c".repeat(64), schema_version: "1.0.0" }));
    });
    stubRemoteOrigin(fixture.origin);
    try {
      const receipt = await registerRunOptions("p-1", optionsBody, {
        headers: { "Idempotency-Key": "0e273d24-9f4c-4d2f-8e5a-6f1a2b3c4d5e" },
      });
      expect(receipt).toEqual({ content_digest: "c".repeat(64), schema_version: "1.0.0" });
      expect(fixture.seenHeaders[0]?.["idempotency-key"]).toBe(
        "0e273d24-9f4c-4d2f-8e5a-6f1a2b3c4d5e",
      );
      expect(fixture.seenHeaders[0]?.authorization).toBe("Bearer t-run-options");
      expect(fixture.seenHeaders[0]?.["content-type"]).toBe("application/json");
      expect(fixture.bodies[0] && JSON.parse(fixture.bodies[0])).toEqual(optionsBody);
      // 无第二 fetch：mutator 单次 fetch 完成补头（seenHeaders 恰一连接）
      expect(fixture.seenHeaders).toHaveLength(1);
    } finally {
      fixture.server.close();
    }
  });

  it("Idempotency-Key 用户意图一次生成并保留（两次调用同键逐字不变——mutator 不重生键）", async () => {
    const key = "7b3e1f0a-2c3d-4e5f-9a8b-7c6d5e4f3a2b";
    const fixture = await startFixture((_req, res) => {
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify({ content_digest: "d".repeat(64), schema_version: "1.0.0" }));
    });
    stubRemoteOrigin(fixture.origin);
    try {
      const body: SettingsWriteRequest = { action: "clear_api_key" };
      await updateRuntimeSettings(body, { headers: { "Idempotency-Key": key } });
      await updateRuntimeSettings(body, { headers: { "Idempotency-Key": key } });
      expect(fixture.seenHeaders).toHaveLength(2);
      expect(fixture.seenHeaders[0]?.["idempotency-key"]).toBe(key);
      expect(fixture.seenHeaders[1]?.["idempotency-key"]).toBe(key); // 同键保留
    } finally {
      fixture.server.close();
    }
  });

  it("publishDesignRevision 传完整 If-Match（含双引号强标签原样透传）", async () => {
    const strongTag = '"2f1a9c8e-version-base-token-0001"';
    const fixture = await startFixture((_req, res) => {
      res.writeHead(200, { "content-type": "application/json", etag: strongTag });
      res.end(JSON.stringify({ snapshot_seq: 1 }));
    });
    stubRemoteOrigin(fixture.origin);
    try {
      const createRequest = {
        summary: "发布" ,
      } as unknown as DesignRevisionCreateRequest;
      await publishDesignRevision("rev-1", createRequest, {
        headers: { "If-Match": strongTag, "Idempotency-Key": "3c2b1a09-8f7e-4d6c-9b5a-4e3f2a1b0c9d" },
      });
      expect(fixture.seenHeaders[0]?.["if-match"]).toBe(strongTag); // 完整 token（双引号在）
    } finally {
      fixture.server.close();
    }
  });
});
