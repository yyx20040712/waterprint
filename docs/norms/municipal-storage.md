# municipal 存储规范摘录（WP2-B3 批测试期望登记处）

> 用途：municipal WP2-B3 批新增测试（ARCH/ST/S/L）的期望值唯一登记处
> （AGENTS「测试期望值唯一合法来源=docs/norms 规范摘录与手算对照表」）。
> 本册只登记「读哪份独立受审输入、哪个指针、哪种相等关系」与手排输入/
> 预期判定；逐 operation 字段值仍读唯一入库 OpenAPI（api-contracts/
> openapi.json），启用状态仍读唯一运行清单
> （api-contracts/municipal-implemented.toml），不另抄第二份规范。
> 2026-12-12 WP2-B3 W0 建立。分组：REG3／SETTINGS／SQL/CAS／VER／ID/WIRE／
> PAGE／PAR3（已迁事件册，见文末指针）；已生效段=REG3、SETTINGS（W0）、
> SQL/CAS（W1）、ID/WIRE、PAGE（W2）与 VER（W3），未生效组摘录落位前，
> 对应测试不得写期望。

## REG3（WP2 登记通道生效行——对应 core/tests/arch/test_wp2_file_contracts.py）

来源：AGENTS.md「代码组织」、ADR-016、docs/file-contracts.md §8、
docs/file-contracts-clients.md / docs/file-contracts-wp2.md、
scripts/wp2_contract_registry.py 规格头、WP2-B3 设计 §2.1（准入扩面）。
手排判定（通用不变量，沿承 docs/norms/municipal-assembly.md REG 摘录）：

- 合法登记行六列样态：`` | `路径` | 类别 | 层 | 唯一职责 | 来源契约 | 计划导出
  名 | ``（路径=仓库相对 posix 首列反引号；导出名=公开标识符顿号连接）；
  INVENTORY 行五列、无导出名格。
- 两次 `--sync-wp2` 主表与各分册逐文件字节相等；WP1 三标记块与
  wp1_file_contracts.toml 字节零变（B2 设计 §3.8 四 SHA 为基准）。
- 登记源拒绝集（任一即非零退出且不写盘）：未知类别/字段、空必填值、单元格
  注入（竖线/反引号/换行）、越准入面、重复路径、册内重复导出名、非 Python
  类别填 exports、登记面整体为空。
- 准入面（WP2-B3 设计 §2.1 扩面，W0 生效）：py 类别＝
  server/waterprint_server/municipal* 前缀（B2 原命名空间不变）＋
  waterprint_server/routers/ 与 waterprint_server/services/ 两目录直置的
  municipal_*.py（同目录准入：拒子目录、拒越目录、拒错前缀）；migration
  类别＝恰三条精确 SQL（001_root.sql、002_versions.sql 与
  003_event_checkpoint.sql，精确枚举——拒任意 SQL、拒目录通配、拒错后
  索、拒子目录、拒跨类冒充）；packaging 等未开放类别显式「尚未核定」拒。
- 分册索引、缺件过渡（[PENDING] 显式＋严格 fail closed）、导出面双向恰等
  与伪 `__all__` 拒：与 municipal-assembly.md REG 摘录同规则，通用不变量。
- 活态期望＝**全部已生效受审规范行**的路径、分类计数和五列渲染全等
  （下表手排行是期望唯一登记处，测试不从产品 TOML 自算；恰等不是子集）。
  B2 历史 11 条的身份/类别/渲染样本冻结于
  core/tests/arch/wp2_registry_samples.py（非活态期望）；旧条只允许上述
  两条已声明职责演进（municipal-implemented.toml 与 municipal.py），
  其余旧条职责逐字保留。

