# 已知风险与在册开放面（known-issues）

> 定位：本文件是**仓内挂账唯一权威载体**（旧面审计编号体系），正文自
> `docs/architecture.md` §6.1 整节原文迁出（2026-12-08，WP1 S6 文档落仓；
> 逐字保留，不压缩不改写）。文中 `§x.y` 指代 `docs/architecture.md` 对应节，
> 「重启触发条件未发生即不重启」等登记规则不变。
> 回链：架构总览与横切约定见 [docs/architecture.md](architecture.md)
> （其 §6.1 位置留有本文件指针）。
> 边界：WP1 新主干（municipal 契约面）的已知边界与 not_run 清单**不并入**
> 本文件（避免两套编号体系混淆），另见
> [docs/municipal-trunk.md](municipal-trunk.md) §5。

<!-- KNOWN-ISSUES:BODY:BEGIN（以下自 architecture.md §6.1 原文迁出，逐字保留；正文禁改写——变更走对应登记流程后同步） -->
审计治理（2026-11-18，34 项）定档后的在册挂账如下表——本表为仓内挂账
唯一权威载体（编号=审计议题号；重启触发条件未发生即不重启）。#5/#26 为
用户裁决不改（接受设计，非开放债）；#10 为独立产品/schema 需求（未立项）；
#22 状态随 #1 不独立挂账——#1/#22 已随 b23（2026-11-18）四伴生件迁
solution 收口（L3→L4 上行 import 消除、伴生件入图谱节点进入校验覆盖，
表行随之退役）；#2（compute 双形态）已随 ADR-011 豁免定案
收口（现行口径见 §3.8，AAO N==1 守卫已随 b26 落地，不构成在册开放面）。

| AUDIT | 类型 | 当前决定 | 重启触发条件 | 代码锚 |
|---|---|---|---|---|
| #5 | 接受设计（裁决不改） | condition_key 双载体保留现名：PlantWarning.condition_key=影响面、unit_api.Warning.condition_key=工况键（§3.7 映射为定案） | core 公共契约准备做版本化迁移且旧 artifact 有处置方案 | core/waterprint/contracts/validation.py:80；contracts/unit_api.py:113 |
| #9 | 开放债（P3） | compareView 三格式化函数本层复刻 solutionsView 配方（12 行；features 互禁 import 的显式替代，注记在案） | 出现第三份复刻、格式规则漂移或 shared 层有明确通用归属 | webapp/src/features/compare/lib/compareView.ts:190-204 |
| #10 | 产品需求（未立项） | Constraint.source 存 kb 键、来源文本装载即弃；Suggestion.basis 只能引键，不扩 schema | 产品明确需要 Suggestion.basis 展示完整来源文本并批准 schema/ADR 涟漪 | core/waterprint/solution/constraints.py:412 |
| #12 | 接受设计 | 批量导出 _ITEM_FAILURES 宽族=H2 项级隔离策略（单项失败不株连批内他项，批终态 done+failures） | 出现 core 缺陷被折叠为项级 failures 的实际事故，或重新裁定项级/批共因边界 | server/waterprint_server/jobs/worker.py:342-344,450 |
| #15 | 开放债（P3） | elevation 纵断 water_depth 缺键静默 0（depth_key=None 分支有 INFO 警告——不对称） | 该输入路径成为用户可达或诊断缺失造成实际问题 | core/waterprint/elevation/profile.py:136 |
| #19 | 接受设计 | async 阻塞策略两制：design-map 进程内 asyncio.to_thread 同步直返例外（~1s 级 CPU 防阻塞），其余同步端点内联轻投影（§2.1 注记） | CPU profiling 证明事件循环阻塞，或新增重 CPU 端点 | server/waterprint_server/routers/calc.py:298-300 |
| #24 | 开放语义债 | manifest 容错两制：unit_prices 装载 fail-fast vs data_version 聚合读 manifest 缺失/畸形静默跳过——本轮不归一 | 部署确定「无 manifest 必须 fail-fast」或确认容忍为公开契约 | core/waterprint/app.py:324-330；core/waterprint/cost/prices.py:69-78 |
| #25 | 开放债（P3） | _design_scale_of 多进水 sorted 取首快照无警告（无输入节点流量已有 InvalidFlowError 兜底） | 多进水成为受支持场景或出现误用 | core/waterprint/flows/__init__.py:363-380 |
| #26 | 接受设计（裁决不改） | executor 恒等再导出壳（noqa F401）=锁名设计，镜像测试 `is` 恒等断言有意钉死；SLUDGE 初值 mm×mm 借用派生有注释+golden 锚 | 锁名意图本身被新架构裁决撤销 | core/waterprint/graph/executor.py:123-140,161-163 |
| #27b | 开放债 | 导出 stale 409 先于路由选项 422 校验的次序维持现状（#27a walrus 泄漏清理已随 b29 2026-11-18 收口——仅剩本次序开放面） | API 明确要统一错误优先级并批准锁测/契约变化 | server/waterprint_server/services/exports.py:299-315 |
| #31 | 开放债（P3） | formulas_kernel.evaluate_batch 空映射裸 StopIteration（正门 apply_batch 已拦，仅绕正门可达） | formulas_kernel 成为直接公共入口 | core/waterprint/registry/formulas_kernel.py:240 |
| #32 | 接受设计 | create_app AI 四键 os.environ.setdefault=B4-4b W1-k2 裁决的进程级注入点（worker 子进程桥只读 env）；路径基点不对称（§4.2 注记）仅注记 | 部署合同要统一 CWD/resolve 基点语义 | server/waterprint_server/settings.py:120,125；server/waterprint_server/main.py:235-244 |
| #33 | 开放债（P3） | drafting plan_view 零尺寸/gap_count 未守卫（max(count,1) 防除零，未防零长度分格产物） | 零/负尺寸成为合法输入或实际出现空分格产物 | core/waterprint/drafting/plan_view.py:124-139 |
| #34 | 接受设计 | flows 包内循环依赖以函数内懒 import 破环（export_batch_lib 先例，注记在案） | 循环依赖阻碍新功能或出现可简化的既有 errors 叶件 | core/waterprint/flows/params_guard.py:187-190 |

