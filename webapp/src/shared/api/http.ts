/**
 * orval 请求实例（mutator）：请求基底、错误归一化到领域错误码。
 *
 * 输入:  (url, init)（orval 8 生成代码传入：url=完整路径含查询串；
 *        init=RequestInit 形——method/headers/body/signal）
 * 输出:  Promise<T>（业务数据；错误统一抛 WaterprintApiError）
 *
 * 规格说明（R2 C1 纠偏 2026-08-28：基底恒空——orval 生成 url 已含
 *   /api 前缀（openapi path 锚面），禁二次前拼（曾致全端点 /api/api 404）；
 *   vite 代理/反代按 /api 键原样透传，同源约定不变）：
 *   - GOV5-1（orval 8 迁移）：mutator 签名 (url, RequestInit) 双参——
 *     查询串改由生成侧 getUrl 拼接（原 withQuery 逻辑上收生成器），
 *     JSON body 生成侧已 stringify 且 Content-Type 已拼入 headers；
 *   - 错误归一化：HTTP 状态 + 服务端领域异常字段 → WaterprintApiError
 *     {code, message, detail}（code=服务端 error_type，无则 HTTP_<status>；
 *     message=统一错误体 detail 文本；成功路径 2xx 非 JSON 体同归一——
 *     M3 对称面；422 附字段路径清单由 detail 承载）；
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

/** 领域错误（结构面冻结：code/message/detail——结构化消费，禁散落判断）。 */
export class WaterprintApiError extends Error {
  readonly code: string;
  readonly detail?: unknown;

  constructor(code: string, message: string, detail?: unknown) {
    super(message);
    this.name = "WaterprintApiError";
    this.code = code;
    this.detail = detail;
  }
}

// 请求基底恒空（R2 C1）：orval 生成 url 已含 /api 前缀——禁二次前拼。
// 联机第六批：客户端模式（getRemoteBaseUrl 非 null）基底=远程服务器
// origin（归一化无尾斜线——url 以 /api 起无缝前拼）；本地模式恒空=
// 同源零行为变。基址切换实现层=mutator 单点（全部 orval 生成调用同经
// 此处，无第二拦截面；SSE 面在 sseUrl.ts 同源切换）。
const BASE_URL = "";

/** WP2-b1 AC-11（orval 8.52 SSE mutator 契约）：SSE 请求判别——生成侧对两条
 * v2 SSE 操作恒并 Accept: text/event-stream（getHeaders 合并产物，小写键
 * 面）；JSON 请求不带该 Accept，判别零歧义。headers 三形态（Headers 实例/
 * 二元组数组/plain object）归一展开。 */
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

const SSE_ACCEPT_VALUE = "text/event-stream";

const isSseRequest = (init: RequestInit): boolean =>
  headerEntries(init.headers).some(
    ([name, value]) =>
      name.toLowerCase() === "accept" && value.trim() === SSE_ACCEPT_VALUE,
  );

export const customInstance = <T>(url: string, init: RequestInit): Promise<T> => {  const path = `${getRemoteBaseUrl() ?? BASE_URL}${url}`;
  // R2-A 批2 D3：token 同步现读——非空拼 Bearer（空=零注入零行为变化）；
  // 生成侧 headers 已含 Content-Type 等静态面（plain object 形态直并）
  const apiToken = getApiToken();
  const headers: Record<string, string> = {
    ...((init.headers as Record<string, string> | undefined) ?? {}),
  };
  if (apiToken !== null) {
    headers.Authorization = `Bearer ${apiToken}`; // token 运行期真相（orval 面无显式 Authorization）
  }
  const responsePromise = fetch(path, {
    ...init,
    headers,
  });
  // WP2-b1 AC-11（orval 8.52 SSE mutator 契约）：SSE 路径返回未读 body 的
  // 原始 Response——生成侧自证 bodyUsed/locked（非原始 Response 即
  // orvalSseFatal TypeError）、自读错误体并抛结构化错误（status/info）、
  // 自治流解析与 Last-Event-ID 重连；本实例禁先 text()/json() 消费 body。
  // 401 先派发 AUTH_EVENT（自愈回路与 JSON 路径对齐——派发后仍交原始
  // Response，错误形态归生成侧）；node 测试环境无 window——守卫零派发。
  if (isSseRequest(init)) {
    return responsePromise.then((response) => {
      if (response.status === 401 && typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent(AUTH_EVENT));
      }
      return response as T;
    });
  }
  return responsePromise.then(async (response) => {
    if (!response.ok) {
      // R2-A 批2 D4：401 先派发 AUTH_EVENT 再走既有归一化 throw
      // （node 测试环境无 window——守卫零派发，错误语义不变；次序由
      // http.test.ts 时序标记断言锁——R 轮 G1-04）
      if (response.status === 401 && typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent(AUTH_EVENT));
      }
      // 错误归一化：服务端统一错误体 {detail, error_type} → WaterprintApiError
      let payload: unknown = null;
      try {
        const text = await response.text();
        payload = text ? JSON.parse(text) : null;
      } catch {
        payload = null; // 非 JSON 错误体（网关页等）——detail 留空
      }
      const body =
        payload && typeof payload === "object"
          ? (payload as Record<string, unknown>)
          : {};
      const code =
        typeof body.error_type === "string" ? body.error_type : `HTTP_${response.status}`;
      const rawDetail = body.detail;
      const message =
        typeof rawDetail === "string" && rawDetail
          ? rawDetail
          : `请求失败：${init.method ?? "GET"} ${path} → ${response.status}`;
      throw new WaterprintApiError(code, message, payload ?? undefined);
    }
    if (response.status === 204) {
      return undefined as T;
    }
    const text = await response.text();
    if (!text) {
      return undefined as T;
    }
    // M3 对称面：成功路径 2xx 非 JSON 体同归一（禁裸 SyntaxError 面世）
    try {
      return JSON.parse(text) as T;
    } catch (error) {
      throw new WaterprintApiError(
        `HTTP_${response.status}`,
        `响应解析失败：${init.method ?? "GET"} ${path} → ${response.status}（2xx 非 JSON 体）`,
        error instanceof Error ? error.message : String(error),
      );
    }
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
