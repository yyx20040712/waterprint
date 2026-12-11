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
- **陈旧注释引用（2026-12-11 宪法收敛批遗留）**：产品面三处注释仍引用
  已清除的脚本作为先例——`core/waterprint/cli.py:94` 与
  `core/waterprint/cli_common.py:5,26`（same_layer_lib 先例）、
  `server/waterprint_server/main.py:234`（gate_patterns.BARE_EXCEPT_RE）。
  cli/cli_common/main 属发布链登记件，字节变更即 context/wheel/OCI 三槽
  漂移，须随下次制品链重建波同窗清理，不得为改注释单独触发链重建。
