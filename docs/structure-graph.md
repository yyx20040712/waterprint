# 结构图谱（模块依赖 · 端到端调用链 · 业务单元映射）

> **手维护文档**（2026-12-11 宪法收敛批起）：机器执法＝core/server/agent
> 三 pyproject 各自的 import-linter 契约（CI 三处实跑）；import-linter
> 不消费本图谱，本文件与契约、真实 import 的一致性由审查核对。
> 本文件回答三层关系：**§1 谁允许依赖谁**、**§2 一次业务动作依次
> 经过哪些文件**、**§3 32 个单元包的业务身份**。
>
> 规则（AGENTS.md「代码组织」「工作流」）：改依赖先改本图谱并同批
> 同步 pyproject 契约；实现期真实 import 应落在 §1 声明边范围内，
> 子集关系由审查核对；新单元先登记 §3 与 file-contracts.md §3，再建目录。

## 1. 模块依赖图

### 1a. 节点表

> 节点表为历史生成快照（ADR-017 机制已随宪法收敛批退役）；改分层
> 契约时同批手工同步本表与 §1c 声明块。

<!-- STRUCT-NODES:BEGIN（节点表——手维护，随分层契约变更同批同步） -->
| 节点 | 层 | 对应路径 |
|------|----|----------|
| `webapp` | L6 | `webapp/src` |
| `waterprint_agent` | L6 | `agent/waterprint_agent` |
| `waterprint_desktop` | L6 | `desktop/waterprint_desktop` |
| `waterprint_server.main` | L5.main | `server/waterprint_server/main.py` |
| `waterprint_server.municipal` | L5.main | `server/waterprint_server/municipal.py` |
| `waterprint_server.municipal_assembly` | L5.assembly | `server/waterprint_server/municipal_assembly.py` |
| `waterprint_server.routers` | L5.routers | `server/waterprint_server/routers` |
| `waterprint_server.services` | L5.services | `server/waterprint_server/services` |
| `waterprint_server.jobs` | L5.jobs | `server/waterprint_server/jobs` |
| `waterprint_server.settings` | L5.settings | `server/waterprint_server/settings.py` |
| `waterprint.cli` | L4.cli | `core/waterprint/cli.py` |
| `waterprint.flows` | L4.flows | `core/waterprint/flows` |
| `waterprint.report` | L4.report | `core/waterprint/report` |
| `waterprint.app` | L4.app | `core/waterprint/app.py` |
| `waterprint.app_enumeration` | L4.app | `core/waterprint/app_enumeration.py` |
| `waterprint.app_export` | L4.app | `core/waterprint/app_export.py` |
| `waterprint.app_export_options` | L4.app | `core/waterprint/app_export_options.py` |
| `waterprint.app_enumeration_gates` | L4.app | `core/waterprint/app_enumeration_gates.py` |
| `waterprint.project` | L4.project-trace | `core/waterprint/project` |
| `waterprint.trace` | L4.project-trace | `core/waterprint/trace` |
| `waterprint.graph` | L3 | `core/waterprint/graph` |
| `waterprint.solution` | L3 | `core/waterprint/solution` |
| `waterprint.elevation` | L3 | `core/waterprint/elevation` |
| `waterprint.cost` | L3 | `core/waterprint/cost` |
| `waterprint.drafting` | L3 | `core/waterprint/drafting` |
| `waterprint.geometry` | L3 | `core/waterprint/geometry` |
| `waterprint.ifc_export` | L3 | `core/waterprint/ifc_export` |
| `waterprint.network` | L3 | `core/waterprint/network` |
| `waterprint.units_lib` | L2 | `core/waterprint/units_lib` |
| `waterprint.registry` | L1 | `core/waterprint/registry` |
| `waterprint.contracts` | L0 | `core/waterprint/contracts` |
| `data` | DATA | `data` |
| `api-contracts` | CONTRACT | `api-contracts` |
<!-- STRUCT-NODES:END -->

> 层序（自上而下）：L6（webapp / waterprint_agent / waterprint_desktop
> ——内核的三种客户端：浏览器、本地 chat CLI（ADR-027 起仅本地对话）、
> pywebview 桌面壳（b7/ADR-028——三角色装配，经 server 工厂内嵌引擎））→ L5.main → L5.assembly（municipal_assembly）→ L5.routers → L5.services →
> L5.jobs → L5.settings → L4.cli → L4.flows（CLI 与 agent 共享用例流层，
> ADR-022）→ L4.report（设计说明书管线消费位——B6 计算说明批 2026-10-09
> 自 agent 移植 core：依赖=app 正门+contracts+registry 只读，server 服务与
> agent 工具两侧消费）→ L4.app（app 与 app_enumeration 同层伴生，SERVER
> D1 2026-08-26——app 再导出保持 server 单入口，方向单一 app→
> app_enumeration 防环）→ L4.project-trace → L3 → L2 → L1 → L0 →
> DATA → CONTRACT。依赖边只许沿层序向下（§1b 边表为声明面；真实
> import 为其子集由审查核对；同层伴生边不入 §1b 边表——见下方注记）。
>
> `core/waterprint/ifc_export/` 于 L5c（2026-09-03）启动并登记本表
> （IfcOpenShell LGPL 评估有条件启动，C1~C6 已并入实装批 DoD——
> 见其 README；评估不通过则删除本行与目录，降级 glTF+DXF）。

### 1b. 依赖边表（声明允许的依赖；未声明的 import 违反分层纪律——由审查核对）

