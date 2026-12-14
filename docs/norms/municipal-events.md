# municipal 事件规范摘录与手算对照（WP2-B4 批测试期望登记处）

> 用途：WP2-B4 批（W1–W7）事件域测试（S/L/ARCH）期望值唯一登记处
> （AGENTS「测试期望值唯一合法来源=docs/norms 规范摘录与手算对照表」）。
> 存储侧通用不变量仍在 docs/norms/municipal-storage.md（REG3/SETTINGS/
> SQL/CAS/ID/WIRE/PAGE/VER 生效段），本册不重复登记；逐 operation 字段值
> 仍读唯一入库 OpenAPI（api-contracts/openapi.json），启用状态读唯一运行
> 清单（api-contracts/municipal-implemented.toml），不另抄第二份规范。
> 已生效：WM、UPGRADE、DISPATCH、#28 PROTOCOL／RESYNC；#27 与满队
> 分流见 [实时流分册](municipal-events-stream.md)。ARCHIVE 的备份、段和故障对照
> 见[归档分册](municipal-events-archive.md)。期望一律独立手算／独立 SELECT／独立 hashlib 复算，
> 不调生产判定、不从产品常量导出；随机值（seq、UUIDv4、token、时间戳）
> 只检文法、次序与跨表关系。裁决出处＝ADR-036 与 WP2-B4 设计 §3–§7。

## WM（一致业务快照与水位——W1 生效段：server/tests/wp2/test_event_snapshots.py）

来源：WP2-B4 设计 §3.3；ADR-036 决策 1（三边界单源）。本段三 nodeid
（test_index_heads／test_snapshot_commit_boundary／test_each_model_watermark）
是 W1 唯一行为镜像；结构全等断言不落本件（归 L 通道）。

### 契约摘录（快照与水位判定）

- W＝全根当前已提交事件最大序号，唯一读法＝同一读事务内取 event_clock
  单行 high（独立 SELECT 对照）；不从热表、项目最大 seq、成员代次或队列
  推算。snapshot_seq＝该响应自身读事务看见的 W；顶层与嵌套（含
  project_snapshot_index.snapshot_seq）必相等且同源本次 W。
- #3 一次 read_uow()：同连接可见性验证→项目行→水位→三类成员及版本头→
  DTO；不跨请求虚构原子性（各详情／列表仍各自取水位）。
- 三族头按显式版本 ID 填充：process_designs[].current_revision_id、
  cases[].current_version_id、site_layouts[].current_revision_id 全部＝
  aggregates.head_version_id（版本行的 version_id）。布局头是布局修订 ID，
  不是 layout_id（成员 ID）；head_revision 数字不充当 ID。未发布空父保留
  成员且值为 null。
- 头核验＝仓储同条 SQL 相关 EXISTS：非空头必须在 versions 表
  version_id/project_id/kind/aggregate_id/revision 五项同时匹配（002
  复合外键只约束父 ID＋修订号，不能证明 ID 匹配）。错配＝存储损坏
  （StoreIntegrityError；HTTP 500 internal_error），不把断链当空头、不以
  筛选条件丢掉空头或坏头。聚合独立读边界保留
  `FROM aggregates … ORDER BY aggregate_id`（既有屏障观测面不改写）。
- #2/5/10 各页 snapshot_seq＝本页读事务取的 W；成员边界＝首屏上界
  B=insert_clock，不是水位——插成员不推水位，发事件才推进。
- #7/12/16 JSON 变体与 #8/13 content：snapshot_seq＝各自读事务 W；
  text/plain 表示不变＝正文恒为所请求显式 ID 的 ASCII 字节＋该版持久化
  强 ETag，不加水位数、不另签 ETag（ADR-041 决策 2 原样）。
- 创建：发布 #6/11/15 的 Detail.snapshot_seq＝同一写事务水位＝自事件
  计入后的 W；建身份 #1/4/9/14 零事件→snapshot_seq 不变。
- 重放：同幂等键命中原回执→原状态／原 body（含原水位）／适用头＋
  `Idempotency-Replayed: true`；body 内 snapshot_seq 不改写为当前 W。
  相同 W 不等于所有业务字段相同（空父创建等不发事件）。

### 手算对照一：种子序水位（真实实发，独立 SELECT event_clock 核）

| 步骤（真实操作） | 新事件数 | 手排 W | 实际响应包装核 |
|---|---|---|---|
| #1 建项目 | 0 | 0 | ProjectDetail.snapshot_seq=0；三清单空 |
| #4/#9/#14 建三族空壳 | 各 0 | 0 | 各 Detail.snapshot_seq=0 |
| #6 发布设计（含边界体） | 1 | 1 | DesignRevisionDetail.snapshot_seq=1 |
| #11 发布案例（冻结签名） | 1 | 2 | CaseVersionDetail.snapshot_seq=2 |
| #15 发布布局（来源 ref） | 1 | 3 | SiteLayoutRevisionDetail.snapshot_seq=3 |

### 手算对照二：#3 逐 ID 头对照（与独立 SQL 五项联接全等）

| 成员 | 独立 SQL head_version_id | #3 字段与断言 |
|---|---|---|
| 已发布设计 | ＝该族 versions 行 ID | process_designs[].current_revision_id 恰等且非空 |
| 未发布空父设计 | NULL | 成员保留、current_revision_id 恰为 null |
| 已发布案例 | ＝versions 行 ID | cases[].current_version_id 恰等且非空 |
| 已发布布局 | ＝布局修订 ID（versions 行 ID） | site_layouts[].current_revision_id 恰等；≠site_layout_id；#16 用它 200、用 layout_id 404 |