其余在册开放面（非上表审计编号体系）：

- **在册功能面**：厂级纵断图真实站距（现按站序排布）；ODA DWG 转换端到端 冒烟（Linux AppImage 形态）；软著申请与开源准备；专家经验表第三建议
  来源接入（solution/diagnose.py 现仅消费约束条目与 grid 统计）；桌面打包面 AppImage/deb 未冒烟（desktop/packaging 骨架在案，ADR-028 挂账）与桌面窗口
  面用户手测、CI 桌面套件 job 未接线（b7 报告在案）。
- **架构在档挂账（审计执行修复项，随审计治理执行批处置）**：AUDIT-#1/
  #22（joint_enumeration 上行 import）已随 b23 迁移收口；AUDIT-#3/#4 （assumptions 数据包启动校验+WATERPRINT_DATA_DIR 通道+版本槽入
  data_version 聚合）已随 b24（2026-11-18）收口——五包入校验面、core
  registry 探测序 env 前置、聚合串三包化（版本槽抬版仍人工）；
  AUDIT-#7/#8（确定性 JSON 参数 5+1 处与 loop.* 键集 4 处手工镜像+
  format_version 三源）已随 b25（2026-11-18）收编既有 L0 契约单源
  （result_schema.JSON_KWARGS / run_env.LOOP_KEYS /
  project_schema.CURRENT_FORMAT_VERSION，server projects.py 两镜像同批
  import as 退役——零新文件零新依赖边）——值逐字搬移序列化字节零漂、
  loop 键四引用同一对象（恒等钉同向兼容）；升版口径=当前版字面量
  单源于 project_schema，升版动作=改该常量+migration._FORMAT_HISTORY
  前缀追加旧当前版（两动作，迁移链不丢版）；二沉池
  与 AAO 同值参数双包独立声明、无一致性校核（AUDIT-#6）已随 b26
  （2026-11-18）收口——共同装配点 app_assembly.assemble 增
  `_check_linked_param_defaults`（两包同图装配时校核 x_mlss/r_external
  声明默认值同值，异值 InvalidAssemblyError 明确拒绝不静默选边；单包
  独立装载不校核，包间禁互 import 不破——校核在装配层，两包互不感知）。；AUDIT-#16/#17/#18（复制/惯式
  收敛）已随 b27（2026-11-18）收口——server 四份逐字复制
  _load_diagnostics〔trust/ops_debug/report/validation〕+site 取数降级
  变体收编 services/_shared/latest_calc 既有件（load_diagnostics/
  latest_done_result_or_none——行为对照表六态恒等 None 后机械合并，
  三态降级语义零变；site「无结果返 None 不抛」故意的降级语义保留为
  变体而非改正门）；core 五份同构 summary 合并 helper〔app._with_energy
  +四伴生件 _with_*〕单源=app_energy.merge_summary_fields（五消费面
  保名再导出——锁定测试 import 面恒等，合并前后结果树逐字节恒等，
  app.py 500→495 行预算减压）；原子写惯式四处按 H5 最严清理归一
  （flows 三处抽件内 _atomic_write 单源，project/io save_project 补
  全异常清理——半写 .tmp 不残留；result_persist_flow 的 uuid 唯一
  tmp 名=K-01 并发双写防护故意语义保留，io 与 flows 跨包不共享件
  记为例外非强行统一）；AUDIT-#11/#13/#14（AI 面异常族收编映射单源）
  已随 b28（2026-11-18）收口——ai_chat 路由两处直抛 HTTPException
  (502/422) 收编经 main_lib 类基表〔AiChatReadError→502 入表、
  ValueError→422 走兜底行，状态码不变、错误体统一带 error_type——
  §4.4 破例注记随之撤除〕；ai_chat runner 三处 process.wait 宽限
  超时 TimeoutExpired 领域化〔_wait_child 单源包装转
  AiChatBridgeTimeoutError 入 DOMAIN_ERROR_CODES 名义族（502）——
  failed 任务 error_code 不再 None 游离〕；WorkspaceLayoutError 拆基
  〔不再继承 UvNotFoundError——except UvNotFoundError 误捕布局错误面
  消除，400 经类基表显式注册、响应 400+error_type 不变〕。
  AUDIT-#23 三小项+#27a+#28+#29a/#29b（CLI/导出/agent/OpenAPI 小项）
  已随 b29（2026-11-18）收口——CLI：new-unit 重名拒绝退码 4→3
  （#23a 校验族正身）、calc --conditions 空段/未知单元键本地拒绝
  退出码 3（#23b——原空段静默吞、未知键静默白算敏感性帧；仅 CLI
  面，server worker/agent 各经 build_condition_set/API 不受影响）、
  四业务线名单单源化 units_lib.UNIT_LINES 公开常量（#23c——cli
  choices 与 app_assembly 线名前缀投影改引同源，第三处人工同步点
  消除；contracts.manifest_validation._BUSINESS_LINES 为 L0 分层
  隔离的独立声明面不随收编）；导出：批量命名推导段 walrus 泄漏
  循环变量清理（#27a——行为零变，stale 409 次序开放面见 #27b 行）；
  agent：run_tool 成功载荷不再物化 {"error": null} 入会话 JSONL
  （#28——失败载荷错误语义不变）；server：_safe_out_name docstring
  归位真 docstring 位（#29a——help() 可见，懒 import 语义零变）、
  GET /api/constraints 描述去冻「18 条」数量口径（#29b——openapi
  合法再生 diff 仅 description 一行，orval 生成面同步仅注释一行变）。
  AUDIT-#20/#21（门禁覆盖与计数口径）已随 b30（2026-11-18）收口——
  #20：agent/ 全量纳入 grep 三查 SCAN_DIRS（D7 裁决：纳管+精确豁免，
  不窄化兜底本体，agent 源零改动），三处注释在案的故意宽族兜底
  〔context.run_tool 工具错误 dict 兜底/tools.projects._update_params_impl
  undo 快照守护/tools.solution._run_joint_enumeration_impl 护栏族统一收敛〕
  按"文件+函数限定名+异常族+理由非空"精确豁免登记（WIDE_EXCEPT_WAIVERS，
  行号不作键；未消费豁免=腐烂报警——函数改名/异常族变化/兜底删除即转红
  触发审查；第四处宽族必红，红绿探针实录在案，覆盖面注记见 §4.6。
  b30 回炉（reviewer FAIL 1 blocker+1 major，同日）：豁免改单处理器精确
  消费+限定名入类链+异常族 AST 精确名（原前缀可冒充消费），回归探针）；
  #21：两门禁单元包计数口径明示——check_structure 33=实业务单元 32+
  _template 模板登记行 1、实单元数 32=登记 33 剔模板行（模板不注册，登记不删不凑数）。