| from | to | 关系 |
|------|----|------|
| `waterprint_agent` | `waterprint.flows` | chat 工具经 flows 用例流正门（ADR-020/022——AI1 集成批） |
| `waterprint_agent` | `waterprint.report` | chat 工具 #21 说明书管线消费（B6 起 report 居 core——import 路径改指，API 面零变化） |
| `waterprint_agent` | `waterprint.app` | 知识/项目工具经内核正门（discover_units/load_project 再导出面） |
| `waterprint_agent` | `waterprint.contracts` | 结果/诊断 schema 类型面（serialize/deserialize） |
| `waterprint_agent` | `waterprint_server.services` | 进程内复用服务层（零 web 框架实证——沿承原 ADR-021 D2 装配，见 ADR-027） |
| `waterprint_agent` | `waterprint_server.settings` | 私有 Settings 绝对路径装配（cwd 钉死） |
| `waterprint_agent` | `waterprint_server.jobs` | 私有 Manager 装配填充（不提交任务——沿承原 ADR-021 D2，见 ADR-027） |
| `webapp` | `api-contracts` | orval 自 OpenAPI 生成 TS 客户端（类型单源，禁手写） |
| `waterprint_desktop` | `waterprint_server.main` | 桌面壳引擎装配消费应用工厂 create_app+UI 静态面同源挂载（联机第七批 b7 2026-11-19，ADR-028——standalone/server 角色内嵌引擎） |
| `waterprint_desktop` | `waterprint_server.settings` | 桌面壳角色化 Settings 覆写装配（host/port/api_token/projects·exports·data 基点——绑定面=角色派生单源，token 沿 WATERPRINT_API_TOKEN 通道；b7/ADR-028） |
| `waterprint_server.main` | `waterprint_server.routers` | 应用工厂挂载路由 |
| `waterprint_server.main` | `waterprint_server.services` | 依赖注入装配服务 |
| `waterprint_server.main` | `waterprint_server.jobs` | 生命周期内创建/销毁进程池 |
| `waterprint_server.main` | `waterprint_server.settings` | 读取配置装配应用 |
| `waterprint_server.main` | `api-contracts` | 启动契约自检并导出 OpenAPI（M2 起） |
| `waterprint_server.municipal` | `waterprint_server.municipal_assembly` | 工厂编排 D/I/C/A 四向核对：消费拆件的解析与核对原语（contract_index/inventory_ids/provider_index/verify_mounts 显式入参——WP2-B3 W0 拆件 2026-12-12） |
| `waterprint_server.municipal` | `waterprint_server.settings` | 已验证配置（工厂边界取字段数据用同一 Settings 模型重验——B2 W2 2026-12-11） |
| `waterprint_server.municipal` | `waterprint_server.services` | 读取 `openapi_catalog_common` 版本常量，以重验后的配置构造 `MunicipalRuntime`，只在 lifespan 打开存储并启动投递任务 |
| `waterprint_server.municipal` | `waterprint_server.routers` | `municipal_protocol.install_error_handlers` 注册异常翻译；静态提供方 `project_router`、`version_router`、`event_router` 按清单核对，每个路由器完整挂载一次 |
| `waterprint_server.municipal` | `api-contracts` | 运行清单 municipal-implemented.toml＋唯一契约 openapi.json（装配前各读一次的文件依赖，路径定位在工厂、读件在拆件——B2 W2 2026-12-11） |
| `waterprint_server.municipal_assembly` | `waterprint_server.services` | 只读 openapi_catalog_common 前缀常量（V2_PATH_PREFIX——D 索引解析；WP2-B3 W0 2026-12-12） |
| `waterprint_server.main` | `waterprint.app` | 模块级内核引用（core 再导出面/领域异常）——ENG2 B3 补登；批6g 2026-09-26 import 现场迁 main_lib 伴生件（R2 异常映射域拆件——边属 main 节点伴生面不变） |
| `waterprint_server.main` | `waterprint.contracts` | InvalidUnitConfig 异常映射（R2 唯一翻译处）——ENG2 B3 补登；批6g 2026-09-26 import 现场迁 main_lib 伴生件（R2 异常映射域拆件——边属 main 节点伴生面不变） |
| `waterprint_server.routers` | `waterprint_server.services` | 薄协议转换，只调服务（禁业务逻辑） |
| `waterprint_server.routers` | `waterprint.contracts` | projects 导入面 parse_project 校验——ENG2 B3 补登 |
| `waterprint_server.routers` | `waterprint_server.settings` | events 开流分量校验 validate_component——AUDIT2 FIX1 I-2 补登 2026-08-30 |
| `waterprint_server.services` | `waterprint_server.jobs` | 计算用例向任务管理器提交 |
| `waterprint_server.services` | `waterprint_server.settings` | 输出目录与上限等配置 |
| `waterprint_server.services` | `waterprint.app` | 进程内调用内核 L4（非 RPC，零胶水） |
| `waterprint_server.services` | `waterprint.contracts` | 项目/结果 schema 类型面（序列化边界）——ENG2 B3 补登 |
| `waterprint_server.services` | `waterprint.elevation` | 高程纵断用例直取（FE7 D1——build_profile/evaluate_pumping/head_losses 不在 app.py 再导出面；FE7 总控裁决 2026-08-29 补登） |
| `waterprint_server.services` | `waterprint.cost` | 概算用例直取（FE8 D1——takeoff/estimate/prices/indicators 四模块不在 app.py 再导出面；FE8 D9 预登记 2026-08-29） |
| `waterprint_server.services` | `waterprint.geometry` | 间距校核用例直取（L4b 2026-09-03——core geometry/spacing spacing_report 裁判不在 app.py 再导出面；总控预裁 6 装配器补登） |
| `waterprint_server.services` | `waterprint.report` | 计算说明书报告服务消费 report 包正门（B6 计算说明批 2026-10-09——build_report_ast/render_markdown/verify_report 装配链；跨包正门 25 名单入口，registry 经包内间接消费零直连） |
| `waterprint_server.jobs` | `waterprint.app` | worker 进程执行内核用例（序列化边界；P2 次批出水标准装载经 app 再导出单入口——ADR-012 D6，jobs→registry 直连被 UF-33 契约拒 CI 实证） |
| `waterprint_server.jobs` | `waterprint.flows` | export 渲染分流件消费 flows 用例流（jobs/export_render._render_artifact：audit→audit_render_flow——exp-audit-20260930 audit 501 收口批；flows 不在 server UF-33 forbidden 面，cli 先例） |
| `waterprint_server.jobs` | `waterprint.contracts` | worker 契约类型（结果序列化/RunEnv/工况/诊断序列化——P2 次批 trust 扩）——ENG2 B3 补登 |
| `waterprint_server.jobs` | `waterprint_server.settings` | 池大小/队列等配置 |
| `waterprint.cli` | `waterprint.flows` | CLI 壳经 flows 用例流编排（ADR-022 两壳分工——AI1 集成批） |
| `waterprint.flows` | `waterprint.app` | 用例流只经内核正门（ADR-022 D1） |
| `waterprint.report` | `waterprint.app` | 说明书 AST 装配经内核正门（discover_units manifest 面——B6 移植自 agent，依赖现实：web 阅读面需 server 供 md，agent→server 单向禁路使 report 必居 core） |
| `waterprint.report` | `waterprint.contracts` | ProjectFile/PlantResult/DiagnosticsReport 类型面（说明书装配输入——B6 随迁） |
| `waterprint.report` | `waterprint.registry` | 公式溯源附录/双打印机经 by_id 只读取 spec（B6 计算说明批） |
| `waterprint.flows` | `waterprint.contracts` | RunEnv/条件集/结果序列化类型面（ADR-022） |
| `waterprint.flows` | `waterprint.trace` | audit 渲染包装例外通道（trace.audit 直调——ADR-020 D2 正门）；est-20261001 起 estimate 渲染流同通道消费 trace.estimate_sheet（xlsx 直写渲染件）与经其间接消费 xlsx_save 共享件 |
| `waterprint.flows` | `waterprint.cost` | 概算流直取 cost 四模块链（estimate_summary_flow——ADR-022 D2） |
| `waterprint.cli` | `waterprint.graph` | 退出码映射的执行期领域异常族（LoopDivergence 等——AI1 T5 回填补登） |
| `waterprint_server.services` | `waterprint.flows` | apply 参数守护转调 params_guard（守护真源收敛 flows——ADR-022 D2） |
| `waterprint.cli` | `waterprint.app` | 命令编排调用用例（经唯一装配点） |
| `waterprint.cli` | `waterprint.contracts` | 参数与项目 schema 校验 |
| `waterprint.cli` | `waterprint.drafting` | export 命令出图（经 flows.export_flow→app_export 间接抵达，类型面直连） |
| `waterprint.cli` | `waterprint.network` | 管网子工具命令 |
| `waterprint.cli` | `waterprint.registry` | network 命令系数装载异常映射（同 app 装载语义）——NET2 补登 |
| `waterprint.cli` | `waterprint.trace` | audit 异常族两枚直连（渲染经 flows.audit_render_flow）——M4a 补登、AI1 改道 |
| `waterprint.cli` | `waterprint.units_lib` | export audit 渲染前公式注册表装载（discover_units——app.assemble 同款；冷进程消费面）——M4a 修复轮补登 |
| `waterprint.app` | `waterprint.units_lib` | 唯一装配点：单元发现/实例化/注入 |
| `waterprint.app` | `waterprint.graph` | 图执行编排 |
| `waterprint.app` | `waterprint.solution` | 方案枚举用例 |
| `waterprint.app` | `waterprint.elevation` | 高程用例（消费实现在 app_export.py 纵断装配与 server services；app.py 为门面） |
| `waterprint.app_enumeration_gates` | `waterprint.solution` | 枚举用例正门族：过滤/排序/诊断/联合枚举消费（批5 拆件自 app——语义随迁） |
| `waterprint.app_enumeration_gates` | `waterprint.graph` | 枚举正门全厂基线执行（execute_graph——批5 随 run_enumeration 迁入） |
| `waterprint.app_enumeration_gates` | `waterprint.contracts` | ProjectFile/ConditionSet/RunEnv 类型面（批5 随迁） |
| `waterprint.app` | `waterprint.cost` | 概算用例 |
| `waterprint.app` | `waterprint.drafting` | 出图用例 |
| `waterprint.app` | `waterprint.geometry` | 三维场景用例 |
| `waterprint.app` | `waterprint.project` | 项目装载与确定性序列化 |
| `waterprint.app` | `waterprint.trace` | 计算迹收集与导出 |
| `waterprint.app` | `waterprint.registry` | 假设/公式/系数装载 |
| `waterprint.app` | `waterprint.contracts` | 契约类型 |
| `waterprint.app_enumeration` | `waterprint.contracts` | 枚举用例契约类型——ENG2 B3 补登；PROFILE3 export 族拆出后剩枚举面（出图契约边随迁 app_export） |
| `waterprint.app_export_options` | `waterprint.drafting` | SCALE_DENOM_MAX 比例域上限常量（批6j 拆件随迁——解析器域值上限） |
| `waterprint.app_export` | `waterprint.contracts` | 产物导出契约类型（PROFILE3 拆分自 app_enumeration——行为零变更纯搬迁） |
| `waterprint.app_export` | `waterprint.drafting` | 单元三视图+总图+纵断 DXF/目录装配——PROFILE3 拆分（PROFILE2 接线面随迁） |
| `waterprint.app_export` | `waterprint.elevation` | build_profile/evaluate_pumping/head_losses 纵断装配——PROFILE3 拆分（PROFILE2 接线面随迁） |
| `waterprint.app_export` | `waterprint.geometry` | ifc 分支场景图组装——PROFILE3 拆分（SC1 边随迁） |
| `waterprint.app_export` | `waterprint.ifc_export` | BIM 模型构造正门——PROFILE3 拆分（SC1 边随迁） |
| `waterprint.app_export` | `waterprint.trace` | calcbook/audit 渲染正门——PROFILE3 拆分（calcbook 边随迁） |
| `waterprint.app_export` | `waterprint.registry` | DEFAULT_ASSUMPTIONS 假设视图——PROFILE3 拆分（registry 边随迁） |
| `waterprint.app_enumeration` | `waterprint.registry` | 假设面经装配注入（DEFAULT_ASSUMPTIONS 现住 app_assembly.py）——ENG2 B3 补登 |
| `waterprint.app_enumeration` | `waterprint.solution` | 网格/约束/诊断用例——ENG2 B3 补登 |
| `waterprint.app_enumeration` | `waterprint.trace` | TraceCollector 注入与计算书渲染——ENG2 B3 补登 |
| `waterprint.project` | `waterprint.contracts` | 项目 schema 校验 |
| `waterprint.trace` | `waterprint.contracts` | 结果与迹节点 schema |
| `waterprint.trace` | `waterprint.cost` | 概算 xlsx 直写渲染件消费 cost 类型面（trace.estimate_sheet→EstimateSheet/FeeLine/IndicatorReport/PriceBook——L4.project-trace→L3 向下合法；est-20261001 estimate 501 收口批 D2） |
| `waterprint.trace` | `waterprint.registry` | 公式溯源查询（条文号） |
| `waterprint.trace` | `data` | Excel 计算书模板（templates 数据包——模板路径由 flows 传入，数据来源语义边） |
| `waterprint.graph` | `waterprint.contracts` | unit_api 协议与量/水质契约 |
| `waterprint.solution` | `waterprint.contracts` | manifest 离散配置与结果契约 |
| `waterprint.solution` | `waterprint.registry` | 网格维度/假设默认值/公式面——ENG2 B3 补登 |
| `waterprint.elevation` | `waterprint.contracts` | 结果契约（标高唯一真源） |
| `waterprint.elevation` | `waterprint.registry` | 假设默认值与公式（水头损失/泵扬程）——ENG2 B3 补登 |
| `waterprint.cost` | `waterprint.contracts` | 结果契约字段 ID 取数 |
| `waterprint.cost` | `data` | 定额单价（unit_prices 数据包） |
| `waterprint.drafting` | `waterprint.contracts` | 结果契约与端口语义 |
| `waterprint.geometry` | `waterprint.contracts` | 结果 schema 纯投影 |
| `waterprint.geometry` | `waterprint.registry` | 假设默认值（池体几何参数）——ENG2 B3 补登 |
| `waterprint.ifc_export` | `waterprint.contracts` | 契约类型面（C2 白名单成员；几何取数全经 geometry 场景图，本包零直连消费）——L5c 登记 2026-09-03 |
| `waterprint.network` | `waterprint.contracts` | 仅共享量与单位（独立域） |
| `waterprint.network` | `waterprint.registry` | 假设默认值与公式注册表（NM-F* 曼宁公式族/求根容差/Excel 护栏）——NET2 补登 |
| `waterprint.units_lib` | `waterprint.contracts` | 端口/工况/manifest 契约 |
| `waterprint.units_lib` | `waterprint.registry` | 公式注册表（假设经装配注入面、系数仅测试面消费） |
| `waterprint.registry` | `waterprint.contracts` | 量纲签名静态校验 |
| `waterprint.registry` | `data` | 去除率/经验系数（coefficients 数据包） |

