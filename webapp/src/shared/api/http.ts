/**
 * orval 请求实例（mutator）：请求基底、错误归一化到领域错误码。
 *
 * 输入:  (url, init)（orval 8 生成代码传入：url=完整路径含查询串；
 *        init=WaterprintRequestInit 形——method/headers/body/signal＋
 *        可选 onResponse 请求级元数据接收器）
 * 输出:  Promise<T>（业务数据；错误统一抛 WaterprintApiError）
 *
 * 规格说明（R2 C1 纠偏 2026-08-28：基底恒空——orval 生成 url 已含
 *   /api 前缀（openapi path 锚面），禁二次前拼（曾致全端点 /api/api 404）；
 *   vite 代理/反代按 /api 键原样透传，同源约定不变）：
 *   - GOV5-1（orval 8 迁移）：mutator 签名 (url, WaterprintRequestInit)
 *     双参——查询串改由生成侧 getUrl 拼接（原 withQuery 逻辑上收生成器），
 *     JSON body 生成侧已 stringify 且 Content-Type 已拼入 headers；
 *   - 错误归一化：HTTP 状态 + 服务端领域异常字段 → WaterprintApiError
 *     {code, message, detail}（code=服务端 error_type，无则 HTTP_<status>；
 *     message=统一错误体 detail 文本；成功路径 2xx 非 JSON 体同归一——
 *     M3 对称面；422 附字段路径清单由 detail 承载）；
 *   - WP2-b2（Q7 双信封）：v2 JSON 错误体识别 {code,message,details,
 *     request_id,retryable} → code=message字段映射，details 入 detail，
 *     request_id/retryable 落附加可选字段；Retry-After 响应头（十进制整秒
 *     ＝全串数字文法，非前缀解析——"1.5"/"1abc"/数字开头日期不合成）保留
 *     到 retryAfterSeconds（非正整数不合成）；legacy {error_type,detail}
 *     路径原样保留（旧消费面零行为变化）；
 *   - WP2-b2（请求级元数据接收器 design §4）：生成函数第二参数扩展可选
 *     onResponse——一次请求把自身 status/只读选定响应头/媒体类型与成功体
 *     或结构化错误回交调用点（每请求恰一次；无全局「最近响应」缓存）；
 *     onResponse 在进 fetch 前剔除（不外泄 fetch init）；接收器异常不拦
 *     归一化 throw（原错误优先面世）；
 *   - WP2-b2（请求头大小写归一）：进 fetch 前按小写键去重合并（后者
 *     覆盖前者——生成静态头 vs options.headers 同名异写不重复上_wire），
 *     保留赢家原始键名大小写；Authorization 注入仍大写 A（既有断言面）；
 *   - WP2-b2（协议头通道）：Idempotency-Key/If-Match 等协议头一律由
 *     调用方经 options.headers 传入——写入端按用户意图一次生成并保留
 *     （mutator 不重生键、不为补头另写 fetch），版本发布传完整 If-Match
 *     （含双引号强标签原样）；写秘密（SetSettingsKey.api_key）走生成的
 *     普通命令函数（updateRuntimeSettings），禁入 useMutation 持久缓存
 *     （mutation cache 驻留末次变量=可重放持久态）；
 *   - WP2-b2（text/plain 编辑表示分支）：Accept 恰为 text/plain 的请求
 *     返回响应文本（不 JSON 解析）；三核（媒体/ID/ETag）与 JSON 通道
 *     收窄在 editRepresentation.ts（readVersionEditRepresentation/
 *     asJsonDetail——本目录手写面第二件，无第二网络出口：只组合生成
 *     函数调用与本实例判定面）；若编辑表示走 React Query，表示标记必须
 *     计入 query key（与同 URI 默认 JSON queryOptions 分键，禁串缓存）；
 *   - R2-A 批2 D3 Bearer 注入：请求面 getApiToken() 同步现读——非空则
 *     拼 Authorization: Bearer <token>（空=零注入零行为变化；token.ts
 *     localStorage 单一真相，设置页保存即时生效）；
 *   - R2-A 批2 D4 401 通知：响应面 status===401 先 window.dispatchEvent
 *     (AUTH_EVENT) 再走既有归一化 throw（错误语义零变化仅加通知面——
 *     App.tsx 监听自动开连接设置 Modal=错 token 自愈回路；node 测试
 *     环境无 window——typeof 守卫零派发）；
 *   - SSE 订阅双轨（WP2-b1 2026-12-10 起）：旧面 /api/events/* 仍 EventSource
 *     直连（useTaskEventSource，？token= 查询通道）；orval 8.52 生成的两条
 *     v2 SSE 操作（getEventStream/streamAiTurn）经本实例——SSE 请求
 *     （Accept: text/event-stream）返回未读 body 的原始 Response（生成侧
 *     契约：非原始 Response 即 orvalSseFatal TypeError；错误体与流解析归
 *     生成侧，Last-Event-ID 重连自治），401 先派发 AUTH_EVENT 再交原始
 *     Response（错误形态与 JSON 路径分立——生成侧结构化错误 status/info）；
 *     #27/#32 双通道分工与 parseSseEventEnvelope 桥语义不变；
 *   - 本文件是 shared/api 中唯一允许手写的文件；generated/ 禁手改；
 *   - B15 增 409 锁冲突判定面（LOCK_HINT/isLockConflict——自
 *     solutionsFields 上移单源；口径源=UX2 AssumptionsPanel D3）；
 *   - F2 并发丢更新批（2026-11-20）增条件保存冲突判定面
 *     isSaveConflict（error_type=ProjectConcurrentWriteError——与锁
 *     冲突分立，无 HTTP_409 兜底；呈现面=shared/ui/saveConflictModal）；
 *   - 联机第六批（客户端模式）：请求基底=本地恒空 ∪ 远程 origin 前拼
 *     （getRemoteBaseUrl 同步现读——null=零行为变；非 null=全部生成
 *     调用走远程，token 仍沿 getApiToken Bearer 通道不变）。
 */

