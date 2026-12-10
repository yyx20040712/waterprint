# shared/api —— 服务端耦合唯一入口

- `generated/`：orval 生成的 TS 类型 + TanStack Query hooks
  （**生成物禁手改、不入库**；重新生成：服务端导出 openapi.json → `pnpm orval`）；
- `http.ts`：请求实例（baseURL /api、错误归一化 WaterprintApiError）——
  orval mutator 引用此处，是本目录唯一允许手写的文件；联机第六批
  （2026-11-19）：客户端模式请求基底=远程 origin 前拼（getRemoteBaseUrl
  同步现读——null=本地同源零行为变；基址切换实现层=mutator 单点裁量，
  全部生成调用同经此处）；WP2-b1（2026-12-10）增 SSE 分轨：orval 8.52
  生成的两条 v2 SSE 操作（getEventStream/streamAiTurn）经本实例——
  Accept: text/event-stream 请求返回未读 body 的原始 Response（生成侧
  契约自证 bodyUsed/locked；错误体与流解析、Last-Event-ID 重连归生成
  侧），401 先派发 AUTH_EVENT 再交原始 Response；v2 SSE 消费面（B7–B9 起）
  取类型化负载一律经 `parseSseEventEnvelope` 类型桥（8.52.0 生成流类型=
  itemSchema 整帧，data.contentSchema 未解——上游 #4696 未进发布版；桥做
  最小形状校验后按 generated EventEnvelope 交还，非法形状抛
  SseEnvelopeMalformed；整帧+data 字符串过渡形态兼容）；旧面 /api/events/*
  EventSource 直连轨道不变（useTaskEventSource——TaskEvent 线格式，不经桥）；
  WP2-b2（2026-12-11）增请求级元数据接收器（生成函数第二参数可选
  onResponse——一次请求恰一次回交 status/只读选定头/媒体/成功体或结构化
  错误，无全局最近响应缓存；进 fetch 前剔除内部参数）＋Q7 双信封错误归一
  （v2 {code,message,details,request_id,retryable}＋Retry-After 保留到
  retryAfterSeconds；legacy {error_type,detail} 零行为变化）＋请求头大小写
  归一合并（同名异写不双写上 wire）＋text/plain 编辑表示分支（三核收口在
  editRepresentation.ts）；协议头（Idempotency-Key/If-Match）一律调用方经
  options.headers 传入（mutator 不重生键、不为补头另写 fetch）；写秘密走
  生成的普通命令函数（不入 useMutation 持久缓存）；输运夹具与桥单测验收=
  `http.sse.test.ts`（环回 node:http 流服务）＋`http.wp2b2.test.ts`
  （接收器/双信封/协议头）＋`editRepresentation.wp2b2.test.ts`（编辑
  表示三核/JSON 通道收窄/设置面——两件分拆系行数预算，断言面互补）；
- `editRepresentation.ts`：D3 编辑基线表示消费助手（WP2-b2 2026-12-11）——
  readVersionEditRepresentation（授权版本详情 text/plain 变体读取：字符串
  体＋媒体/ID/ETag 三核缺一即停不合成基线，etag=完整强标签可直作
  If-Match 回发；React Query 消费须把表示标记计入 query key——与同 URI
  默认 JSON queryOptions 分键）+asJsonDetail（三详情 GET 生成类型
  Detail | string 的 JSON 通道收窄——误入文本表示转硬错误）；与 http.ts
  同手写面约定：无第二网络出口（只组合生成函数调用与 mutator 判定面）；
  单测随 `http.wp2b2.test.ts`；
- `token.ts`：API token 存取（R2-A 批2）——localStorage 单键
  `waterprint.api_token` 三函数（getApiToken/setApiToken/clearApiToken，
  同步现读+node 环境守卫）；消费方=http.ts（Bearer 注入）+
  useTaskEventSource（SSE ？token=——连接级现取）+tokenSettingsModal
  （设置页）+App（首参引导写入）；
- `sseUrl.ts`：SSE 订阅 URL 单源（B6 批 D8，2026-09-06；联机第六批
  客户端模式远程 origin 前拼——与 http.ts 请求面同源切换）——
  buildTaskStreamUrl(taskId, token)（useTaskFeed/useExportBatch 双实现
  下沉；taskId 路径段编码+token 非空 ？token= 查询通道——EventSource
  无法自定义头的现实通道）；消费方=useTaskEventSource 单点
  （B3-b 起 EventSource 建连唯一处）；
- `remoteBase.ts`：客户端模式远程基址存取（联机第六批 2026-11-19）——
  localStorage 单键 `waterprint.remote_server` v1 单服务器档案
  （JSON {base_url}——多服务器列表是稿开放问题 8 缺省单档案）；
  normalizeRemoteBaseUrl 归一化纯函数（仅认 http(s)://host[:port]——
  path/query/fragment/credentials 拒）+get/set/clear 三函数（token.ts
  同制式同步现读）；消费方=http.ts（请求基址）+sseUrl.ts（SSE 基址）
  +app 连接态面（store 水合/设置面板）；
- `clientProtocol.ts`：客户端协议期望值（联机第六批 2026-11-19——版本
  握手比对面）：EXPECTED_API_VERSION（镜像 server API_SEMANTIC_VERSION
  同源常量策略）+EXPECTED_DATA_VERSION（三包聚合串形态镜像——core
  load_run_env 同形）；漂移防线=clientProtocol.test.ts 自仓库 data/
  三 manifest 重算对拍（数据包抬版未同步常量即红）；消费方=
  remoteHandshake.compareServerVersions；
- `useTaskEventSource.ts`：任务 SSE EventSource 生命周期单源（B3-b
  《裁决书》方案二 2b——useTaskFeed/useExportBatch 双实现收敛）——
  useTaskEventSource 长订阅 hook（退避/慢探测恢复态机+onConnection
  四态〔F2 B-2 增 'polling' 降级标记〕+probing 周期任务状态轮询兜底
  〔probeTaskStatus 可注入，默认 probeTaskStatusTerminal 走既有
  GET /api/calc/tasks/{task_id}——轮询得终态即同款收口转 onTerminal〕）
  +subscribeTaskEvents 命令面（一次性等待——浏览器内建自动重连
  保留，失败计数/超时治理归消费方）+TaskEventReading 解读协议
  （畸形丢弃/健康/终态三态——解析归约注入归消费方）+重连纯函数族
  （nextReconnectDelayMs/planRecovery）；消费方=useTaskFeed（归约薄壳
  ——solutions）+useExportBatch（awaitTerminal——drawings）+ChatPane
  （ai_chat——F2 批 R2 起）；
- 契约漂移防线：CI 校验 openapi.json 与服务端实际 schema 一致
  + 前端客户端必须同源生成（§6.7 类型单一源头）。

**禁止**：手写任何 request/response 类型（双份类型 = 漂移起点，教训 A2）。
