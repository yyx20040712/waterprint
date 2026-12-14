# WP2 源码与清册分册（file-contracts 职责分册·wp2 角色）

> 主表「职责分册」索引成员：承载 WP2 产品源码职责行（SOURCE 块）与非
> Python 清册行（INVENTORY 块）。生成块由 scripts/gen_contract_lines.py
> --sync-wp2 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；记录
> 真源=该 TOML（本册不镜写 WP1 通道）。职责表口径与分册索引见主表
> docs/file-contracts.md §8；已登记未创建文件由 check_structure.py 逐项
> [PENDING]，WP2 默认严格口径（--allow-wp2-pending 仅登记过渡）。

<!-- WP2-FILE-CONTRACTS:SOURCE:BEGIN（生成物——gen_contract_lines.py --sync-wp2 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；工序=先登记后建源码） -->
WP2 产品源码预登记行（生成物——gen_contract_lines.py 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；工序=先登记后建源码；已登记未创建文件由 scripts/check_structure.py 逐项 [PENDING]，默认严格口径）：

| 路径 | 类别 | 层 | 唯一职责 | 来源契约 | 计划导出名 |
|------|------|----|----------|----------|------------|
| `server/waterprint_server/municipal.py` | py | L5.main | municipal 隔离生产装配工厂：Settings 边界重验、按清单序完整挂载提供方与正式启动入口（D/I/C/A 解析与核对拆 municipal_assembly；W3 起正式入口传受信有界停机预算；W4 起挂事件读路由并关闭原始访问日志） | B2 设计 §4.1 | MunicipalAssemblyError、create_app |
| `server/waterprint_server/municipal_assembly.py` | py | L5.assembly | municipal 装配核对拆件：D/I/C/A 的解析、双向校验与装配阻断异常（接受显式文件路径与提供方入参） | WP2-B3 设计 §2.2（ADR-029/041） | MunicipalAssemblyError、contract_index、inventory_ids、provider_index、verify_mounts |
| `server/waterprint_server/routers/municipal_event_routes.py` | py | L5.routers | W4 挂 #28 持久事件拉取＋W5 接 #27 getEventStream（EVENT_OPERATIONS 明确对象＋route_metadata 渲染原语＋真实安全依赖与开流预检） | WP2-B4 设计 §5（ADR-029/036/041） | event_router |
| `server/waterprint_server/routers/municipal_projects.py` | py | L5.routers | #1–5/9/10/14 真正处理器，调用项目/分页服务（静态 project_router） | WP2-B3 设计 §5（ADR-029/041） | project_router |
| `server/waterprint_server/routers/municipal_protocol.py` | py | L5.routers | 路由声明元数据、D3 响应协商与统一异常→HTTP 翻译（W4 起含事件域拒绝映射） | WP2-B3 设计 §4.1/§5（ADR-029/041）；WP2-B4 设计 §5.1（W4 事件游标/不可见拒绝映射） | MunicipalHttpError、edit_representation、install_error_handlers、new_request_id、reject、route_metadata |
| `server/waterprint_server/routers/municipal_queries.py` | py | L5.routers | W4 单值查询与事件输入解析＋W5 重连头、凭据回退与双游标合并（GET 查询解析自 municipal_wire 按职责迁出） | WP2-B4 设计 §5.1（ADR-029/036/041） | EventInputs、merge_event_cursor、parse_event_inputs、parse_get_query、parse_last_event_id、parse_sse_query_token |
| `server/waterprint_server/routers/municipal_sse.py` | py | L5.routers | W5 SSE 标记、发送边界帧编码与有界断开（JsonErrorsSSE 错误媒体标记；MunicipalSseRoute 帧适配、逐次发送截止与终止信号收束） | WP2-B4 设计 §5.2（ADR-029/036/041） | JsonErrorsSSE、MunicipalSseRoute、StreamSession |
| `server/waterprint_server/routers/municipal_versions.py` | py | L5.routers | #6–8/11–13/15–16 真正处理器，调用发布/版本服务（W3 挂 #6/7/8；静态 version_router） | WP2-B3 设计 §5（ADR-029/041） | version_router |
| `server/waterprint_server/routers/municipal_wire.py` | py | L5.routers | 原始字段行/URI/正文边界、可信鉴权与严格 JSON 绑定（MunicipalRoute 包装；W4 起 GET 查询解析迁 municipal_queries 并接入事件输入；W5 起 #27 双通道鉴权与凭据不落 state） | WP2-B3 设计 §4.1（ADR-029/041）；WP2-B4 设计 §5.1（W4 事件输入接缝；W5 双通道回退） | MunicipalRoute、WireInputs、municipal_bearer |
| `server/waterprint_server/services/municipal_access.py` | py | L5.services | 服务端主体与项目可见/写权限（单获配主体常时比较解析与按 ID 的 ACL 查询） | WP2-B3 设计 §4.1（ADR-029/041） | DeploymentCredentials、Principal、ProjectAccess |
| `server/waterprint_server/services/municipal_archive_io.py` | py | L5.services | 归档文件安全打开、独占写入与逐级目录持久化 | WP2-B4 设计 §6.1（ADR-036） | open_regular、mkdir_persisted、fsync_directory、write_new |
| `server/waterprint_server/services/municipal_backup_manifest.py` | py | L5.services | 核验备份清单、完成标记和副本文件的路径与摘要 | WP2-B4 设计 §6.2（ADR-036） | BackupManifest、read_backup_manifest |
| `server/waterprint_server/services/municipal_blob.py` | py | L5.services | 服务端摘要寻址、不可覆盖发布、验证后打开 | WP2-B3 设计 §3.3（ADR-029/041） | BlobHandle、BlobStore |
| `server/waterprint_server/services/municipal_checkpoint.py` | py | L5.services | 协调轮转资格、读者保护、段封存、检查点原子推进与故障复验 | WP2-B4 设计 §6.3–6.4（ADR-036） | CheckpointService、RotationResult |
| `server/waterprint_server/services/municipal_checkpoint_rows.py` | py | L5.services | 逐条核验轮转资格和封存行，以摘要证据在最终写事务内复核热区 | WP2-B4 设计 §6.3（ADR-036） | RowEvidence、eligible_rows、verify_final_rows |
| `server/waterprint_server/services/municipal_event_archive.py` | py | L5.services | 不可覆盖发布事件段，重读核验原始信封、逐行索引、封存标记与承诺链 | WP2-B4 设计 §6.1（ADR-036） | ArchiveStore、SealedSegment |
| `server/waterprint_server/services/municipal_event_backup.py` | py | L5.services | 核验独立备份、原回执和版本来源，限定可裁剪的已确认前缀 | WP2-B4 设计 §6.2（ADR-029/036） | BackupCoverage、verify_backup_coverage |
| `server/waterprint_server/services/municipal_event_policy.py` | py | L5.services | W2 存储假设校验与单次加载 | WP2-B4 设计 §2.3（ADR-029/036/041） | StoragePolicy、load_storage_policy |
| `server/waterprint_server/services/municipal_event_store.py` | py | L5.services | W2 已提交信封核验、热表范围读、迁移补摘要和边界核对 | WP2-B4 设计 §3.1（ADR-029/036/041） | EventRepository、EventRow、EventBounds、verify_event_row、seed_event_evidence |
| `server/waterprint_server/services/municipal_events.py` | py | L5.services | 用调用方连接分配 seq、构造持久信封、核验信息与 outbox | WP2-B3 设计 §3.4（ADR-029/041）；WP2-B4 设计 §3.1（同事务 event_evidence） | EventWriter、committed_watermark |
| `server/waterprint_server/services/municipal_keyset.py` | py | L5.services | 作用域签名游标、首屏成员边界和索引查询（HMAC 游标与 state 目录安全签发） | WP2-B3 设计 §5.2（ADR-029/041） | CursorBinding、CursorContext、CursorRejected、KeysetPager |
| `server/waterprint_server/services/municipal_limits.py` | py | L5.services | 声明正文读流累计上限、分页游标解码上限和事件游标有效位数上限 | WP2-B3 设计 §2.3；WP2-B4 设计 §5.1（architecture §4.3） | MUNICIPAL_CURSOR_MAX_CHARS、MUNICIPAL_EVENT_CURSOR_MAX_DIGITS、MUNICIPAL_READ_LIMIT_BYTES |
| `server/waterprint_server/services/municipal_migration.py` | py | L5.services | 固定迁移清单、账本核对、升级前备份与事务建库 | WP2-B3 设计 §3.1（ADR-029/041） | StoreFormatError、migrate_store |
| `server/waterprint_server/services/municipal_outbox.py` | py | L5.services | W3 单根有序投递、重试及条件 ACK | WP2-B4 设计 §4.1（ADR-029/036/041） | OutboxPump |
| `server/waterprint_server/services/municipal_projects.py` | py | L5.services | 项目及三类子身份创建、项目索引与 DTO 投影（同一写事务取 born_ord/回执） | WP2-B3 设计 §3.2/§5（ADR-029/041） | AggregateRow、ProjectRepository、ProjectRow、create_aggregate |
| `server/waterprint_server/services/municipal_publish.py` | py | L5.services | 受理观察→CAS→L0/事务内竞争→回执（首发竞争＝ADR-041 决策 3 桥接） | WP2-B3 设计 §4.2–4.3（ADR-029/041） | publish_version |
| `server/waterprint_server/services/municipal_receipts.py` | py | L5.services | 四元组查找、L0 记录投影、原始回执读写 | WP2-B3 设计 §4.2（ADR-029/041） | ReceiptRepository、StoredResponse |
| `server/waterprint_server/services/municipal_registry_port.py` | py | L5.services | 仅经 §2.2 批准的四条精确装配边装载发布所需 municipal 注册快照与 policy（ADR-043 唯一孔位） | WP2-B3 设计 §2.2/§4.3（ADR-029/041/043） | MunicipalRegistryPort |
| `server/waterprint_server/services/municipal_replay.py` | py | L5.services | W4 事件回放读路径：授权读页与游标判定（域异常复用订阅槽单源；W5 会话接续补发） | WP2-B4 设计 §4–5（ADR-029/036/041） | CursorExpired、CursorInvalid、ProjectInvisible、ReplayService、ReplayStart |
| `server/waterprint_server/services/municipal_revision_data.py` | py | L5.services | 从获验显式输入产出三类不可变记录、工程前像和编辑内容摘要（二阶段构造复核终稿） | WP2-B3 设计 §4.3（ADR-029/041） | InputRejection、PreparedVersion、prepare_case_version、prepare_layout_version、prepare_version、verify_case_bindings、verify_layout_placements |
| `server/waterprint_server/services/municipal_runtime.py` | py | L5.services | 消费工厂重验后的 Settings 路径，管理根所有权和运行资源生命周期（W3 投递器/订阅器装配启停；W5 起策略经装配面交接 SSE 边界） | WP2-B3 设计 §2.2/§3.1（ADR-029/041）；WP2-B4 设计 §4.1（W3 投递器/订阅器装配与启停握手）；§5.2（W5 预检交接） | MunicipalRuntime、StorageUnavailable、StoreIntegrityError |
| `server/waterprint_server/services/municipal_subscription_slot.py` | py | L5.services | W3 订阅连接槽：有界通知队列、终止信号、未发送摘要对照与裁剪保护位置（W5 起终止信号事件供发送边界等待） | WP2-B4 设计 §4.2（ADR-029/036/041）；W3 拆件（订阅器超全仓预算，2026-12-13）；§5.2（W5 发送边界等待面） | EventNotice、Subscription |
| `server/waterprint_server/services/municipal_subscriptions.py` | py | L5.services | W3 单循环订阅、队列、终止通知及并发裁剪保护（W5 起补发块软字节预算与边界 ACL 重核） | WP2-B4 设计 §4.2（ADR-029/036/041）；§5.2（W5 边界重核与软预算） | EventNotice、Subscription、SubscriptionHub |
| `server/waterprint_server/services/municipal_uow.py` | py | L5.services | 有界写入、独立读快照及唯一提交/回滚出口 | WP2-B3 设计 §3.1（ADR-029/041）；WP2-B4 设计 §6.4（W3 受限维护事务接缝——ACK 复用 write_uow 事务实现） | StoreConnections、UnitOfWork |
| `server/waterprint_server/services/municipal_upgrade_backup.py` | py | L5.services | W2 只负责升级前一致备份及与源库核对 | WP2-B4 设计 §3.2（ADR-029/036/041） | backup_before_upgrade |
| `server/waterprint_server/services/municipal_version_families.py` | py | L5.services | 三族版本域差异面：kind/路径字段映射、本族事件载荷与 Detail DTO 投影、受理校验钩子（publish/router 唯一差异消费面） | WP2-B3 设计 §4.3/§5（ADR-029/041） | FAMILIES、FamilyProbe、VersionFamily |
| `server/waterprint_server/services/municipal_versions.py` | py | L5.services | 版本引用/版本头读写、条件 SQL 与授权内容读取（受验观察头与恰一行守卫） | WP2-B3 设计 §3.2/§4.3（ADR-029/041） | ObservedHead、VersionRepository |
<!-- WP2-FILE-CONTRACTS:SOURCE:END -->