import { AUTH_EVENT } from "../events";
import type { EventEnvelope } from "./generated/model";
import { getRemoteBaseUrl } from "./remoteBase";
import { getApiToken } from "./token";

/** 领域错误（结构面冻结：code/message/detail——结构化消费，禁散落判断）。
 * WP2-b2 附加可选字段（旧消费面零影响）：retryAfterSeconds（Retry-After
 * 十进制整秒保留）/requestId（信封或 X-Request-ID）/retryable（信封透传）。 */
export class WaterprintApiError extends Error {
  readonly code: string;
  readonly detail?: unknown;
  readonly retryAfterSeconds?: number;
  readonly requestId?: string;
  readonly retryable?: boolean;

  constructor(
    code: string,
    message: string,
    detail?: unknown,
    extra?: {
      retryAfterSeconds?: number;
      requestId?: string;
      retryable?: boolean;
    },
  ) {
    super(message);
    this.name = "WaterprintApiError";
    this.code = code;
    this.detail = detail;
    this.retryAfterSeconds = extra?.retryAfterSeconds;
    this.requestId = extra?.requestId;
    this.retryable = extra?.retryable;
  }
}

/** 请求级响应元数据（WP2-b2 design §4——一次请求恰一次回交调用点）。
 * ok=HTTP 响应面语义（2xx true）；headers=只读选定响应头（小写键，冻结
 * 副本）；body=成功体（JSON 已解析/文本字符串/204 undefined）；
 * error=归一化失败在场时与 throw 同一实例（body 缺席）。 */
export interface WaterprintResponseMeta {
  status: number;
  ok: boolean;
  mediaType: string | null;
  headers: Readonly<Record<string, string>>;
  body?: unknown;
  error?: WaterprintApiError;
}

/** 生成函数第二参数（RequestInit 扩展）：onResponse 为请求级元数据接收器
 * ——进 fetch 前剔除内部参数，不外泄 fetch init。 */
export interface WaterprintRequestInit extends RequestInit {
  onResponse?: (meta: WaterprintResponseMeta) => void;
}

// 请求基底恒空（R2 C1）：orval 生成 url 已含 /api 前缀——禁二次前拼。
// 联机第六批：客户端模式（getRemoteBaseUrl 非 null）基底=远程服务器
// origin（归一化无尾斜线——url 以 /api 起无缝前拼）；本地模式恒空=
// 同源零行为变。基址切换实现层=mutator 单点（全部 orval 生成调用同经
// 此处，无第二拦截面；SSE 面在 sseUrl.ts 同源切换）。
const BASE_URL = "";

/** headers 三形态（Headers 实例/二元组数组/plain object）归一展开。 */
const headerEntries = (headers: RequestInit["headers"]): [string, string][] => {
  if (headers === undefined || headers === null) return [];
  if (typeof Headers !== "undefined" && headers instanceof Headers) {
    return [...headers.entries()];
  }
  if (Array.isArray(headers)) {
    return headers as [string, string][];
  }
  return Object.entries(headers as Record<string, string>);
};

