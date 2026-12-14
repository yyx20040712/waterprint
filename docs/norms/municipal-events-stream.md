# municipal 事件实时流规范摘录与手算对照（WP2-B4 W5 生效段）

> 用途：WP2-B4 W5 #27 getEventStream 生效面的测试期望唯一登记处（AGENTS
> 「测试期望值唯一合法来源=docs/norms 规范摘录与手算对照表」）。自
> municipal-events.md 按职责拆分（该册 500 行满，#27 生效面内容另立分册）；
> 两册互为指针，判定真源不变：WP2-B4 设计 §4.2/§5/§7.1 与 ADR-036。镜像=
> server/tests/wp2/test_event_replay.py（补发与游标）＋test_event_stream_limits.py
> （鉴权、限流和发送截止）＋core/tests/server_contracts/test_wp2_event_contracts.py（生效
> 锚=getEventStream＋pullEventLog）。期望一律独立手算／独立 SELECT／独立
> hashlib 复算；随机值只检文法、次序与跨表关系。数字真源＝
> data/assumptions/municipal-storage.toml（经 load_storage_policy 消费）；
> 心跳间隔真源＝锁版 FastAPI（fastapi.sse._PING_INTERVAL=15 秒）。

## PROTOCOL-S（#27 请求、权限、预检与帧——W5 生效段）

来源：设计 §4.2/§5.1–§5.2；wp1 events §4；ADR-036 决策 7/8。运行清单锚
（唯一增量，与真实实现同一逻辑单元）＝
`getEventStream = "server/tests/wp2/test_event_replay.py::test_get_event_stream"`；
成品 18 操作。

- 【W5 生效】原生标记：真 async generator 逐条 yield 严格校验后的 L0
  `EventEnvelope`；返回注解 `AsyncIterator[EventEnvelope]`（不显式传
  `response_model=None` 遮蔽推断——帧面 itemSchema 由推断承载）；锁版原生
  一条模型产一条单行 `data: <payload>\n\n`（无 id/event 字段）。
- 【W5 生效】`JsonErrorsSSE`（EventSourceResponse 子类）只把类 `media_type`
  设 `application/json`（仅影响附加错误模型默认媒体——六个错误响应保持
  application/json ErrorEnvelope $ref）；成功流由锁版 `is_sse_stream` 原生
  `StreamingResponse(media_type='text/event-stream')` 实发。
- 【W5 生效】`route_metadata` 此分支只传错误 responses（保留
  `model=ErrorEnvelope` 使单操作组件闭合——200 由 is_sse_stream 生成）及
  parameters；安全依赖按入库 securitySchemes 名称/描述/顺序声明 OR：
  `HTTPBearer(auto_error=False)`（scheme_name=httpBearer）＋
  `APIKeyQuery(name='token', scheme_name='sseTokenQuery', auto_error=False)`
  →`security=[{"httpBearer":[]},{"sseTokenQuery":[]}]`。auto_error=False
  不是放行：真正凭据核验在原始线入口、共用 `ProjectAccess.authenticate`。
- 【W5 生效】帧适配（`MunicipalSseRoute` 只包装真实 MunicipalRoute 处理
  结果，在 ASGI 响应发送边界处理框架交来的完整 body 消息——不以 TCP 分片
  划帧）：非空业务消息严格验形（恰一 `data:` 行、空行终结、无其他字段）→
  `EventEnvelope.model_validate_json` → canonical UTF-8 字节 → 与已校验
  待发 `(seq,type,digest)` 逐项核对 → 经 `fastapi.sse.format_sse_event`
  传 `id=str(seq), event=type.value, data_str=canonical.decode()` 实发
  ——帧形 `id: <seq>\nevent: <type>\ndata: <canonical>\n\n`（字段各一次、
  空行终结；完整 data 不二次 JSON 字符串化）。原生 `: ping\n\n` 注释透传
  （不带 id/event/data、不进 events 读、不推进位点）；终止空 body 原样。
  未知 framing、额外帧（无对照空缺）、同号异内容＝完整性故障 fail closed
  （终止流、不塞 error 事件）。
- 【W5 生效】实发头：`Content-Type: text/event-stream; charset=utf-8`、
  `Cache-Control: no-cache`、`X-Accel-Buffering: no`；错误（200 前拒绝）
  为 application/json ErrorEnvelope 五字段。H5 常驻对照不变。
- 【W5 生效】双通道鉴权（§5.1 OR）：只在无 Authorization 头时允许唯一
  query token 回退；有头以头为准（错误头不降级到 query）、重复 Authorization
  歧义恒 401；重复 token=（同值亦然）、空 token=、token 缺值、无凭据均
  401 authentication_required；token 值百分号解码恰一次＋严格 UTF-8。#28
  及既有操作仅 Bearer（query token 无认证效果——W4 已锁）。
- 【W5 生效】重连头（Last-Event-ID）：原始重复头（大小写变体、同值也算）
  → 422 validation_failed（details.field=Last-Event-ID）；单值文法＝ASCII
  十进制非负整数（空/负/符号/浮点/指数/乱码/逗号拼头 → 422
  event_cursor_invalid）；只对声明该头的操作生效（#28 不消费重连头）。