- **文档登记债**：constraint_kb 无跨单元联动条目（§3.4 联动链示例为
  规划语义）。
- **数值溯源债务**：data/coefficients 部分条目仍为旧系统基线/"出处待核对"
  （removal_rates.yaml、factors.yaml 等），待专家按 §4.3 三类准入口径核定。
- **领域待确认**：浓缩上清液/脱水滤液回流是否纳入 golden 案例（决定回路
  默认值）；矿井水案例"III 类"执行口径（GB 3838 从严 or 地方标准）；
  巴歇尔槽 C/n 系数表按 CJ/T 3008.3-1993 正式文本核对。
- **扩展轴**：合流制截流校核（雨季）不在当前工况轴内（ADR-007 开放封闭）；
  全厂联合枚举已落地（ADR-025）；多副本任务续跑=Redis 化路线（当前不做）。
- **平台差异**：Linux 开发机无 Windows 只读属性屏障，测试完整性依赖哈希
  事后检测（改写会在下一次校验被抓，但无写入阻止）。
- **图谱一致性剩余风险（2026-12-11 宪法收敛批登记，接受设计）**：
  structure-graph 改为手维护文档后，图谱 ↔ pyproject 契约 ↔ 真实 import
  的一致性不再机器执法（import-linter 只读各 pyproject 契约、不消费
  图谱；desktop 无 import-linter 契约）——漏同步、desktop 越层、同层
  例外与图谱漂移不再自动失败，由审查承载。触发复核＝改层/改边/改包/
  改调用链。