成员集合断言：三清单成员 ID 集合＝独立 SELECT 的 aggregates 成员集合
（空父不丢）；清单内排序仍按 aggregate_id 升序（既有读边界不变）。

### 手算对照三：错父头＝损坏隔离（不当空头、不吞不猜）

- 现场构造（独立 SQL）：同项目同族两个已发布聚合 A、B，直接
  `UPDATE aggregates SET head_version_id = B 的版本行 WHERE aggregate_id = A`
  （复合外键仍满足——FK 只对 aggregate_id+head_revision，ID 可错）。
- 判定：#3 对该项目返回 500 `internal_error`（StoreIntegrityError 信封）；
  仓储级 `aggregates_by_kind` 同样抛 StoreIntegrityError。不返回 B 的
  版本 ID、不把 A 当空头、不静默丢成员。

### 手算对照四：两连接提交边界（旧读全旧、新读全新）

- 屏障＝#3 的水位读处扣住读者（此前可见性检查已固定同读事务快照——
  扣住点之前）；另一连接在同一 BEGIN IMMEDIATE 内登记「下一版」
  （blob_refs+versions revision=2+另一族头推进+水位+1，恰一笔提交），
  提交完毕才放行读者。
- 旧读必须全旧：snapshot_seq=旧 W、三族头=旧 ID、空父成员 null（放行前
  提交者一律不可见——水位与成员读同一读事务）。
- 新读必须全新：snapshot_seq 与全部头取提交后值，且与独立 SQL 对照恰等。
- 判红面：拆事务（成员读另开事务）者第二事务段在放行后开启→必然见到
  已提交头＝半新即红；水位另开事务者读到的就是放行后的新 W＝即红；
  缓存 W 复用→水位滞旧即红。

### 手算对照五：各业务读自身水位（实际包装核 W）

| 操作（包装） | 判定 |
|---|---|
| #2 listProjects 页 | snapshot_seq＝独立 SELECT 水位（种子序后=3） |
| #5 listProcessDesigns 页 | 同上；head_revision 数字（1/空 null）与水位互不冒充 |
| #10 listCases 页 | 同上 |
| #7 getDesignRevision JSON | snapshot_seq=3；详情体指认所寻址版本 |
| #7 同路径 text/plain | 正文=显式 ID ASCII；ETag=该版 SQL token；无水位数（表示不变） |
| #8 design content | snapshot_seq=3；content 为该版 canonical 体 |
| #12 case-versions JSON | snapshot_seq=3 |
| #13 case content | snapshot_seq=3 |
| #16 layout-revisions JSON | snapshot_seq=3 |
| #16 同路径 text/plain | 正文=布局修订 ID ASCII；ETag=该版 SQL token |
| 创建：#6 再发布一版 | snapshot_seq=独立水位+1（自事件计入同写事务） |
| 创建：#4 建空父设计 | snapshot_seq 不变（零事件），水位独立核不动 |
| 重放：首发布同键同体重发 | `Idempotency-Replayed: true`；body snapshot_seq=1（原回执水位，非当前）；独立核水位与事件数零推进 |
| 复读（发新事件后） | #2 与 #7 的 snapshot_seq＝推进后水位（缓存 W 复用即红） |

## DISPATCH（单根投递与订阅切换——W3 生效段：server/tests/wp2/test_event_dispatch.py）

来源：设计 §4；ADR-036 决策 2/9。`test_event_dispatch.py` 核验分发顺序、
确认、恢复和停机；满队与单订阅摘要冲突的隔离对照见[实时流分册](municipal-events-stream.md)。
持久行与投递批不一致时隔离整根，只有单个订阅不一致时仅断开该订阅。
运行参数取自 data/assumptions/municipal-storage.toml 事件域键
（经 load_storage_policy 消费，源码不写裸数值）。期望一律独立手算／独立
SELECT／独立 hashlib 复算；暂停屏障只在测试上下文按该测试自己的运行根
设置，观察到已进入等待、随本根停机信号回收（§8.1——终信号与放行同窗，
无放行后停机前的扫描窗口）。

### 契约摘录（投递确认与订阅切换）

- ACK＝本根分发器按序受理（入队／已核相同重复／明确断开之一）后另一笔
  短事务持久确认；不是浏览器读到、应用、落盘或历史客户端确认。无在线
  订阅者也可完成分发；未订阅或非该项目不产生目标（@system 内部作用域
  事件无任何项目目标）。
- 状态序：已提交待发→已读取未发→已分发未 ACK→已确认→已归档；一次只
  处理最早一个连续批；读 `(D, W]` 待发并核从 D+1 连续；读事务结束后才
  分发；确认事务复核后条件 `UPDATE outbox … AND delivered_at IS NULL`
  逐条恰一并推进 `delivered_through`，显式提交；不删 outbox、不改 W。
- 故障：发前中断重开从原 D+1 发；发后 ACK 前中断允许重发同字节（订阅
  按已核摘要去重，不重复入队）；同号异内容／次序逆转／应有却缺＝停分
  发并隔离，不跳批、不重执业务。预期存储异常（锁忙）窄捕获后保留原批
  重试，投递器不隔离；程序错误与完整性故障在档可查、任务收敛。