> L3 八个子系统互不依赖（independence 契约），主消费面 L0 契约（registry/data 例外边见表）；
> 单元包互相独立；pint 只在 contracts.quantity 出现——三条铁律仍由 core
> pyproject 的 import-linter 契约强制（independence×2＋pint forbidden）；
> 本图谱与契约的一致性由审查核对（无双源机检）。

> B3 补登注记（ENG2 R1-b 裁决 2026-08-27，真实 import 扫描收口）：本表
> 补登 14 边——server 面五边（main/routers/services/jobs → waterprint.
> contracts 与 main → waterprint.app）属 UF-33 core 调用白名单
> [app+contracts] 合法面；elevation/geometry/solution → registry 三边属
> UF-12 在册图谱缺口；app_enumeration 六边为 SERVER D1 伴生件滞后登记。
> 第 15 组 waterprint.app → waterprint.app_enumeration 为同层边，按 §1c
> 同层边声明块承载（不入边表——"严格向下"规则不为同层边放开）。

> **UF-12 定版注记（批6k 2026-09-29 闭项）**：①图谱缺边两族已先后补登
> 上表（elevation→registry=ENG2 B3；network→registry=NET2——「先改图谱
> 再动代码」纪律的历史履行事实核验在案）；②constraint_kb **装载路径
> 定版=恰两面**——core 面：`registry/effluent.py`（kb effluent_standard
> 12 条 → EffluentStandard 族，UF-39 装载面）；server 面：`services/
> constraints.py`（全量 29 条八键投影 ConstraintCatalog）与 `jobs/
> worker.py`（枚举约束装配，路径键 `data_dir/constraint_kb/constraints.
> json`）。core `solution/constraints.py`=纯消费面（约束集由调用方传入，
> 不装载不 I/O）。kb **不进 data_version 聚合**（UF-10 ARCH1 D4 维持）：
> 约束面不进复算三元组——勾选过滤影响枚举结果集，不影响单元计算与
> serialize 产物。

