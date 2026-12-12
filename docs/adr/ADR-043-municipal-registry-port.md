# ADR-043：municipal 注册适配射击孔（registry_port 四条精确装配边）

- 状态：**已接受（WP2-B3 批，2026-12-12）**——用户明示采纳射击孔方案（组
  合边裁决路线）；实施规格唯一来源＝dev-troupe 过程区
  `wp2/b3-design/design.md` §2.2 与 b4-design 送审修订版（r2 PASS）。本
  ADR 是 UF-33 的一次精确组合边裁决，不是首发竞争 ADR（首发竞争归
  ADR-041 决策 3，本 ADR 不涉及其裁决内容，不修订 ADR-029/031/032）。
- 引用约定：UF-33 机器面＝server/pyproject.toml「core 调用只经
  waterprint.app 与 waterprint.contracts」forbidden 契约；注册生产入口
  ＝core/waterprint/registry/{municipal,municipal_design_revision,
  municipal_package,quantity_policies}.py 的既有公开函数；图形登记＝
  docs/structure-graph.md §1b。

## 背景

- WP2-B3 的 #6 版本发布必须在服务端装载并校验 municipal 注册快照与数量
  政策；core/waterprint/registry/ 四个具名模块已有专门生产入口，但
  UF-33 禁止 server 直连 waterprint.registry，且旧 `waterprint.app` 不
  是隔离的 municipal 门面（app_assembly 还加载旧 graph/units_lib）。
- 备选路线（未被采纳，留档）：另立 `core/waterprint/app_municipal_
  versions.py` 作 L4 正门，纳入 core/pyproject 的 layers，server 只调正
  门；代价是 core 新件/登记、独立测试与 released 输入命中同窗重建。经
  2026-12-12 用户裁决采射击孔方案，本备选不实施。

## 决策

| # | 决策 | 内容 |
|---|------|------|
| 1 | 射击孔位置 | 唯一孔位＝`waterprint_server.services.municipal_registry_port`（W3 建件，单一模块）；除它之外 server 任何模块对 waterprint.registry 仍必红 |
| 2 | 四条精确装配边 | `municipal_registry_port` → `waterprint.registry.municipal`（装载注册快照）、→ `waterprint.registry.municipal_design_revision`（校验设计修订投影）、→ `waterprint.registry.municipal_package`（校验包实例）、→ `waterprint.registry.quantity_policies`（取已登记数量政策）；逐边显式 `ignore_imports`，不加包通配、不开子模块面 |
| 3 | 限制 | 其余服务/子模块不得经该孔直连；registry_port 只装载、校验、转公开 RegistryError、取 policy，不在 server 重写 registry 或经动态 import/调用旧 flows 绕过；legacy 发现/计算路径保持必红 |
| 4 | 落地窗 | 四条 ignore_imports 与 municipal_registry_port 模块本体随 WP2-B3 W3 落地（本 ADR 先行登记裁决与层归属）；落地时独审以合法四边及「别的服务→同一模块」「本件→旧 registry 其他子模块」两反例实跑 |

## 影响

- server/pyproject.toml 自 WP2-B3 W0 起在 layers 契约单列
  `waterprint_server.municipal_assembly` 层（装配根之下、routers 之上）
  ——这是分层声明变更，不新增运行时依赖，依赖列表与 uv.lock 不变。
- 文档同步：docs/structure-graph.md §1b（municipal→assembly/routers/
  services/settings 边）、docs/architecture.md §2.1/§3.1/§4.1（municipal
  细节承接 docs/municipal-storage.md）。
- 未验边界：W3 落地前四条边未实际生效；任何在 W3 之前出现的 server→
  waterprint.registry import 仍是违规，不由本 ADR 追认。