<!-- REG3:EFFECTIVE:BEGIN（手排生效行清单——活态期望唯一登记处；五列=路径/类别/层/唯一职责/来源契约，组内按路径升序） -->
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
| `docs/norms/municipal-events-stream.md` | doc | NORMS | W5 #27 实时流生效面期望分册：帧面/预检/双通道/H3 #27 列/交错/快照恢复/心跳/撤权/限流手排对照 | WP2-B4 设计 §5/7（ADR-029/036/041） |
| `docs/norms/municipal-events.md` | doc | NORMS | W1 手排水位、投递／切换、协议、升级、归档和故障期望 | WP2-B4 设计 §7（ADR-029/036/041） |
| `docs/norms/municipal-storage.md` | doc | NORMS | municipal 存储规范摘录与手排对照（REG3/SQL/CAS/VER/ID/WIRE/PAGE/PAR3 分组；生效段=REG3、SETTINGS、SQL/CAS 与 ID/WIRE、PAGE、VER） | WP2-B3 设计 §6.2（ADR-029/041） |
| `scripts/contract_lines_wp1_registry.py` | py-tool | CI | 搬迁冻结 WP1 解析与字段守卫（数据类/常量/装载，不读 WP2） | B2 设计 §3.5 |
| `scripts/wp2_contract_registry.py` | py-tool | CI | 解析校验并渲染 WP2 登记记录 | B2 设计 §3.4 |
| `scripts/wp2_contract_sync.py` | py-tool | CI | WP2 通道编排入口（--sync-wp2/--check-wp2 命令：写前碰撞门与零漂校验的命令行编排） | B2 设计 §3.4；b3 整改 M1 拆件（2026-12-12） |
| `scripts/wp2_contract_volumes.py` | py-tool | CI | 由主表显式索引定位、读取并验证全部分册 | B2 设计 §3.5 |
| `scripts/wp2_openapi_compare.py` | py-tool | CI | municipal 路由 parity 的 L3 组件闭包比较助手（递归 $ref 闭包/断链/同名同形与工厂探针夹具；仅供测试消费，产品禁 import） | B2 设计 §4.3；b3 整改 B1/B2 拆件（2026-12-12 主控裁决 a） |
| `server/tests/wp2/test_admission_lifecycle.py` | test | S | 写受理名额生命周期实发回归（BEGIN 失败恰释放一次＋名额覆盖预备段屏障实证） | WP2-B3 设计 §3.1；b3 整改 B2/M1（2026-12-13） |
| `server/tests/wp2/test_archive_validation.py` | test | S | 独立校验段格式、文件绑定、逐条读取、链式承诺和已重签副本负例 | WP2-B4 设计 §6.1–6.2/7（ADR-036） |
| `server/tests/wp2/test_checkpoint.py` | test | S | 验证连续前缀、备份覆盖、封存链、读者保护、回执和过期恢复 | WP2-B4 设计 §6–7（ADR-036） |
| `server/tests/wp2/test_checkpoint_coordination.py` | test | S | 验证轮转与登记互斥、重复取消、读者延期、未决重试和提交歧义 | WP2-B4 设计 §4.2/6.3–6.4/7（ADR-036） |
| `server/tests/wp2/test_checkpoint_integrity.py` | test | S | 检查点故障回归：时钟回退、持久化重试、异型数据、整根隔离与停机收敛 | WP2-B4 设计 §6.3–6.4/7（ADR-036） |
| `server/tests/wp2/test_event_admission.py` | test | S | 验证归档失败时全部新命令拒绝、原键重放、并发写准入与根隔离 | WP2-B4 设计 §6.4/7（ADR-036） |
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
| `server/tests/wp2/wp2_event_support.py` | test | S | W3 真工厂、独立回环、受控暂停投递＋W5 SSE 帧读取、事件实发助手与真实入口子进程机件 | WP2-B4 设计 §5/7/8（ADR-029/036/041） |
| `server/tests/wp2/wp2_schema_support.py` | test | S | W2 从旧存储镜像拆出迁移样本、封闭库账本读取与独立 v3 摘要对照 | WP2-B4 设计 §3.2/8（ADR-029/036/041） |
| `server/tests/wp2/wp2_sql_observers.py` | test | S | 独立 SQL 状态观察机件（sql_ro 持锁一致快照/state_of/cas_path，自 wp2_case_layout_support 按职责迁出；不收集 nodeid） | WP2-B3 设计 §6.2（ADR-029/041）；b3 整改 m1 拆件（2026-12-13） |
| `server/tests/wp2/wp2_stream_faces.py` | test | S | W5 定位屏障与交错/矩阵/恢复流面期望承载（对照九——trace 屏障非生产 failpoint；不收集 nodeid） | WP2-B4 设计 §5/7（ADR-029/036/041） |
| `server/tests/wp2/wp2_stream_support.py` | test | S | 实时流独立帧解析、进程内 ASGI 读取和回环测试支撑（不收集 nodeid） | WP2-B4 设计 §5/7（ADR-036） |
| `server/tests/wp2/wp2_version_cuts_support.py` | test | S | F2 版本侧断点机件支撑（种子/实发/针脚/计数/重放判据；不收集 nodeid，供 V/I 两件显式导入） | WP2-B3 设计 §6.2（ADR-029/041） |
| `server/waterprint_server/municipal.py` | py | L5.main | municipal 隔离生产装配工厂：Settings 边界重验、按清单序完整挂载提供方与正式启动入口（D/I/C/A 解析与核对拆 municipal_assembly；W3 起正式入口传受信有界停机预算；W4 起挂事件读路由并关闭原始访问日志） | B2 设计 §4.1 |
| `server/waterprint_server/municipal_assembly.py` | py | L5.assembly | municipal 装配核对拆件：D/I/C/A 的解析、双向校验与装配阻断异常（接受显式文件路径与提供方入参） | WP2-B3 设计 §2.2（ADR-029/041） |
| `server/waterprint_server/routers/municipal_event_routes.py` | py | L5.routers | W4 挂 #28 持久事件拉取＋W5 接 #27 getEventStream（EVENT_OPERATIONS 明确对象＋route_metadata 渲染原语＋真实安全依赖与开流预检） | WP2-B4 设计 §5（ADR-029/036/041） |
| `server/waterprint_server/routers/municipal_projects.py` | py | L5.routers | #1–5/9/10/14 真正处理器，调用项目/分页服务（静态 project_router） | WP2-B3 设计 §5（ADR-029/041） |
| `server/waterprint_server/routers/municipal_protocol.py` | py | L5.routers | 路由声明元数据、D3 响应协商与统一异常→HTTP 翻译（W4 起含事件域拒绝映射） | WP2-B3 设计 §4.1/§5（ADR-029/041）；WP2-B4 设计 §5.1（W4 事件游标/不可见拒绝映射） |
| `server/waterprint_server/routers/municipal_queries.py` | py | L5.routers | W4 单值查询与事件输入解析＋W5 重连头、凭据回退与双游标合并（GET 查询解析自 municipal_wire 按职责迁出） | WP2-B4 设计 §5.1（ADR-029/036/041） |
| `server/waterprint_server/routers/municipal_sse.py` | py | L5.routers | W5 SSE 标记、发送边界帧编码与有界断开（JsonErrorsSSE 错误媒体标记；MunicipalSseRoute 帧适配、逐次发送截止与终止信号收束） | WP2-B4 设计 §5.2（ADR-029/036/041） |
| `server/waterprint_server/routers/municipal_versions.py` | py | L5.routers | #6–8/11–13/15–16 真正处理器，调用发布/版本服务（W3 挂 #6/7/8；静态 version_router） | WP2-B3 设计 §5（ADR-029/041） |
| `server/waterprint_server/routers/municipal_wire.py` | py | L5.routers | 原始字段行/URI/正文边界、可信鉴权与严格 JSON 绑定（MunicipalRoute 包装；W4 起 GET 查询解析迁 municipal_queries 并接入事件输入；W5 起 #27 双通道鉴权与凭据不落 state） | WP2-B3 设计 §4.1（ADR-029/041）；WP2-B4 设计 §5.1（W4 事件输入接缝；W5 双通道回退） |
| `server/waterprint_server/services/municipal_access.py` | py | L5.services | 服务端主体与项目可见/写权限（单获配主体常时比较解析与按 ID 的 ACL 查询） | WP2-B3 设计 §4.1（ADR-029/041） |
| `server/waterprint_server/services/municipal_archive_io.py` | py | L5.services | 归档文件安全打开、独占写入与逐级目录持久化 | WP2-B4 设计 §6.1（ADR-036） |
| `server/waterprint_server/services/municipal_backup_manifest.py` | py | L5.services | 核验备份清单、完成标记和副本文件的路径与摘要 | WP2-B4 设计 §6.2（ADR-036） |
| `server/waterprint_server/services/municipal_blob.py` | py | L5.services | 服务端摘要寻址、不可覆盖发布、验证后打开 | WP2-B3 设计 §3.3（ADR-029/041） |
| `server/waterprint_server/services/municipal_checkpoint.py` | py | L5.services | 协调轮转资格、读者保护、段封存、检查点原子推进与故障复验 | WP2-B4 设计 §6.3–6.4（ADR-036） |
| `server/waterprint_server/services/municipal_checkpoint_rows.py` | py | L5.services | 逐条核验轮转资格和封存行，以摘要证据在最终写事务内复核热区 | WP2-B4 设计 §6.3（ADR-036） |
| `server/waterprint_server/services/municipal_event_archive.py` | py | L5.services | 不可覆盖发布事件段，重读核验原始信封、逐行索引、封存标记与承诺链 | WP2-B4 设计 §6.1（ADR-036） |
| `server/waterprint_server/services/municipal_event_backup.py` | py | L5.services | 核验独立备份、原回执和版本来源，限定可裁剪的已确认前缀 | WP2-B4 设计 §6.2（ADR-029/036） |
| `server/waterprint_server/services/municipal_event_policy.py` | py | L5.services | W2 存储假设校验与单次加载 | WP2-B4 设计 §2.3（ADR-029/036/041） |
| `server/waterprint_server/services/municipal_event_store.py` | py | L5.services | W2 已提交信封核验、热表范围读、迁移补摘要和边界核对 | WP2-B4 设计 §3.1（ADR-029/036/041） |
| `server/waterprint_server/services/municipal_events.py` | py | L5.services | 用调用方连接分配 seq、构造持久信封、核验信息与 outbox | WP2-B3 设计 §3.4（ADR-029/041）；WP2-B4 设计 §3.1（同事务 event_evidence） |
| `server/waterprint_server/services/municipal_keyset.py` | py | L5.services | 作用域签名游标、首屏成员边界和索引查询（HMAC 游标与 state 目录安全签发） | WP2-B3 设计 §5.2（ADR-029/041） |
| `server/waterprint_server/services/municipal_limits.py` | py | L5.services | municipal 存储声明数值：原始线读流累计上限与游标负载解码上限（§4.3 在册精确声明件——真源链注本件规格头；纯声明无逻辑） | WP2-B3 设计 §2.3；b3 整改 m4 迁址（2026-12-13 主控裁决：release 在册件字节零变，不经制品链） |
| `server/waterprint_server/services/municipal_migration.py` | py | L5.services | 固定迁移清单、账本核对、升级前备份与事务建库 | WP2-B3 设计 §3.1（ADR-029/041） |
| `server/waterprint_server/services/municipal_migrations/001_root.sql` | migration | STORE | 建新格式身份、兼容版本/迁移账本及根级基础表 | WP2-B3 设计 §3.1（ADR-029/041） |
| `server/waterprint_server/services/municipal_migrations/002_versions.sql` | migration | STORE | 建本批业务表、同属外键、唯一性和索引；含事件/回执 | WP2-B3 设计 §3.2（ADR-029/041） |
| `server/waterprint_server/services/municipal_migrations/003_event_checkpoint.sql` | migration | STORE | W2 检查点、热事件摘要与归档段索引 | WP2-B4 设计 §3.1（ADR-029/036/041） |
| `server/waterprint_server/services/municipal_outbox.py` | py | L5.services | W3 单根有序投递、重试及条件 ACK | WP2-B4 设计 §4.1（ADR-029/036/041） |
| `server/waterprint_server/services/municipal_projects.py` | py | L5.services | 项目及三类子身份创建、项目索引与 DTO 投影（同一写事务取 born_ord/回执） | WP2-B3 设计 §3.2/§5（ADR-029/041） |
| `server/waterprint_server/services/municipal_publish.py` | py | L5.services | 受理观察→CAS→L0/事务内竞争→回执（首发竞争＝ADR-041 决策 3 桥接） | WP2-B3 设计 §4.2–4.3（ADR-029/041） |
| `server/waterprint_server/services/municipal_receipts.py` | py | L5.services | 四元组查找、L0 记录投影、原始回执读写 | WP2-B3 设计 §4.2（ADR-029/041） |
| `server/waterprint_server/services/municipal_registry_port.py` | py | L5.services | 仅经 §2.2 批准的四条精确装配边装载发布所需 municipal 注册快照与 policy（ADR-043 唯一孔位） | WP2-B3 设计 §2.2/§4.3（ADR-029/041/043） |
| `server/waterprint_server/services/municipal_replay.py` | py | L5.services | W4 事件回放读路径：授权读页与游标判定（域异常复用订阅槽单源；W5 会话接续补发） | WP2-B4 设计 §4–5（ADR-029/036/041） |
| `server/waterprint_server/services/municipal_revision_data.py` | py | L5.services | 从获验显式输入产出三类不可变记录、工程前像和编辑内容摘要（二阶段构造复核终稿） | WP2-B3 设计 §4.3（ADR-029/041） |
| `server/waterprint_server/services/municipal_runtime.py` | py | L5.services | 消费工厂重验后的 Settings 路径，管理根所有权和运行资源生命周期（W3 投递器/订阅器装配启停；W5 起策略经装配面交接 SSE 边界） | WP2-B3 设计 §2.2/§3.1（ADR-029/041）；WP2-B4 设计 §4.1（W3 投递器/订阅器装配与启停握手）；§5.2（W5 预检交接） |
| `server/waterprint_server/services/municipal_subscription_slot.py` | py | L5.services | W3 订阅连接槽：有界通知队列、终止信号、未发送摘要对照与裁剪保护位置（W5 起终止信号事件供发送边界等待） | WP2-B4 设计 §4.2（ADR-029/036/041）；W3 拆件（订阅器超全仓预算，2026-12-13）；§5.2（W5 发送边界等待面） |
| `server/waterprint_server/services/municipal_subscriptions.py` | py | L5.services | W3 单循环订阅、队列、终止通知及并发裁剪保护（W5 起补发块软字节预算与边界 ACL 重核） | WP2-B4 设计 §4.2（ADR-029/036/041）；§5.2（W5 边界重核与软预算） |
| `server/waterprint_server/services/municipal_uow.py` | py | L5.services | 有界写入、独立读快照及唯一提交/回滚出口 | WP2-B3 设计 §3.1（ADR-029/041）；WP2-B4 设计 §6.4（W3 受限维护事务接缝——ACK 复用 write_uow 事务实现） |
| `server/waterprint_server/services/municipal_upgrade_backup.py` | py | L5.services | W2 只负责升级前一致备份及与源库核对 | WP2-B4 设计 §3.2（ADR-029/036/041） |
| `server/waterprint_server/services/municipal_version_families.py` | py | L5.services | 三族版本域差异面：kind/路径字段映射、本族事件载荷与 Detail DTO 投影、受理校验钩子（publish/router 唯一差异消费面） | WP2-B3 设计 §4.3/§5（ADR-029/041） |
| `server/waterprint_server/services/municipal_versions.py` | py | L5.services | 版本引用/版本头读写、条件 SQL 与授权内容读取（受验观察头与恰一行守卫） | WP2-B3 设计 §3.2/§4.3（ADR-029/041） |
<!-- REG3:EFFECTIVE:END -->