> **同层边机制说明（ADR-014，GOV2 2026-09-12 一等公民化）**：同层边=
> 跨节点、同层 token 的合法依赖边，历史上以本节后散置注记承载（SERVER
> D1 app→app_enumeration / L5c ifc_export→geometry / PROFILE3
> app_enumeration→app_export / PROFILE drafting→elevation.pumps 四段）
> ——登记面=下方 §1c 声明块（每边出处入块内 note 字段）。机器强制
> =core/pyproject importlinter 两契约的 ignore_imports 清单（历史生成
> 快照，改 §1c 块时同批手工同步）。新增同层边工序=编辑 §1c 块→同批
> 手工同步 pyproject 两契约清单（一致性由审查核对）。

> 同节点伴生边（B7 笔① 2026-09-06，文件粒度拆件注记——与同层边不同
> 面：同节点内 import 不属跨节点边、import-linter 契约天然不涉及，
> 无 §1c 声明义务；原 check_module_graph 的节点粒度忽略规则已随
> 宪法收敛批退役）：`waterprint_server.services.
> exports` → `waterprint_server.services.exports_registry`（读面拆件：
> resolve_export_file/list_exports 逐字迁出，经 exports 顶部 import
> 透传再导出+调用——公开面/__all__ 恒等）与 `waterprint_server.services.
> exports_registry` → `waterprint_server.services.exports_support`
> （下载两闸常量 DOWNLOAD_SUFFIXES/_DOWNLOAD_STEM_PATTERN+ExportMeta+
> raise 面两异常消费）。两边均在 `waterprint_server.services` 包节点
> 内部（文件粒度），故不入上方边表而以本注记登记（ENG7 的 exports→
> exports_support 既有同面边同此口径）。R2 回炉拆件（2026-09-30）同款
> 两边随注登记：`waterprint_server.services.exports` → `waterprint_server.
> services.exports_gates`（预校验闸域拆件——reject_bad_route_options
> import 随迁，消费面=create_export 唯一）与 `waterprint_server.services.
> exports_gates` → `waterprint_server.services.exports_support`（提取件
> _unit_id_of/_sheet_of+InvalidExportRequestError 消费）。

### 1c. 同层边声明块（登记面——ADR-014；生成器已随宪法收敛批退役，改此处后同批手工同步 pyproject 两契约的 ignore_imports 清单）

> 字段：`from`/`to`=模块名（文件粒度边写至文件模块）；`note`=出处注记
> （人读先例，改写须携历史日期）；`independence`=
> true 时该边同时对应 L3 independence 契约豁免（同层且跨 L3 子系统的
> 消费边）；`glob`=true 时 pyproject 展开为 `<from>.* -> <to>`（grimp
> 精确模块匹配语义——importer 为包子模块的边需通配，先例 ifc_export
> .builder）。本块为登记面，无机器直接解析（旧 fail-closed 校验已随
> 宪法收敛批退役）；块与 pyproject 清单的一致性由审查核对。

