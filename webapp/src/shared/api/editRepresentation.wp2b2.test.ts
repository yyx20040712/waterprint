/**
 * D3 编辑基线表示消费助手测试（WP2-b2）：text/plain 编辑表示三核＋
 * JSON 通道收窄＋设置面（#38/#39）——与 http.wp2b2.test.ts 分件
 * （行数预算拆分，断言面互补不重叠）。
 *
 * 输入:  readVersionEditRepresentation/asJsonDetail（editRepresentation.ts）
 *        ＋orval 生成的 getDesignRevision/getRuntimeSettings/
 *        updateRuntimeSettings＋node:http 环回服务（本进程内
 *        127.0.0.1:0，零真实外联）
 * 输出:  八面断言——①三核通过（媒体/ID/ETag 齐备→{id,etag,raw}；wire
 *        Accept=text/plain；读请求无 If-Match/幂等键）②正文非请求版本
 *        ID ③媒体非 text/plain ④ETag 缺席 ⑤JSON 通道误用（响应体非
 *        字符串）⑥asJsonDetail 收窄（Detail 直通/字符串硬错误）⑦
 *        settings 读 Cache-Control 上接收器 ⑧settings 写普通命令直返
 *        脱敏回执（不回显请求秘密）
 *
 * 规格说明（WP2-b2 design §3/§4）：编辑表示三核缺一即停不合成基线；
 *   React Query 消费编辑表示须把表示标记计入 query key（本测试面为
 *   函数级——无 UI 流，约定面见 editRepresentation.ts 规格头）；写秘密
 *   走生成的普通命令函数（不入 useMutation 持久缓存）。
 */
import { createServer, type IncomingMessage, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  asJsonDetail,
  readVersionEditRepresentation,
} from "./editRepresentation";
import { getDesignRevision } from "./generated/v2-process-designs/v2-process-designs";
import {
  getRuntimeSettings,
  updateRuntimeSettings,
} from "./generated/v2-settings/v2-settings";
import type { SettingsWriteRequest } from "./generated/model";
import { WaterprintApiError, type WaterprintResponseMeta } from "./http";
import { clearApiToken } from "./token";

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

