# ADR-029：新领域模型与存储（五主对象/不可变版本/Run/SQLite+CAS）

- 状态：**已接受（WP1 契约批，2026-12-08）**——本件定新主干领域模型与存储契约；
  存储运行时（SQLite/CAS/Repository/UoW）归 WP2 实现验收，不因本件写为已实现。
  替代关系：supersedes ADR-004、ADR-018（同批状态切换见两件；替代口径见下
  「替代范围」）。
- 落仓来源：WP0 实现批草案＋WP1 细化规划回填定稿（2026-12-08 落仓）。
- 引用约定（工作区过程区文档不在本仓，一律指针引用、正文不复制进本仓）：
  `规划 §x.y`＝工作区 `preliminary-design.md` §x.y（全局规划）；`边界`＝wp0
  `schema-boundaries.md`；`词典`＝wp0 `domain-glossary.md`；`矩阵`＝wp0
  `adr-replacement-matrix.md`；`台账`＝wp0 `retirement-ledger.md`；WP1 契约
  细化＝wp1/ 下 `domain-schemas.md`、`state-machines.md`、
  `events-errors-idempotency.md`、`evaluation-verification-artifact-schemas.md`、
  `hashing.md`、`routing-and-draft-store.md`、`registry-boundary.md`、
  `api-contract.md`（§ 号即各文件内部章节号）；主仓 ADR＝本目录 `docs/adr/`。

## 背景

- 用户已锁定：旧项目和历史结果均为测试数据，不采纳、不迁移；新 Schema、API、
  项目格式可干净重设计，不建设旧 API、旧 URL、旧项目文件兼容门面（规划 §1.7）。
- 落仓时点旧面现状：项目文件为单文件双态结构（design/view/metadata 三段）加
  format_version 迁移链，可复算依据是 design_hash + engine_version + data_version
  三元组（ADR-004，现已由本件替代）；多工况对比以"最近 done calc 任务结果"为
  比对数据源（ADR-018 决策 D3/D5，现已由本件替代）。
- 规划点名要求处理 ADR-004 的旧项目双态/迁移链与新不可变版本、SQLite/CAS 的
  替代关系，以及 ADR-018 的"最近完成结果"比较入口与显式 Run/Result、
  ResultSourceSet 来源的替代关系（规划 §11.2；矩阵 §2）。

## 替代范围（superseded＝新语义整件替代，不等于旧代码已删除或旧端点已停服）

- 对 ADR-004：新主干不采用旧项目三段双态、format_version 迁移链与
  "content_hash + 可复算三元组"失效判定语义，由本件五主对象、不可变版本、Run
  承接（存储运行时归 WP2）；统一序列化与哈希由 ADR-030 承接。旧项目不迁移、
  不建设兼容门面。**整件替代指新语义整件替代，不撤销旧面存续安排**：旧项目
  文件存储按台账 §2.1"项目文件存储（底层）"存续至 WP7 满足退役三要件并获
  批准，不因本件落仓写成已停用或已删除；旧确定性序列化只服务旧 `.wp.json` 面，
  不进入新 canonicalizer。
- 对 ADR-018：新主干禁止以"最近完成结果/最近 done calc 结果"为比较来源，改用
  显式 Run/Result 与 ResultSourceSet（契约面见 domain-schemas §9、hashing §8）；
  多工况比较能力在 WP4 以显式来源复验。旧 D3 pinned_hash 与 D5 compare 聚合
  端点只在旧比较链中继续服务，按台账 §2.1 对应端点组与 §2.2 工况入口在
  WP3/WP4 满足退役三要件并获批准后退役；不得把旧入口作为新 API 的来源实现。
  ADR-018 的 2+k 工况族不属本件替代范围，由 ADR-007→ADR-032 承接。

## 决策（已决项）