- 订阅状态机（未登记→暂存→已定位→补发→live→已释放）与交叉正确性：
  首个 SELECT 固定快照前提交的事件不大于 W₀ 必在补发；其后提交必大于
  W₀；「既不在快照又未登记却保持连接」不得出现。暂存通知按已验证分发
  摘要消除 ≤W₀ 交叉项；补发与 live 交叉先验确系该持久事件再去重；
  seq≤W₀ 已覆盖；队列为空且无在途重读即不阻止归档。
- 保护和背压：暂存期禁前缀越过热区（禁推进）；补发期保护 a；live 对
  排队、直交等待者和在途重读中的最小号保护到该号减一。通知只含
  seq/scope/digest，不存整份信封；不持锁等待慢客户端；满队时明确断开。
- 停机：先停新订阅、发终止信号（队列外、满队也能唤醒）、停止取新批；
  已分发的批只允许完整 ACK 或留待恢复；等待订阅注销、线程收敛后释放
  根锁（重开可再取得）。uvicorn 正式入口按受信 `event_shutdown_seconds`
  传 `timeout_graceful_shutdown`（整秒接口）。

### 手算对照一：零订阅不滞留与 ACK 痕迹（test_only_committed_prefix 前半）

空根、零订阅；写面直接提交两事件（项目 P；occurred_at 固定
`2026-12-13T00:00:00.000000Z`）：

| 独立 SELECT | 手排期望 |
|---|---|
| event_checkpoint.delivered_through | 轮询至恰 2（无在线订阅者照样完成分发——不滞留） |
| outbox 全行 (seq, delivered_at) | 恰两行；delivered_at 均非空（确认不删行） |
| events / event_evidence 行数与字节 | 恰两行；字节与提交时一致（投递器零业务改写） |
| event_clock.high | 恰 2（投递器不推进 W） |
| delivered_at 文法 | `^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$`（服务端 UTC） |

### 手算对照二：登记早于提交与回滚重号（test_only_committed_prefix 后半）

| 步骤 | 手排判定 |
|---|---|
| 无游标订阅 P → 定位 | a=W₀（当时 0）；随后提交 seq=3 → 恰收 1 条通知 (3, digest=独立 sha256(events 行字节))；复读信封 payload.project_id==P |
| append 分配 seq=4 后回滚 | event_clock high 仍 3（未提交号不占号）；无任何通知、无 ACK |
| 再提交重用 seq=4（异内容） | 恰收 1 条通知 (4, digest==重用内容行字节)；提交序列恰 [1,2,3,4] 无洞；delivered_through 终值 4 |

### 手算对照三：H1 同构样本项目分流（test_ack_after_fanout）

全局六条 `(1:A, 2:B, 3:A, 4:@system, 5:B, 6:A)`（H1 事件样本同构；
A/B 两项目；4 号=reconciliation_report 内部作用域）：

| 订阅 | 恰收通知 seq（保序） |
|---|---|
| A 项目订阅 | [1, 3, 6]（2/4/5 无目标） |
| B 项目订阅 | [2, 5]（1/3/4/6 无目标） |

逐条对拍（H1 末条）：通知 digest==独立 sha256(对应 events.envelope_bytes)；
复读信封 type 与持久行一致；两订阅集合不相交。ACK 面：delivered_through
恰 6；outbox 六行 delivered_at 非空；同批时间戳逐行非递减；W 仍 6。

### 手算对照四：暂停—恢复—异内容隔离（test_pending_restart_and_conflict）

| 阶段 | 手排判定 |
|---|---|
| 暂停首扫中提交 1:A、2:B | outbox 两行 delivered_at 均 NULL、delivered_through==0（原批待发不 ACK——`delivered_at is None` 断言面） |
| 同根重开（投递器运行） | 恢复从原 D+1：游标 0 重连（项目 A）恰经补发块收 [1]（首个待发项不跳过）；投递器确认同一批（含他项目 2 号），delivered_through==2——跳批者 D 滞 0 即红 |
| ACK 前窗同号异内容 | 已分发未 ACK 时改写 3 号信封并重算摘要，不确认该号并隔离。独立双行批 D=0、W=2，单改第 2 条原字节或核验作用域，或写锁忙后替换该信封并重算摘要：确认事务仍须比对原批。两行 delivered_at 均保留 NULL，D=0；投递器隔离、任务收敛、失败在档，订阅终止 |
| 首扫前作用域篡改 | 暂停于首扫，改写 4 号 event_evidence.scope_key 为他项目后放行 → 首扫核验（scope 与 events.project_id 矛盾）即隔离：零通知、零 ACK、delivered_through 不变 |
| ACK 忙等重试 | 外部写锁占位期间放行 ACK → 窄捕获 StorageUnavailable 保留原批（failure 为空、不隔离）；解锁后原批重试（订阅按已核摘要去重恰收 1 条）→ delivered_through 推进恰 1 |
| 应有却缺（人工抬钟零事件） | 独立根直连 SQL 抬钟 +N 且零 events/outbox 行（test_storage :245 同构式）→ 首扫核验「空待发而 W>D」（健康态无待发 ⟺ D==W）即停分发并隔离：pump_failure 在档含「应有却缺」、delivered_through 保持 0、outbox 空——人工不完整 DB 不流经生产连续性核验（§8.1） |