/** 请求头大小写归一（WP2-b2）：按小写键去重合并（后者覆盖前者）——返回
 * Map（小写键→[原始键名, 值]）：分支判别走小写视图，wire 面保留赢家原始
 * 键名大小写（生成侧小写 vs 调用方 Idempotency-Key 同名异写不重复上_wire）。 */
const mergeRequestHeaders = (
  headers: RequestInit["headers"],
): Map<string, [string, string]> => {
  const merged = new Map<string, [string, string]>();
  for (const [name, value] of headerEntries(headers)) {
    merged.set(name.toLowerCase(), [name, value]);
  }
  return merged;
};

const SSE_ACCEPT_VALUE = "text/event-stream";
const TEXT_PLAIN_ACCEPT_VALUE = "text/plain";

/** 只读选定响应头（WP2-b2 元数据接收器——小写键白名单副本）。 */
const SELECTED_RESPONSE_HEADERS = [
  "etag",
  "retry-after",
  "idempotency-replayed",
  "x-request-id",
  "vary",
  "cache-control",
] as const;

const selectResponseHeaders = (
  response: Response,
): Readonly<Record<string, string>> => {
  const selected: Record<string, string> = {};
  for (const name of SELECTED_RESPONSE_HEADERS) {
    const value = response.headers.get(name);
    if (value !== null) {
      selected[name] = value;
    }
  }
  return Object.freeze(selected);
};

/** Retry-After 保留（Q7：十进制整秒，schema integer/minimum 1）——先做
 * 全串十进制数字文法校验（非前缀解析："1.5"/"1abc"/"1e3"/数字开头
 * HTTP-date/前导空格等一律 undefined），再转换并要求安全整数且 ≥1；
 * 非正整数（HTTP-date/缺失/0/超安全整数数字串）不合成 undefined。 */
const parseRetryAfterSeconds = (raw: string | null): number | undefined => {
  if (raw === null) return undefined;
  if (!/^[0-9]+$/.test(raw)) return undefined;
  const parsed = Number(raw);
  return Number.isSafeInteger(parsed) && parsed >= 1 ? parsed : undefined;
};

/** v2 JSON 错误体识别（Q7 ErrorEnvelope：{code,message,details,
 * request_id,retryable}）——code 非空字符串即判 v2 信封。 */
const v2EnvelopeField = (
  body: Record<string, unknown>,
  field: string,
): string | undefined => {
  const value = body[field];
  return typeof value === "string" && value !== "" ? value : undefined;
};

const fallbackMessage = (
  method: string | undefined,
  path: string,
  status: number,
): string => `请求失败：${method ?? "GET"} ${path} → ${status}`;

/** 非 2xx 错误归一（Q7 双信封）：v2 {code,…} 优先，legacy {error_type,
 * detail} 原样；Retry-After/X-Request-ID 两面共通附加。 */
const normalizeErrorResponse = (
  response: Response,
  method: string | undefined,
  path: string,
  payload: unknown,
): WaterprintApiError => {
  const body =
    payload && typeof payload === "object"
      ? (payload as Record<string, unknown>)
      : {};
  const retryAfterSeconds = parseRetryAfterSeconds(
    response.headers.get("retry-after"),
  );
  const requestIdHeader = response.headers.get("x-request-id") ?? undefined;
  const v2Code = v2EnvelopeField(body, "code");
  if (v2Code !== undefined) {
    const message = v2EnvelopeField(body, "message") ?? fallbackMessage(method, path, response.status);
    return new WaterprintApiError(v2Code, message, body.details, {
      retryAfterSeconds,
      requestId: v2EnvelopeField(body, "request_id") ?? requestIdHeader,
      retryable:
        typeof body.retryable === "boolean" ? body.retryable : undefined,
    });
  }
  const rawDetail = body.detail;
  const message =
    typeof rawDetail === "string" && rawDetail
      ? rawDetail
      : fallbackMessage(method, path, response.status);
  const code =
    typeof body.error_type === "string" ? body.error_type : `HTTP_${response.status}`;
  return new WaterprintApiError(code, message, payload ?? undefined, {
    retryAfterSeconds,
    requestId: requestIdHeader,
  });
};