| # | 决策 | 理由（来源） |
|---|------|------|
| 1 | 五类用户可寻址主对象：Project（项目工作空间及设计、案例、布局、Run、AI 会话和交付索引）、ProcessDesign（一项工艺设计的稳定身份，下挂多个 DesignRevision）、Case（一组进水边界、出水目标和评价意图的稳定身份，可复用于边界签名匹配的不同工艺）、Run（一次可复算执行，统一 calculate/explore/spatial/export）、SiteLayout（独立版本化的总平面、标高、管段和空间输入） | 规划 §4.1；词典 §1；逐字段以 domain-schemas §3～§11 为准 |
| 2 | 不引入多用户协作语义 | 规划 §1.12、§4.1 |
| 3 | 不可变记录与值对象：DesignRevision/CaseVersion/ConditionPlan/Result 不可变；Draft 为可变编辑工作副本；ViewState 不参与工程哈希；不存在隐式 latest 结果槽。不可变实现契约（容器字段递归冻结、顶层/嵌套修改拒绝）以 domain-schemas §12 为准 | 规划 §4.2；词典 §2；边界 §1.1/§1.2 |
| 4 | Run 创建时冻结 DesignRevision、CaseVersion、ConditionPlan 和依赖版本完整快照；worker 只读提交时冻结的来源 | 规划 §4.3.4、§4.7；边界 §4 |
| 5 | CaseVersion 仅在边界签名兼容时复用，不匹配必须明确拒绝，不按名称猜测（boundary_signature 契约以 domain-schemas §6 为准） | 规划 §4.3.5 |
| 6 | 全链分离 unit_type 与 instance_id：registry 按类型查版本；图边、结果、警告、工况、计算迹、SiteLayout、图纸和 IFC 按实例定位 | 规划 §4.3.6；边界 §1.3；registry-boundary §5 |
| 7 | 存储物理模型：项目经 project_id 形成逻辑工作区；SQLite 管当前状态、版本头、事务、审批、事件和索引；CAS（blobs/sha256）管不可变输入、完整结果和交付文件；不采用每项目一套独立文件系统，不引入 ORM、事件溯源框架、PostgreSQL 或 Redis | 规划 §7.1；边界 §2 |
| 8 | 数据格式归属：DesignRevision/CaseVersion/SiteLayout/Run 快照与 CalculateResult/SpatialResult 为规范化 UTF-8 JSON 入 CAS；ExploreResult/CandidateEvaluation 为 SQLite 查询摘要 + 确定性 JSON 分片；Run 状态/版本头/幂等/候选索引与 AI 会话/Turn/审批/事件/outbox 入 SQLite；ArtifactDescriptor 入 SQLite、文件本体入 CAS；浏览器 IndexedDB 仅草稿恢复副本，不是工程真源 | 规划 §7.2；边界 §2 |
| 9 | .wpkg 为 ZIP + manifest 的新 Schema 归档/交换格式，可包含 designs/cases/layouts/runs/results/artifacts；不是运行数据库，也不是旧数据迁移器 | 规划 §7.2；边界 §2 |
| 10 | 存储技术边界：Python sqlite3、显式 SQL migration、窄 Repository（Project/Run/Candidate/Artifact/Ai/Event/BlobStore/UnitOfWork）与 UnitOfWork 事务边界 | 规划 §7.3；边界 §2；词典 §11 |
| 11 | spatial/export 通过 ResultSourceSet 显式引用既有来源，禁止隐式 latest、自引用或来源环 | 规划 §4.4/§4.7/§11.3-3 |
| 12 | 新版本发布顺序：先 CAS 发布，再单事务插版本、条件更新版本头、追加事件（版本头条件更新=乐观并发） | 规划 §7.3.1；边界 §4 |
| 13 | 旧项目不迁移；不建设旧 API、旧 URL、旧项目格式兼容门面 | 规划 §1.7、§11.3-2、§11.2 |

## 待定项处置（WP1 回填定稿；过程区正文不复制，写指针＋一句结论）