<!-- WP2-FILE-CONTRACTS:INVENTORY:BEGIN（生成物——gen_contract_lines.py --sync-wp2 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；工序=先登记后建源码） -->
WP2 清册登记行（生成物——gen_contract_lines.py 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；类别 test/doc/config/data 等禁填 exports，不冒充 Python 导出面）：

| 路径 | 类别 | 层 | 唯一职责 | 来源契约 |
|------|------|----|----------|----------|
| `api-contracts/municipal-implemented.toml` | config | CONTRACT | municipal 运行清单：获准上线 v2 operationId 与 S 证据定位索引（装配前读一次的显式 TOML 表） | B2 设计 §4.1 |
| `core/tests/arch/test_wp2_file_contracts.py` | test | ARCH | WP2 登记/分册闭合 ARCH 镜像测试（登记渲染零漂、分册索引、注册器拒绝集、类别门） | B2 设计 §3.6/§6.2 REG |
| `core/tests/arch/wp2_registry_samples.py` | test | ARCH | WP2 登记 ARCH 控制样本、期望读取与隔离副本夹具件（B2 手排历史样本、norms 生效行读取、登记/准入/注记探针控制样本、sync 与结构隔离副本直跑夹具；不收集 nodeid、不以工具结果作期望） | WP2-B3 设计 §6（ADR-029/041） |
| `core/tests/server_contracts/test_wp2_event_contracts.py` | test | L | W4/W5 事件切片声明、逐操作反射、错误媒体、身份方案及负控（生效锚=pullEventLog＋getEventStream） | WP2-B4 设计 §5/7（ADR-029/036/041） |
| `core/tests/server_contracts/test_wp2_media_reflection.py` | test | L | municipal H5 媒体反射常驻对照（SSE 两条与 binary 两条的入库 200.content 正反对照） | B2 设计 §6.2 MEDIA/附录 A |
| `core/tests/server_contracts/test_wp2_route_parity.py` | test | L | municipal 真实入口路由 parity 比较基座（L1/L2/L3 与非空证人，期望独立读入库契约与运行清单） | B2 设计 §4.3/§6.2 PAR |
| `core/tests/server_contracts/test_wp2_storage_contracts.py` | test | L | 本批已批准切片（存储 16 操作＋事件生效锚）的精确并集等式、逐操作全等及差异正反控 | WP2-B3 设计 §6.2（ADR-029/041）；WP2-B4 设计 §8.1（W4/W5 事件切片生效锚并集） |
| `core/tests/server_contracts/wp2_parity_support.py` | test | L | municipal 路由 parity 通用支撑件（路由枚举、原字段与 L1/L2/L3 断言，复用 wp2_openapi_compare；不收集 nodeid） | WP2-B3 设计 §6（ADR-029/041） |
| `data/assumptions/municipal-storage.toml` | data | DATA | 仅 municipal 存储运行假设（非工程系数、非 legacy 清单输入）；无导出 | WP2-B3 设计 §2.3（ADR-029/041） |
| `docs/adr/ADR-036-durable-events-and-sse.md` | doc | ADR | W1 持久事件、投递确认、归档、重放与过期恢复选择及替代 | WP2-B4 设计 §3–6（ADR-029/036/041） |
| `docs/adr/ADR-043-municipal-registry-port.md` | doc | ADR | municipal 注册适配裁决记录：registry_port 四条精确装配边、备选路线与限制（Accepted；四条 ignore_imports 已随 W3 落地） | WP2-B3 设计 §2.2（ADR-029/041） |
| `docs/municipal-storage.md` | doc | DOCS | municipal 新格式存储架构承接文档（存储/启动/隔离操作口径与已验证边界，承接 architecture 正文细节） | WP2-B3 设计 §2–5（ADR-029/041） |
| `docs/norms/municipal-events-archive.md` | doc | NORMS | 事件段和备份的独立校验样本、准入边界及中断恢复判据 | WP2-B4 设计 §6–7（ADR-036） |
| `docs/norms/municipal-events-delivery.md` | doc | NORMS | 事件运行假设、分发器退出、单页读事务与逐帧授权的独立对照 | WP2-B4 设计 §2.3/4–5/7（ADR-036） |
| `docs/norms/municipal-events-stream.md` | doc | NORMS | W5 #27 实时流生效面期望分册：帧面/预检/双通道/H3 #27 列/交错/快照恢复/心跳/撤权/限流手排对照 | WP2-B4 设计 §5/7（ADR-029/036/041） |
| `docs/norms/municipal-events.md` | doc | NORMS | W1 手排水位、投递／切换、协议、升级、归档和故障期望 | WP2-B4 设计 §7（ADR-029/036/041） |
| `docs/norms/municipal-storage.md` | doc | NORMS | municipal 存储规范摘录与手排对照（REG3/SQL/CAS/VER/ID/WIRE/PAGE/PAR3 分组；生效段=REG3、SETTINGS、SQL/CAS 与 ID/WIRE、PAGE、VER） | WP2-B3 设计 §6.2（ADR-029/041） |
| `server/tests/wp2/test_admission_lifecycle.py` | test | S | 写受理名额生命周期实发回归（BEGIN 失败恰释放一次＋名额覆盖预备段屏障实证） | WP2-B3 设计 §3.1；b3 整改 B2/M1（2026-12-13） |
| `server/tests/wp2/test_archive_validation.py` | test | S | 独立校验段格式、文件绑定、逐条读取、链式承诺和已重签副本负例 | WP2-B4 设计 §6.1–6.2/7（ADR-036） |
| `server/tests/wp2/test_checkpoint.py` | test | S | 验证连续前缀、备份覆盖、封存链、读者保护、回执和过期恢复 | WP2-B4 设计 §6–7（ADR-036） |
| `server/tests/wp2/test_checkpoint_coordination.py` | test | S | 验证轮转与登记互斥、重复取消、读者延期、未决重试和提交歧义 | WP2-B4 设计 §4.2/6.3–6.4/7（ADR-036） |
| `server/tests/wp2/test_checkpoint_cuts.py` | test | S | F5 进程切点镜像：分发四位置、段文件各边界与检查点提交两侧的子进程强停、两次重开、原键重放与补发/过期恢复 | WP2-B4 设计 §7.2–7.3（ADR-036） |
| `server/tests/wp2/test_checkpoint_integrity.py` | test | S | 检查点故障回归：时钟回退、持久化重试、异型数据、整根隔离与停机收敛 | WP2-B4 设计 §6.3–6.4/7（ADR-036） |
| `server/tests/wp2/test_event_admission.py` | test | S | 验证归档失败时全部新命令拒绝、原键重放、并发写准入与根隔离 | WP2-B4 设计 §6.4/7（ADR-036） |
| `server/tests/wp2/test_event_delivery.py` | test | S | 验证分发器异常退出的隔离、拉取线程边界和已缓冲帧的交付授权 | WP2-B4 设计 §4–5/7（ADR-036） |
| `server/tests/wp2/test_event_dispatch.py` | test | S | W3 提交可见性、发件箱重试、项目分流及生命周期 | WP2-B4 设计 §4/7（ADR-029/036/041） |
| `server/tests/wp2/test_event_migration.py` | test | S | W2 空根、v1/v2 升级、错根／失效备份、账本和 WAL 切点 | WP2-B4 设计 §3.2/7（ADR-029/036/041） |
| `server/tests/wp2/test_event_replay.py` | test | S | W4 #28 真拉取＋W5 #27 真帧生效入口（锚回环真 HTTP＋入参/权限负例＋H3 矩阵双列＋交错/分流/快照恢复） | WP2-B4 设计 §5/7（ADR-029/036/041） |
| `server/tests/wp2/test_event_snapshots.py` | test | S | W1 三族真头、无版本成员、并发读边界和各业务读自身水位 | WP2-B4 设计 §3.3（ADR-029/036/041） |
| `server/tests/wp2/test_event_stream_limits.py` | test | S | 实时流凭据与请求头、心跳、慢读、撤权、发送前终止、取消及日志脱敏 | WP2-B4 设计 §5/7（ADR-029/036/041） |
| `server/tests/wp2/test_idempotency.py` | test | S | 原始 HTTP、作用域、原回执、并发、F2 断点（本波 14 nodeid，W3 增版本侧五断点） | WP2-B3 设计 §4.2/§6.2（ADR-029/041） |
| `server/tests/wp2/test_idempotency_scope.py` | test | S | 聚合父项目幂等作用域实发回归（三族两项目同键独立成功＋各自回执独立重放） | WP2-B3 设计 §4.2；b3 整改 B1（2026-12-13） |
| `server/tests/wp2/test_municipal_entry.py` | test | S | municipal 正式启动屏障与回环 HTTP（真实模块入口、脱敏失败路径、D−I 负例矩阵） | B2 设计 §5/§6.2 START |
| `server/tests/wp2/test_pagination.py` | test | S | 三列表实发、稳定集合、越权/篡改、执行计划（PG 六 nodeid） | WP2-B3 设计 §5.2/§6.2（ADR-029/041） |
| `server/tests/wp2/test_sql_snapshot.py` | test | S | sql_ro 持锁一致快照读窗针对性用例（读窗内他连接提交不可见） | WP2-B3 设计 §6.2；b3 整改 m1（2026-12-13） |
| `server/tests/wp2/test_storage.py` | test | S | municipal 路径配置/装配、真 WAL、CAS、migration、项目/父子和故障；含小型私有真服务上下文 | WP2-B3 设计 §6.2（ADR-029/041） |
| `server/tests/wp2/test_storage_cuts.py` | test | S | municipal 故障注入拆件（f1 迁移/CAS 断点矩阵与受控子进程屏障，自 test_storage 按职责迁出） | WP2-B3 设计 §6.2（ADR-029/041） |
| `server/tests/wp2/test_storage_paths.py` | test | S | municipal 路径配置拆件（四 paths nodeid：缺省/覆盖/拒绝/反射零 IO，自 test_storage 按职责迁出） | WP2-B3 设计 §6.1/§6.2（ADR-029/041） |
| `server/tests/wp2/test_version_matrices.py` | test | S | 三族首发竞争/条件基线/no-op/ABA 矩阵（七 nodeid，自 test_versions 按职责迁出；W3 两断言恢复——详情/回执版本 ID 经族元数据） | WP2-B3 设计 §6.2（ADR-029/041）；b3 整改 M2/m2 拆件（2026-12-13） |
| `server/tests/wp2/test_versions.py` | test | S | 三族发布、合法正文、读变体（#6–8/11–13/15–16 九 nodeid——16 键 S 证据所在件；竞争/条件矩阵已迁 test_version_matrices） | WP2-B3 设计 §6.2（ADR-029/041）；b3 整改 M2/m2 拆件（2026-12-13） |
| `server/tests/wp2/test_wal_durability.py` | test | S | 崩溃残留 WAL 耐久性回归（子进程 COMMIT 后硬退，迁移重开合入已提交帧且就绪根零侧车残留） | B3 前置修复（2026-12-13，planner 探针 wal_probe 红证转正） |
| `server/tests/wp2/wp2_archive_support.py` | test | S | 构造独立备份与隔离热窗口样本，独立观察冷段和热表 | WP2-B4 设计 §6–7（ADR-036） |
| `server/tests/wp2/wp2_case_layout_support.py` | test | S | 三族实发机件支撑（载荷构造/种子/实发/族元数据/首发与协商判据；不收集 nodeid；SQL 观察已迁 wp2_sql_observers） | WP2-B3 设计 §6.2（ADR-029/041）；b3 整改 m1 拆件（2026-12-13） |
| `server/tests/wp2/wp2_cut_evidence.py` | test | S | 采集并核对 F5 中断现场与恢复证据，供进程切点镜像调用 | WP2-B4 设计 §7.3（ADR-036） |
| `server/tests/wp2/wp2_event_cuts.py` | test | S | F5 切点机件支撑（自有子进程真服务与 IPC 屏障、强停现场与 WAL 取证、独立冷热对账及证据落盘；不收集 nodeid，供 test_checkpoint_cuts 显式导入） | WP2-B4 设计 §7.3/8（ADR-036） |
| `server/tests/wp2/wp2_event_support.py` | test | S | W3 真工厂、独立回环、受控暂停投递＋W5 SSE 帧读取、事件实发助手与真实入口子进程机件 | WP2-B4 设计 §5/7/8（ADR-029/036/041） |
| `server/tests/wp2/wp2_schema_support.py` | test | S | W2 从旧存储镜像拆出迁移样本、封闭库账本读取与独立 v3 摘要对照 | WP2-B4 设计 §3.2/8（ADR-029/036/041） |
| `server/tests/wp2/wp2_sql_observers.py` | test | S | 独立 SQL 状态观察机件（sql_ro 持锁一致快照/state_of/cas_path，自 wp2_case_layout_support 按职责迁出；不收集 nodeid） | WP2-B3 设计 §6.2（ADR-029/041）；b3 整改 m1 拆件（2026-12-13） |
| `server/tests/wp2/wp2_stream_faces.py` | test | S | W5 定位屏障与交错/矩阵/恢复流面期望承载（对照九——trace 屏障非生产 failpoint；不收集 nodeid） | WP2-B4 设计 §5/7（ADR-029/036/041） |
| `server/tests/wp2/wp2_stream_support.py` | test | S | 实时流独立帧解析、进程内 ASGI 读取和回环测试支撑（不收集 nodeid） | WP2-B4 设计 §5/7（ADR-036） |
| `server/tests/wp2/wp2_version_cuts_support.py` | test | S | F2 版本侧断点机件支撑（种子/实发/针脚/计数/重放判据；不收集 nodeid，供 V/I 两件显式导入） | WP2-B3 设计 §6.2（ADR-029/041） |
| `server/waterprint_server/services/municipal_migrations/001_root.sql` | migration | STORE | 建新格式身份、兼容版本/迁移账本及根级基础表 | WP2-B3 设计 §3.1（ADR-029/041） |
| `server/waterprint_server/services/municipal_migrations/002_versions.sql` | migration | STORE | 建本批业务表、同属外键、唯一性和索引；含事件/回执 | WP2-B3 设计 §3.2（ADR-029/041） |
| `server/waterprint_server/services/municipal_migrations/003_event_checkpoint.sql` | migration | STORE | W2 检查点、热事件摘要与归档段索引 | WP2-B4 设计 §3.1（ADR-029/036/041） |
<!-- WP2-FILE-CONTRACTS:INVENTORY:END -->