## SETTINGS（municipal 路径配置期望——server/tests/wp2/test_storage.py 四 nodeid；W1 实装）

来源：WP2-B3 设计 §2.2/§6.1/§6.2。`server/waterprint_server/settings.py`
已在主表 docs/file-contracts.md 职责表既有行登记（不重复登记到 WP2 TOML/
分册，不为 Settings 创建 WP2 登记）；`municipal_store_root` 与
`municipal_state_dir` 两字段随 W1 落入该既有件，不新增模块公开名。配置
模型沿用 SettingsConfigDict（env_prefix=WATERPRINT_、env_file=.env、
frozen、extra=forbid）与 Field(default_factory=…)；显式构造值优先于进程
env，env 优先于 .env 和缺省；不另设 alias/配置模型。

手排判定（四 nodeid，均不充当业务锚）：

- `test_municipal_paths_defaults`：隔离 CWD/HOME、清除两项 WATERPRINT 配置
  且 `_env_file=None` 下，分别给绝对/无/空串/相对 `XDG_STATE_HOME`（空串
  参数变体与未设同走 `Path.home()/.local/state` 回退）；把 CWD 固在模块
  导入时或总读真实 HOME 者红。绿证：`municipal_store_root` 缺省=构造时
  CWD 下 `waterprint-data`（词法绝对化，不用 resolve() 跟随链接），
  `municipal_state_dir` Linux 缺省=绝对的进程 `XDG_STATE_HOME` 下
  `waterprint/municipal`；两字段为手排绝对 Path，且未创建任何目录。