```toml
[[edge]]
from = "waterprint.app"
to = "waterprint.app_enumeration"
note = "SERVER D1 2026-08-26 同层伴生边：app 再导出保 server 单入口（UF-33）；方向单一防环=app_enumeration 零 app 依赖"
independence = false

[[edge]]
from = "waterprint.app_enumeration"
to = "waterprint.app_export"
note = "PROFILE3 2026-09-08 export 族拆分再导出伴生边；方向单一防环=app_export 零 app 系依赖"
independence = false

[[edge]]
from = "waterprint.app_export"
to = "waterprint.app_export_options"
note = "批6j 2026-09-29 路由选项解析器族拆件伴生边（ADR-024 预算墙配方——app_export 566>500）；ArtifactKindNotReady 基类随段迁+app_export 再导出保公开面；方向单一防环=app_export_options 零 app 系依赖"
independence = false

[[edge]]
from = "waterprint.app"
to = "waterprint.app_enumeration_gates"
note = "批5 2026-09-26 枚举用例正门族伴生边：app.py 预算墙恰满拆件（app_assembly 先例第三例）——两枚举正门迁出再导出保 server/cli/测试单入口；方向单一防环=gates 零 app 依赖（env 补齐经 app_assembly.completed_env 单源）"
independence = false
[[edge]]
from = "waterprint.app_enumeration_gates"
to = "waterprint.app_enumeration"
note = "批5 2026-09-26 枚举伴生件类型面消费：gates 消费 EnumerationOptions/EnumerationOutcome/UpstreamSource/enumerate_across_conditions（app→gates→enumeration 链式面经两边声明承载）"
independence = false

[[edge]]
from = "waterprint.ifc_export"
to = "waterprint.geometry"
note = "L5c 2026-09-03 BIM 互操作纯投影消费场景图（§10.2 路线 C）；importer 侧通配=grimp 精确模块匹配语义（builder 为实际 import 现场）"
independence = true
glob = true

[[edge]]
from = "waterprint.drafting.profile_drawing"
to = "waterprint.elevation.pumps"
note = "PROFILE 2026-09-08 纵断图 PumpingPlan 纯类型/数据消费（R3 标注面，文件粒度对——包粒度兄弟互禁不放开）"
independence = true

[[edge]]
from = "waterprint.solution"
to = "waterprint.graph"
note = "B4-3 2026-09-20 联合枚举末段复验直调 execute_graph（W6 终裁：不新写拓扑序不构成双轨——唯一 import 现场=solution.joint_enumeration 包根 __init__，子件经包根中继；import-linter 单段通配锚定成立；原模块图节点粒度双面机检 2026-12-11 退役，图谱登记与契约清单一致性由审查核对）"
independence = true
glob = true

[[edge]]
from = "waterprint.solution.joint_enumeration"
to = "waterprint.cost"
note = "backend-calc-complete 批2b 2026-09-25 capex 第四真键：final_eval 装配束消费 cost 四模块链（takeoff→build_estimate——services/cost.py R3 同款链 core 侧单点）；import 收敛经 cost 包根再导出面（五函数+三类型批2b 扩白名单；批6c 2026-09-26 增 EstimateSheet 四类型——capex_annualized 消费分级小计，边不变）；from=一层子包粒度（import-linter 单段通配锚定——子件 final_eval 直接 import 现场；原按 solution→cost 节点对豁免的模块图节点归一机检 2026-12-11 退役，solution→graph 先例同构）"
independence = true
glob = true
```

### 1d. WP1 新主干契约面语义（prose 注记——非生成段，不入节点表/同层边块）

> 本节为语义注记（S6 2026-12-08），不改变 §1a 节点表、§1b 边表、§1c 同层边
> 声明块任何一行；WP1 契约面不进旧模块图节点——新主干源码仍居既有
> `waterprint.contracts` / `waterprint.registry` / `data` / `api-contracts`
> 节点内，职责登记走 file-contracts §1 WP1 预登记块（先登记后建源码）。

- **契约边界与新旧并存纪律**：WP1 新主干契约面整体落在既有 L0
  `waterprint.contracts` 节点内（canonical_json/schema_common/领域 Schema/
  事件/状态机/source_set/前像指纹/错误目录），与旧 L0 面（result_schema/
  unit_api/领域异常/端口协议）同节点分层并存；旧面消费边（§1b 各行
  →contracts）保持不变，新主干运行时消费方（server 端点执行/registry
  municipal 装载接线）归 WP2，本图谱不为此新增声明边（ADR-029 实现锚点节）。
- **canonical→领域 Schema→registry→OpenAPI 契约链**（契约面构造链，区别于
  §2 旧运行时链）：canonical_json v1（ADR-030）→ 公共基座 schema_common
  （受限值域/日历时间戳/不可变深冻结）→ 领域 Schema（design/case/draft/
  condition_plan/run/site/spatial——domain-schemas §3~§12）→ 注册快照
  `data/municipal/registry-structure-1.0.json`（24 类结构目录/171 参数槽；
  registry municipal 装载）→ Pydantic 单源派生组件经 dump_openapi 合并入
  `api-contracts/openapi.json` 单文档（ADR-039）。
- **/api/v2 冻结面与两条旧式 OpenAPI 边的关系**：openapi.json 现为混合文档
  （76 paths/87 operations＝旧面 42/47 逐值保全＋/api/v2 34 paths/40 新操作；
  74/84/37 为 b1 时点历史数）。§1b
  两条既有 OpenAPI 边语义不变、保留原行：`webapp`→`api-contracts`（orval
  生成客户端，消费全文档）与 `waterprint_server.main`→`api-contracts`
  （启动契约自检＋dump 导出＝反射面 ∪ 声明清单）；/api/v2 端点运行时执行
  归 WP2，不新增边。冻结面字节锁＝CI 重生成与入库件逐字节比对；契约面
  现状叙述见 `docs/municipal-trunk.md` §3/§4。

## 2. 端到端调用链（一次业务动作经过的文件，路径均实际存在）