describe("text/plain 编辑表示（D3 三核——缺一即停不合成基线）", () => {
  const revisionId = "5e9a1c7b-3d4e-4f5a-8b9c-0d1e2f3a4b5c";

  function startEditServer(headers: Record<string, string>, body: string): Promise<FixtureServer> {
    return startFixture((_req, res) => {
      res.writeHead(200, headers);
      res.end(body);
    });
  }

  it("三核通过：媒体/ID/ETag 齐备 → {id, etag, raw}；wire Accept=text/plain", async () => {
    const fixture = await startEditServer(
      {
        "content-type": "text/plain",
        etag: '"edit-etag-1"',
        vary: "Accept, Origin",
      },
      revisionId,
    );
    stubRemoteOrigin(fixture.origin);
    try {
      const representation = await readVersionEditRepresentation(
        (options) => getDesignRevision(revisionId, options),
        revisionId,
      );
      expect(representation).toEqual({ id: revisionId, etag: '"edit-etag-1"', raw: revisionId });
      expect(fixture.seenHeaders[0]?.accept).toBe("text/plain"); // 助手经 options.headers 传 Accept
      expect(fixture.seenHeaders[0]?.["if-match"]).toBeUndefined(); // 读请求无 If-Match/幂等键
      expect(fixture.seenHeaders[0]?.["idempotency-key"]).toBeUndefined();
    } finally {
      fixture.server.close();
    }
  });

  it("正文非请求版本 ID → EditRepresentationInvalid（不合成基线）", async () => {
    const fixture = await startEditServer(
      { "content-type": "text/plain", etag: '"etag-x"' },
      "not-the-requested-id",
    );
    stubRemoteOrigin(fixture.origin);
    try {
      const run = readVersionEditRepresentation(
        (options) => getDesignRevision(revisionId, options),
        revisionId,
      );
      await expect(run).rejects.toMatchObject({ code: "EditRepresentationInvalid" });
    } finally {
      fixture.server.close();
    }
  });

  it("媒体非 text/plain（JSON 通道误配）→ EditRepresentationInvalid", async () => {
    const fixture = await startEditServer(
      { "content-type": "application/json", etag: '"etag-y"' },
      JSON.stringify({ snapshot_seq: 3 }),
    );
    stubRemoteOrigin(fixture.origin);
    try {
      const run = readVersionEditRepresentation(
        (options) => getDesignRevision(revisionId, options),
        revisionId,
      );
      await expect(run).rejects.toMatchObject({ code: "EditRepresentationInvalid" });
      // 错误详情点名列媒体项
      const caught = await readVersionEditRepresentation(
        (options) => getDesignRevision(revisionId, options),
        revisionId,
      ).catch((error: unknown) => error as WaterprintApiError);
      expect(JSON.stringify((caught as WaterprintApiError).detail)).toContain("text/plain");
    } finally {
      fixture.server.close();
    }
  });

  it("ETag 缺席 → EditRepresentationInvalid（text/plain 变体必有头）", async () => {
    const fixture = await startEditServer({ "content-type": "text/plain" }, revisionId);
    stubRemoteOrigin(fixture.origin);
    try {
      await expect(
        readVersionEditRepresentation(
          (options) => getDesignRevision(revisionId, options),
          revisionId,
        ),
      ).rejects.toMatchObject({ code: "EditRepresentationInvalid" });
    } finally {
      fixture.server.close();
    }
  });

  it("JSON 通道误用（响应体非字符串）→ EditRepresentationInvalid（typeof 核验）", async () => {
    const mock = vi.fn(async () =>
      new Response(JSON.stringify({ snapshot_seq: 1 }), {
        status: 200,
        headers: { "content-type": "application/json", etag: '"etag-z"' },
      }),
    );
    vi.stubGlobal("fetch", mock);
    // 不经助手传 Accept——request 返回解析后对象（JSON 通道）
    await expect(
      readVersionEditRepresentation((options) => getDesignRevision(revisionId, options), revisionId),
    ).rejects.toMatchObject({ code: "EditRepresentationInvalid" });
  });
});

describe("JSON 通道收窄与设置面（#38/#39）", () => {
  it("asJsonDetail：Detail 直通；字符串硬错误（JsonDetailExpected）", async () => {
    const detail = { snapshot_seq: 1, revision_id: "r-1" };
    expect(asJsonDetail(detail)).toBe(detail); // 同一引用直通（运行时窄化零拷贝）
    expect(() => asJsonDetail("5e9a1c7b")).toThrow(WaterprintApiError);
    try {
      asJsonDetail("5e9a1c7b");
    } catch (error) {
      expect((error as WaterprintApiError).code).toBe("JsonDetailExpected");
    }
  });

  it("getRuntimeSettings 元数据面：Cache-Control: no-store 上接收器（脱敏投影直返）", async () => {
    const projection = {
      snapshot_seq: 9,
      has_api_key: false,
      source: "none",
      completeness: "missing",
    };
    const fixture = await startFixture((_req, res) => {
      res.writeHead(200, {
        "content-type": "application/json",
        "cache-control": "no-store",
        "x-request-id": "req-settings",
      });
      res.end(JSON.stringify(projection));
    });
    stubRemoteOrigin(fixture.origin);
    try {
      const received: WaterprintResponseMeta[] = [];
      const detail = await getRuntimeSettings({
        onResponse: (meta) => void received.push(meta),
      });
      expect(detail).toEqual(projection);
      expect(received[0]!.headers["cache-control"]).toBe("no-store"); // 只读选定头上接收器
      expect(received[0]!.headers["x-request-id"]).toBe("req-settings");
      expect(fixture.seenHeaders[0]?.["content-type"]).toBeUndefined(); // GET 无 body 无 Content-Type
    } finally {
      fixture.server.close();
    }
  });

  it("updateRuntimeSettings 普通命令函数直返脱敏回执（不回显请求秘密）", async () => {
    const projection = {
      snapshot_seq: 10,
      has_api_key: true,
      source: "os_keyring",
      completeness: "configured",
    };
    const fixture = await startFixture((_req, res) => {
      res.writeHead(200, { "content-type": "application/json", "cache-control": "no-store" });
      res.end(JSON.stringify(projection));
    });
    stubRemoteOrigin(fixture.origin);
    try {
      const secret = "sk-set-api-key-secret-value";
      const detail = await updateRuntimeSettings(
        { action: "set_api_key", api_key: secret } as SettingsWriteRequest,
        { headers: { "Idempotency-Key": "9d8c7b6a-5f4e-4d3c-8b9a-0f1e2d3c4b5a" } },
      );
      // 回执=同一脱敏状态模型：从不回显请求（api_key 不在场）
      expect(detail).toEqual(projection);
      expect(JSON.stringify(detail)).not.toContain(secret);
      expect(fixture.bodies[0]).not.toContain("masked"); // 原始体按用户意图原样上行
      expect(fixture.bodies[0]).toContain("set_api_key");
    } finally {
      fixture.server.close();
    }
  });
});