### 手算对照五：停机与恢复（test_dispatch_shutdown）

| 场景 | 手排判定 |
|---|---|
| 已分发批＋停机 | 通知已入队、投递器停在 ACK 前发停机 → 该批完整 ACK（delivered_through==已分发末号）后退出；订阅终止、任务收敛 |
| 未分发批＋停机 | 暂停首扫中提交 seq 后停机 → 不取新批（delivered_at 仍 NULL、delivered_through 不变）＝留待恢复 |
| 恢复投递 | 同根重开（暂停于首扫）：游标 1（＝停机前 D）重连恰经补发块收 [2]（从原 D+1=2 恢复，不重发 1、不跳 2）→ 确认后 delivered_through==2 |
| 根锁 | 两次重开（及独立 runtime 探针 open/close）均成功——停机已等线程收敛后释放锁 |

## PROTOCOL（#27/#28 请求、权限与帧——W4 生效＝#28 全节＋#27 只读声明面；W5 生效＝#27 帧面/预检/双通道/限流）

来源：设计 §5.1–§5.2；wp1 events §4；ADR-036 决策 7/8。逐条标注生效波；
镜像=W4 起 test_event_replay.py（#28 入口＋W5 #27 真帧）＋
test_wp2_event_contracts.py（声明/反射/负控）＋test_event_stream_limits.py
（W5 限流）；期望真源＝本节手算对照＋HAND H3 双列＋W5 起分册
municipal-events-stream.md（PROTOCOL-S/对照八/九/RESYNC-S——#27 生效面拆分登记）。

- 【W4/W5 生效】运行清单增量随真实操作提交：pullEventLog（W4）与
  getEventStream（W5）各自锚定 S 证据 nodeid（同批登记非预挂）；L0 类型、
  URL、security、错误码与生成客户端原样不动。
- 【W4 生效】#28 输入表（§5.1）：无 after_seq（缺省）或 after_seq=0 →
  a=C（首次/最早保留）；n>W₀ → 422 event_cursor_invalid；n<C → 409
  event_cursor_expired（details 恰 {oldest_available_seq=C+1, watermark=
  W₀, resync_required:true}、retryable=false——HTTP 级 409 取证归 W6 真实
  封存链，W4/W5 不以直接改 C 代证；W4 以判定/映射层取证）；n=C → 从 C+1
  续（读 (C,W₀]）；C<n≤W₀ → 从 n+1 续；n=W₀ → 空 items（不是 404）。GET
  不为判定添加 400。
- 【W4 生效】事件输入区分未提供／空值／零／非零；名与值百分号解码恰一次
  ＋严格 UTF-8、识别解码后同名；重复查询（同值亦然）不得后值覆盖 → 422
  validation_failed（details.field 注明）；游标只收 ASCII 十进制非负整数，
  空、缺等号、负、符号、浮点、指数、乱码、过大均 422
  `event_cursor_invalid`（去前导零、按长度／字典序比可接受水位再转整数
  ——防 Python/SQLite 溢出）；limit 严格同法、公开 `1..1000`、缺省 100，
  错为 422 `validation_failed`；未声明参数不赋予含义（无重连头、通用
  cursor 或第二位置语义）。
- 【W4 生效】鉴权先于披露任何项目、C 或 W；未知与不可见同 404
  resource_not_found（消息不含 C/W）；#28 仅 Bearer（query token 无认证
  效果）；#27 `httpBearer` 或 `sseTokenQuery` 声明 OR（W5 挂载生效），
  仅无 Authorization 时允许唯一 query token 回退；重复／空凭据／未认证均 401。
- 【W4 生效】#28 在单次读事务（read_uow 语义——连接同线程创建、BEGIN 后
  首个 SELECT 固定快照、用毕关闭）内完成授权、C/W 读取、游标判定与
  `project_id=? AND seq>a AND seq<=? ORDER BY seq LIMIT ?`；直接查 events、
  不筛 delivered_at（未分发已提交也可见）；行数上界=公开 limit（声明面
  单源），内部块预算不截短对外记录；返 `EventEnvelopePage(snapshot_seq=W,
  items=tuple(...))`——每页从本页读事务取 W，无 next/offset/签名游标；空
  页＝本快照下无剩余可见项；独立页允许 W 增加。读路径不写裸数字（页行上
  界=声明面 limit；补发块软字节预算见分册——W5 生效）。
- 【W4 生效】事件域拒绝映射（municipal_protocol 统一翻译出口）：
  CursorExpired→409 event_cursor_expired（details 如上、retryable=false）、
  CursorInvalid→422 event_cursor_invalid（静态文案不回显游标值）、
  ProjectInvisible→404 resource_not_found；均 ErrorEnvelope 五字段 JSON。
- 【W5 生效】#27 帧面/预检/双通道鉴权/重连头/双游标合并/有界关闭/限流与
  日志脱敏期望＝municipal-events-stream.md PROTOCOL-S（W5 拆分登记；运行
  清单锚=getEventStream→test_get_event_stream，成品 18 操作）。
- 【W4 生效】正式入口 `access_log=False`（测试启动同走真实入口）；不记录
  原始 URI、query、token 或未净化 SQL；异常与背景日志只记可公开类别、
  request_id、必要 seq／计数。

