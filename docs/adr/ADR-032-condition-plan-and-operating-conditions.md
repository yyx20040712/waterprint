# ADR-032：ConditionPlan 与工况承接（2+k 语义过渡）

- 状态：**已接受（WP1 契约批，2026-12-08）**——amends ADR-007（修订承载结构，
  非整件替代）；WP1 定契约、WP3 落算法与声明式映射数据；待定 #3 保留
  pending/WP3。
- 落仓来源：WP0 实现批草案＋WP1 细化规划回填定稿（2026-12-08 落仓）。
- 引用约定（工作区过程区文档不在本仓，一律指针引用、正文不复制进本仓）：
  `规划 §x.y`＝工作区 `preliminary-design.md` §x.y；`词典`＝wp0
  `domain-glossary.md`；`边界`＝wp0 `schema-boundaries.md`；`矩阵`＝wp0
  `adr-replacement-matrix.md`；`台账`＝wp0 `retirement-ledger.md`；ConditionPlan
  Schema 与工况规格＝wp1 `domain-schemas.md` §7、`evaluation-verification-artifact-schemas.md`
  （FormulaSpec/ParameterSpec/ConstraintSpec）、`hashing.md`（condition_hash
  前像）、`registry-boundary.md` §6（ParameterSpec 版本化）；主仓 ADR＝本目录
  `docs/adr/`。

## 背景

- ADR-007 冻结 2+k 工况语义：flow_case ∈ {design(最高日最高时), avg(平均时)}
  全局两档 × pool_config 逐单元检修敏感性；运行次数 = 2 + k（k=受检单元数，
  线性），禁止 2^n 全组合；工况对参数的影响走 manifest 声明式映射 DSL，
  compute 内禁止工况 if 分支（ADR-007 决策 1～3）。
- 规划目标语义：ConditionPlan 是 Run 内不可变值对象；所有重算入口必须消费
  同一完整 ConditionPlan，禁止 2+k 静默降为 2（规划 §4.2/§5.2）。规划点名
  处理 ADR-007 的 2+k 语义与新 ConditionPlan 的承接（规划 §11.2；矩阵 §2）。
- 需求锚点：REQ-07（离散选型后按实际安装规模复核；n−1 不重设计设施）
  （规划 §3.5）。

## 修订范围（amends ADR-007）

- **保留（语义内核）**：全局 design/avg 两档 + 逐单元检修敏感性的 2+k 运行
  次数语义；运行次数线性；禁止 2^n 全组合；n−1 只改运行状态不改安装规模
  （ADR-007；矩阵 §2 ADR-007 行）。
- **修订（承载结构）**：工况集承载从旧 ConditionSet 契约（build_condition_set）
  迁移为 Run 内 ConditionPlan 值对象，随 Run 创建冻结完整有序工况；所有重算
  入口消费同一完整 ConditionPlan，禁止 2+k 静默降为 2（规划 §5.2）。
- ADR-007 决策 3（manifest 声明式工况映射受限 DSL）不直接删除：WP1 只确定其
  在新 FormulaSpec/ConstraintSpec/ParameterSpec 契约下的版本化承接形状
  （见待定项 #2），具体映射数据归 WP3。

## 决策（已决项）

| # | 决策 | 理由（来源） |
|---|------|------|
| 1 | ConditionPlan 是 Run 内不可变值对象，包含 design/avg 和逐实例 n−1 校核；只改运行实例状态，不改安装规模（逐字段契约以 domain-schemas §7 为准） | 规划 §4.2；词典 §2/§12 |
| 2 | 所有重算入口必须消费同一完整 ConditionPlan，禁止 2+k 静默降为 2 | 规划 §5.2 |
| 3 | 离散选型后必须按实际尺寸、池数和台数复核；n−1 只改变运行状态，不能重新设计设施 | 规划 §5.2；REQ-07 |
| 4 | condition_hash 对完整有序 ConditionPlan 计算，是六类根输入哈希之一（前像以 hashing §5 为准） | 规划 §4.6；词典 §6；ADR-030 |
| 5 | Run 创建时冻结 ConditionPlan（连同 DesignRevision、CaseVersion 和依赖版本完整快照） | 规划 §4.3.4 |
| 6 | 保留 ADR-007 语义内核：全局 design/avg 两档 + 逐单元检修敏感性；运行次数 = 2+k 线性；禁止 2^n 全组合 | ADR-007（修订基准）；矩阵 §2 ADR-007 行 |
| 7 | n−1 语义：逐实例停一座校核；只改运行状态，不重新设计设施 | 词典 §12；规划 §4.2/§5.2 |

## 待定项处置

| # | 待定项 | 处置 |
|---|---|---|
| 1 | ConditionPlan 逐字段契约：完整有序工况的表示、condition_key 语义、与边界接口（boundary_id/boundary_signature）的关系 | **已关闭**：以 domain-schemas §7 为准；有序性与边界关系公开向量在档（hashing 向量集，含 H24/H25 有序性向量）；n−1 不改安装规模契约测试在档（core/tests/contracts/） |
| 2 | ADR-007 manifest 声明式工况映射 DSL（如 `{"n_active": "n if pool.all_pools else n - 1"}`）在新规格契约下的承接形式 | **契约形状已定**：FormulaSpec/ParameterSpec/ConstraintSpec 版本化承接（evaluation-verification-artifact-schemas；registry-boundary §6.1——ParameterSpec 字段单源＝该文件 §4.3）；WP1 定 Schema，WP3 填数据与算法，不提前宣布旧 DSL 已迁移 |
| 3 | 工况求值算法实现：连续工艺需求计算→构造圆整与设备离散→固定实际安装规模→全厂传播与回流→实际负荷复核各步骤中工况的介入时点与顺序 | **pending/WP3**（规划 §12 WP3 细化规划 1；矩阵 §1"WP3 落算法"）：本波不关闭 |

## 后果

- WP3 退出门检验项：安装后复核、n−1 不改规模（规划 §12 WP3 退出门）；
  工况静默减少属 WP3 阻塞项（规划 §12 WP3 阻塞/回退）。
- 同批切换纪律已履行：ADR-007 状态行改为"由 ADR-032 修订（amended）"，
  2+k 语义内核保留声明在其状态行；活文档（architecture.md §2.2/§3.3）双时态
  同步。旧面沿用旧实现直至对应旧链退役，不因本件写为已停用（台账 §2.2
  工况入口行）。
- 下游影响：WP4 最终候选全部 2+k 真值复验依赖本契约（规划 §5.5）；旧 webapp
  工况入口随旧链退役，新 ConditionPlan 运行确认在 WP3 接入（台账 §2.2）。
