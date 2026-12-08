# ADR-030：canonical JSON 与统一哈希

- 状态：**已接受（WP1 契约批，2026-12-08）**——canonical JSON v1 规范、工程
  数值预处理、公开向量与哈希/指纹契约已在 WP1 定稿并落地；新增（无被替代者，
  矩阵 §1）。
- 落仓来源：WP0 实现批草案＋WP1 细化规划回填定稿（2026-12-08 落仓）。
- 引用约定（工作区过程区文档不在本仓，一律指针引用、正文不复制进本仓）：
  `规划 §x.y`＝工作区 `preliminary-design.md` §x.y；`边界`＝wp0
  `schema-boundaries.md`；`词典`＝wp0 `domain-glossary.md`；`矩阵`＝wp0
  `adr-replacement-matrix.md`；canonical/哈希契约正文＝wp1 `hashing.md`
  （§ 号即其内部章节号）；主仓 ADR＝本目录 `docs/adr/`。

## 背景

- 规划要求：所有哈希使用同一个版本化 canonical JSON + SHA-256 规则；TV1 必须
  验证数值规范化、非有限数拒绝、键序、Unicode 和跨进程一致性；如采用
  RFC 8785，必须先固定工程数值预处理，不得另造专项私有等价哈希（规划 §4.6）。
- 落仓时点旧面现状：旧体系存在专项哈希实践——ADR-004 的 content_hash 只覆盖
  design 段、序列化采用 round(x,10) 定点等专项规则（该件已由 ADR-029 替代）。
  本件为新增 ADR，无单一被替代者；旧专项哈希只服务旧面，不进入新 canonicalizer。
- 需求锚点：REQ-03（规划 §3.5）。

## 决策（已决项）

| # | 决策 | 理由（来源） |
|---|------|------|
| 1 | canonicalizer 全系统唯一：一个版本化实现、一套测试向量；禁止专项私有等价哈希 | 规划 §4.6；边界 §3 分工规则 1 |
| 2 | 六类根输入哈希 process_hash/case_hash/layout_hash/condition_hash/evaluation_hash/view_hash 的内容与影响域按规划 §4.6 表执行（本文不复述）；comparison_semantics_hash 不是第七种根输入哈希 | 规划 §4.6；词典 §6；边界 §3；前像构造以 hashing §4/§5 为准 |
| 3 | run_fingerprint 只对明确枚举的规范化语义字段计算：schema_version + kind + 各适用语义 hash + result source 内容指纹；不适用字段显式为 null；不得直接哈希包含数据库 ID、时间、路径或随机请求 ID 的整个 Run 记录（语义字段清单以 hashing §6 为准） | 规划 §4.6；词典 §6 |
| 4 | 请求幂等键与 run_fingerprint 分离：前者防止重复提交，后者表达工程语义等价 | 规划 §4.6；边界 §3 规则 2；events-errors-idempotency §6 |
| 5 | ResultSourceSet 在指纹中使用来源 Result 的内容摘要/来源 Run 指纹，不使用易变数据库 ID；ID 可作为索引保存在哈希外 | 规划 §4.6；边界 §3 规则 3；hashing §8 |
| 6 | 规范 verification 状态不是 calculate/explore 的数值算法输入；其变化只重新评价 formal_allowed、相关导出和既有 Artifact 的当前交付资格，不得在公式与数据未变时无故重算工程结果 | 规划 §4.6；边界 §3 规则 4 |
| 7 | Artifact 的文件内容 SHA-256 与工程 run_fingerprint 是两个字段，不得互相替代 | 规划 §4.6；词典 §6 |
| 8 | 哈希分工：谁在什么时点计算、存哪里、谁消费，按边界 §3 分工表与 hashing §5/§8 执行（如 process_hash 由 server 领域服务在 DesignRevision 创建时计算；condition_hash 由 Run 创建冻结 ConditionPlan 后计算） | 边界 §3 |
| 9 | stale 传播按规划 §4.6 最小矩阵执行；"下游"只指显式引用该结果的 Run/Artifact，不按时间或 latest 猜测；历史 Result 对其原 Run 仍有效，stale 是相对当前上下文的关系（判定函数以 hashing §9 为准） | 规划 §4.6；边界 §3 规则 5；词典 §5 |
| 10 | 项目改名、主题和窗口变化不产生工程 stale | 规划 §4.6 |
| 11 | evaluation_hash 按 kind 分离（calculate/explore 的引擎、公式/约束/数据与算法；spatial 的空间算法；export 的导出器与选项），仅影响该 kind 及下游 | 规划 §4.6 |
| 12 | canonical JSON 采受控 RFC 8785 口径，工程数值预处理先行固定，不得另造专项私有等价哈希（规格正文以 hashing §2/§3 为准） | 规划 §4.6；hashing §2/§3 |