### 手算对照六：H3 #28 判定矩阵（C=3, W=8 单元层——W4 判定/映射面真源）

输入为合法十进制游标串（去前导零后判定）；期望=HAND H3 #28 列逐行：

| 输入 | 手排判定 |
|---|---|
| `"2"`（n<C=3） | 抛 CursorExpired(oldest_available_seq=4, watermark=8)；映射层 409 event_cursor_expired、details 恰 `{oldest_available_seq:4, watermark:8, resync_required:true}`、retryable=false（HTTP 级取证归 W6） |
| `"3"`（n=C） | a=3（读 (3,8]——从 4 后按项目可见项续） |
| `"8"`（n=W₀） | a=8（读 (8,8]＝空页——不是 404） |
| `"9"`／`"9"*400`（n>W₀／超长数） | 抛 CursorInvalid（422 event_cursor_invalid；映射层静态文案不回显值；超长数去前导零后按长度比不转整数——防溢出） |
| 缺省（None）／裸 `"0"`／`"00"` | a=3（=C，最早保留起——同分支；裸 0 误当普通续传 a=0 者即红） |
| `"08"`／`"007"` | 去前导零后同 `"8"`／`"7"`（`"7"`<`"8"` 合法续传） |

### 手算对照七：#28 HTTP 层样本（健康根 C=0；暂停根 D=0；W4 判定/权限面）

样本构造：项目 A/B 经真实授权创建；写面提交全局 `(1:A设计, 2:B设计,
3:A设计)`（独立 SELECT 核 W=3；暂停根 D=0、outbox 三行 delivered_at 均 NULL）：

| 请求（Bearer） | 手排判定 |
|---|---|
| A 缺省页／`after_seq=0` | 200；items seq 恰 [1,3]、snapshot_seq=3（H1 同构——项目过滤跳号）；裸 0 与缺省恰同页（缺省≡裸 0——H3 行） |
| A `after_seq=1`／`after_seq=3` | [3]（按页尾 seq 续，不以水位 3 跳页）／空 items、snapshot_seq=3（n=W₀ 不是 404） |
| A `after_seq=4` | 422 event_cursor_invalid（判定缺席者返 200 空页即红） |
| B `after_seq=2`／`after_seq=3` | 空 items、snapshot_seq=3（W=3＞B 最大号 2——项目最大号不冒充 W：误取项目最大号者对 B `after_seq=3` 误 422 即红） |
| A `after_seq=2`（暂停根） | [3]——未分发（delivered_at NULL）已提交可见：delivered_at 误筛者空页即红；W 误取 D=0 者对 `after_seq=2` 误 422 即红 |
| A 页逐条对拍 | 独立 SELECT events.envelope_bytes→EventEnvelope.model_validate_json 与响应 items 逐条全等；信封 canonical 字节独立 hashlib 摘要与 event_evidence.envelope_sha256 恰等 |
| 范围查询计划 | 实发捕获 `SELECT seq FROM events WHERE project_id = ? AND seq > ? AND seq <= ? ORDER BY seq LIMIT ?`；EXPLAIN QUERY PLAN 走 (project_id, seq) 索引 SEARCH、无 TEMP B-TREE ORDER BY、无全表 SCAN |
| `after_seq=`／缺等号／`-1`／`+1`／`1.5`／`1e3`／`abc`／全角／`%FF`／`%2532`／超长数 | 422 event_cursor_invalid（`%2532` 解码恰一次得 `%32` 非数字；`%31`/`%32`→解码值参与判定；防溢出不转整数） |
| `after_seq=1&after_seq=2`／`after%5Fseq=1&after_seq=2`／同值重复 | 422 validation_failed（解码后同名＝单值歧义；不后值覆盖） |
| `limit=0`／`1001`／空／非数字／超长 | 422 validation_failed；`limit=1`／`1000`／`0001` → 200（缺省 100 同页） |
| `cursor=5`／`foo=bar`／`token=…`（有头） | 不赋予含义（同缺省页——token 无认证效果）；无 Authorization／坏 Bearer／`?token=…` 无头 → 401 authentication_required |
| 未知 UUIDv4 项目 | 404 resource_not_found（与不可见同面；响应不含 C/W/边界） |
| 映射层（真实 app 异常处理器） | CursorExpired/CursorInvalid/ProjectInvisible 三 handler 在册；直调分别得 409/422/404 信封（上表 details 逐字段） |

## RESYNC（过期恢复与消费者职责——W4 生效＝#28 分页消费面；W5 生效＝#27 重新登记位点面）

来源：设计 §5.3；wp1 events §4.2。逐条标注生效波；镜像=W4/W5 test_event_
replay.py（分页消费面＋对照九恢复样本）。

- 【W4 生效（#28 面）】消费者按最后**已应用**的 item.seq 请求下一页；
  页面水位（snapshot_seq）远大于本页尾也不跳到水位——不以 409
  watermark、oldest、snapshot_seq 或水位充当代位点；空页＝本快照下无剩
  余可见项，不据此覆盖业务消费位；重复 seq 必同内容（同号信封 canonical
  字节独立摘要恰等）；页面只承载已提交事件记录，不是业务快照。W4 以测
  试侧状态表驱动真实服务验证分页位点（不实现前端存储）。