- **产品面陈旧注释挂账（2026-12-11 宪法收敛批收口）**：发布链登记件
  引用已退役脚本/旧登记面（check_magic_numbers、check_module_graph、
  gate_patterns、same_layer_lib）的产品陈旧注释，已随本批制品链重建
  同窗全部清理——原挂账 11 件（`core/pyproject.toml` 两处
  ignore_imports 标记段注释与 independence 说明；
  `core/waterprint/flows/params_guard.py`、
  `core/waterprint/units_lib/_constants.py`、
  `core/waterprint/units_lib/_template/compute.py`、
  `core/waterprint/graph/cache.py`、`core/waterprint/project/migration.py`、
  `core/waterprint/cli.py`、`core/waterprint/cli_common.py`、
  `core/waterprint/units_lib/__init__.py`；
  `server/waterprint_server/main.py`、
  `server/waterprint_server/services/openapi_catalog_common.py`）
  逐处清空或改指现行声明/登记面，经注释剥离后 AST/TOML 解析全等、
  双 dump 零漂与 released 制品链三门实测验收。完成后的产品陈旧注释
  挂账＝空集（0 文件／0 处）；此后新增此类陈旧注释先报告登记、随
  下次制品窗清理。文档/README/图谱/非制品注释面的同名残留已随本批
  文档块清理。

## 网络直连站点登记（2026-12-11 宪法收敛批起唯一登记面）

> 下表路径基点＝`webapp/src/`。归属列区分正规输运与既有绕行；新增
> 直连（fetch/XHR/EventSource）先报告并登记；改动现有调用者、输运
> 能力或目的 origin 时复核本表——不把文件级登记解释为未来调用不限。

| 精确文件:行 | 归属 | 实际用途 |
|---|---|---|
| `shared/api/http.ts:268` | 正规输运出口 | orval mutator 的 fetch（基址、Bearer、错误归一/SSE 分轨）。 |
| `shared/api/useTaskEventSource.ts:153` | 正规输运出口 | 旧 SSE 生命周期的 EventSource；`sseUrl.ts` 只是构造 URL。 |
| `app/remoteHandshake.ts:70,107` | 既有绕行（两处） | 向候选远程服务器 `GET /api/meta` 可达性及版本核实、`GET /api/projects` 受保面凭据探测——不是两次均无 token。 |
| `features/viewer3d/assemble/thumbSource.ts:64` | 既有绕行 | 缩略图 PNG-first 与降级，消费图像字节而非 JSON 响应。 |
| `features/drawings/api/useExportArtifact.ts:91` | 既有绕行 | 导出 POST 取得 blob，保留薄下载壳既有理由。 |

