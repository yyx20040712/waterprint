# ADR-039：契约单源与 Schema 布局（Pydantic 单源/单文档混合导出/生成客户端）

- 状态：**已接受（WP1 契约批，2026-12-08）**——新增（无被替代者；槽位顺延
  登记＝wp0 adr-replacement-matrix §1 与 K-22 裁定：api-contract 的
  AC-1/AC-3/AC-5/AC-8/AC-9/AC-11 构成"契约单源/布局/lint/变更程序"独立决策
  组，ADR-029～032 均不承接）。ADR-009 的 Schema 层修订由本件承接
  （WP3 数据层另行裁定，见 ADR-009 状态行）。
  2026-12-11 ADR-042 部分修订：仅 D8 前端网络扫描→站点登记＋审查承载；
  契约单源、Schema 布局与已由 ADR-040/041 演进的决策不变。
- 引用约定（工作区过程区文档不在本仓，一律指针引用、正文不复制进本仓）：
  契约布局与变更程序正文＝wp1 `api-contract.md`（AC-x 即其验收条目号）；
  `规划 §x.y`＝工作区 `preliminary-design.md` §x.y；裁定记录＝wp1
  `integration-notes.md`（C-14/C-15）；主仓 ADR＝本目录 `docs/adr/`。

## 背景

- 主干既定前提 P-2/P-4 要求 Pydantic 单源、单一 OpenAPI 文档与生成客户端，
  但 ADR-029～032 分别覆盖领域存储、哈希、产品边界和工况，没有承接
  "模型 → JSON Schema/OpenAPI → 生成客户端、契约版本布局与变更程序"的
  独立技术决策（adr-switch-scope §3.1；K-22）。
- 旧面已有"OpenAPI → orval 生成前端客户端、禁手写双份类型"实践
  （api-contracts/README 既有流水线）；WP1 将契约面扩为 /api/v2 新主干操作并
  立契约门与批准面，需要独立 ADR 承接。

## 决策（已决项）

| # | 决策 | 内容与锚点 |
|---|------|------|
| 1 | **Pydantic 单源**：领域模型以 Pydantic 为唯一 Schema 源，JSON Schema/OpenAPI 组件由模型派生，不维护第二份手写 Schema | 主干前提 P-2/P-4；模型身份见 domain-schemas |
| 2 | **单文档混合导出**：`api-contracts/openapi.json` 为单一 OpenAPI 3.1.1 文档＝生产 app 反射面 ∪ WP1 声明清单（merge 三断言：路径/operationId/组件）。现值 74 paths／84 operations（旧面 42 paths/47 operations 逐值保全＋/api/v2 37 新操作），组件规模以 openapi.json 现值为准。运行期 `/openapi.json` 仍为纯反射面，合并只发生在 dump 落点；server 启动期自检三轴＝路径/operationId/组件一致性 | dump 入口＝`server/waterprint_server/dump_openapi.py`（唯一生成入口，禁手改）；api-contract AC-3/AC-5 |
| 3 | **契约 lint 门**：Redocly CLI 钉版 2.82.0（2.x 结构校验规则名 `struct`，1.x 名 `spec`）；`recommended` 加严六项 error（security-defined、operation-operationId、operation-operationId-unique、operation-summary、operation-4xx-response、no-ambiguous-paths），`no-empty-servers`/`info-license` 关闭并随行注理由；指针级豁免恰 10 条精确 JSON Pointer（旧面无 4xx 集合端点 8 条＋FastAPI 原生 SSE itemSchema 2 条），逐条随行注释写理由；R8 批准面（`redocly-approved-surface.json`）为唯一维护处，与 `redocly.yaml`/`.redocly.lint-ignore.yaml` 三向逐条精确相等（对账测试 core/tests/arch/test_redocly_surface_parity.py）。消费命令＝webapp `pnpm lint:contract` | api-contract §8；C-15 §7.18 |
| 4 | **生成客户端一致性门**：前端类型唯一来源＝orval 自 openapi.json 生成的 `webapp/src/shared/api/generated/`（禁手改、禁手写双份类型）。orval 版本事实以 `webapp/package.json` 现值为准；8.31/8.48 拒绝 v2 SSE itemSchema、7.21 缺 tslib 不可执行的实验事实在档 | api-contract §9/AC-11 |
| 5 | **orval 三断言 AC-11 部分未闭合→WP2 移交**：orval 输入校验拒绝两条 v2 SSE 路径 itemSchema（与 Redocly struct 规则同源同因），候选实验（升版/跳过校验）失败后按批准回退复原（build+vitest 绿），三断言如实记 **not_run**——全事实链在档（C-15），**不记 passed**；判别键检查已精化：28 个判别器逐一断言判别键必选，`kind?` 仅允许出现在 GET /api/v2/runs 查询过滤参数模型。WP2 接收条件＝解决 orval/解析器对 FastAPI 原生 SSE itemSchema 兼容后补跑三断言＋判别键口径验收 | C-15（integration-notes §7.18）；S4c 记录 |
| 6 | **WP1 职责表生成源**：WP1 新源码文件职责＝`scripts/wp1_file_contracts.toml` 预登记 → `scripts/gen_contract_lines.py` 渲染 file-contracts 职责表标记块 → 再建源码（先登记后建源码；标记段内禁手编；`--check-wp1` 零漂校验） | file-contracts §1 生成段头注；C-03 |
| 7 | **api-contracts 冻结面字节锁**：openapi.json 只能由 dump 入口重生成、禁手改；CI 常驻"重生成与入库件逐字节比对"零漂移步；契约变更＝重新导出 + 消费面同步一个提交内完成 | dump_openapi R1/R2；api-contract §7 变更规则 |
| 8 | **前端网络调用扫描**：`scripts/check_webapp.py` 以 NETWORK_ALLOWLIST 精确文件集扫描网络调用面（白名单外命中报红；理由逐条随清单声明），防前端旁路 API 约定直连 | check_webapp 规格头 |

## 分步提交口径（s6_additions）

WP1 首次契约引入按分步提交演进，各步证据与裁定指针在档：

1. **S4b**：契约文档与契约测试（单文档合并、声明清单、启动自检、镜像测试）；
2. **S4c**：Redocly lint 门、orval 客户端生成失败与三断言 not_run（C-14/C-15
   裁定，含判别键检查精化）；
3. **WP2 待接收**：orval 三断言补跑与客户端一致性收口（C-15 移交口径）。

## 后果

- 契约面是新旧并存的双时态结构：/api/v2 新主干操作与旧面操作在同一文档
  逐值保全并存；旧面退役随台账波次办理，文档合并面不提前删除旧值。
- ADR-009 的 Schema 层原则（ParameterSpec 版本化、registry_version +
  unit_definition_hash + actual_dependency_index 可重放）按 registry-boundary
  §6 执行并由本件承接；B1～B16 数值与矿井水内容仅描述旧面/历史（WP3 裁定）。
- orval 兼容问题解决前，v2 SSE 路径的生成客户端一致性保持 not_run；任何文档
  或流程不得将其写为通过（C-15 口径不因文档同步而变化）。