- `test_municipal_paths_overrides`：两项分别用 `.env`、进程 env 及显式
  构造覆盖（含带空格/中文的绝对状态路径及相对运行根），锁定「显式构造 >
  env > .env > 缺省」。用 `model_copy` 注入仍合法的相对 store 值，观察
  工厂重验把它定为绝对后再切 CWD/更改两项 env 并启动同一 app：实际
  DB/CAS 与捕获的 state 基点只认重验值；丢弃重验返回对象或运行时重读
  env 必红。
- `test_municipal_paths_reject_unsafe`：两字段逐测空白/空串、NUL、`..`、
  `.`/文件系统根（Path 转换前拒）；另测相对 state、两新基点相等/互含、
  与 data_dir/projects_dir/exports_dir 重叠（municipal 装配按同一构造时
  CWD 比较）。区分字段/模型 ValidationError 与 municipal 工厂脱敏
  MunicipalAssemblyError；`model_construct`/`model_copy` 绕构造仍在工厂
  被拒，零 bind/目录。对词法合法的运行根再置入链接或普通文件，核 lifespan
  开根时拒绝、不写链接目标（W1 实装后核验）；状态目录的实际签发拒绝归
  W2 实发。
- `test_municipal_paths_reflection_no_io`：对两个尚不存在的私有路径构造
  Settings，真实 `create_app`＋`app.openapi()`；同时查目录前后与
  mkdir/SQLite open/密钥创建/bind 观察点。工厂或缺省值工厂提前打开即红；
  绿证为反射成功且存储/监听操作为零（读取配置与既有运行清单/OpenAPI 是
  允许的）；不把「最终没有文件」当作未打开的充分证明。

存储运行假设键面（W2 生效——test_event_policy_fail_closed＋load_storage_policy）：数字真源＝data/assumptions/municipal-storage.toml（schema_version=1；每条 [[assumption]] 恰六字段）。四向核对（键集/值域/单位/字段集）任一不符拒启并脱敏；缺项不取宽松值；单次加载为不可变策略。手排期望值（旧两写面键已在 SQL/CAS 真源行登记；除 D5 外均为待审初值）：

| 键（组） | 缺省 | 单位 | 用途 |
|---|---|---|---|
| event_hot_days / event_hot_seq | 30 / 50000 | 天 / 条 | D5 方案 B 热区并集保留线 |
| event_batch_rows / event_idle_poll_seconds | 128 / 0.25 | 行 / 秒 | 待发扫描与补发块行上界；空闲轮询间隔 |
| event_stream_slots / event_live_slots | 32 / 256 | 名额 / 条 | 流读取名额；每订阅待处理通知上界 |
| event_send_timeout_seconds / event_replay_hold_seconds / event_shutdown_seconds | 10 / 120 / 30 | 秒 | 发送截止；补发保护上限；停机预算 |
| event_segment_rows / event_read_block_bytes | 1024 / 2097152 | 行 / 字节 | 每段最大记录数；补发软字节预算（完整信封不切断） |

判定：计数键=正整数、秒键=正有限实数；bool 冒整数/非有限/非正/类型或单位不符/未知/同名/缺键/字段集缺一律 StorageUnavailable 拒启（脱敏；零监听，失败开根释放锁；测试缩窗走隔离根显式清单，不给生产加开关）。

## SQL/CAS（存储与内容寻址——W1 生效段）

来源：WP2-B3 设计 §2.2/§2.3/§3.1–§3.4/§4.2.2/§6.2（ADR-029/041）；数字真源＝data/assumptions/municipal-storage.toml（旧两键 write_admission_slots=1、write_wait_seconds=2；W2 十一键见 SETTINGS 生效段）。期望一律独立手算/外部对照（独立 sqlite3 连接、独立文件读取、hashlib/sha256sum），不调生产判定、产品常量或默认工厂反算。

### 手排时点文件清单（运行根=重验后 municipal_store_root）

- 构造/反射时点（Settings 构造、重验、create_app、app.openapi()）：零磁盘
  副作用——根与状态目录不建任何条目（mkdir/SQLite open/密钥创建/bind 均
  为观察点，非"事后无文件"即算数）。