describe("媒体 essence 精确比较与正文恒等核验（WP2-b2 整改 M1——不前缀匹配、不 trim）", () => {
  const revisionId = "5e9a1c7b-3d4e-4f5a-8b9c-0d1e2f3a4b5c";

  /** 单夹具：给定响应头与体，断言四重核验拒（EditRepresentationInvalid）。 */
  async function expectInvalid(headers: Record<string, string>, body: string): Promise<void> {
    const fixture = await startFixture((_req, res) => {
      res.writeHead(200, headers);
      res.end(body);
    });
    stubRemoteOrigin(fixture.origin);
    try {
      await expect(
        readVersionEditRepresentation(
          (options) => getDesignRevision(revisionId, options),
          revisionId,
        ),
      ).rejects.toMatchObject({ code: "EditRepresentationInvalid" });
    } finally {
      fixture.server.close();
    }
  }

  it("正控：text/plain; charset=utf-8（首个分号剥参后 essence 恰等）→ 通过，id/raw 恒等", async () => {
    const fixture = await startFixture((_req, res) => {
      res.writeHead(200, {
        "content-type": "text/plain; charset=utf-8",
        etag: '"etag-charset"',
      });
      res.end(revisionId);
    });
    stubRemoteOrigin(fixture.origin);
    try {
      const representation = await readVersionEditRepresentation(
        (options) => getDesignRevision(revisionId, options),
        revisionId,
      );
      expect(representation).toEqual({ id: revisionId, etag: '"etag-charset"', raw: revisionId });
    } finally {
      fixture.server.close();
    }
  });

  it.each(["text/plain-evil", "text/plaintext", "text/plain+json", "text/plain ; charset=utf-8"])(
    "媒体 %s（前缀同、essence 非 text/plain）→ EditRepresentationInvalid",
    async (mediaType) => {
      await expectInvalid({ "content-type": mediaType, etag: '"etag-media"' }, revisionId);
    },
  );

  it("媒体 TEXT/PLAIN（essence 比较区分大小写）→ EditRepresentationInvalid", async () => {
    await expectInvalid({ "content-type": "TEXT/PLAIN", etag: '"etag-case"' }, revisionId);
  });

  it.each([
    ["ID+换行", `${revisionId}\n`],
    ["前导空格", ` ${revisionId}`],
    ["尾随空格", `${revisionId} `],
  ])("正文%s → EditRepresentationInvalid（正文恒等比较，不 trim）", async (_label, body) => {
    await expectInvalid({ "content-type": "text/plain", etag: '"etag-body"' }, body);
  });
});
