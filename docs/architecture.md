# 工程架构（architecture）

> 本文描述 WaterPrint 的当前工程现状，分六组：目标与约束、系统边界与方案策略、
> 模块结构与关键运行流程、部署与横切约定、架构决策索引、质量与术语。
> **双时态声明（2026-12 起）**：新主干＝municipal 契约主干（municipal-only，
> U-5 严格制品口径，ADR-031——契约面已落、运行时归 WP2，现状见
> [docs/municipal-trunk.md](municipal-trunk.md)）；旧面四线按方案 A 冻结存续
> 至各退役波次，本文新旧并存描述均按此口径。已知风险与在册开放面已迁
> [docs/known-issues.md](known-issues.md)（仓内挂账唯一权威载体）。
> 规则权威＝AGENTS.md 正文；门禁脚本只承担正文无法承载的执法（清单见
> `scripts/run_gates.py`），其余规范由审查承载。决策详情见 `docs/adr/`；
> 逐文件职责见 `docs/file-contracts.md`；依赖与调用链细目见 `docs/structure-graph.md`（手维护）。

## 1. 目标与约束

### 1.1 产品目标

污水处理工艺设计计算平台：用户在节点画布上布置工艺单元、连线成流程图，
平台完成全厂水力/水质/泥量计算、方案枚举与约束校核，产出概算、图纸
（DXF/IFC）、三维布置与计算说明书。当前为双时态并存：