- 启动就绪时点（lifespan open 完成后）运行根应有且仅有：`waterprint.db`
  （文件头=`SQLite format 3\0`，user_version=随包清单最高版——当前 3；
  显式钉版核对以各测试注记为准）、`blobs/sha256/`
  空桶树、`staging/` 空、`tmp/` 空、`ownership.lock`；无 `-wal/-shm` 残留
  （清理前先经读写连接 checkpoint(TRUNCATE) 合入全部已提交帧——崩溃残留
  WAL 重开不得丢已确认提交，server/tests/wp2/test_wal_durability.py 回归；
  合入失败或 checkpoint 未净＝保守拒启）、无 `init-in-progress.json`
  残留、无 `.building-*.db*` 残留。状态目录零条目（W1 不签发）。
- 禁止面：非 SQLite/空 DB 文件、未知表、缺账本、已应用迁移字节摘要变动、
  未来版（高于随包清单）、非连续链、user_version 与账本不全等、布局目录非
  空且无库无标记、已有 blobs 对象或 event-archive 现场却无库——全部拒启
  或隔离，不写。

### 迁移账本手排值（原字节 SHA-256，外部 sha256sum 对照）

| version | name | sql_sha256 |
|---|---|---|
| 1 | `001_root.sql` | `274622ec8ffef8a3ba884d135e97dfad75ef62ab485cf0ace8dcc0d4ffef5ec2` |
| 2 | `002_versions.sql` | `01a57a30a9564abd8b171fbe25d56d38f95be9fcd41ab1691211549999eb7c8a` |
| 3 | `003_event_checkpoint.sql` | `a0f7b83c1562c27382e2e762ac0693c771157436aff9a243d4eb67dc39323372` |

表闭集：历史 v2（恰 14）＝schema_version、store_meta、event_clock、insert_clock、actor_acl_epoch、projects、project_access、aggregates、versions、blob_refs、boundary_catalog、receipts、events、outbox；缺省 v3（恰 17）＝v2 ∪ {event_evidence, event_segments, event_checkpoint}（003 起；版本与表闭集逐版全等——v2 混入三表＝半表拒；外加 sqlite_%）；账本顶版行 min_reader=min_writer=迁移号（当前 3/3），旧两行保持 1/1。
就绪库种子：store_meta 恰一行（format=`municipal-store/1`、root_id=UUIDv4 hex、id=0）；event_clock 单行 high=0；insert_clock 单行 generation=0；actor_acl_epoch 空表读 0；缺省 v3 另有 event_checkpoint 恰一行 (0,0,NULL,NULL,NULL)、event_evidence/event_segments 空。事件行 envelope_bytes=信封 canonical JSON（键集恰 {seq,type,schema_version,aggregate,payload,occurred_at}）；W2 起写入即同事务增 event_evidence（scope_key=写入作用域、envelope_sha256=原 canonical 字节独立 SHA-256——手算向量见事件册 UPGRADE）。

### CAS 发布协议手排（staging→fsync→link→目录 fsync→unlink→目录 fsync）

F1 断点状态差集（受控子进程＋外部 IPC 确认屏障后 SIGKILL；随后独立
os.walk/独立读取核对；SQL 引用差=独立 SELECT blob_refs/versions 恒空）：

| 断点 | staging/ | blobs 桶 | 判据 |
|---|---|---|---|
| partial（staging 半写） | 存在，字节少于全量且不等于全量摘要 | 无 | 无头指向半 blob |
| before-file-fsync（fsync #1 前） | 存在，字节=全量、摘要相符 | 无 | 写全未确认落盘不发布 |
| after-publish（link 后） | 存在（与 final 同 inode） | 存在，字节相符 | 目录项未 fsync 即被杀=可复原现场 |
| before-dir-fsync（staging 目录 fsync 前） | 已 unlink | 存在 | 目录 fsync 缺失只可能多孤儿不丢已发布 |
| after-dir-fsync（全部落盘） | 已 unlink | 存在 | 发布完成、无 staging 残留 |

去重/碰撞：同字节重复发布=同一 handle、单文件、不改写（重开比长度+真实
摘要仅去重）；既有对象字节与摘要不符=隔离根（拒读封新写），坏字节原样
保留；被引用缺失=拒开不出默认字节。摘要=对实际字节 hash_evidence_bytes
（测试侧用独立 hashlib 复算）。

### 事务与 WAL 手排

- 连接核实面：foreign_keys=ON（返回 1）、synchronous=FULL（返回 2）、写
  连接 journal_mode=WAL；isolation_level=None 显式 BEGIN/COMMIT/ROLLBACK。
- 读快照：读连接 BEGIN 后首个 SELECT 固定快照；写连接提交推进全局水位
  后，旧读事务重读仍见原值；旧读事务内升级写=SQLITE_BUSY_SNAPSHOT（重新
  开写事务，不伪装竞争）。
- seq 纪律：UPDATE event_clock…RETURNING 分配；回滚后号可再用（提交序列
  无洞）；已提交号不复用；每事件恰一 outbox 行（delivered_at NULL，部分
  索引 WHERE delivered_at IS NULL）。
- 升级/初始化事务：每版本一步 BEGIN IMMEDIATE→逐条语句（禁 executescript）→顶版数据步（v2 全局 1..W 逐条验信封后一次性补摘要并种 D=真实连续 ACK 末号，B3 正常为 0）→自检→账本行+user_version 同事务→COMMIT；kill 后重开只见完整旧版或完整新版；每步升级先经一致备份并逐项核对（错根/同根但旧/半件/链接/不可还原＝保留现场拒升，细则见事件册 UPGRADE），旧根可还原。

## VER（版本与 ETag——W3–W4 生效段：设计族 #6/7/8＋案例/布局族 #11/12/13/15/16）

来源：WP2-B3 设计 §4.3/§5 表 #6–8/§6.2 V 行（ADR-041 决策 2/3）；L0＝
contracts/idempotency_conditional_save.py（If-Match 文法 R3/版本头判定表
R4/409 十字段 §7.3）、event_payloads_domain.py（design_revision_created
九字段）、preimages_design/derived_preimages/canonical_json（前像排除列与
摘要域）。期望一律独立手算/独立 SELECT/独立 hashlib 复算，不调 server 产
品判定、不反算随机值（UUIDv4/token/时间戳只检文法与关系）。