export const customInstance = <T>(
  url: string,
  init: WaterprintRequestInit,
): Promise<T> => {
  // WP2-b2：内部参数进 fetch 前剔除（接收器不外泄 fetch init）
  const { onResponse, ...fetchInit } = init;
  const path = `${getRemoteBaseUrl() ?? BASE_URL}${url}`;
  // R2-A 批2 D3：token 同步现读——非空拼 Bearer（空=零注入零行为变化）；
  // 生成侧 headers 已含 Content-Type 等静态面（大小写归一后直并）
  const apiToken = getApiToken();
  const merged = mergeRequestHeaders(fetchInit.headers);
  if (apiToken !== null) {
    // token 运行期真相（orval 面无显式 Authorization；覆盖调用方同名异写
    // ——归一面单一 authorization 头上 wire，不双写）
    merged.set("authorization", ["Authorization", `Bearer ${apiToken}`]);
  }
  const headers = Object.fromEntries(merged.values());
  // 分支判别走小写视图（wire headers 保留赢家原始键名——Accept/accept 同判）
  const acceptValue = merged.get("accept")?.[1]?.trim();
  const responsePromise = fetch(path, {
    ...fetchInit,
    headers,
  });
  // WP2-b1 AC-11（orval 8.52 SSE mutator 契约）：SSE 路径返回未读 body 的
  // 原始 Response——生成侧自证 bodyUsed/locked（非原始 Response 即
  // orvalSseFatal TypeError）、自读错误体并抛结构化错误（status/info）、
  // 自治流解析与 Last-Event-ID 重连；本实例禁先 text()/json() 消费 body。
  // 401 先派发 AUTH_EVENT（自愈回路与 JSON 路径对齐——派发后仍交原始
  // Response，错误形态归生成侧）；node 测试环境无 window——守卫零派发。
  if (acceptValue === SSE_ACCEPT_VALUE) {
    return responsePromise.then((response) => {
      if (response.status === 401 && typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent(AUTH_EVENT));
      }
      return response as T;
    });
  }
  return responsePromise.then(async (response) => {
    const mediaType = response.headers.get("content-type");
    if (!response.ok) {
      // R2-A 批2 D4：401 先派发 AUTH_EVENT 再走既有归一化 throw
      // （node 测试环境无 window——守卫零派发，错误语义不变；次序由
      // http.test.ts 时序标记断言锁——R 轮 G1-04）
      if (response.status === 401 && typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent(AUTH_EVENT));
      }
      // 错误归一化：Q7 双信封（v2 {code,…}/legacy {error_type,detail}）
      let payload: unknown = null;
      try {
        const text = await response.text();
        payload = text ? JSON.parse(text) : null;
      } catch {
        payload = null; // 非 JSON 错误体（网关页等）——detail 留空
      }
      const error = normalizeErrorResponse(response, fetchInit.method, path, payload);
      onResponse?.({
        status: response.status,
        ok: false,
        mediaType,
        headers: selectResponseHeaders(response),
        error,
      });
      throw error;
    }
    // WP2-b2：text/plain 编辑表示分支——返回响应文本（不 JSON 解析）；
    // 媒体/ID/ETag 三核归 readVersionEditRepresentation（消费端收口）
    if (acceptValue === TEXT_PLAIN_ACCEPT_VALUE) {
      const body = await response.text();
      onResponse?.({
        status: response.status,
        ok: true,
        mediaType,
        headers: selectResponseHeaders(response),
        body,
      });
      return body as T;
    }
    if (response.status === 204) {
      onResponse?.({
        status: response.status,
        ok: true,
        mediaType,
        headers: selectResponseHeaders(response),
        body: undefined,
      });
      return undefined as T;
    }
    const text = await response.text();
    if (!text) {
      onResponse?.({
        status: response.status,
        ok: true,
        mediaType,
        headers: selectResponseHeaders(response),
        body: undefined,
      });
      return undefined as T;
    }
    // M3 对称面：成功路径 2xx 非 JSON 体同归一（禁裸 SyntaxError 面世）
    let parsed: unknown;
    try {
      parsed = JSON.parse(text) as T;
    } catch (error) {
      const normalized = new WaterprintApiError(
        `HTTP_${response.status}`,
        `响应解析失败：${fetchInit.method ?? "GET"} ${path} → ${response.status}（2xx 非 JSON 体）`,
        error instanceof Error ? error.message : String(error),
      );
      onResponse?.({
        status: response.status,
        ok: true,
        mediaType,
        headers: selectResponseHeaders(response),
        error: normalized,
      });
      throw normalized;
    }
    onResponse?.({
      status: response.status,
      ok: true,
      mediaType,
      headers: selectResponseHeaders(response),
      body: parsed,
    });
    return parsed as T;
  });
};