- 【W5 生效（#27 位点面）】重连只携带已应用位点、补 (S,W₀] 去重接 live、
  断线前已读未应用末帧重发且逐字节相同＝municipal-events-stream.md
  RESYNC-S/对照九（W5 拆分登记；HTTP 级 409 触发面归 W6 真实封存链）。
- 【W6 服务端恢复对照】409→清除失效订阅但不把游标清零冒充首次→重读授权 #3
  核对全量成员与当前头→将所覆盖模型及其快照 S 一致替换→以
  `after_seq=S` 重新登记→补 `(S, W₀]`、按 seq 去重、接 live。不从 409
  watermark、oldest、#28 snapshot_seq 或当前 live 起步。
- 【W6 服务端恢复对照】消费者按（数据根身份，稳定主体，project_id，读模型）
  保存业务状态与已应用位点；网络收到、服务端 D、浏览器保存的最后接收
  ID 都不是已应用证据；异内容停消费报协议错误。共享连接可从各已完整建
  立快照的最小 S 续、按各模型独立位点过滤，不取最大 S 跳过较早模型需要
  的事件；普通断流只携带已应用位置。

## UPGRADE（v3 迁移、升级备份与启动核验：`test_event_migration.py`）

来源：设计 §3.1–§3.2；ADR-036 决策 6；数字真源＝data/assumptions/
municipal-storage.toml（storage SETTINGS 生效段）与随包静态 SQL（原字节
SHA 见 storage SQL 生效段账本表）。期望一律独立手算／独立 SELECT／独立
hashlib（sha256sum 同式）复算，不调生产判定、不从产品常量导出。

### 契约摘录（迁移与升级判定）

- 003 不可回改：`event_evidence`（seq PK FK events；摘要 64 位小写 hex
  CHECK＋作用域）、`event_segments`（只追加、区间闭合 count=last−first+1、
  起点正、首段从 1 且 previous_id 空、format_version=
  'municipal-event-archive/1'、双摘要与备份证据引用 hex CHECK、
  UNIQUE(last_seq,segment_id)）、`event_checkpoint`（id=0 单行、0≤C≤D、
  C=0⇔tip NULL、非空时 (C,tip) 复合 FK 指段唯一 (last_seq,segment_id)、
  rotation_id/write_hold 不充当裁剪依据）。「后续段紧接前段并匹配前段 ID」
  由写事务核验承载（SQL CHECK 无子查询）；旧 001/002 字节零变。
- 空根按同卷临时库顺序 001→002→003、核账、干净 checkpoint 后不可覆盖
  发布；无 DB 而有 CAS、event-archive 或未知现场不建新库。已有根按该账
  本版本核表闭集（v2 混入 v3 半表拒）、必要索引定义、迁移 SHA、user_version 与根身份
  hex；未来版／降级／缺表／索引缺失或同名异义拒启；v3 另做开根全量核对。
- 升级分步（v1→v2、v2→v3），每步先一致备份再迁移：`Connection.backup()`
  向独占临时库一致复制（不用文件拷贝 .db）、副本净关闭合并 WAL、
  checkpoint(TRUNCATE) 核零未合入、fsync 文件与目录、os.link 不可覆盖
  发布 backup-pre-upgrade-v<旧版>.db；隔离重开核 verify 版本、根身份、
  原账本、完整性/FK、W、表集合与全部受保护记录（显式列序、主键序、批次
  流式对拍，BLOB 先比长度再比字节——含回执 response_bytes 与 events 信
  封），blob_refs 逐引用核原 CAS 对象实际长度/摘要（v1 无 blob_refs 按
  旧版闭集跳过；原 CAS 只增不改，副本不复制 CAS）。错根、同根但旧、半
  件、链接（含与源库同 inode 的副本、CAS 路径中的符号链接）、不完整或不可还原均保留现场拒升。
  已有合格副本复用不重写。升级副本不等同 ARCHIVE 组的轮转备份。
- v2→v3 同一 BEGIN IMMEDIATE 逐条静态 SQL（禁 executescript）：v2 应是
  全局 1..W（断号／v3 混表／ACK 非连续前缀拒升），逐条验信封（严格 JSON、
  模型校验、重新 canonical 字节全等、载荷 project_id=作用域）后一次性补
  event_evidence；种 C=0、tip=NULL、D=真实连续 ACK 末号（B3 正常为 0，
  不伪发）；顶版账本行 min_reader=min_writer=本次迁移号，旧两行保持 1；
  同步 user_version 与健康核验，任一失败回滚本步，重开只见旧版或完整新
  版。已有 v3 普通开根不重跑／不重种（账本 applied_at 与 evidence 不漂）；
  有新增提交后禁止直接把上次备份覆回原身份。
- 开根核对（v3 全量）：检查点单行、0≤C≤D≤W、热区三表键集恰 (C,W]
  （count+min+max 闭式核——整数主键下与连续等价）、outbox 待发数=W−D、
  逐条交叉摘要、段链自 tip 回溯至首段（首段 first=1、previous 空、链式
  紧接、无链外行）；对账读不用 INNER JOIN 掩盖缺项；信封解码／校验失败
  转 StoreIntegrityError 封锁。中断后重开只见完整旧版或完整新版；旧 WAL
  已提交帧经升级保留（不得丢帧）。

### 手算对照一：event_evidence 摘要向量（信封 canonical 字节独立 sha256）