### 手算 canonical 对照（最小发布载荷——空图设计版本）

`edit_bytes`＝请求六字段 canonical JSON（排服务端后赋
design_revision_id/revision/created_at/process_hash/boundary_signature/
schema_version；客户端冻结来源引用与标签原样保留）。最小载荷（
registry_version=municipal-structure-1.0、instances/edges/boundaries/
method_selections 空数组、process_assumptions 空对象）手排 canonical 字节
（键序码点序、无空白、UTF-8 无 BOM/尾换行）：

- `{"boundaries":[],"edges":[],"instances":[],"method_selections":[],"process_assumptions":{},"registry_version":"municipal-structure-1.0"}`
- edit_digest＝对该字节的 SHA-256＝`d1435a699b07955a0a2108138a776b3bb12e9a4804bf815cb3e996e5563446fd`
  （外部 `sha256sum` 对照同值；L0 canonicalize_json 输出逐字节一致）。
- 复用/无变化判定只比 edit_digest（不以 request_fingerprint 或工程摘要替代
  ——键/基线参与指纹；label 等被工程前像排除，两者都吞不掉用户保存）。

CAS 物理地址手排关系（值随机→检文法与关系，不预猜）：整条终稿模型
canonical JSON 键集恰 14 键（boundary_signature/boundaries/created_at/
design_id/design_revision_id/edges/instances/method_selections/
process_assumptions/process_hash/project_id/registry_version/revision/
schema_version，码点序）；`versions.blob_digest＝SHA-256(cas_bytes)`、
`byte_length＝len(cas_bytes)`（独立 hashlib/长度复算）；process_hash 与
boundary_signature 为 64 位小写 hex、终稿内 boundary_signature≠占位
64×`0`。二阶段复核语义：同内容 staged→final 两前像重算必须全等（前像排
除自摘要字段——server 内部不变量，红证＝变异构造占位泄漏）。

boundary_catalog 手排（#6 随版本冻结已验证接口——设计 §3.2）：每次推进
发布同事务登记恰一行 (project_id, signature＝该版 boundary_signature,
interface_digest)——interface_digest＝该版本边界定义列表（按模型 JSON 投
影序）的 canonical JSON 的 SHA-256（空边界＝字节 `[]`，独立 hashlib 可复
算）；同签名不同接口字节＝损坏隔离（StoreIntegrityError），同接口去重跳
过（不新行）。

### ETag 与头手排判定（ADR-041 决策 2）

- token 文法＝`DQUOTE + uuid4().hex + DQUOTE`（34 字符、内部 32 位小写
  hex）；与 version_id 两次独立生成（token 内 hex ≠ version_id 去连字符）；
  versions.token UNIQUE——两版 token 必不同、碰撞不得提交为另一版。
- ETag 头仅：#6 成功响应（必有）、#7 text/plain 变体（该版持久化 token；
  JSON 变体无编辑 ETag）；#8 无编辑 ETag；no-op/重放不另签发（no-op 返同
  tag；同键重放原样回头）。稳定读前版回那一版 tag；历史 text/plain 字节/
  tag 不变（JSON 水位随别项目事件前进——不挂永久版 tag）。
- A→B→A 仍新修订（revision 连续 3、token 新签）；旧 token 不复活（对 v3
  头用 v1 token→409）。

### 条件判定与首发竞争手排（ADR-041 决策 3；#6/11/15 三族同一判定）

| 输入（#6/11/15，目标聚合头状态→请求） | 判定（手排=L0 R4 表，server 不重写） |
|---|---|
| 无头＋缺省 If-Match | publish（首版 revision=1、prior/base ID=null、一个 design_revision_created） |
| 已有头＋缺省 | 422 `save_base_required`（reason=if_match_absent，details={}） |
| 任态 `*`／弱 `W/"x"`／空／非法单标签（`abc`） | 422 `save_base_required`（reason=if_match_any / if_match_malformed；与头无关） |
| 无头＋合法强 token | 422 `save_base_required`（reason=version_head_absent） |
| 合法强 token＝当前基线＋内容不同 | publish（新版本推进头＋一个事件） |
| 合法强 token＝当前基线＋内容相同 | no-op（原 version+原 ETag、零新版本/事件；新键得自己回执） |
| 合法强 token≠当前基线 | 409 `save_base_conflict` 十格：conflict_type=version_head_advanced、expected_base=去 OWS 后请求原值（即使内容恰同也先冲突）、其余八格取当前头 |
| 受理屏障两请求均见零头、不同键，写时已有一方提交 | **真实首发竞争**：输家 409，`expected_base` 为长度 0 字符串 `""`（非 null/引号头/可重发 token），十格从同一已提交获胜头取，retryable=false；恰一版本/事件/outbox。先有头再到的漏头另为 422（非此格） |

十格键集恰 {conflict_type, resource_type, resource_id, expected_base,
current_base, current_version_id, current_content_hash, updated_by,
updated_at, winning_request_id}；事件数/头/SQL 行用独立 SELECT 核对。

### 两表示与读取手排（#7/#8；#12/#13/#16 同一判定——显式 ID 按各端点路径参数）

- 协商：明确首选 text/plain（q 权重更高；q=0 排除）→text；无明确优先/
  通配/同权/缺省→JSON；Accept 多行按原序合并。text 体＝该 revision_id 的
  ASCII UUIDv4（无引号/换行/BOM）、Content-Encoding identity 不压缩。
- 两表示公共头：`Cache-Control: private, no-store, no-transform`；`Vary`
  大小写不敏感并 `Accept` 和 `Origin`（不覆盖原值）。
- #7 JSON＝DesignRevisionDetail{snapshot_seq,design_revision{四字段}}，无
  编辑 ETag，snapshot_seq=读时已提交水位；#8＝DesignRevisionContent
  {snapshot_seq,content}，content=CAS canonical 字节（独立 hashlib 复核
  ＝versions.blob_digest），授权链＝版本→父→项目→权→已提交 ref→CAS，
  拒绝不打开不泄露字节；CAS 被换/缺＝不出字节（500 完整性隔离）。
- 同版本已承诺字节不符＝介质损坏（隔离），不是 content_changed。

### 注册端口与数据包绑定（V::publish_design_revision 同验）