## 待定项处置（WP1 回填定稿）

| # | 草案待定项 | 处置 |
|---|---|---|
| 1 | canonical JSON 规范定稿（RFC 8785 采否、工程数值预处理、非有限数与 Unicode） | **已关闭**：canonical JSON v1＝受控 RFC 8785 口径；工程数值预处理＝受控有理换算（pint Decimal 28 位近似污染实验在案，规则以 hashing §3 为准）；非有限数拒绝；Unicode 代理项处理（S4a 修正：surrogatepass 复解死分支→canonical_lone_surrogate 拒绝） |
| 2 | 公开测试向量集（TV1 验收对象） | **已关闭**：公开向量集在仓 `core/tests/contracts/vectors/`（含有效/拒绝/语义哈希/陈旧矩阵等分组）；向量总数口径以 `core/tests/contracts/test_canonical_json.py` 的唯一 ID 计数断言为准；跨进程复现证据（四进程复跑一致）在档（TV1 验收） |
| 3 | 导出策略和验证快照进入 export 指纹的方式 | **已关闭**：以 hashing §8 export 前像为准；verification 变化只影响 formal_allowed/交付资格，不使工程 Result stale（决策 6） |

## 落仓补记（实现期事实，2026-12-08）

- 错误目录新增 `canonical_malformed_json` 码（HTTP 422，畸形 JSON 体拒绝）；
  错误目录口径以 `core/waterprint/contracts/error_catalog.py` 现码与计数断言为
  准（该文件头注钉枚举/HTTP 映射/族三处计数，漂移即测试红）。
- 编码代理项判定修正（S4a）：原 surrogatepass 复解路径为死分支，改为
  `canonical_lone_surrogate` 显式拒绝。

## 实现锚点（WP1 契约基座，现状事实）

- `core/waterprint/contracts/canonical_json.py`（唯一 canonicalizer）、
  `engineering_quantity.py`、`quantity_units.py`、`error_catalog.py`；
  `core/waterprint/registry/quantity_policies.py`（数量政策装载）。
- 公开向量：`core/tests/contracts/vectors/`；契约测试
  `core/tests/contracts/test_canonical_json.py` 等。

## 后果

- TV1 已在 WP1 验收：公开向量全绿＋跨进程复现一致（证据在档）；WP3 工程
  复算复用同一规则（规划 §11.4 TV1）。
- 全部哈希单源后，旧体系专项哈希（如旧 content_hash/三元组）不再作为新主干
  的失效判定依据；失效判定依据为六类根输入哈希 + stale 矩阵（规划 §4.6；
  ADR-004 替代关系见 ADR-029）。旧面序列化（round(x,10) 定点）仅服务旧面。
- 每类哈希影响域固定后，"仅视图变化不重算工程""仅搜索算法变化不使既有真实
  终评失效"等行为由 stale 矩阵约束（规划 §4.6 矩阵行；hashing §9）。
- canonical/算法/Schema 版本升级政策以 hashing §10 为准：升级须换版本号并
  全向量重算，不静默漂移。