| # | 草案待定项 | 处置 |
|---|---|---|
| 1 | Draft 恢复点与正式 DesignRevision/CaseVersion 创建粒度 | **已关闭**：Draft＝纯前端本地双队列编辑副本，恢复点与创建粒度已定（routing-and-draft-store §3；字段以 domain-schemas §10 为准） |
| 2 | Run/AiTurn/Approval/Artifact 状态机、迁移、取消/重启/失败与事件目录 | **已关闭（契约面）**：以 state-machines（含取消 §2、重启对账 §3）＋events-errors-idempotency（事件类型全目录 §2、统一错误信封 §5、幂等键 §6）为准；Artifact 字段以 evaluation-verification-artifact-schemas 为准。WP2/WP7 是实现验收而非另造语义 |
| 3 | 五主对象/不可变记录/值对象逐字段 Schema 与 JSON 往返契约 | **已关闭**：以 domain-schemas §3～§12 为准；往返证据＝镜像测试在档（core/tests/contracts/）；不可变深冻结与 JsonValue 受限值域执法已随 S6-R 整改落地（C-20 记录） |
| 4 | ResultSourceSet 防环与内容摘要算法 | **已关闭**：以 hashing §8 为准；防环与语义向量（H14～H29 等）在档 core/tests/contracts/vectors/；来源记录跨 kind 一致性与布局/工况/选项一致性核验已随 S6-R 补齐（C-20/R2 复验记录） |
| 5 | queued 取消、重启残留归类与对账规则 | **契约已写定**（state-machines §2/§3、events-errors-idempotency §6）；WP2 按 TV6 做实现验收——TV6 未验前不宣称重启/对账可靠性已证实 |
| 6 | 新主干用例编排是否复用 core.flows 用例流共享层（ADR-022） | **pending/WP3**：本波不关闭，不得写成已复用或已弃用（矩阵 §2 ADR-022 行 pending_ruling） |

## 实现锚点（现状事实）

- WP1 契约基座——契约模块：`core/waterprint/contracts/`——领域 Schema
  （design_schema / case_schema / draft_schema / condition_plan / run_schema /
  site_layout / spatial_schema / result 等）、事件载荷族（event_payloads_
  domain/system/ai/artifact + event_envelope）、状态机（lifecycle_state_
  machines / run_state_machine）、来源集与前像指纹（source_set /
  derived_preimages / preimages_context / preimages_design /
  result_fingerprints / run_fingerprint）、canonical 与错误目录
  （canonical_json / engineering_quantity / quantity_units / error_catalog /
  schema_common）；镜像测试与公开向量：`core/tests/contracts/`（含
  `vectors/` 公开向量集）。
- WP2 存储运行时位于 `server/waterprint_server/services/`。`municipal_runtime`
  管理运行根独占和启停；`municipal_migration` 核对 001_root、002_versions、
  003_event_checkpoint 的账本和升级前副本。`municipal_blob` 负责 CAS 不可覆盖
  发布，`municipal_uow` 管理读快照、单写许可和根级写入准入。三族版本通过
  `municipal_revision_data`、`municipal_versions`、`municipal_publish` 和
  `municipal_version_families` 发布，原命令回执由 `municipal_receipts` 保存。
- `municipal_events` 在业务事务内分配 seq 并写入事件、证据和 outbox；
  `municipal_outbox`、`municipal_subscriptions`、`municipal_replay` 分别承担
  分发确认、实时订阅和持久补读。内部 `municipal_checkpoint` 的保留、封存和
  故障语义见 [ADR-036](ADR-036-durable-events-and-sse.md)。对外路由仍由
  `api-contracts/municipal-implemented.toml` 驱动四向核对，不开放轮转接口。
- 以上为实现位置，不修订本件决策表。内部验证独立副本不等于完成整根灾备；
  未验边界仍包括 TV2 的批准负载验证、组合写与租约、运营备份及整根恢复演练。
  当前部署限制见[存储与运行边界](../municipal-storage.md)。

## 后果

- 同批切换纪律已履行：ADR-004、ADR-018 同批标记 superseded 并指向本件；
  活文档（architecture.md）双时态同步。旧面退役仍按台账三要件逐波办理，
  不因本件提前（台账 §1）。
- 不保留兼容门面、不迁移旧项目：新主干无旧 API/URL/项目格式兼容层
  （规划 §1.7、§11.3-2）。
- 下游影响：WP2 依本契约实现 SQLite migration、CAS、Repository/UoW、租约、
  outbox/SSE 与备份恢复（规划 §12 WP2）；WP4 退出门复验"多工况和候选比较
  投影显式绑定 Run/Result，不读取最近完成结果"（规划 §12 WP4）。
- 回退方式：WP1 下游未接入时可整组回退；已有消费者后按契约变更集回退，
  不保留双契约（规划 §12 WP1 阻塞/回退）。
- 验证依赖：TV1（canonical JSON 跨进程稳定复现）已在 WP1 验收（公开向量在档，
  见 ADR-030）；TV2（SQLite/CAS 批准负载下分页、恢复、一致）归 WP2 初验、
  WP4 大候选复验（规划 §11.4；矩阵 §1）。