固定输入（UUID/hex/时刻逐字）：seq=1、type=design_revision_created、
schema_version=1.0.0、aggregate id=aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee
（type=DesignRevision）、payload=DesignRevisionCreated 八字段
（project_id=process_design_id=aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee、
design_revision_id=11111111-2222-4333-8444-555555555555、revision=1、
base_revision_id=null、process_hash=64 个 '0'、actor_id=hand-vector-subject、
request_id=hand-vector-request-1）、occurred_at=2026-12-13T00:00:00.000000Z。

- envelope canonical UTF-8 字节（顶层键序 aggregate/occurred_at/payload/
  schema_version/seq/type；payload 键序 actor_id/base_revision_id/
  design_revision_id/process_design_id/process_hash/project_id/request_id/
  revision）＝`{"aggregate":{"id":"aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee","type":"DesignRevision"},"occurred_at":"2026-12-13T00:00:00.000000Z","payload":{"actor_id":"hand-vector-subject","base_revision_id":null,"design_revision_id":"11111111-2222-4333-8444-555555555555","process_design_id":"aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee","process_hash":"0000…0000（64 个 0）","project_id":"aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee","request_id":"hand-vector-request-1","revision":1},"schema_version":"1.0.0","seq":1,"type":"design_revision_created"}`
- event_evidence.envelope_sha256＝SHA-256(上述完整字节)＝
  `7438d9e97d23c1f6e17565c8c8e8e6f009f79143429494bde9dae4b1dc3009e7`
  （外部 sha256sum 对照同值；scope_key=该 project_id）。
- 回滚面：append 分配 seq 后回滚→event_evidence 零残留、未提交号可再用
  （提交序列无洞）；拒绝面：同 seq 异内容＝完整性故障，解码/校验失败转
  StoreIntegrityError 封锁，不走 422。

### 手算对照二：003 账本行与缺省 v3 种子（原字节 SHA-256，外部 sha256sum 对照）

| version | name | sql_sha256 | min_reader/min_writer |
|---|---|---|---|
| 3 | `003_event_checkpoint.sql` | `a0f7b83c1562c27382e2e762ac0693c771157436aff9a243d4eb67dc39323372` | 3 / 3 |

缺省 v3 建库：表闭集恰 17（与 storage SQL 生效段同值）；event_segments
唯一索引恰 4（pk、first_seq、last_seq、复合 (last_seq,segment_id)）；
显式命名索引仍恰 B3 四条；event_checkpoint 种子恰 (0,0,NULL,NULL,NULL)、
event_evidence/event_segments 空；重复开根零漂（账本 applied_at 与库字
节不变）。未发事件经 v3：evidence 恰每事件一行（对照一摘要）、C=0、
tip=NULL、D=0。003 事务内须收到 `REACHED before-ledger` 才强停子进程，
重开只见完整 v2（无 v3 半表）且旧 WAL 提交帧保留。提交后子进程先发
`COMMITTED after-ledger` 再硬退 0，缺标记或非零退出均失败；首次重开前
即有完整 v3 账本和单条摘要，连续两次重开不重种。超时须终止并回收子进程。
假设键缺失/非有限/越界拒启零监听且失败开根释放锁。

## ARCHIVE（归档、检查点与全根写准入——W6 验收依据）

来源：设计 §6；ADR-036 决策 4/5/10/11/12。摘录落位：

- 段文件：`events.ndjson`（原始 envelope_bytes+LF，升序无 BOM 不改写）、
  `index.ndjson`（canonical 逐条 offset/length/摘要/ACK 时间，无尾随
  字节）、`manifest.json`（`municipal-event-archive/1`，segment_id=自身
  manifest 字节 SHA-256）、`SEALED`（最后发布）。先 fsync 数据文件与
  manifest，再不可覆盖发布，最后持久标记；完成后经最终路径新句柄重读
  核验，不复用写时对象。
- 备份资格：独立、只读、操作期内受保护的备份引用；核对完成标记、备份
  ID、根 ID、账本、DB 长度与摘要、C/段尾/W、CAS 引用与既有段约束。
  第一版要求备份与当前根 C 及 tip 一致、备份 W 不大于当前 W；目标段
  逐条与备份中 `seq,scope,原信封` 及已 ACK 事实一致；无法证明覆盖的
  来源不准裁掉。
- 资格与并集（D5=方案 B）：`H=min(W−event_hot_seq, D, Db, C+段行上限,
  保护上限)`；候选逐条可信、已确认、在可验备份中，且 occurred_at 与
  delivered_at 都严格早于 `T−30 天`（取较晚者保守），正好临界保留；
  从 C+1 依序向前，到第一个不合格即停；不以天数或数量任一超出删除，
  不按日期跳过中间项。
- 原子裁剪：登记唯一 rotation_id（不动 C）→无写事务下建段、封存、
  封存后重读并与备份和热区核对→共用互斥段内受限维护事务复核
  root_id/rotation_id/原C/原tip、D≥E、W−E≥保留数、逐条摘要/作用域/ACK
  与封存完全相等→条件插段行、条件推进 C、按序删该区间已确认三表
  （每表恰 E−旧C 行）→重核边界→显式 COMMIT；任一不符整笔回滚。