| 场景 | 链路（自上而下） |
|------|------------------|
| 全流程计算（F5） | `webapp/src/features/canvas` → `server/waterprint_server/routers/calc.py` → `server/waterprint_server/services/calculation.py` → `server/waterprint_server/jobs/manager.py` → `server/waterprint_server/jobs/worker.py` → `core/waterprint/app.py` → `core/waterprint/graph/executor.py` → `core/waterprint/units_lib`（各单元 compute）→ `core/waterprint/contracts/result_schema.py` → `core/waterprint/trace/collector.py`；进度经 `server/waterprint_server/routers/events.py`（SSE）推送 |
| 方案枚举 | `webapp/src/features/solutions` → `server/waterprint_server/routers/calc.py` → `server/waterprint_server/services/enumeration.py` → `core/waterprint/app.py`（run_enumeration 用例，SENS-B 2026-08-23 UF-33）→ `core/waterprint/solution/grid.py` → `core/waterprint/solution/enumerate.py` → `core/waterprint/solution/constraints.py` → `core/waterprint/solution/ranking.py`（无可行解走 `core/waterprint/solution/diagnose.py`） |
| 可行域引导（FD） | `webapp/src/features/params/feasibility` → `server/waterprint_server/routers/calc.py`（asyncio.to_thread）→ `server/waterprint_server/services/design_map.py` → `core/waterprint/app.py`（run_design_map 用例，FD PD1~PD5 2026-09-10）→ `core/waterprint/solution/design_map.py`（轴解析+点数预算+双源掩码）→ `core/waterprint/solution/grid.py`（guard_base=False）→ `core/waterprint/solution/enumerate.py`（R1 单实现双用稠密求值）→ `core/waterprint/solution/constraints.py`（约束通过面） |
| 导出计算书 | `webapp/src/features/drawings` → `server/waterprint_server/routers/exports.py` → `server/waterprint_server/services/exports.py` → `server/waterprint_server/jobs/export_render.py`（渲染分流件——单产物/批量统一经此，exp-audit-20260930）→ `core/waterprint/app.py`（export_artifact 用例，SENS-B 2026-08-23 UF-33）→ `core/waterprint/trace/calcbook.py` → `data/templates`（模板驱动，禁 Excel 公式） |
| 图纸导出（DXF） | `server/waterprint_server/routers/exports.py` → `server/waterprint_server/services/exports.py` → `server/waterprint_server/jobs/export_render.py`（渲染分流件——单产物/批量统一经此，exp-audit-20260930）→ `core/waterprint/app.py`（export_artifact 用例，SENS-B 2026-08-23 UF-33）→ `core/waterprint/drafting/plan_view.py` / `core/waterprint/drafting/section_view.py` → `core/waterprint/drafting/dxf_writer.py`（全库唯一 ezdxf 接触点） |
| 审计报告导出（HTML，exp-audit-20260930） | `server/waterprint_server/routers/exports.py` → `server/waterprint_server/services/exports.py` → `server/waterprint_server/jobs/export_render.py`（渲染分流件——audit→flows/余 kind→app）→ `core/waterprint/flows/__init__.py`（audit_render_flow：discover_units 前置+render_audit_html+原子落盘）；批量面经 `server/waterprint_server/jobs/worker.py`（export_batch 逐项同分流）→ `core/waterprint/trace/audit.py`（自包含 HTML 渲染） |
| 概算导出（xlsx，est-20261001） | `server/waterprint_server/routers/exports.py` → `server/waterprint_server/services/exports.py`（estimate 项 condition_key 缺省归一 design+路由键置空；data_dir 单产物透传/批量载荷键）→ `server/waterprint_server/jobs/export_render.py`（渲染分流件——estimate→flows.estimate_render_flow[data_dir 必填]）→ `core/waterprint/flows/__init__.py`（estimate_render_flow：estimate_summary_flow 计算链单源复用+cost 四域异常包装 InvalidFlowError）→ `core/waterprint/trace/estimate_sheet.py`（openpyxl 直写两表：概算汇总+指标校核）→ `core/waterprint/trace/xlsx_save.py`（字节确定性保存共享件）；计算链经 `core/waterprint/cost`（takeoff→estimate→indicators——§1b trace→cost 边）消费 `data/unit_prices`；批量面经 `server/waterprint_server/jobs/worker.py`（export_batch 逐项同分流，data_dir 读 payload 透传） |
| 项目保存/加载 | `webapp/src/app` → `server/waterprint_server/routers/projects.py` → `server/waterprint_server/services/projects.py` → `core/waterprint/app.py`（load_project/save_project 用例，SENS-B 2026-08-23 UF-33）→ `core/waterprint/project/io.py` → `core/waterprint/project/content_hash.py`（dirty 判定）→ `core/waterprint/project/migration.py`（旧版本升级链）；F2 并发丢更新批 2026-11-20：保存链条件 PUT（乐观锁）——webapp 保存面携读时基线 `?base_hash=metadata.content_hash`（`webapp/src/shared/ui/saveConflictModal.tsx` baseHashOf 单源，四保存链消费：topBar/AssumptionsPanel/enumerateModal/SiteplanPane），不符 409 ProjectConcurrentWriteError→FE 三选对话（覆盖=重拉新基线重发/放弃=清编辑态重拉/稍后=留本地） |
| 管网水力子工具 | `core/waterprint/cli.py`（独立命令）→ `core/waterprint/network/excel_io.py` → `core/waterprint/network/solver.py` → `core/waterprint/network/manning.py`（不共享厂区图引擎） |
| 操作链观测（B4-1；v1-20261015 转正批：webapp 消费面〔features/opsdebug〕随 legacy 退役删除——本链 server 侧在册，端点可达性=API 面） | `server/waterprint_server/routers/debug.py` → `server/waterprint_server/services/ops_debug.py` → `server/waterprint_server/services/_shared/latest_calc.py`（最近结果集槽位）+`server/waterprint_server/services/calculation.py`（task_status 状态正门）→ `server/waterprint_server/jobs/manager.py`（注册表查询面）→ `core/waterprint/contracts/result_schema.py`（plant 反序列化+trace 聚合）+`core/waterprint/contracts/trust.py`（diag 件读取——《裁决书》方案五①） |
| municipal 归档与准入 | `municipal_runtime` 装配内部 `municipal_checkpoint` → `municipal_event_backup` 核独立副本与覆盖 → `municipal_event_archive` 封存、重读；`municipal_subscriptions` 登记与边界提交互斥，`municipal_uow` 区分新命令和维护事务。`municipal_migration` 先验 SQL 边界与已承诺段，再处理 WAL。无 HTTP 轮转入口或自动调度 |
| municipal 事务投递与实时订阅 | `services/municipal_events.py` 写入事件、核验行与 outbox → `municipal_outbox.py` 按提交顺序读、分发、确认 → `municipal_subscriptions.py` 管理各订阅和补发 → `routers/municipal_event_routes.py` 与 `municipal_sse.py` 发送完整信封；单项目拉取经 `services/municipal_replay.py` 直读持久事件，不要求已确认 |
| municipal 启动（WP2-B3 W0 2026-12-12：模块入口→启动配置→清单/提供方核对→uvicorn；启动屏障与回环 HTTP 镜像=`server/tests/wp2/test_municipal_entry.py`） | `python -m waterprint_server.municipal`（main 入口）→ `server/waterprint_server/settings.py`（get_settings 一次配置：env/.env→Settings 构造校验，非法构造即拒）→ `server/waterprint_server/municipal.py`（create_app：Settings 边界重验→基点重叠拒绝→四向核对编排→构造 MunicipalRuntime（零磁盘副作用）；任一不符在任何监听副作用之前非零退出并脱敏提示）→ `server/waterprint_server/municipal_assembly.py`（D=contract_index/I=inventory_ids/C=provider_index/A=verify_mounts——显式文件路径与提供方入参，错误文案与 B2 零变化）→ `api-contracts/municipal-implemented.toml`＋`api-contracts/openapi.json`（装配前各读一次，路径由工厂定位）→ `server/waterprint_server/services/municipal_runtime.py`（lifespan：核根链/锁/假设清单→services/municipal_migration 开根迁移→blob/uow/events/receipts 组件；WP2-B3 W1 2026-12-12——失败不提供服务）→ `uvicorn.run(app, host=重验值, port=重验值)`（同源 host/port；默认 127.0.0.1:8000；启动即开根迁移，不复制旧数据、不启进程池） |