policy 路径/摘要/实际使用字节来自同一已验 manifest 的
files[role=quantity_policies]（data/municipal/manifest.json:4–14；当前登记
`quantity-policies-1.0.0.json`＝sha256
`7c3c7c632f7d90315bcb9dbe8596bcd7cc18902eee38a5a4ac2995825edb8adc`）：
隔离副本中未登记的邻近候选不能顶替（端口只读登记路径、不扫描）；已登记
文件被换字节则不发布（422 `validation_failed`，零版本/头/事件）。数值只
采已解析 policy（pending/缺行/版本不符拒绝）——server 不凭空填 WP3
pending 系数。

### case/layout 两族生效段（W4：#11/12/13/15/16——设计 §4.3/§5/§6.2 V 行）

**三族同一判定**：#11/#15 与 #6 走同一仲裁 UoW（同一条件 SQL/竞争/no-op/
回执路径——ADR-041 决策 3 十格表、ETag 文法与 ABA 表、条件判定表对三族
逐字同一；事件/DTO/受理校验差异面见族表，不另造保存判定）。两族首发竞争
（first_publish_race[case/layout]）同样要求屏障精确放行、一胜一 409、
`expected_base` 恰零长串、恰一版本/事件/outbox；两详情两表示协商与历史
字节/tag 稳定性同 #7/#12/#16 行（text identity＝所请求显式 ID——#12 为
version_id、#16 为独立不可变 revision_id，原 tag 直送配对发布即 no-op）。

**case 族（#11）手排判定**：
- 冻结签名精确查：按项目＋请求 `boundary_signature` 精查 `boundary_catalog`
  （独立 SELECT 核目录行）；未知签名→422 `validation_failed`
  （details.field=boundary_signature，零回执/零版本/零事件——受理校验先于
  回执查找）；跨项目冻结引用（他项目目录签名）→同 422（目录按项目作用
  域）；相同接口可供同项目多案例复用（不偷绑单一设计）。
- 逐方向核完整键/metric/unit：每个已冻结接口定义恰一同 key 绑定、绑定无
  目录外键、values 键集恰等 required_metrics 的 metric_key 集、各值单位与
  指标单位一致；缺方向绑定/单位不符/未知绑定键逐格 422（field=
  influent_bindings[/…]/effluent_bindings[/…]）。
- case_hash＝L0 `build_case_preimage → hash_semantic(case_hash)`（前像排
  自摘要字段——测试以占位 case_hash 构造后独立复算终稿复核）；最小体
  edit_bytes 手排 canonical（七键码点序：boundary_signature/
  discharge_standard{snapshot,status}/effluent_bindings/evaluation_metrics/
  influent_bindings/optimization_objectives/project_constraints；空绑定
  ＋`{"snapshot":null,"status":"not_applicable"}`），edit_digest＝SHA-256。
- CAS 键集恰 14 键（CaseVersion 模型码点序）；versions 行
  boundary_signature＝冻结签名、source_design_version_id/geometry_
  fingerprint 为 NULL；事件 `case_version_created` 九字段（版本序号字段名
  =revision、首版 base_version_id=null、含 case_hash 与 boundary_signature）。

**layout 族（#15）手排判定**：
- 来源 ref 四字段核：`based_on_design_revision`（design_revision_id/
  design_id/revision/process_hash）须与本项目已提交 ProcessDesign 版本行
  逐格全等（条件连接；伪造 ref/跨项目冻结引用→422 validation_failed，
  field=based_on_design_revision）。
- placement 实例归属：placements 键（instance_id）全部属于来源设计版本
  CAS 实例清单（来源 CAS 经授权链核验后重建）；发明实例→422
  （field=placements/<instance_id>）。
- layout_hash＝L0 `build_layout_preimage → hash_semantic(layout_hash)`；
  `geometry_fingerprint` 为冻结入参原样入 CAS 与 versions 列并参与
  layout_hash（不从 GeometryProjection 计算/核实任何空间结果）；CAS 键集
  恰 10 键（SiteLayout 模型码点序）；versions 行 source_design_version_id
  ＝ref.design_revision_id、geometry_fingerprint＝冻结值、boundary_
  signature 为 NULL。
- 响应 ref＝**SiteLayoutRef 三字段正典** `{layout_id, revision, layout_hash}`
  （X-25；不扩 ref 为四字段——#15 响应不含版本 ID）；#16 以独立不可变
  layout revision_id 寻址（客户端在 #3 索引取得；layout_id 跨版本不变、
  不可替代 revision_id——以父 ID 请求→404）；事件
  `site_layout_revision_created` 九字段（首版 base_revision_id=null、含
  layout_hash 与 geometry_fingerprint）。

### F2 版本侧断点差集（I::f2_cut 五参数；#6 首发、父行预置）

| 断点（SQL 语句已到、COMMIT 前） | 重开后独立 SQL 观察 | 原键重发 |
|---|---|---|
| after-version（INSERT INTO versions） | versions/receipts/events/outbox 全零；头零推进 | 可执行（新 ID/token；恰一套版本/回执/事件） |
| after-head（UPDATE aggregates） | 同上＋无半行头 | 同上 |
| after-seq（UPDATE event_clock） | 同上（seq 未提交可再用） | 同上 |
| after-event（INSERT INTO events） | 同上 | 同上 |
| after-outbox（INSERT INTO outbox） | 同上（最多 CAS 孤儿） | 同上 |

## ID/WIRE（幂等与原始线——W2 生效段）

来源：WP2-B3 设计 §4.1/§4.2/§6.2（ADR-041）；L0＝contracts/
request_fingerprint.py（§6.3～§6.4 七键前像）、idempotency_conditional_save.py
（§5.2/§6.1/§6.2）、canonical_json.py（严格解析）。事件目录摘录：本批八操作
（#1/4/9/14 建身份）**零版本事件**（空壳不创新事件，§3.4）、九 GET 不发命令
回执；事件/outbox/seq 纪律沿用 SQL/CAS 生效段，W2 不新增事件类型。

### H21 前像独立向量（手算 canonical bytes＋外部 sha256sum 前像）

独立输入（原文逐字节）：`POST /api/v2/projects?flag=`，头
`Content-Type: application/json`、`Idempotency-Key:
0f0e0d0c-0b0a-4999-8877-665544332211`，auth_subject=`hand-vector-subject`，
body 原文 `{"label_zh":"地表水厂"}`（UTF-8 无 BOM）。手算判定链：