服务端 CORS 的允许来源（settings.allowed_origins）不等于前端出网
host 清单；远程服务器基址是用户配置的合法 HTTP(S) origin，不新增
硬编码第三方 host，确需新增须先写 ADR。生成客户端的 mutator 唯一
与零直连局部断言（generatedContract.wp2b2.test.ts）仍运行；全
`webapp/src` 无词法网络机检（原 check_webapp 词法门 2026-12-11
退役），边界由本登记与审查共同承载。

## 已批准的宽异常处理器（2026-12-11 宪法收敛批起唯一登记面）

> 键＝仓内路径＋最近的函数限定名（含类/嵌套链）＋精确异常族
> （`Exception` 或 `bare`）；行号只是定位、不作键。理由非空，一条
> 登记只消费一个处理器；新增、重复消费、改名/换族、删除后未消费
> 均须复核，不按整文件豁免。现行五行均为 `Exception`，无 `bare`
> 登记。b30 的机器豁免登记（WIDE_EXCEPT_WAIVERS）已随 grep 门禁
> 退役，本表为唯一在用清单。

| 路径及符号（现行 handler 行） | 理由 |
|---|---|
| `scripts/wp1_closure_shim_reconcile.py` · `_face`（70） | 惰性导出不可解析必须如实记入导出错误，不能以漏报制造对账通过。 |
| `agent/waterprint_agent/context.py` · `run_tool`（175） | 工具最外层把异常转为 {error,hint} 并记账，不让异常穿透调用协议。 |
| `agent/waterprint_agent/tools/projects.py` · `_update_params_impl`（213） | 保存失败后尽力清除半写 undo 快照，原异常重抛给外层工具。 |
| `agent/waterprint_agent/tools/solution.py` · `_run_joint_enumeration_impl`（70） | 联合枚举护栏失败转 rejected 结果，调用方据状态处理。 |
| `desktop/waterprint_desktop/main.py` · `main`（99） | GUI 后端初始化异常因平台而异；stderr 提示并退出 1，不静默吞错。 |

## 非确定失败记录（测试纪律：单次复跑定绿放行；同一用例两次即立案排查）

- 2026-12-13 `server/tests/wp2/test_idempotency.py::test_f2_cut[before-commit]`：
  主控 WP2-B4 W4 收口复跑首轮红（全套 1 failed/88 passed，断言细节未留存
  ——输出截断），单节点复跑 8/8 绿、全套复跑 89/89 绿（
  `.zcode/dev-troupe/waterprint-restructure/wp2/b5-design/w4/raw/controller-s-full-rerun.log`，
  仓外过程区）。该节点 W3 前后执行岗与主控累计 5 轮全绿，本次为首次非确定
  出现。【推断，非结论】W3 起子进程面新增真实投递任务，切断时序窗变宽；再
  现即按两次规则立案。

- 2026-12-13 `server/tests/wp2/test_event_migration.py::test_event_upgrade_cuts`：
  W5 首次非确定失败，交接复验再次失败，已排查并修正测试支撑件。提交后
  `after-ledger` 的父进程在同一轮先后两次查询退出状态，子进程在其间正常
  退出也会被判早退；第一次观察到非零退出又可能被当成成功。失败库副本的
  完整性、外键、v3 账本和事件摘要均有效，两次重开不变。现以提交标记和
  退出码共同判定，重开前独立核账；缺标记与非零退出负例均由红转绿。
  证据：工作区 `.zcode/dev-troupe/wp2-b4-handoff-0rCpsM/` 的 `first-run.log`、
  `upgrade.log` 与 `waterprint-restructure/wp2/b5-design/pre-w6/master/exit-*.log`。

- 2026-12-14 `server/tests/wp2/test_event_dispatch.py::test_pending_restart_and_conflict`：
  定向回归中首次出现 `pump_failure` 非空后 `pump_stopped` 仍为假的情况，单节点
  原样复跑通过。原实现先记录隔离原因，再通知订阅并退出任务；测试线程可以在
  两步之间观察到原因。现在根隔离仍立即生效，投递器只在任务结束后提供终态故障。
  原断言未改。证据：工作区 `waterprint-restructure/wp2/b5-design/w7/master/`
  的 `slice.log`、`dispatch-rerun.log` 与 `delivery-after.log`。
