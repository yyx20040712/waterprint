# ADR-031：municipal-only 主干与矿井水冻结

- 状态：**已接受（WP1 契约批，2026-12-08；WP8 复核）**——U-3/U-5/U-6 三项
  用户裁定（2026-11-22）与独立评审已闭合；新增（REQ-01 落点，无被替代者，
  矩阵 §1）。待定 #2（冻结参考源码保留位置的正式登记）保留 WP8。
- 落仓来源：WP0 实现批草案（U-3/U-5/U-6 已回填）＋WP1 闭包与制品现实补记
  （2026-12-08 落仓）。
- 引用约定（工作区过程区文档不在本仓，一律指针引用、正文不复制进本仓）：
  `规划 §x.y`＝工作区 `preliminary-design.md` §x.y；`词典`＝wp0
  `domain-glossary.md`；`台账`＝wp0 `retirement-ledger.md`；`登记册`＝wp0
  `requirements-register.md`；注册边界细化＝wp1 `registry-boundary.md`；
  仓内现状叙述＝`docs/municipal-trunk.md`；主仓 ADR＝本目录 `docs/adr/`。

## 背景

- 用户已锁定：只做市政污水；矿井水不进入新导航、路线模板、规范认证、测试
  验收或新主干适配（规划 §1.1）。
- 用户已锁定矿井水边界：不注册、不依赖、不构建、不验收；既有源码暂时冻结
  留作参考，不擅自删除，不用长期 feature flag 维持双轨（规划 §1.2）。
- 落仓时点旧面现状：units_lib 注册面含四业务线（UNIT_LINES=("municipal",
  "mine_water","sludge","conveyance")），mine_water 8 个单元包、内核多处显式
  分支/字段、数据面 mine 条目、测试锁面 mine 相关条目（台账 §2.5 只读扫描
  在档）。**冻结保留是本件决策，不是已执行的删除**。
- 需求锚点：REQ-01（主责 WP1、WP8）（规划 §3.5；登记册 REQ-01.1～REQ-01.4）。

## 处置关系

新增（无被替代者）。对主仓现状的动作是"注册边界切换"，不是旧面退役：目录
注册面不在退役台账删除面内（台账 §2.1 目录面行注明"切换非退役"）；矿井水
冻结源码不属于 REQ-16 引用清零的删除面（台账 §2.5）。本件不写"旧面已停用"
"全仓已无矿井水"——旧四线物理包按方案 A 冻结存续至各退役波次。

## 决策（已决项）

| # | 决策 | 理由（来源） |
|---|------|------|
| 1 | 新主干只注册 municipal；矿井水单元包不进入新注册边界 | 规划 §12 WP1 实现 2；登记册 REQ-01.1（上游规划 §1.1） |
| 2 | 新生产主干的注册、依赖、构建与验收闭包零矿井水引用；扫描域＝新主干代码、构建产物与发布面；冻结参考源码及其锁定测试物理保留，不属该闭包。**【U-5 已裁定 2026-11-22】**新主干发布产物（wheel/镜像/发布清单）不得含矿井水功能代码、数据、测试或验收条目——不允许 dormant bytes 放宽口径；旧版镜像只作为明确区分的旧面制品存续分发 | 登记册 REQ-01.2（上游规划 §11.3-1）；U-5 用户裁定（快照 approvals.wp1_pre_adjudications） |
| 3 | 冻结语义：源码与在档测试文件保留原位，不进入 REQ-16 引用清零的删除面；冻结期间不动测试锁面；如需移出锁定集走测试锁人类流程，代理不自行重锁 | 台账 §2.5；登记册 REQ-01.2；规划 §11.3-10 |
| 4 | WP8 复核"四不"状态并确认冻结源码保留位置；发布清单与全部 REQ 最终追踪无矿井水功能、构建或验收条目（冻结保留声明除外） | 规划 §12 WP8 细化规划 3；登记册 REQ-01.3/REQ-01.4 |
| 5 | 数据面旧 mine 条目（coefficients/removal_rates.yaml 等、constraint_kb）留档不删；新数据包版本不再被新主干消费 | 台账 §2.5 |
| 6 | 不用长期 feature flag 维持双轨；不以删除矿井水源码为切换动作——冻结不等于删除 | 规划 §1.2；台账 §2.5 |
| 7 | **【U-3 已裁定 2026-11-22，用户裁定＝方案 A】**旧注册器 `UNIT_LINES`/`discover_units` 四线行为冻结保留至各旧面退役波次（目录面@WP2），WP1 不改旧注册常量、不触碰锁定测试；"从 UNIT_LINES 移除 mine_water"不作为 WP1 动作。WP1 的切换动作＝建立只含 municipal 的新版本化注册边界并使新主干闭包与旧注册面切断。sludge/conveyance 以市政产品域支持性类型归入 municipal 定义集（U-6 同日裁定） | 用户裁定（快照 approvals.wp1_pre_adjudications）；registry-boundary §1.3/§2 与实验记录（方案 B 实测 52 锁定失败/错误、31 用例不再收集——实验证据，非已执行方案） |