/** WP2-b1 AC-11 SSE 负载类型桥（唯一适配点；2026-12-10 主控追问裁决规则 2）。
 *
 * 背景：orval 8.52.0 生成的流 TS 类型＝itemSchema 整帧（GetEventStream200，
 * data: string），data.contentSchema 的 $ref EventEnvelope 未解引用（上游
 * #4696 未进任何已发布版；#4693 的 transformEvent/reviver 均为类型保持
 * 运行时钩子、无输出侧类型配置面——配置面事实与源码定位见
 * dev-troupe wp2/b1 evidence §4b）。本桥是 v2 SSE 流（getEventStream/
 * streamAiTurn）负载的类型化唯一入口：生成运行时实际产出＝data 字段
 * JSON.parse 后的 EventEnvelope 形对象（夹具实证），本桥做最小运行时形状
 * 校验后按 generated EventEnvelope 类型交还；并兼容「整帧 +data 字符串」
 * 形态（上游修复类型后过渡期无害——两形态判定键＝有无 seq）。
 *
 * 消费面约定：B7–B9 起 v2 SSE 消费一律经本桥取类型化负载（禁直接把生成
 * 流元素当整帧消费）；旧面 /api/events/* EventSource 轨道（useTaskEventSource）
 * 线格式为 TaskEvent，不经本桥。非法形状/非法 JSON 一律抛
 * WaterprintApiError(code=SseEnvelopeMalformed)——禁裸 cast 面世。
 */
export function parseSseEventEnvelope(event: unknown): EventEnvelope {
  let candidate: unknown = event;
  if (
    typeof candidate === "object" &&
    candidate !== null &&
    typeof (candidate as { data?: unknown }).data === "string" &&
    !("seq" in candidate)
  ) {
    // 整帧形态：data 字段承载 JSON 文本——解析后进入形状校验
    try {
      candidate = JSON.parse((candidate as { data: string }).data);
    } catch (error) {
      throw new WaterprintApiError(
        "SseEnvelopeMalformed",
        "SSE 事件 data 字段非法 JSON",
        error instanceof Error ? error.message : String(error),
      );
    }
  }
  const problems = envelopeShapeProblems(candidate);
  if (problems.length > 0) {
    throw new WaterprintApiError(
      "SseEnvelopeMalformed",
      `SSE 事件负载形状不符 EventEnvelope（events §3.1 六字段）：${problems.join("；")}`,
      problems,
    );
  }
  return candidate as EventEnvelope;
}

/** 最小形状校验（不做 payload 联合判别——领域校验归服务端与 B9 消费面）。 */
function envelopeShapeProblems(value: unknown): string[] {
  const problems: string[] = [];
  if (typeof value !== "object" || value === null) {
    return [`负载须为对象，实见 ${value === null ? "null" : typeof value}`];
  }
  const body = value as Record<string, unknown>;
  const isInt = (input: unknown): input is number =>
    typeof input === "number" && Number.isInteger(input);
  if (!isInt(body.seq) || body.seq < 1) problems.push("seq 须为 ≥1 整数");
  if (typeof body.type !== "string") problems.push("type 须为字符串");
  if (typeof body.schema_version !== "string") {
    problems.push("schema_version 须为字符串");
  }
  if (typeof body.aggregate !== "object" || body.aggregate === null) {
    problems.push("aggregate 须为对象");
  }
  if (typeof body.payload !== "object" || body.payload === null) {
    problems.push("payload 须为对象");
  }
  if (typeof body.occurred_at !== "string") problems.push("occurred_at 须为字符串");
  return problems;
}

/** 409 锁冲突保守提示（CP2 D2——照 UX2 AssumptionsPanel 口径不 force 不重试；
 *  B15 自 features/solutions/lib/solutionsFields.ts 上移收敛——原 AssumptionsPanel
 *  本地双实现销账，判定语义单源）。 */
export const LOCK_HINT = "项目已被他处修改，请刷新后重试（并发写锁守门——不自动覆盖）";

/** 409 面=锁文件冲突（server error_type=ProjectLockedError；HTTP_409 兜底）。 */
export function isLockConflict(error: unknown): boolean {
  return (
    error instanceof WaterprintApiError &&
    (error.code === "ProjectLockedError" || error.code === "HTTP_409")
  );
}

/**
 * 409 面=条件保存基线不符（F2 并发丢更新批 2026-11-20；server
 * error_type=ProjectConcurrentWriteError——?base_hash≠存档现行
 * content_hash）。与 isLockConflict 分立判定：本 code 精确，无 HTTP_409
 * 兜底（兜底族归锁冲突提示面）；消费面先判本函数再落锁冲突回退。
 */
export function isSaveConflict(error: unknown): boolean {
  return (
    error instanceof WaterprintApiError &&
    error.code === "ProjectConcurrentWriteError"
  );
}