- 双游标合并保留三种语义：两者缺省只收实时事件（起点 W₀）；仅 query 为
  零（含前导零）表示首次读取（起点 C）；带头或非零 query 为普通续传，
  包括头 0 和等值双零。先去前导零比数值，双传不等或超过 19 位十进制
  有效位 → 422 event_cursor_invalid，不触发整数转换上限或 SQLite 溢出。
  在授权读事务取得的同一对 C、W₀ 上定位，不先把首次读取折成整数 0。
- 【W5 生效】预检（Depends request 范围异步生成依赖）：先占读取名额（无
  名额/停机＝503 storage_unavailable，200 前返回）→ 全新读事务按 §4.2
  定位（level/acl_epoch→W₀→C→游标判定）→ 事务外核暂存交叉并置保护 a →
  首次 yield 会话前 try/finally 保护注销（响应结束/异常/取消都注销——
  函数级依赖退出不释放队列面）。409 `event_cursor_expired` details 恰
  `{oldest_available_seq:C+1, watermark:W₀, resync_required:true}`、
  `retryable=false`；404 未知与不可见同面；422 游标面；未预期事务错误
  500；确有暂时存储不可用才 503（无虚构 Retry-After）。不可把 409/422
  判定写在流生成器第一行（先 200 后报预检错误＝验收门红灯面）。
- 【W5 生效】授权线性化：订阅的每次读块（level/epoch 每块重验）及每条
  业务帧交付前（复读重验）重核 ACL/代次，变更即断开、不发已排队后续；
  闲置注释（心跳）时也重核；已交网络的帧不可撤回。
- 有界关闭：以实际调用 ASGI `send` 为界，不能只等后台终止任务唤醒。
  定位成功但尚未提交响应头时注销，返回一次 503 JSON `storage_unavailable`，
  不补 200；200 已提交、业务帧仍在框架缓冲区时注销，丢弃未发帧，传输可写时
  仅发一次终止空 body。两种情况都释放名额，ASGI 2.3 和 2.4 同义。
  响应与队列外终止信号并行等待，每次发送（含心跳）受 `event_send_timeout_seconds`
  限制。悬挂、满队、撤权和取消时停止消费并取消、收回在途发送。传输不可写时
  由服务器结束连接，不发第二个状态或错误帧。沿用 Starlette 的断连监听，
  不增加竞争读取 `receive()` 的任务；关闭期间的取消须继续传播。
- 【W5 生效】补发块软字节预算（策略 event_read_block_bytes）：块内累计
  字节超软预算即止（行数上界仍为策略 event_batch_rows）；一条完整合法
  信封超软预算仍单条发，不切断 JSON。
- 【W5 生效】日志脱敏：正式入口 access_log=False（W4 已锁）基础上，
  #27 的 WireInputs 不保存含凭据的 raw_query；正式进程 stdout/stderr 与
  应用日志不出现凭据、查询串、原始拒绝输入或他项目正文；新故障日志用
  静态安全文本。

## 手算对照八：#27 实时流 HTTP 样本（C=0；暂停根 D=0 与活动根两组）

样本构造：项目 A/B 经真实授权创建；全局 `(1:A, 2:B, 3:A)`（对照七同构）。
帧解析独立于两个消费者相等性：逐帧核对 id/event/data 与持久行
（独立 SELECT events.envelope_bytes；canonical 字节独立 hashlib 摘要与
event_evidence 恰等）。

| 请求（回环真 HTTP） | 手排判定 |
|---|---|
| A `after_seq=0`（暂停根） | 200；头三件如上；帧序恰 [1,3]（项目过滤跳号）——补发不筛 delivered_at（D=0 未分发可见） |
| A 无游标（无参数，活动根） | 仅 live：已提交 1..3 一概不发；新提交 4:A 后首帧恰 `id=4` |
| A 头 `Last-Event-ID: 0`（单独，暂停根） | 普通零位点：a=C=0 → 帧 [1,3]（C>0 时该面 409——判定/映射层取证，HTTP 级归 W6） |
| A 头 0＋query `after_seq=0`（等值双零） | 同上（等值＝普通续传判定；帧 [1,3]） |
| A 头 1＋query `after_seq=1`（等值续传） | 帧 [3] |
| A 头 2＋query `after_seq=3`（数值不等） | 422 event_cursor_invalid（200 前拒绝——判定在过期判定之前） |
| A `after_seq=3`（n=W₀，活动根） | 补发空＋等 live：新提交后首帧恰新号（不是 404/422） |
| A `after_seq=4`（n>W₀）／头 `"9"*400`／超长 | 422 event_cursor_invalid |
| 头 `"abc"`／逗号拼 `"2,3"`／空 | 422 event_cursor_invalid |
| 重复头（`Last-Event-ID:1`＋`last-event-id:1`） | 422 validation_failed（同值亦拒） |
| 判定层（C=3, W=8 手排——H3 #27 列） | 裸 query 0 或 00 从 4 起；头 0/等值双零 → 0 < C → CursorExpired(oldest=4, watermark=8) → 409 details 恰三键；n=3 从 4 续、n=8 等 live。无游标直接等 live。 |
| 错误体/日志隔离 | 任意 4xx/5xx 体与正式进程 stdout/stderr、应用日志不含报告正文或他项目正文/凭据/查询串 |
| `: ping` 心跳（间隔测试缩窗注入） | 帧形恰一行注释；无 id/event/data；空闲窗口 SQL 无 events 读；ACL 重核读允许 |
| 只读主体（project_access can_write=0） | 订阅与收帧正常（query token 通道）。登记后定位前撤权，按项目不可见处理；补发前或已取通知尚未复读时撤权或提高授权代次，终止订阅，不交付该行。闲置时也重核。 |
| 发送悬挂（测试侧阻塞 send 屏障） | 逐次发送截止内有界断开：不发后续业务帧、不塞 error 事件；订阅注销；普通写不受阻；停机终止信号同样有界收束 |