## 落仓补记：闭包与制品现实（2026-12-08；摘要值不内联）

新主干闭包与发布链已在仓内建成并验收，**一切摘要值、版本号与镜像引用以
`deploy/municipal-release-manifest.json`（现态 released）为唯一权威登记处，
本文不内联、不复制摘要**（一事实一处维护）：

- 依赖切断执法：import-linter forbidden 契约（新旧分层与 WP1 隔离面；契约
  枚举以 `core/pyproject.toml` 为准）＋新主干允许清单
  （`scripts/wp1_closure_sources.py` 登记集）。红证探针（隔离副本注入后契约
  BROKEN）在档（C-20/M3 勘误记录）。
- 闭包门禁四子命令：`scripts/check_municipal_closure.py` 的
  source/wheel/image/acceptance（无参缺省＝manifest 驱动 source 门）；
  source 门 16 入口闭包实测 exit 0。正允许清单与扫描规则以
  `scripts/README.md` §check_municipal_closure 为准。
- 发布链：prepared 上下文 → wheel 构建 → 仓外隔离安装复核 → 契约 OCI 镜像
  构建 → released 三槽对账登记 → 归档（仓外归档 tar 与校验和记录属过程区
  证据，在档不进本仓）。唯一 wheel 与契约 OCI 的摘要、版本、镜像引用均以
  发布清单为唯一权威登记处，本文不写值。
- **OCI 性质＝契约交付物，非运行镜像**：`Dockerfile.municipal-contracts` 产物
  无 Cmd/Entrypoint，不承载可运行服务；与 legacy 双容器运行镜像
  （`deploy/compose.yml`）是两类制品，不混写（详见 `docs/municipal-trunk.md`）。
- install_verify_tests：47 件值集自 C-19 #3（2026-12-06）冻结，现值以发布
  清单为准；后续增删须新裁决（连带 wheel/镜像重建链）。
- 方案 A 口径：旧注册器四线冻结保留至各退役波次（决策 7）；方案 B 仅作裁定
  时的对照实验证据，**不写为已执行**。

## 待定项

| # | 待定项 | 责任波次 |
|---|---|---|
| 1 | 内核多处 mine_water 显式分支/字段的逐项处置（app_assembly mine_ 键名前缀、contracts/drawing_projection_mine.py、contracts/manifest.py 业务线字段枚举、registry/dimension_specs mine 参数档、solution/app_influent mine_water_input 标志键）；相关文件是否保留冻结 | **已由 WP1 细化规划给出**（registry-boundary §3，U-3＝方案 A）：旧文件冻结保留、新主干整体切断、逐项处置随各旧面退役波次（目录面@WP2、计算链@WP3/WP4、空间@WP5）；改锁定测试须走测试锁人类流程 |
| 2 | 冻结参考源码保留位置的正式登记（WP8 发布清单引用对象） | **pending/WP8**（登记册 REQ-01.3 主责 WP8）：本波只登记现状路径与 WP8 责任，不伪造最终保留位置批准 |

## 后果

- 验收证据：REQ-01 的最低验收证据为注册/依赖/构建扫描与发布清单（规划
  §3.5）——现状：source 门 16 入口 exit 0；wheel/image 门与发布清单对账在
  S6-R 二轮链重建后全过（证据在档，摘要以发布清单为准）。
- 新主干导航、路线模板、规范认证、测试验收均不含矿井水（规划 §1.1）；不写
  "全仓已无矿井水"——冻结保留面仍在。
- WP8 清旧不得把"旧面清零"解释为删除该参考源码或执行其验收（规划 §12 WP8
  细化规划 3）。
- 下游波次无矿井水适配工作（规划 §1.1/§1.2）。
- 矿井水在档测试文件冻结期间保留原位、不修改（台账 §2.5）。旧 CI 对这些测试
  的执行方式：保留旧 CI 为旧面回归（registry-boundary §2 方案 A 口径），不计
  入新主干矿井水验收；只有修改、删除锁定测试或 manifest 时才进入测试锁人类
  流程。