| 运行时信息与配对（联机架构第五批 2026-11-19——用户裁决 Minecraft 式开关模型） | `webapp/src/app/shellV4/statusBar.tsx`（+workbenchZone.tsx 运行方式卡/runtimeSettingsModal.tsx 配对卡——useGetRuntimeApiRuntimeGet 同键缓存） → `server/waterprint_server/routers/meta.py` → `server/waterprint_server/services/runtime.py` （role 派生=绑定地址即角色〔settings.is_loopback_host〕；token_reveal 仅请求者 socket 回环） → `core/waterprint/app.py`（load_run_env 空 project——UF-10/b24 三包 data_version 聚合面单源复用，服务层零第二聚合源） + `core/waterprint/contracts/project_schema.py`（空项目载体）；webapp 绑定切换控件经 `webapp/src/app/desktopBridge.ts` 接口约定→desktop 壳（b7 批实装） |

| 桌面壳三角色装配（联机第七批 b7 2026-11-19——ADR-028） | `webapp/src/app/desktopBridge.ts`（TS 契约）+`webapp/src/app/onboardingGate.tsx`（首启三选） → `desktop/waterprint_desktop/bridge.py`（getConfig/setNetworkRole——活体重启壳侧承担） → `desktop/waterprint_desktop/runtime.py`（RuntimeSupervisor 生命周期编排） → `desktop/waterprint_desktop/roles.py`（plan_for 决策单源）+`desktop/waterprint_desktop/config.py`（desktop.json+token secrets 生成）；引擎态（standalone/server）：`desktop/waterprint_desktop/engine.py` → `server/waterprint_server/main.py`（create_app+UI 同源挂载）+`server/waterprint_server/settings.py`（角色化覆写） → `desktop/waterprint_desktop/server_thread.py`（uvicorn 显式启停）；客户端/引导态：`desktop/waterprint_desktop/static_shell.py`（127.0.0.1:8620 serve webapp 构建产物——dist 不入仓，运行期经 resolve_webapp_dist 解析）；窗口装配薄层=`desktop/waterprint_desktop/main.py`（不进测试——用户手测面） |

| 客户端模式通路（联机架构第六批 2026-11-19——用户裁决厚客户端模型：界面本地加载，数据/计算全走远程服务器） | `webapp/src/app/clientConnectionPanel.tsx`（连接测试+握手阻断）+`webapp/src/app/remoteHandshake.ts`（performHandshake 三步探测〔meta 豁免面→projects 受保面 Bearer 探针→版本比对——期望值 `webapp/src/shared/api/clientProtocol.ts` 构建期常量，clientProtocol.test 自 data/ 三 manifest 重算锚定〕） → 远程服务器 GET /api/meta+GET /api/projects（跨 origin fetch——既有直连登记见 docs/known-issues.md「网络直连站点登记」）；运行期全量 API 经 `webapp/src/shared/api/http.ts`+`webapp/src/shared/api/sseUrl.ts`（基址切换实现层=orval mutator 单点——getRemoteBaseUrl 前拼，token 沿 waterprint.api_token Bearer 通道）；状态机驱动 `webapp/src/app/useClientConnection.ts`（supervisor——meta 查询+queryCache 401/恢复）→`webapp/src/app/clientConnectionStore.ts`（六态）→ 消费面 statusBar/projectsZone（四态）/workbenchRuntimeCard；CORS 生产通道 `server/waterprint_server/main.py`（开发白名单 ∪ settings.allowed_origins〔`server/waterprint_server/settings.py`——缺省桌面壳 127.0.0.1:8620〕，token 门禁独立） |

## 3. 业务单元总表（32 包；与 file-contracts.md §3、units_lib 目录的三方比对由审查承载——行数/目录形状仍由 check_structure 机检）

> 参数级中文名真源=各单元 manifest.py params 的 `label_zh`（B2 起，233 条全量——本表"中文名"列是单元级映射，参数级不入本表防双源）。