- 故障与准入：新段/备份验证失败、空间不足、fsync/发布失败→不推进 C、
  持久 `write_hold`、拒绝全部新 municipal 写命令（#1/4/6/9/11/14/15，
  含 no-op 与终局拒绝；无写效果的非法请求不伪装成已受理）；已知键重放、
  读面、#27/#28 保持可用。`StoreConnections.reserve_admission()` 前后与
  `write_uow` 取得写许可后两时点复核；拒绝走 503 `storage_unavailable`
  （无虚构 Retry-After），零业务/时钟/事件/回执变化、名额恰释放一次。
  重启见无活动持有者的 rotation_id 仍拒新写；复验通过且维护状态确定才
  清标记。健康轮转（内存尝试号与 SQL 一致）不封写。
- 完整性故障（段缺失、摘要异内容、热区空洞、头/回执不可复核）：停分发、
  取消流、封新写、保存现场，开根无法证明一致即拒启；不自修时钟。

## HAND（§7.1 手排样本——期望冻结条目，随各波测试启用）

以下三组为 WP2-B4 设计 §7.1 的全部手排样本条目，是 W3–W7 对应测试的
期望来源；本波（W1）不实发其中 #27/#28/归档行为。

### H1 事件样本（全局序与项目分流——W3/W4/W5 消费）

- 全局样本六条：`(1:A设计, 2:B案例, 3:A案例, 4:系统报告, 5:B布局,
  6:A布局)`；同一事务可追加多事件（同事务多号连续）；显式注入回滚后，
  下一次追加重用未提交号（提交序列无洞）。
- 首读 W₀=6；A 从 1 续只得 `[3,6]`，B 得 `[2,5]`（项目过滤跳号是正常
  视图）；A 从 0 拉且 `limit=2` 时首屏 `[1,3]`、水位 6，续 `after_seq=3`
  得 `[6]`——不能以水位 6 跳过第二页（按页尾 seq 续）。
- 无游标订阅登记早于 W₀：6 即使投递迟到也不发给该订阅（先缓冲后核
  去重）；随后插 `7:B, 8:A`，A 只增 8。
- 系统报告（4 号）含两项目特征标记：两个项目通道、错误体和应用日志均
  不出现报告正文或他项目正文；审计原始段仍能逐字取回（不改写、不删
  字段版本）。
- 独立 SQL 与帧解析对拍：不能只测两个消费者恰好相等（须逐帧核对
  id/event/data 与持久行摘要）。

### H2 时间／数量样本（热区并集与资格——W6 消费）

- 隔离策略取保留 3 号、30 天；样本状态 W=8, D=7, Db=6。1–3 均够老，
  4 恰在时间临界、5 更早：数量上限允许到 5，仍只能裁至 3（两项保留线
  取并集，从 C+1 连续推进，逐条资格）。
- 若第 2 号待发、未覆盖、刚确认或校验失败，不得把 3–5 越过它；完整性
  失败连候选都不推进（H 不越过第一个不合格号）。
- 另测：W 不足保留数；全部在时间内；全部够老但尾部受数量保护；发布
  日期乱序（不假定 occurred_at 随 seq 递增）；D 或备份恰在边界。
- 真实默认政策另测 50,000 与 50,001 的分界（全局 seq 窗口）；大小窗口
  分列报告，不在本批报 B10 性能结论。

### H3 游标与再同步样本（C=3, W=8 矩阵——W4/W5 消费）

| 输入 | 手排判定 |
|---|---|
| 普通 2（<C） | 409，details 恰 `{oldest_available_seq:4, watermark:8, resync_required:true}` |
| 普通 3（=C） | 从 4 起按项目可见项续 |
| 普通 8（=W₀） | 空页／等 live（不是 404） |
| 9（>W₀）／双游标数值不等 | 422 `event_cursor_invalid` |
| 裸 query 0（无头） | 最早保留起（首次例外） |
| 头 0 单独／头 0 与 query 0 等值双传 | 409（普通零位点，C>0 时过期） |
| #28 缺省（无参） | 与裸 query 0 相同（最早保留起） |

- 快照头＋迟到分发恰一次：#3 读出 S=8 后、重新登记前提交 `9:A`，登记
  后首个 SELECT 前提交 `10:B`，取水位后提交 `11:A`，使 9 的分发滞后；
  该订阅应得到快照头＋9＋11 恰一次（10 属他项目不发）。
- 同一期间另一业务读可为 S=10：不能跳掉本项目的 9（各模型独立位点）。
- 再次过期→重取快照（不从 409 watermark 或 live 起步）；旧 S=0 送头
  （`Last-Event-ID: 0` 普通 409 面）；断线前已读未应用的末帧不能被跳过
  （重连从已应用位置续，重复必同内容）。

## PAR3（§5 已批准 16 操作切片——自 municipal-storage.md 迁址；2026-12-13 W2）

未生效。将登记：逐 ID/方法/路径/S 锚的已批准集合、入库 JSON 指针及原字段
关系（其波测试实施前不得据其写期望）。

## 与既有规范面的关系

- 存储层 SQL/CAS、ID/WIRE、PAGE、VER 生效段（docs/norms/municipal-storage.md）
  继续约束建面、幂等、分页与版本语义；本册只新增事件域判定，不放宽任何
  既有断言。
- REG3 活态期望已含本册与 ADR-036 登记行（同批 W1 行）；登记渲染与
  分册零漂由 ARCH 镜像与 gen_contract_lines 双 sync 执法。
- 未生效组在其波测试落位并生效前，仅作设计摘录登记，不得被任何测试
  引用为期望来源。