- **新主干**＝municipal 契约主干（municipal-only，U-5 严格制品口径）：
  已有 L0 和 /api/v2 契约、项目与不可变版本存储、事件回放与实时订阅。
  新主干的 Run 与工程计算尚未接通，见 [运行范围](municipal-trunk.md#3-api-契约面)。
- **旧面**：工艺单元库四线 municipal / mine_water / sludge / conveyance
  （32 物理包）按方案 A 冻结存续至各退役
  波次（ADR-031 决策 7；台账逐波办理），本文件不作旧面即时退役表述。

### 1.2 质量目标

- **确定性**：同输入双跑字节级一致；序列化往返无损；incremental 结果与全量重算字节级一致（常驻测试）。
- **可复算**：结果 = f(design_hash, engine_version, data_version)；缓存只是
  优化不参与语义；输入变更后旧结果标 stale，不静默覆盖。
- **防双轨**：每个耦合量、每类数值只有一个真源（manifest 声明 / registry数据包 / 结果契约字段 ID）。
- **可审计**：数值带出处（GB 国标/行业标准/设计手册三类）；警告必带来源条文与调节方向；计算迹可回放。

### 1.3 工程硬约束（机器强制、正文承载与审查承载的分界）

机器强制（门禁脚本，清单见 `scripts/run_gates.py`）：

- 分层依赖只许向下（core/server/agent 各 pyproject 的 import-linter 契约，见 §3.1）。
- `.py/.ts/.tsx/.md` 文件 ≤500 行；units_lib 的 compute.py ≤400 行
  （check_file_budgets）。
- 测试目录只读（哈希清单校验，见 §4.6）；选定文本文件 UTF-8（严格
  解码测试，见 §4.6）；仓内 markdown 禁 AI 模型代号（check_model_names）。

正文与审查承载（2026-12-11 宪法收敛批起，规范入 AGENTS.md）：

- 禁占位实现；TODO/FIXME/XXX 整词标记；宽捕获逐处理由并登记
  （known-issues「已批准的宽异常处理器」）；乱码字节禁令。
- 数值字面量真源区与声明面允许集＝§4.3 唯一登记（违例由评审拒绝，
  不设扫描门）。
- webapp 网络直连纪律＝§2.1 前端边界与 known-issues 网络站点登记。

## 2. 系统边界与方案策略

### 2.1 系统与边界

| 系统 | 路径 | 职责 | 边界 |
|---|---|---|---|
| 计算内核 | `core/waterprint/` | 纯 Python：单元库、图引擎、枚举、导出 | 禁 import 服务层依赖（fastapi/structlog）；数值字面量按 §4.3 允许集 |
| 服务层 | `server/waterprint_server/` | FastAPI 双装配根：`main`（legacy）与 `municipal`（新主干，工厂＋assembly 拆件，按 `api-contracts/municipal-implemented.toml` 挂载已实现的操作，不以契约声明代替运行能力；装配/启动细节见 [docs/municipal-storage.md](municipal-storage.md)）→ routers → services → jobs，计算进程池、任务注册表、导出 | 不含工艺计算逻辑（例外：FD design-map 可行域求值在进程内 asyncio.to_thread 同步直返——~1s 级 CPU 防阻塞，非计算进程池；其余同步端点内联执行轻投影面，async 阻塞策略两制为接受设计，见 known-issues #19）；统一异常映射 |
| 前端 | `webapp/src/` | React + R3F 三维（feature 切片）；交互画布在 app 层（shellV4/thumbnailFlow），canvas 片承载投影/数据层 | API 客户端由 OpenAPI 生成（orval），禁手写 |
| 数据包 | `data/` | 版本化数值资产（assumptions/coefficients/constraint_kb/templates/unit_prices） | 全部带出处；随镜像分发，不占运行卷 |
| 契约源 | `api-contracts/openapi.json` | OpenAPI 契约 | 前端客户端唯一生成源 |
| agent 面 | `agent/waterprint_agent/` | 本地 chat CLI：LLM 对话经 toolspec 25 工具操作项目与计算（ADR-027；含决策纪要链跨滑窗持久），沙箱隔离 | 经 core.flows 共享编排层（ADR-022），不旁路内核；无 MCP/外部宿主面 |
| 桌面壳 | `desktop/waterprint_desktop/` | pywebview 窗口+联机三角色装配（ADR-028）：单机=127.0.0.1:8621 无 token、服务端=0.0.0.0:8621 强制 token，引擎 UI 同源；客户端=不起引擎、静态壳 127.0.0.1:8620 供 UI、API 走远程（b6 通路）；桥 getConfig/setNetworkRole 与 webapp desktopBridge 契约对齐；首启三选向导（onboardingGate） | 窗口装配薄 main 层不进测试（前台焦点红线）；绑定面=角色派生单源（WATERPRINT_HOST 壳内忽略）；分层=structure-graph §1b 声明边两条（→server.main/settings），真实 import 子集关系由审查核对，不另设 import-linter |
| 契约发布面 | `deploy/`＋`api-contracts/openapi.json` | WP1 新主干契约交付物：唯一 wheel＋契约 OCI（`Dockerfile.municipal-contracts`）＋发布清单；闭包门禁四子命令 | **契约制品非运行镜像**（OCI 无 Cmd/Entrypoint，不承载服务）；摘要一律以 `deploy/municipal-release-manifest.json`（released）为唯一登记处；现状见 `docs/municipal-trunk.md` §4 |

### 2.2 关键方案策略

- **新主干工况承载**：ConditionPlan 为 Run 内不可变完整有序工况值对象，
  所有重算入口消费同一 ConditionPlan、禁止静默降为 2（ADR-032；契约面已落，
  运行确认 WP3 接入）。
- **新主干序列化与哈希**：canonical JSON v1 唯一 canonicalizer＋六类根输入
  哈希与 stale 矩阵（ADR-030；公开向量在档）。
- **声明式单元（旧面）**：每个工艺单元是一个声明式包（manifest 声明参数/
  端口/去除率/规范引用/工况映射），compute 是唯一计算正门；工况对参数的
  影响只走 manifest 映射，代码内无工况 if 分支（ADR-007/011；新主干参数
  规格走版本化 ParameterSpec/FormulaSpec——ADR-032/039）。
- **字段 ID 契约**：内核输出契约 = result_schema 字段 ID（键集全 ASCII）；
  概算/图纸/三维按字段 ID 取数；参数/输出级中文名真源 = manifest 的
  label_zh 值字段，由 i18n 显示链路消费。
- **API 单源**：OpenAPI → orval 生成前端客户端；schema 变更走 ADR + 契约
  测试 + 前端重新生成三步。
- **工况语义（旧面）**：flow_case 全局 2 档（design/avg）× pool 逐单元检修
  敏感性，运行次数 = 2 + k，禁止 2^n 全组合（ADR-007；语义内核由 ADR-032
  修订承载为 ConditionPlan，旧实现沿用至旧链退役）。
- **枚举语义**：单单元枚举 + 全厂传播（ADR-005）；全厂联合枚举已落地为
  异步任务（`POST /api/solution/joint-enumerate`，ADR-025 分层 beam 方案）。
- **导出基线**：DXF R2018 为默认恒定交付格式（ADR-006）；DWG 经用户自装
  ODA 转换器可选；PDF 计算书经 Typst 引擎；IFC 三维交换。
- **单位制三层**：pint 只在边界（输入/输出/schema/序列化）；内核热路径用
  规范单位裸数组（流量 m³/s、浓度 mg/L、几何 m）。落盘口径分两形：
  数据包与边界 Quantity = 数值 + 显式 unit/dim 字段；结果树/诊断/项目
  文件 = 规范单位裸值，单位语义经字段 ID → registry 单位元数据恢复（ADR-002）。

## 3. 模块结构与关键运行流程

### 3.1 分层总览

层序（依赖只许向下；图谱见 `docs/structure-graph.md` §1——手维护文档，
与契约、真实 import 的一致性由审查核对）：

```
L6  webapp / agent / desktop         内核的三种客户端（浏览器 / 本地 chat CLI / pywebview 桌面壳 ADR-028）
L5  server：main|municipal（双装配根，互不调用）→ assembly（municipal_assembly）→ routers → services → jobs → settings
L4  cli → flows → report → app(app_enumeration/app_export...) → project/trace
L3  graph / solution / elevation / cost / drafting / geometry / ifc_export / network
L2  units_lib（单元包，包间禁互 import）
L1  registry（旧面 assumptions/coefficients 装载；WP1 municipal 装载=注册快照）
L0  contracts（旧面：result_schema / unit_api / 领域异常 / 端口协议；
    WP1 新主干契约面：canonical JSON/领域 Schema/事件/状态机/来源集与前像
    指纹/错误目录/注册快照契约——细目见 docs/municipal-trunk.md §2）
    data（DATA 数据包；含 municipal 注册快照与数量政策）· api-contracts（CONTRACT OpenAPI）
```

L3 子系统互不依赖（independence 契约），主消费面为 contracts 层；部分子系统另
有登记在册的 registry 与数据包边（假设默认值/公式/单价取数，细目见
structure-graph.md §1 边表）。装配：graph/executor.py 只依赖 contracts 层
（含 unit_api 协议），零具体单元依赖；单元发现/实例化实现在 app 节点的
伴生件 `app_assembly.py`（app.py 为装配门面）。服务层 municipal 装配根＝
隔离工厂，装配时核对契约、运行清单、路由提供方与成品路由。受控空清单仍合法；`main|municipal` 互不调用。见 [存储与运行边界](municipal-storage.md)。

### 3.2 计算主链

```
项目文件（design 态，参与 content-hash）
  → graph 构建（节点=单元实例，边=端口连接；SCC 识别回路）
  → 汇流/缺项传播（graph/propagate，§3.4 规则）
  → executor 逐单元求值（manifest 工况映射 → compute 向量化路径）
  → result_schema 结果树 + 警告流（app_validation）
  → solution 约束过滤与方案排序（§3.5）
  → 产物导出：xlsx 概算 / DXF 图纸 / HTML 报告 / IFC 三维 / PDF 计算书
```

回路（污泥外回流 R、滤液/上清液回流）走 SCC 回路组固定点迭代 + 阻尼 +
发散诊断（ADR-003）；内回流 Ri 与高密池回流是包内参数，不进图迭代。

### 3.3 参数初始化链（旧面）

```
manifest 默认值（带条文出处）
  → assumptions 注入（registry 唯一真源，含出处/适用条件/调节影响元数据；
    项目 assumption_overrides 覆盖）
  → 用户参数覆盖（design 态）
  → 工况映射（manifest 声明式规则）
  → compute 消费
```

初始参数不保证可行是设计预期：第一次计算允许约束失败，失败是方案空间探索的入口（§3.5）。
新主干参数初始化走版本化 ParameterSpec（类型/单位/值域/默认值/角色/来源显式
声明，`registry_version + unit_definition_hash + actual_dependency_index`
可重放；默认值与系数引用分离——registry-boundary §6.1、ADR-032/039），
municipal 装载见 `docs/municipal-trunk.md` §2。

### 3.4 单元间业务规则

**耦合量单一归属**（防双源，值只在一处拥有，他处经结果契约只读）：

| 耦合量 | 归属 |
|---|---|
| 外回流比 R、MLSS、污泥负荷 Ns、内回流比 Ri | AAO manifest（可枚举自由参数）；CASS 仅 ns/x_mlss |
| 二沉池固体负荷 | 二沉池派生量，不反向影响 AAO |
| 化学除磷 PAC 投加量（mg/L） | data/coefficients |
| 汇流 Kz | 取 max（graph/propagate 语义） |
| 泥量含水率链 | 各单元 manifest 改写并产出新 SludgeFlow，禁原地修改 |
| 工况键 condition_key | 图引擎分配，全链路只读 |

**汇流派生式**（WATER 股多股汇入同一 dst 端口）：q_avg_total=Σ（按 PortRef
排序求和）；Kz_total=max；q_design_total=q_avg_total×Kz_total（派生属性，
无双轨）；水质按当前工况流量负荷加权（非浓度平均）；SLUDGE 股独立走sludge.mix（湿量/DS 双守恒）。

**缺项指标三层语义**：mix 层按在场股加权（全缺=键不存在）；零依赖面缺项
透传不伪值；公式依赖面进水缺项=InvalidUnitConfig 领域异常（不跳过不默认 0）。

**守恒断言点**（性质测试挂钩）：汇流节点流量/负荷守恒；污泥合并湿量与 DS
双守恒；浓缩/消化/脱水/干化 DS 守恒且含水率单调下降；化学除磷泥量计入
污泥线；高程链水面衔接连续（跌水/提升显式事件化）。

**约束联动链**（上游承诺字段 → 下游进水要求的跨单元校核，规划语义：
constraint_kb 现无跨单元条目，见 known-issues「文档登记债」条）：高密池出水 SS ↔ V 滤进水
SS<20（GB 50014-2021 §7.11.7）；V 滤出水 SS ≤10 ↔ 紫外消毒剂量前提；
AAO 进水 BOD5/TN≥4 ↔ 初沉超越开关依据。

**离散枚举对象**：管径、水泵台数、巴歇尔槽喉宽档、池数/分格数、CASS 周期档、
消化温度档、干化出泥档——档位即 manifest 声明的 grid。

耦合归属/汇流派生式/守恒断言/联动链细目见 [docs/business-logic.md](business-logic.md)。

### 3.5 可行解闭环（核心产品语义）

```
计算 → 约束过滤（solution/constraints，pass_matrix）
  ├─ 有可行解 → 排序输出（裕度/成本）
  └─ 无可行解 → 诊断（最小冲突集）→ 建议清单（参数键/方向/幅度/依据/影响面）
        → 用户调整（手动或显式"建议应用"= design 变更）→ 重算，循环
```

建议来源现两条：约束知识库规则（失败建议方向由约束表达式算符推导，
constraint_kb 条目无独立建议字段）、枚举统计（可行域边缘分布）；
专家经验表（coefficients）为规划中的第三来源，solution/diagnose.py
尚未消费（开放面见 known-issues「在册功能面」条）。建议应用必须落
design 态变更 + 新 content-hash，不允许后台自调。

### 3.6 导出与图纸/三维

- **概算**：xlsx（openpyxl 直写，单价取 data/unit_prices；data/templates
  模板服务计算书与管网两产物）。
- **图纸**：DXF R2018（drafting 层；`sheet=profile` 厂级纵断图白名单路由）；
  DWG 可选（部署侧 ODA 转换器，失败只跳过 DWG 不阻塞 DXF）。
- **报告**：report 层产 Markdown（HTML 呈现由 webapp KaTeX 承担）与
  Typst 源（PDF 由 server 调 typst CLI 编译），公式源 = sympy 表达式树
  单源双态打印；HTML 审计报告是另一 artifact（trace/audit.py）。
- **三维**：IFC 交换（ifc_export）+ 前端 R3F 场景（viewer3d feature，server
  scene 端点供站序/布置）；Blender 参数化建模管线在 `tools/blender/`
  （渲染资产生产工具链）。

### 3.7 警告体系

三级：error（约束硬失败/配置非法）/ warn（越出建议带未违反强条）/ info
（假设生效提示）。每条警告必带来源（条文/知识库键）+ 调节方向（参数键）+
影响面。服务端聚合按去重键三元组 **(code, param_key, scope)** 跨工况聚合：
scope=影响面（"plant" 或节点 ID），命中=越门实例，severity 取最严重，
命中工况键清单按 ConditionSet 迭代序；API 字段名硬约束 `scope` +
`condition_keys[]`（客户端零去重逻辑）。聚合三源（F4 扩源批 2026-11-19——v1 第三警告面排除解除）：A=val 件（∅ 哨兵）、B=maint.* kb 键（越门 0.0）、C=计算期快照 unit_api.Warning（码=unit_warning_code 派生）。core 两载体字段语义映射（AUDIT-#5 定案 2026-11-18：维持现名，接受设计非开放债，见 known-issues #5）：PlantWarning.condition_key 载荷=影响面，unit_api.Warning.condition_key=所属工况键。契约：单条警告=contracts/validation.py（PlantWarning）；聚合响应行=services/validation.py（源 C 并入面=伴生件 validation_snapshots.py）；前端聚合视图=webapp features/validation 切片（analysisPane 内嵌——T3 2026-11-19）。

### 3.8 单元包结构（脚手架生成，禁自由发挥）

```
units_lib/<line>/<unit>/
├─ manifest.py        # 声明式清单：参数/端口/去除率/规范引用/工况映射（唯一对外）
├─ compute.py         # 唯一计算源；≤400 行（形态两态见下注）
├─ constraints.py     # 声明式约束定义
├─ README.md          # 一段话职责 + 输入输出
└─ tests/             # test_compute.py（golden 数值）+ properties*.py（物理不变性；
                      #   向量化包另含 test_vector_baseline/variants.py）
```

单元对外只暴露 `UNIT_ID`、`make_unit`、`manifest` 三名（装配消费面按
两名铁律校验 manifest+make_unit）。compute 形态两态为受支持路径（ADR-011
豁免定案 2026-11-18）：municipal 13 包 = `_apply_batch` 同源向量路径， 其余三线 19 包 = `_apply` 标量路径——批量=逐行调用（19 包逐行 `_apply` 驱动、13 包 N=1 退化形态），非逐元素向量语义；向量包 N>1 批量的首元素
离散口径（aao/compute.py 四处取首）为已知边界，显式 N==1 拒绝守卫已随 审计治理批 b26 落地（`_first` 取首前域错误拒绝，消息注明成文前提；
N==1 数值与消息零变化）。新单元用 `uv run python -m waterprint.cli new-unit <line> <name>`（core 目录执行；
wp console script 未注册）从 `_template` 生成，先登记 structure-graph §3 与 file-contracts §3 再实现。预算墙拆件配方（ADR-024）：manifest 顶墙立
`formulas_<族名>.py` 兄弟声明件；compute 顶墙迁 `<段名>.py` 计算段； compute.py 仍是唯一计算正门。
物理包计数口径保持 32 实业务单元＋_template 模板登记行（check_structure 33=
32+1，不删登记不凑数）；WP1 新主干的 24 类结构目录是 municipal 注册快照契约
面（registry-structure-1.0，定义态 pending），不是物理单元包证据，二者不相
互冒充（见 `docs/municipal-trunk.md` §2）。

### 3.9 agent 面

`agent/waterprint_agent/`：本地 chat CLI（`python -m waterprint_agent.chat`），经 server
ai_chat 子进程桥供 webapp 对话；工具面=chat/toolspec 25 工具 schema+dispatch
直调 impl（ADR-027 去 harness 化后的唯一工具真源）；沙箱五区+PathGuard
与会话审计链沿承（原 ADR-021 D2~D4 语义继续适用）；用例编排复用 core.flows
层（ADR-022）；数值溯源第一铁律（ADR-019）。分层约束由 agent/pyproject
的 import-linter 契约校验（ADR-020/ADR-022）；图谱面与 desktop 越层
核对由审查承载（2026-12-11 宪法收敛批起）。

## 4. 部署与横切约定

### 4.1 部署形态（两类制品，双时态区分）

- **legacy 运行镜像（旧面）**：Docker 双容器（本节以下所述红线与细节均描述
  该旧面）。
- **WP1 契约制品（非运行镜像）**：`deploy/Dockerfile.municipal-contracts` 产物＝契约
  交付物 OCI（无 Cmd/Entrypoint，不承载可运行服务，不与 legacy 运行镜像混写）；发布
  链与闭包门禁见 `docs/municipal-trunk.md` §4，摘要一律以 `deploy/municipal-release-manifest.json`（released）为唯一登记处。

legacy 双容器（旧面）：`docker compose -f deploy/compose.yml up -d --build`：server（FastAPI/uvicorn，
容器内 0.0.0.0:8000，**不发布宿主**——compose 不为 server 容器声明任何 `ports:`，禁止任何宿主端口
（不止等端口直映）发布到该容器的 8000；`EXPOSE` 仅为声明不构成发布）+ webapp（nginx 承载前端静态产物并
反代 `/api`）。对外唯一入口 = http://localhost:8080，只应在可信内网/防火墙后暴露。

**安全红线**：任何经反代/端口映射对外可达的部署形态，无论绑定地址，必须配置
`WATERPRINT_API_TOKEN`（Bearer token，≥16 位；除三个公开只读 GET〔assumptions/
constraints/units〕外全部操作受保，受保面以 `api-contracts/openapi.json` 的
security 字段为准；token 空=鉴权关）。机器防线：token 空且绑定 host 不在回环集合
{127.0.0.1, ::1, localhost} 时构造即拒。municipal 正式启动入口＝`python -m
waterprint_server.municipal`：同一份重验通过的 host/port 传 uvicorn（配置与
监听同源），非法配置/清单在任何监听副作用之前非零退出并脱敏提示；启动边界
细目见 `docs/municipal-storage.md` §2。服务单进程契约（api replicas=1 +
calc workers=N），不可水平扩副本。
客户端模式（联机第六批）：厚客户端（本地 UI+数据计算全走远程 API）跨 origin fetch——
CORS=开发白名单 ∪ `WATERPRINT_ALLOWED_ORIGINS`；连接前版本握手（/api/meta api/data 不匹配=阻断，
期望值=clientProtocol.ts 构建期常量）；客户端档案=localStorage `waterprint.remote_server`（token 沿既有 Bearer 通道）。

**PDF 计算书前置**：默认 server 镜像不安装 typst CLI 与 PDF 字体；PDF 导出
（`POST /api/exports/report_pdf`）要求服务主机具备 typst（PATH 发现或
`WATERPRINT_TYPST_PATH` 指定）及系统字体 Times New Roman + SimSun，缺失时端点
显式报错（安装细目见 [docs/archive/deployment.md](archive/deployment.md)「导出格式」节）。
桌面壳（ADR-028，联机第七批）：`desktop/` uv 包（pywebview+uvicorn，path 引
waterprint-server）——单进程多线程（uvicorn Server 显式启停，角色切换活体重启）；
配置 `~/.config/waterprint/desktop.json`（token 首启 server 角色生成≥16 持久化）；
端口约定：静态壳 127.0.0.1:8620（=CORS 缺省白名单值）、引擎缺省 8621
（WATERPRINT_PORT 覆盖）；打包面 AppImage/deb 仅骨架未冒烟（desktop/packaging）。
Linux 运维面（2026-11-19 运维批，ADR-028 补记）：venv 唯一正确建法=
`desktop/bootstrap.sh`（系统 Python 3.12+`--system-site-packages`——gi/PyGObject
仅系统 apt 源可用〔PyPI 只发 sdist 且缺 GNOME dev 头件不可编，requires-python
上界 <3.13〕；裸 `uv sync` 重建丢该开关即白屏化失败）；WebKitGTK 在 VM
（VMware/VBox）的 DMABUF 渲染路径白屏/渲染进程 SIGTRAP——main.py R5 以
setdefault 注入 `WEBKIT_DISABLE_DMABUF_RENDERER/COMPOSITING_MODE` 双禁走软件
渲染（真机可显式覆盖恢复）；启动入口 `desktop/launch.sh`（gi 自检+同口径 env）。

数据卷：`waterprint_wp-projects`（项目 *.wp.json）与 `waterprint_wp-exports`（导出产物）；数据包打入镜像
不占卷。缺数据包=启动即拒绝（双入口校验：`python -m` 启动块+容器 entrypoint；校验面=五包 assumptions/
coefficients/constraint_kb/templates/unit_prices，AUDIT-#3 b24 起 assumptions 收口进校验面，core 装载同走
`WATERPRINT_DATA_DIR`）。本地开发注记：server venv 的 waterprint-core 为非 editable 拷贝安装——core 改动后
须 `uv sync --reinstall-package waterprint-core` 刷新再跑 server 测试（CI fresh sync 无此问题）。data_version
聚合串=三包 `assumptions@…+coefficients@…+unit_prices@…`（包名排序拼接；assumptions 版本槽入聚合系 AUDIT-#4
b24，抬版仍需人工）。服务重启不续跑任务：崩溃/强杀残留的排队与运行中任务转 failed（InterruptedByRestart），
优雅停机时排队任务转 cancelled；终态任务记录可查。

开发态：legacy=`cd server && uv run python -m waterprint_server.main`（默认只听
127.0.0.1:8000，数据包缺省自动定位 `<仓库根>/data`）；municipal 启动入口见上「安全红线」。

### 4.2 环境变量（WATERPRINT_ 前缀）

仅列部署关键面；全字段与裸机缺省值见 `server/waterprint_server/settings.py`。表中
/app/* 默认值为容器口径（Dockerfile ENV）；裸机缺省 projects/exports 为 CWD 相对、data 为包定位。

| 变量 | 默认 | 说明 |
|---|---|---|
| `WATERPRINT_PROJECTS_DIR` / `WATERPRINT_EXPORTS_DIR` | /app/projects、/app/exports | 项目/导出根（卷挂载点）；裸机缺省两基点不对称——projects_dir 保持 CWD 相对形态、exports_dir 构造期 resolve() 绝对化（接受设计，见 known-issues #32） |
| `WATERPRINT_DATA_DIR` | /app/data | 数据包根（五包同根；AUDIT-#3 b24 起 assumptions 亦走本 env——core registry 装载与 server 启动校验同源） |
| `WATERPRINT_MUNICIPAL_STORE_ROOT` / `..._STATE_DIR` | `<CWD>/waterprint-data`、`$XDG_STATE_HOME/waterprint/municipal`（XDG 未设/空/相对回退 `~/.local/state/...`） | municipal 存储运行根与运行状态目录两基点（WP2-B3 W1：词法校验拒空串/NUL/`..`/`.`/文件系统根，state 显式须绝对；lifespan 开根迁移） |
| `WATERPRINT_CALC_WORKERS` | max(1, CPU 数−1) | 计算进程池大小 |
| `WATERPRINT_API_TOKEN` | 空=鉴权关 | Bearer token，非空即生效，≥16 位 |
| `WATERPRINT_ALLOWED_ORIGINS` | http://127.0.0.1:8620 | 客户端模式 CORS 配置面（联机第六批 2026-11-19）：逗号分隔 origin〔scheme://host[:port]，形态 fail fast〕——厚客户端（桌面壳本地静态源/自托管静态源）跨 origin 访问 API 的白名单；CORS 面=开发白名单 ∪ 本配置面，token 门禁独立（Bearer 非 cookie 无 CSRF 面） |
| `WATERPRINT_HOST` / `WATERPRINT_PORT` | 127.0.0.1:8000 | 裸机绑定面（容器内不生效） |
| `WATERPRINT_DWG_CONVERTER_PATH` / `..._TIMEOUT_S` | 空=关 / 100 | ODA DXF→DWG 可选转换 |
| `WATERPRINT_TYPST_PATH` / `..._TIMEOUT_S` | 空=PATH 发现 / 100 | PDF 计算书引擎 |
| `WATERPRINT_LOG_LEVEL` / `WATERPRINT_LOG_FILE` | INFO | 日志级别 / JSON 行落点 |
| `WATERPRINT_MAX_UPLOAD_MB` | 10 | 上传体积闸 |

### 4.3 单位制与数值

pint 只存在于边界；内核裸数组（m³/s、mg/L、m）；落盘"数值 + 显式 unit 字段"。
数值真源唯一 = registry 数据包 + manifest 声明面；假设条目六字段（键/默认值/
量纲 dim/出处/备注 note/调节影响）。出处准入口径三类：GB 国标、行业标准
（CJJ 131-2009 等）、《给水排水设计手册》；现存数据包尚有旧系统基线与"出处待核对"
条目未按此口径收口（见 known-issues「数值溯源债务」条）。

数值字面量纪律（2026-12-11 宪法收敛批重建，逐路径允许集唯一登记面；AGENTS.md「代码组织」
与 docs/business-logic.md §9 共同引用本节、不复制清单；不设扫描门，违例由评审拒绝）：

- 口径：内核 `core/waterprint/` 与服务 `server/waterprint_server/` 的产品
  Python 代码中的实际数值字面量 int/float（不含布尔、字符串、注释）；
  测试期望另走 docs/norms 规范摘录与手算对照规则。普通计算/服务代码只用
  0/1/2/10；工程值由带出处的 registry、`data/assumptions`、
  `data/coefficients` 或 manifest 注入。
- 可声明的基础路径＝`core/waterprint/registry/**`、精确 `core/waterprint/contracts/quantity.py`，
  以及前缀与文件名同时符合的 `core/waterprint/units_lib/**/manifest.py`（同包 `compute.py`
  等其余 units_lib 文件不在其内）。
- 下列为额外的**精确声明文件**（登记其声明用途；非 13 个新目录、非
  目录级豁免，不为无来源的业务常量开绿灯）；municipal 存储声明数值（读流/游标上限）＝精确声明件`server/waterprint_server/services/municipal_limits.py`，真源链注其规格头）：

| 声明文件 | 登记的声明用途 |
|---|---|
| `core/waterprint/contracts/canonical_json.py` | canonical JSON 资源界限、I-JSON/RFC 字节与数值边界 |
| `core/waterprint/contracts/engineering_quantity.py` | 量值文本、scale、受控换算与编码界限 |
| `core/waterprint/contracts/schema_common.py` | 通用契约标量的格式、长度 |
| `core/waterprint/contracts/evaluation_specs.py` | 映射算子的元数 |
| `core/waterprint/drafting/styles.py` | 制图标准的图层/样式常量 |
| `core/waterprint/drafting/sheets.py` | 图幅及图框标准参数 |
| `core/waterprint/contracts/source_set.py` | 来源图节点/边资源上限 |
| `core/waterprint/units_lib/_constants.py` | 单元共享的时间换算声明 |
| `core/waterprint/graph/cache.py` | ResultCache 的容量声明 |
| `core/waterprint/geometry/pipes.py` | 管廊断面、净空等渲染几何常量 |
| `core/waterprint/flows/params_guard.py` | 有追认出处的 builtin 参数硬界与提示带 |
| `core/waterprint/project/migration.py` | 迁移舍入位数 |
| `server/waterprint_server/services/openapi_catalog_common.py` | server 契约常量（分页、声明计数及契约限值） |

### 4.4 错误处理

领域异常（InvalidUnitConfig/LoopDivergence 等）与程序缺陷二分；内核禁抛
HTTP 语义异常；server 层唯一翻译处按映射表注册 exception handler
（异常→状态码映射单源=server main_lib `_EXCEPTION_STATUS`，状态集以该表
为准；429 附 Retry-After 头。b28 起 ai_chat 路由直抛 HTTPException 破例
收编——全部路由异常经统一翻译处，错误体统一 {detail, error_type}）。
禁止裸 `except:` 与无理由、无登记的 `except Exception` 等宽捕获——既有宽捕获逐处登记于
known-issues「已批准的宽异常处理器」（唯一登记面），由审查核对；可预期错误仍用领域异常
表达，不许静默；捕获后三选一（处理/转换再抛/终止）。
项目保存条件 PUT（F2 并发丢更新批 2026-11-20）：`PUT /api/projects/{id}
?base_hash=` 携读时 content_hash，与存档不符→409（FE 三选对话：覆盖/
放弃/稍后；缺省不携基线=直写兼容期——view-only 并发保存仍 LWW 记档）。

### 4.5 日志

structlog JSON 行（容器内 /app/waterprint-server.log）；日志是结构化事实
不是叙事文本；SSE 事件流（events 端点）推送任务进度。

### 4.6 测试体系

- 分层：架构门禁 → 镜像单测（骨架期休眠 skip，实现合入归零，CI `-ra`
  平台守卫白名单外 SKIP 即 FAIL）→ 性质测试（hypothesis，守恒/单调/往返/
  结合四模板）→ golden 端到端（期望值只在 `core/tests/golden/golden_data/`，
  基准来自 docs/norms 手算对照表）→ 快照回归（syrupy 锚 xlsx/DXF/HTML
  内容哈希，ADR-010）→ 性能基准。
- 只读锁：`core/tests/`、`server/tests/`、units_lib 包内 `tests/`、
  `agent/tests/`、`desktop/tests/` 全部文件由 `test-lock.manifest.json`
  （sha256）锁定；改测试 = 显式
  流程（批末 `scripts/lock_tests.py` 全根清单重锁、独立 commit），触碰
  三信任根的 commit 须带 `[TEST-LOCK]`。
- 门禁覆盖面：占位实现、宽捕获、乱码禁令的规范由 AGENTS.md 正文
  承载（2026-12-11 宪法收敛批清除 grep 门禁与豁免登记面，沿革归
  git）；既有宽捕获逐处登记于 known-issues「已批准的宽异常处理器」，
  由审查核对；可预期错误一律用领域异常表达，不许静默。
- 全仓 UTF-8 覆盖口径（2026-12-11 宪法收敛批迁回独立测试）：选定文本文件按九后缀
  （.py/.ts/.tsx/.md/.json/.yaml/.yml/.toml/.txt）严格解码（排除生成区/构建输出等目录）
  ——是「选定文本可解码」的判定，不是对所有二进制或所有乱码形态的判断。
- 红绿纪律：每个测试先失败一次再通过才算数。
- 前端：vitest（webapp/src/**/*.test.*）。

### 4.7 序列化与确定性（双轨注记）

旧面：项目文件双态（design 态参与 content-hash / 结果态绑定快照 hash，
ADR-004——已由 ADR-029 替代，旧面存续）序列化键排序、round(x,10) 浮点定点、
无随机 ID、保存两次字节级相同；`__snapshots__` 更新走显式命令 + 人审。
新主干：canonical JSON v1 统一序列化与哈希（ADR-030），round(x,10) 定点等
旧专项规则不进入新 canonicalizer。

## 5. 架构决策索引

| ADR | 决策（一句） |
|---|---|
| [ADR-001](adr/ADR-001-react-flow-canvas.md) | 节点画布采用 React Flow（含三维参数化 schema 与 R3F） |
| [ADR-002](adr/ADR-002-unit-strategy.md) | 单位制三层策略（pint 边界 / 裸数组内核 / 注册表元数据） |
| [ADR-003](adr/ADR-003-loop-iteration.md) | 回路迭代策略（固定点 + 阻尼 + 发散诊断） |
| [ADR-004](adr/ADR-004-project-dual-state.md) | 项目文件双态结构与确定性序列化〔superseded by ADR-029；旧面存续至 WP7〕 |
| [ADR-005](adr/ADR-005-enumeration-semantics.md) | 方案枚举语义（单单元枚举 + 全厂传播） |
| [ADR-006](adr/ADR-006-dxf-baseline.md) | DXF 制图基线（R2018 / UTF-8 / 国标字体 / ODA 外挂） |
| [ADR-007](adr/ADR-007-operating-conditions.md) | 工况语义（全局 2 档 × 逐单元检修敏感性，2+k）〔amended by ADR-032：承载切 ConditionPlan〕 |
| [ADR-008](adr/ADR-008-process-calculation-routes.md) | 工艺计算方法路线 |
| [ADR-009](adr/ADR-009-defaults-and-coefficients.md) | 默认值与系数库层级〔Schema 层由 ADR-039 修订；数值声明面归属由 ADR-042 修订；WP3 数据层 pending〕 |
| [ADR-010](adr/ADR-010-export-snapshot-testing.md) | 导出产物快照测试 |
| [ADR-011](adr/ADR-011-vectorized-compute.md) | 向量化 compute 唯一化（批量=同源向量路径） |
| [ADR-012](adr/ADR-012-trust-diagnostics.md) | 结果可信度诊断通道（独立并列 artifact） |
| [ADR-013](adr/ADR-013-semantic-gates.md) | 语义门禁词汇面〔词法执法与过载词口径由 ADR-042 修订〕 |
| [ADR-014](adr/ADR-014-same-layer-edges.md) | 同层边一等公民化〔D1–D3 机器声明/生成/双校由 ADR-042 部分替代；同层边理由与 D4 通配语义仍有效〕 |
| [ADR-015](adr/ADR-015-lock-manifest-draft.md) | 锁面 manifest CI 草稿重生成〔草稿器/辅助工序由 ADR-042 superseded；锁定/人审本体不废止〕 |
| [ADR-016](adr/ADR-016-contract-line-annotations.md) | file-contracts 行数注记数字生成化 |
| [ADR-017](adr/ADR-017-structure-nodes-generated.md) | structure-graph 节点表生成化〔节点生成/对照机制由 ADR-042 superseded；分层事实不废止〕 |
| [ADR-018](adr/ADR-018-multi-condition-compare-lock.md) | 多工况对比与锁定〔superseded by ADR-029：显式 Run/Result＋ResultSourceSet〕 |
| [ADR-019](adr/ADR-019-numeric-provenance.md) | 数值溯源（agent 面第一铁律） |
| [ADR-020](adr/ADR-020-agent-face-contracts.md) | agent 面分层契约 |
| [ADR-021](adr/ADR-021-mcp-sync-sandbox.md) | agent 面运行模型（MCP 同步 + 沙箱隔离）〔superseded by ADR-027〕 |
| [ADR-022](adr/ADR-022-core-flows-layer.md) | core.flows 用例流共享层 |
| [ADR-023](adr/ADR-023-status-generator-sunset.md) | status.md 计数生成源〔D1–D3/D5 的 status 生成/路由/计数消费由 ADR-042 部分替代；D4 sunset 历史决定不重审〕 |
| [ADR-024](adr/ADR-024-energy-dose-calculation-face.md) | 能耗药耗计算面（单元级输出 + 全厂聚合） |
| [ADR-025](adr/ADR-025-joint-enumeration.md) | 全厂联合枚举（分层 beam） |
| [ADR-026](adr/ADR-026-kb-block-gate.md) | kb 断路器运行时执法（design 帧阻断门） |
| [ADR-027](adr/ADR-027-agent-local-chat-only.md) | agent 面去 harness 化（MCP 面退役，只留本地 chat）〔D5 的 L6 图校承诺由 ADR-042 修订〕 |
| [ADR-028](adr/ADR-028-desktop-online.md) | 桌面壳（pywebview）与联机三角色装配（单机/服务端/客户端）〔「分层与执法面」自动扫描由 ADR-042 修订；桌面角色/监听/token 不变〕 |
| [ADR-029](adr/ADR-029-domain-model-and-storage.md) | 新领域模型与存储（五主对象/不可变版本/Run；SQLite/CAS 归 WP2；supersedes 004/018） |
| [ADR-030](adr/ADR-030-canonical-json-and-hashing.md) | canonical JSON 与统一哈希（新增；公开向量在档） |
| [ADR-031](adr/ADR-031-municipal-only-trunk.md) | municipal-only 主干与矿井水冻结（新增；WP8 复核） |
| [ADR-032](adr/ADR-032-condition-plan-and-operating-conditions.md) | ConditionPlan 与工况承接（amends ADR-007；算法归 WP3） |
| [ADR-036](adr/ADR-036-durable-events-and-sse.md) | 全局事件水位、分发器确认、归档边界及 SSE 过期恢复 |
| [ADR-039](adr/ADR-039-contract-single-source-and-schema-layout.md) | 契约单源与 Schema 布局（新增；承接 ADR-009 Schema 层）〔D8 前端网络扫描由 ADR-042 修订：改站点登记＋审查〕 |
| [ADR-040](adr/ADR-040-openapi-3-2-contract-migration.md) | 契约文档版本迁移 3.1.1→3.2.0（修订 ADR-039 决策 2/3/5）〔D4 提及的检查系 WP2-b1 当批实测；后续网络检查口径见 ADR-042〕 |
| [ADR-041](adr/ADR-041-d2-d3-contract-evolution.md) | D2/D3 第二契约变更窗（选项登记＋设置读写＋版本读基线编辑表示） |
| [ADR-042](adr/ADR-042-constitution-and-gate-scope.md) | 宪法收敛：规则权威迁回正文、门禁收敛与退役件语义裁决〔与 009/013/014/015/017/023/027/028/039/040 的关系见各 ADR 状态行〕 |
| [ADR-043](adr/ADR-043-municipal-registry-port.md) | 市政注册快照的单一服务端适配入口与分层约束 |

## 6. 质量与术语

### 6.1 已知风险与在册开放面

本节已整节原文迁出至 [docs/known-issues.md](known-issues.md)（仓内挂账唯一
权威载体，正文零压缩零改写；文中 `§x.y` 指代本文件对应节）；本文件不再
重复，登记与重启规则见该文件。

### 6.2 术语

| 术语 | 含义 |
|---|---|
| 工艺单元包 | units_lib 下一个自包含单元（manifest/compute/constraints/tests） |
| 工况（condition） | 求值轴：design/avg 两档 + 逐单元检修敏感性档 |
| 影响面（scope） | 警告的作用对象："plant" 或节点 ID（与工况轴正交） |
| 汇流 | 多股 WATER 流入同一 dst 端口的合并（流量求和、Kz 取 max、负荷加权） |
| Kz | 总变化系数（日变化），汇流取 max（保守语义） |
| DS | 干固体（Dry Solid），污泥线守恒量 |
| golden 案例 | 端到端验收案例，期望值存 core/tests/golden/golden_data/ |
| content-hash | design 态内容的确定性哈希，可复算三元组之一 |
| result_schema | L0 的内核输出契约（字段 ID 树） |
| constraint_kb | 约束知识库数据包（条文约束 + 失败建议） |
| 站序排布 | 三维场景缺省布置策略（按流程顺序摆放） |
| 手算对照表 | docs/norms 下测试期望的唯一合法来源（领域专家批量追认） |
| Run | 一次可复算执行，统一 calculate/explore/spatial/export 四 kind；显式对象，不存在隐式 latest 结果槽（ADR-029） |
| Result（显式） | Run 产出的工程结果记录；引用只走显式来源，禁止"最近完成结果"语义（ADR-029 替代 ADR-018） |
| ResultSourceSet | spatial/export 等的来源引用集：显式引用既有 Result，禁隐式 latest、自引用与来源环（ADR-029 决策 11；hashing §8） |
| ConditionPlan | Run 内不可变完整有序工况值对象（ADR-032；承载替代旧 ConditionSet，2+k 语义内核保留） |
| DesignRevision | 工艺设计的不可变版本记录（ProcessDesign 下挂多版本；ADR-029） |
| registry_version | municipal 注册快照版本（municipal-structure-1.0；与 unit_definition_hash 联合定位注册内容，ADR-031/032） |
| unit_definition_hash | 单元类型定义内容哈希（注册快照四方全等，重放依据之一；registry-boundary §6.1） |
| canonical JSON | 全仓唯一规范化 JSON 序列化规则 v1（ADR-030；规格见 hashing §2/§3） |
| 幂等键 | 请求防重复提交键，与 run_fingerprint 分离——防重复提交≠工程语义等价（ADR-030 决策 4） |