| 包路径 | 业务线 | 中文名 | 旧 mod | 里程碑 | golden 绑定 | 典型上下游 |
|--------|--------|--------|--------|--------|-------------|------------|
| `core/waterprint/units_lib/municipal/cugeshan/` | 市政污水 | 粗格栅 | `cugeshan` | M1 先行示范 / M2 正式验收 | municipal_34760 | 市政输入节点或 wushui_tisheng 提升泵房 → xigeshan 细格栅 |
| `core/waterprint/units_lib/municipal/xigeshan/` | 市政污水 | 细格栅 | `xigeshan` | M1 先行示范 / M2 正式验收 | municipal_34760 | cugeshan 粗格栅 → chenshachi 旋流沉砂池 |
| `core/waterprint/units_lib/municipal/chenshachi/` | 市政污水 | 旋流沉砂池 | `chenshachi` | M1 先行示范 / M2 正式验收 | municipal_34760 | xigeshan 细格栅 → chuchenchi 初沉池或 tiaojiechi 调节池（按工艺配置） |
| `core/waterprint/units_lib/municipal/chuchenchi/` | 市政污水 | 辐流初沉池 | `chuchenchi` | M2 | municipal_34760 | chenshachi 旋流沉砂池 → aao 生物池或 cass 生物池 |
| `core/waterprint/units_lib/municipal/tiaojiechi/` | 市政污水 | 调节池 | `tiaojiechi` | M2 | municipal_34760 | chenshachi 旋流沉砂池 → aao 生物池或 cass 生物池 |
| `core/waterprint/units_lib/municipal/aao/` | 市政污水 | AAO 生物池 | `aao` | M2 | municipal_34760 | chuchenchi 初沉池或 tiaojiechi 调节池 → erchunchi 辐流二沉池 |
| `core/waterprint/units_lib/municipal/cass/` | 市政污水 | CASS 生物池 | `cass` | M2 | municipal_34760 | chuchenchi 初沉池或 tiaojiechi 调节池 → erchunchi 辐流二沉池 |
| `core/waterprint/units_lib/municipal/gaomidu/` | 市政污水 | 高密沉淀池 | `gaomidu` | M2 | municipal_34760 | erchunchi 二沉池或生物池出水 → vxinglvchi V型滤池 |
| `core/waterprint/units_lib/municipal/vxinglvchi/` | 市政污水 | V型滤池 | `vxinglvchi` | M2 | municipal_34760 | gaomidu 高密沉淀池 → ziwai 紫外消毒 |
| `core/waterprint/units_lib/municipal/ziwai/` | 市政污水 | 紫外消毒 | `ziwai` | M2 | municipal_34760 | vxinglvchi V型滤池 → bashi_jiliangcao 巴歇尔计量槽 |
| `core/waterprint/units_lib/municipal/erchunchi/` | 市政污水 | 辐流二沉池 | `erchunchi`（社区） | M2 | municipal_34760 | aao 或 cass 生物池 → gaomidu 高密沉淀池或排放 |
| `core/waterprint/units_lib/municipal/bashi_jiliangcao/` | 市政污水 | 巴歇尔计量槽 | `bashi_jiliangcao`（社区） | M2 | municipal_34760 | ziwai 紫外消毒 → 排放口 |
| `core/waterprint/units_lib/municipal/wushui_tisheng/` | 市政污水 | 污水提升泵房 | `wushui_tisheng`（社区） | M2 | municipal_34760 | 市政输入节点 → cugeshan 粗格栅 |
| `core/waterprint/units_lib/mine_water/input/` | 矿井水 | 矿井水输入 | `kw_input` | M3 | mine_43836 | 线起点（内置输入节点） → tiaojiechi 调节池 |
| `core/waterprint/units_lib/mine_water/tiaojiechi/` | 矿井水 | 调节池 | `kw_tiaojiechi` | M3 | mine_43836 | input 矿井水输入 → chenshachi 平流沉砂池 |
| `core/waterprint/units_lib/mine_water/chenshachi/` | 矿井水 | 平流沉砂池 | `kw_chenshachi` | M3 | mine_43836 | tiaojiechi 调节池 → ningjiao 混凝反应 |
| `core/waterprint/units_lib/mine_water/ningjiao/` | 矿井水 | 混凝反应 | `kw_ningjiao` | M3 | mine_43836 | chenshachi 平流沉砂池 → cifenli 磁分离或 gaomidu 高密沉淀 |
| `core/waterprint/units_lib/mine_water/cifenli/` | 矿井水 | 磁分离 | `kw_cifenli` | M3 | mine_43836 | ningjiao 混凝反应 → gaomidu 高密沉淀 |
| `core/waterprint/units_lib/mine_water/gaomidu/` | 矿井水 | 高密沉淀 | `kw_gaomidu` | M3 | mine_43836 | cifenli 磁分离或 ningjiao 混凝反应 → vxinglvchi V型滤池 |
| `core/waterprint/units_lib/mine_water/vxinglvchi/` | 矿井水 | V型滤池 | `kw_vxinglvchi` | M3 | mine_43836 | gaomidu 高密沉淀 → ziwai 紫外消毒 |
| `core/waterprint/units_lib/mine_water/ziwai/` | 矿井水 | 紫外消毒 | `kw_ziwai` | M3 | mine_43836 | vxinglvchi V型滤池 → 回用或排放 |
| `core/waterprint/units_lib/sludge/hebing/` | 污泥 | 污泥合并 | `wuni_hebing` | M3 | 污泥链全流程 | 各线单元排泥口 → shusong 污泥输送 |
| `core/waterprint/units_lib/sludge/shusong/` | 污泥 | 污泥输送 | `wuni_shusong` | M3 | 污泥链全流程 | hebing 污泥合并 → bengzhan 污泥泵站 |
| `core/waterprint/units_lib/sludge/bengzhan/` | 污泥 | 污泥泵站 | `wuni_bengzhan` | M3 | 污泥链全流程 | shusong 污泥输送 → nongsuo 污泥浓缩 |
| `core/waterprint/units_lib/sludge/nongsuo/` | 污泥 | 污泥浓缩 | `wuni_nongsuo` | M3 | 污泥链全流程 | bengzhan 污泥泵站 → xiaohua 污泥消化或 tuoshui 污泥脱水 |
| `core/waterprint/units_lib/sludge/xiaohua/` | 污泥 | 污泥消化 | `wuni_xiaohua` | M3 | 污泥链全流程 | nongsuo 污泥浓缩 → tuoshui 污泥脱水 |
| `core/waterprint/units_lib/sludge/tuoshui/` | 污泥 | 污泥脱水 | `wuni_tuoshui` | M3 | 污泥链全流程 | xiaohua 污泥消化或 nongsuo 污泥浓缩 → ganhua 污泥干化或外运 |
| `core/waterprint/units_lib/sludge/ganhua/` | 污泥 | 污泥干化 | `wuni_ganhua` | M3 | 污泥链全流程 | tuoshui 污泥脱水 → 外运处置 |
| `core/waterprint/units_lib/conveyance/jishuijing/` | 集配水 | 集水井 | `jishuijing` | M3 | 随各线 golden 覆盖 | 各线来水 → 处理单元或配水设施 |
| `core/waterprint/units_lib/conveyance/peishuijing/` | 集配水 | 配水井 | `peishuijing` | M3 | 随各线 golden 覆盖 | 集水设施或上游处理单元 → 并联处理系列 |
| `core/waterprint/units_lib/conveyance/jipeishuijing/` | 集配水 | 集配水井 | `jipeishuijing` | M3 | 随各线 golden 覆盖 | 各线来水 → 并联处理系列 |
| `core/waterprint/units_lib/conveyance/peishuiqu/` | 集配水 | 配水渠 | `peishuiqu` | M3 | 随各线 golden 覆盖 | 配水井或上游处理单元 → 并联处理系列 |

> 折叠为配置（非单元包）：旧 `jcws_smbg`（进厂水面标高）、`gdys_stss`
> （管道水头损失）→ elevation 子系统输入配置；内置图节点（市政输入/
> 汇流/水质编辑）→ graph 引擎内置类型（§14.3 归属表）。
