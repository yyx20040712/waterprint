/**
 * D3 编辑基线表示消费助手（WP2-b2：同 URI text/plain 编辑表示）。
 *
 * 输入:  request=生成的详情 GET 普通函数（第二参数收 WaterprintRequestInit
 *        ——经 options.headers 传 Accept: text/plain＋onResponse 元数据
 *        接收器）+expectedVersionId=请求的显式版本 ID
 * 输出:  readVersionEditRepresentation → EditRepresentation{id,etag,raw}
 *        （媒体/ID/ETag 三核＋字符串体核验，缺一即停不合成基线）；
 *        asJsonDetail → Detail（JSON 通道收窄，误入文本表示转硬错误）
 *
 * 规格说明（design §3/§4——编辑客户端须核验媒体、ID、头三者，缺一即停）：
 *   - 三详情 GET（#7/#12/#16）生成成功类型已扩为 Detail | string；无/
 *     通配 Accept 仍给 application/json（运行时 Detail），仅明确优先
 *     Accept: text/plain 才选编辑表示（正文固定为请求的显式版本 ID、
 *     ETag 必有）；本助手是四重核验唯一收口（①typeof body==='string'
 *     ②媒体 essence＝Content-Type 按首个分号剥离参数后与 text/plain
 *     精确比较（区分大小写、不做 trim——分号前空白文法外即拒）③正文
 *     恒等于请求的显式版本 ID（identity 全等、不 trim——尾随换行/前后
 *     空白/任何非 ID 字符均拒）④ETag 在场非空）——任一不符抛
 *     WaterprintApiError(EditRepresentationInvalid)；
 *   - JSON 通道收窄：asJsonDetail 把误入的文本表示转硬错误
 *     （JsonDetailExpected），禁静默漏串入 Detail 消费面；
 *   - React Query 消费约定：编辑表示若入 useQuery，表示标记必须计入
 *     query key（如 ['edit-representation', revisionId]）——与同 URI
 *     默认 JSON queryOptions 缓存分键，禁串用；
 *   - etag=完整强标签（含双引号 opaque 强标签，可直接作 If-Match 原样
 *     回发）；无变化复用同版本时服务端复用同 token，消费端不缓存猜测头；
 *   - 本文件与 http.ts 同手写面约定：无第二网络出口——只组合生成函数
 *     调用与 http.ts 判定面（fetch 面仍 mutator 单点）。
 */
import {
  WaterprintApiError,
  type WaterprintRequestInit,
  type WaterprintResponseMeta,
} from "./http";

/** 编辑基线表示（etag=完整强标签，含双引号——可直接作 If-Match 回发）。 */
export interface EditRepresentation {
  id: string;
  etag: string;
  raw: string;
}

const TEXT_PLAIN_ACCEPT_VALUE = "text/plain";

/**
 * 授权版本详情的 text/plain 编辑基线读取（D3 唯一收口助手）。
 *
 * 用生成的普通函数请求文本（本助手经 options.headers 传 Accept:
 * text/plain＋onResponse 接收器），四重核验缺一即停（不合成基线）：
 * ①typeof body==='string'；②媒体 Content-Type 按首个分号剥离参数得
 * essence（不做 trim——分号前空白属文法外）后与 text/plain 精确比较
 * （区分大小写；text/plain; charset=utf-8 通过，text/plain-evil 等前缀
 * 近邻与 text/plain ; charset=utf-8 文法外空白拒）；③正文恒等于请求的显式版本 ID
 * （ASCII UUIDv4——identity 全等比较、不 trim：尾随换行、前后空白及任何
 * 非 ID 字符均拒）；④ETag 响应头在场非空。任一不符抛
 * WaterprintApiError(EditRepresentationInvalid)。核验通过时返回值
 * {id, etag, raw} 中 id＝expectedVersionId、raw＝响应体（二者恒等）。
 */
export async function readVersionEditRepresentation(
  request: (options?: WaterprintRequestInit) => Promise<unknown>,
  expectedVersionId: string,
): Promise<EditRepresentation> {
  let meta: WaterprintResponseMeta | undefined;
  const body = await request({
    headers: { Accept: TEXT_PLAIN_ACCEPT_VALUE },
    onResponse: (received) => {
      meta = received;
    },
  });
  const problems: string[] = [];
  if (typeof body !== "string") {
    problems.push(`响应体须为文本字符串，实见 ${body === null ? "null" : typeof body}`);
  }
  const mediaType = meta?.mediaType ?? null;
  // 媒体核验：取 Content-Type 原值，按首个分号剥离参数得 essence（不做
  // trim——分号前空白属文法外，fail-closed），与 text/plain 精确比较
  // （区分大小写；text/plain; charset=utf-8 通过；text/plain-evil、
  // text/plaintext、text/plain ; charset=utf-8 等一律拒）；缺席即拒。
  const mediaEssence =
    mediaType === null ? null : (mediaType.split(";")[0] ?? "");
  if (mediaEssence !== TEXT_PLAIN_ACCEPT_VALUE) {
    problems.push(`媒体须为 text/plain，实见 ${mediaType ?? "缺席"}`);
  }
  const etag = meta?.headers.etag;
  if (typeof etag !== "string" || etag === "") {
    problems.push("ETag 头缺席或为空（text/plain 变体必有）");
  }
  // 正文核验：与请求的显式版本 ID 直接恒等比较，不 trim——尾随换行、
  // 前后空白及任何非 ID 字符均拒（identity 编码全等）。
  if (typeof body !== "string" || body !== expectedVersionId) {
    const preview = typeof body === "string" ? body : String(body);
    problems.push(
      `正文须恰为请求的显式版本 ID（无换行无空白），实见「${preview.slice(0, 64)}」≠「${expectedVersionId}」`,
    );
  }
  if (problems.length > 0) {
    throw new WaterprintApiError(
      "EditRepresentationInvalid",
      `编辑基线表示核验失败（缺一即停，不合成基线）：${problems.join("；")}`,
      problems,
    );
  }
  if (typeof body !== "string" || typeof etag !== "string") {
    // 可达性护栏（problems 已拦）——类型收窄显式面，不合成空值
    throw new WaterprintApiError(
      "EditRepresentationInvalid",
      "编辑基线表示核验失败：体/ETag 非文本（内部护栏）",
    );
  }
  return { id: expectedVersionId, etag, raw: body };
}

/**
 * JSON 通道调用收窄——三详情 GET 生成成功类型已扩为 Detail | string
 * （同 URI 增 text/plain 编辑表示），JSON 通道（默认无 Accept/通配）运行
 * 时仍只回 Detail；本助手把误入的文本表示转硬错误（不静默漏串入 Detail
 * 消费面）。
 */
export function asJsonDetail<T>(value: T | string): T {
  if (typeof value === "string") {
    throw new WaterprintApiError(
      "JsonDetailExpected",
      "JSON 通道收到文本编辑表示（Accept 协商异常）——禁串入 Detail 消费面",
    );
  }
  return value;
}