- body 原文 sha256sum（外部 `sha256sum` 对照）＝
  `7870b6d7ffa8c6281ad1a4235264b68257aa75cdec753f8d00c3205c239023a4`——即
  前像 `body_digest`（声明 JSON→严格解析→canonical 字节摘要，canonical 化
  不改此形）。
- 前像 canonical bytes（键序码点序、无空白，仅前像层加域
  `waterprint/request_fingerprint\0`，不在 canonical bytes 本身）＝
  `{"auth_subject":"hand-vector-subject","body_digest":"7870b6d7…23a4","headers":{"content-type":"application/json","idempotency-key":"0f0e0d0c-0b0a-4999-8877-665544332211"},"method":"POST","path":"/api/v2/projects","query":{"flag":""},"schema_version":"request_preimage/v1"}`
- 域摘要＝`request_fingerprint\0` ＋ 上行 bytes 的 SHA-256＝
  `ad61b57d9066d210d8cfda7b484eb6e66f3d45c1444fcaf124fbdfcc6b5970f9`。
- 参与头仅白名单三头（Authorization/X-Request-ID/时间类不进前像）；
  `?flag=` 是有值为空（`query.flag=""`）；字面 `+` 不转空格、同名保序。

### 原始线手排判定（H1/H2——raw HTTP 输入）

| 输入（挂载操作实发） | 判定 |
|---|---|
| 同名头两行，即使同值 | 白名单三头（content-type/idempotency-key/if-match）：POST＝400 `malformed_request`、GET＝422 `validation_failed`；Authorization 歧义恒＝401 `authentication_required`（读写均然——不取「碰巧有效」的一个，2026-12-12 验收返工 R1 归一） |
| 单行 `If-Match: "a", "b"`/弱/星/空 | 由 L0 判 422（opaque-tag 内逗号不是重复行）；W2 无 If-Match 消费操作——重复行仍按上行走线拒绝 |
| 无 Authorization/非 Bearer/不可解析凭据 | 401 `authentication_required`（读写均然；回环空 token 可启动但不可匿名执行） |
| POST query `?flag`（无等号）/空段/坏转义 | 400 `malformed_request`（L0 query 规范化拒绝；不经 parse_qs） |
| POST query `?flag=` | 合法有值为空——进指纹；`?a=b+c` 与 `?a=b%20c` 指纹不同（`+` 不转空格）；`?k=1&k=2` 与 `?k=2&k=1` 指纹不同（同名保序） |
| GET query 声明参数单值歧义（cursor/limit 重复） | 422 `validation_failed`（按字段指明；不取其一）；无歧义的无关参数不解释 |
| POST 正文重复键/坏 UTF-8/超原始字节累计限 | 422 `canonical_duplicate_key` / 422 `canonical_malformed_json` / 400 `malformed_request`（读流累计限制，有无 Content-Length 都验；不先无限缓冲） |
| POST 缺/非 JSON content-type、不支持的 Content-Encoding | 400 `malformed_request`（声明 JSON 面路由） |

### F2 断点差集（提交边界；受控子进程＋外部确认屏障＋SIGKILL）

| 断点 | 重开后独立 SQL 观察 | 原键重发 |
|---|---|---|
| after-receipt（回执 INSERT 已到、COMMIT 前） | receipts/projects/insert_clock 全零（最多孤儿）；无事件 | 原键可执行（得新 ID） |
| before-commit（COMMIT 语句已到、执行前） | 同上——提交边界证明 | 原键可执行 |
| after-commit-before-response（响应 start 已到） | receipts=1、projects=1、insert_clock=1；响应丢失但持久 | 同键重放：同 ID/同体/`Idempotency-Replayed: true`，计数不增 |

判定次序（§4.2.3）：回执四元组（actor/operation/project_scope/key）精查先于
If-Match；先 replay/conflict 再版本判定；未受理的鉴权/framing/Schema/键格式
拒绝不建回执；确定性终局拒绝（W2 无）同提交保存自己的错误回执。

## PAGE（稳定集合分页——W2 生效段）

来源：WP2-B3 设计 §5.2；数字真源＝入库声明 limit 1/100/1000（缺省 100）。
固定序 `created_at ASC, id ASC`（二进制 ID 序）；首屏同快照读上界
B=insert_clock（不是事件水位）；续页 `born_ord<=B AND (created_at,id)>(last)`，
`LIMIT limit+1`、末页 `next_cursor:null`、无 OFFSET。

手排行（同 timestamp 不同 ID——直接构造 projects 行，born_ord 递增）：

| created_at | id 尾段 | born_ord | 期望序 |
|---|---|---|---|
| `2026-12-12T00:00:00.000000Z` | `…aaaa` | 1 | 先（ID 小者） |
| `2026-12-12T00:00:00.000000Z` | `…ffff` | 2 | 后 |

判定手排：同 timestamp 按 ID 升序；`updated_at` 变化不重排（排序键只有
created_at/id）；首屏后**迟到插入**（born_ord>B，含倒钟 created_at 更小或
ID 更小）不得挤入任何续页，新首屏才可见；撤权（actor_acl_epoch 推进）后旧
cursor 拒（422 `validation_failed`），权限每页重验。

游标手排判定（不透明有版本）：负载＝`root_id,actor,scope,operation,filters,
sort,upper_ord,last_at,last_id,acl_epoch` 确定性 canonical JSON＋HMAC-SHA256
（base64url 规范编码，`payload.mac` 两段）；伪造/截断/跨根/跨主体/跨项目/
跨端点/过滤不符/旧授权代次/排序不符/首屏边界不符→422 `validation_failed`；
MAC 常时比较；密钥＝独立运行签名材料，只落 validated.municipal_state_dir
（首次签发前重验父链无链接、不与存储/旧基点重叠、属主权限合格、原子排他
创建；不安全→503 `storage_unavailable` 不发 cursor；反射/启动/未授权读取
不建签名文件；store 中无密钥）。索引按 §5.2 末段：#2 全局序 seek＋EXISTS
精确 ACL；EXPLAIN QUERY PLAN 须带索引 seek、无大 OFFSET、无无谓临时排序。

## PAR3（§5 已批准 16 操作切片——迁址指针）

完整迁至 docs/norms/municipal-events.md PAR3（2026-12-13 W2，§2.2 指针规
则）；原处不再登记。

B2 历史样本与仍然有效的登记、装配规则见 [装配规范](municipal-assembly.md#生效规则与历史样本)。