只读授权变化对照：初始事件 `[1]`，从 0 补读时若权限在首块前变化，游标仍为 0。
仅实时订阅起于 1，取到第 2 号通知后、复读前，裁剪上限仍是 1。断流后该订阅
不再占用名额或保护位。所有者仍能从日志读到原来的 `[1]` 或 `[1,2]`。

### 满队断开与独立投递（ADR-036 决策 2、9）

两个项目各有一个订阅，先登记 A 再登记 B，均已到 live。暂停首扫，依次
提交 `1:A, 2:A, 3:B`，不消费 A。队列容量为 2 时两者均存续；缩到 1 时第
2 条只断开 A，A 的名额和保护只释放一次。两种情形 B 都能读到 3、D 都推进
到 3，A 从日志仍能补读 `[1,2]`。随后提交 `4:B` 仍能收到 4 并确认到 4。
单个订阅的待发通知同号异摘要时，只终止该订阅，不跳过后续订阅。通知直接
交给等待者后，到等待者恢复并完成重读前，该号仍受保护。定位、补发或交叉
核验期间已被注销的订阅保持已释放，读操作返回后不得复活。若定位期间已被
终止，在响应开始前返回 503 `storage_unavailable`；已开流则停止发送后续帧。

## 手算对照九：H1 同构交错与快照恢复（§7.1 手排样本 W5 消费面）

- 交错（暂停根，投递迟到面）：全局 `(1:A, 2:B, 3:A, 4:@system, 5:B, 6:A)`
  提交后、无游标订阅登记早于 W₀=6 → 放行投递：6 即使迟到也不发（≤W₀
  去重——通道零帧）；随后 `7:B, 8:A` → A 通道恰增 8。
- 「先读 W」跨事务水位错位面（请求中途并发提交屏障——测试侧 trace 屏障，
  非生产 failpoint）：登记后、定位读事务首个 SELECT 前（测试侧屏障）并发
  提交 `7:A`；携 `after_seq=6` 重连 → 帧 [7] 恰一次且在投递器放行前即达
  （补发按新 W₀ 覆盖——不依赖分发；先读 W 后登记者此面丢失或迟到即红）。
- 快照恢复：`#3` 读出 S=8 后、重新登记前提交 `9:A`；登记（after_seq=8）
  后首 SELECT 前提交 `10:B`；取水位后提交 `11:A`（W₀=10）；投递滞后 →
  帧 [9,11] 恰一次（10 属他项目不发；9 由补发覆盖、迟到的 9 分发通知
  ≤W₀ 去重）。同一期间另一业务读可为 S=10（各模型独立位点——不代本流
  位点、不跳掉 9）。断线重连 `after_seq=8` → [9,11] 逐字节重复必同内容
  （断线前已读未应用的末帧不能被跳过）。
- 分流：A 通道 [1,3,6]、B 通道 [2,5]；系统报告（4 号，含两项目标记）
  不入任何项目通道；审计原始段（events 行）逐字取回（不改写、不删字段
  版本）；两通道逐帧独立对拍 SQL（不测「恰好相等」）。

## RESYNC-S（过期恢复 W5 生效条目＝重新登记与位点面；409 触发面归 W6）

- 【W5 生效（#27 面）】重连只携带已应用位点：`after_seq=S`（S=0 同送
  `Last-Event-ID: 0` 语义＝普通零位点）→ 补 `(S, W₀]`、按 seq 去重、接
  live；重复必同内容。不从 409 watermark、oldest、#28 snapshot_seq 或
  当前 live 起步（409 触发面本身归 W6 真实封存链——W5 以重连位点面与
  判定/映射层取证）。
- 【W5 生效】普通断流只携带已应用位置；断线前已读未应用的末帧重连后
  重发且逐字节相同。
- 【W6 服务端恢复对照】收到 409 → 清除失效订阅但不把游标清零冒充首次 → 重读授权
  #3 核对全量成员与当前头 → 以 `after_seq=S` 重新登记（HTTP 级 409 面）。
