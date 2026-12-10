# ADR-041：D2/D3 第二契约变更窗（选项登记＋设置读写＋版本读基线编辑表示）

- 状态：**已接受（WP2-b2 契约演进批，2026-12-10）**——用户批准 D2/D3=B（WP2
  立项 §10 裁决记录）及 b2 细化裁决五项（同处【b2 细化裁决 2026-12-10】）；
  精确锁面差量＝10 改＋1 新＋0 删（481→482；WP1 基线 nodeid 1886→1892，
  471 键保全哈希 `e9b0d01f…` 为实施核对锚）。实施规格唯一来源＝dev-troupe
  过程区 `wp2/b2-design/design.md`（本 ADR 不复制其全部细节）。不修订
  ADR-040（3.2 迁移的历史记录保持双时态原样）。
- 引用约定：裁决记录＝wp2 `implementation-plan.md` §10（D2/D3=B＋细化五项）；
  扩表授权链＝wp1 `api-contract.md:137,157–164`（U-2→AC-4/AC-5/AC-7；
  b2 三行另附本 ADR 锚）；错误矩阵依据＝wp1 `events-errors-idempotency.md`
  §5～§7 与 L0 `error_catalog.py`（65 码/63 同步映射零改）；C-14 旧界＝
  wp1 `integration-notes.md:419–430,438`。

## 背景

- D2（客户端如何取得真实 #17 options 摘要、设置如何接 API）与 D3（保存读
  基线）按 §10 裁决取 B：完整体验——项目作用域 typed options 登记、受保护
  设置读/只写命令、版本详情 GET 提供可读取的编辑基线表示；Q7 未声明的必要
  准入/对账/过载错误按适用操作入册。
- 两个会改变方案的前提（design.md 开篇）：详情 JSON 的顶层 `snapshot_seq`
  是本次读事务可见的最高全局提交序号，不能给它挂永久不变的强 ETag 冒充两个
  表示的同一校验值（RFC 9110 §8.8.1/§8.8.3）；`ApiMeta.api_version` 是
  `Literal`（生成 TS 为字面 `'2.0.0'`），版本抬升是既有值域替换而非纯新增。
- 均不以放松旧断言解决；红绿随迁按 design §6 语句级清单执行。

## 决策

| # | 决策 | 内容与锚点 |
|---|------|------|
| 1 | **新增三操作两路径（#37–#39）**：`POST /api/v2/projects/{project_id}/run-options`（#37 registerRunOptions：四 kind 判别联合请求体本身 oneOf＋discriminator，不包 options；必填 Idempotency-Key；200＝L0 BlobRef 命令回执，恰 `{content_digest, schema_version}`）、`GET /api/v2/settings`（#38 getRuntimeSettings：脱敏状态投影 RuntimeSettingsDetail，键全集封闭）、`POST /api/v2/settings`（#39 updateRuntimeSettings：SettingsWriteRequest 严格 action 联合 set/clear；api_key writeOnly+format password、minLength 1/maxLength 4096、拒空白与控制字符；回执同一 RuntimeSettingsDetail，从不回显请求；Cache-Control: no-store）。逐操作显式 `security: [{httpBearer: []}]`；请求体上限以 `requestBody.x-wp-max-body-bytes` 登记（#37=65536／#39=32768，§1 拟初值，B10 实测后改公开边界须再走契约变更流程）；四 kind 各仅 schema_version 1.0.0；tag 新增 `v2-settings`；清单轴 37→40 操作、32→34 路径 | design §1；implementation-plan §10 细化裁决⑤ |
| 2 | **D3＝同 URI text/plain 编辑基线表示**：#7/#12/#16 三个授权详情 GET 的 `200.content` 增 `text/plain` 变体（正文＝所请求的显式版本 ID，ASCII UUIDv4、无换行、identity），仅 `Accept: text/plain` 明确优先时选择，响应必有 ETag（该不可变版本基线的强 entity-tag，可原样回送对应发布 #6/#11/#15 的 If-Match）；默认 JSON 变体**不发送**该 ETag、仍在同事务给 `snapshot_seq`。声明面：200 `headers.ETag`（required=false——OpenAPI 公共 header 表不能表达「仅某一媒体必有」，以描述＋两变体真实 HTTP 断言承载，归 B3 波验收）与 `Vary`（Accept＋Origin 合并）。#8/#13 content、列表、Draft、SSE、#36 不增加编辑 ETag；旧 If-Match 集仍仅三发布 | design §3；细化裁决② |
| 3 | **首发竞争败者诊断格＝`expected_base: ""`**：仅真实命令获准时已观测"无头"且原子竞争中另一首次发布抢先提交的 409 `save_base_conflict`（`retryable=false`、`conflict_type='version_head_advanced'`）以长度 0 的诊断字符串表示"没有原基线"——不缺字段、不传 null、不是含引号的 HTTP entity-tag、不送进 L0 当合法头；其余十字段（resource_type/resource_id/current_base/current_version_id/current_content_hash/updated_by/updated_at/winning_request_id＋conflict_type/expected_base）取获胜的真实提交。三个发布 409 在原 schema 旁追加 `examples.firstPublishRace`（完整脱敏十字段）；不以不同错误模型替换 `$ref`。普通过时 If-Match 的 `expected_base` 仍为去 OWS 的原 token | design §3；细化裁决③；L0 `SaveBaseConflictDetails`/`decide_version_publish` 零改 |
| 4 | **Q7 错误矩阵＝逐操作精确集合**：403 `permission_denied` 12 操作（#1,4,6,9,11,14,15,17,20,37,38,39）、429 `rate_limited` 3 操作（#17,37,39；必带 `Retry-After` 头 integer/minimum 1）、503 `storage_unavailable`/`service_reconciling` 26 操作（#1–21,27,28,37–39；`Retry-After` 可选）＋503 `worker_unavailable` 仅 #17。旧操作以 `extra_errors` 逐操作并入（不改七个旧基础错误档、不新增 L0 枚举、不改错误信封形状；403 不列 `cloud_blocked`、普通 503 不列 `worker_unavailable`——每码经 L0 `ERROR_HTTP_STATUS` 校验相符）；#36 与 #38 无 422；502 仍仅 #32；#22–26/#29–35/#36 等待 readiness 不新增状态。v2 错误 response 键 167→221 | design §2；细化裁决⑤ |
| 5 | **版本联动＝`info.version` 3.0.0**：`API_VERSION`（openapi_catalog_common 单一常量）2.0.0→3.0.0；`ApiMeta.api_version` Literal 与制品 `artifact.api_version` 同源联动（wp1_closure_manifest_invariants 同步）；不改 `/api/v2` 前缀、OpenAPI 3.2.0 方言、事件 schema_version、legacy 运行 0.1.0 与 legacy 客户端 1.0 握手。版本不匹配会阻断旧严格握手——属既有值域替换，按 §5 全消费方 major 路径处理 | design §5；细化裁决④ |
| 6 | **锁面与生成面随迁（红绿在档）**：10 个既有锁键按 design §6 语句级清单迁移＋新件 `SC/test_wp2_b2_contract.py`（恰 7 个固定 ID）；471 个其余旧键路径与 SHA 全等（保全哈希 `e9b0d01f…`）；`test-lock.manifest.json` 重锁归主控独立 `[TEST-LOCK]` 提交。Redocly 三件（approved-surface/redocly.yaml/lint-ignore）零变——新三操作均有 4xx、显式 security、唯一 operationId/summary，无借 `operation-4xx` 消音；orval/前端再生归波次 3 同一提交（生成树不预手编） | design §6/§7；细化裁决① |
| 7 | **制品与运行语义边界**：本窗只改契约声明数据源（openapi_* 与 scripts 字面），不挂业务路由、不实现 endpoint handler——B2（真 routes 同形）/B3（两变体 ETag 行为）/B5（#37 严格校验链）/B7（SecretStore 写换删）按各波验收；deploy 制品三槽重建归本批后续波次同窗完成 | design §7；implementation-plan §8–§9 |

## 后果

- 新段组件 278→288（新增恰十名：L0 闭包净增 CalculateOptions、ExploreOptions、
  SnapshotConditionPlanRef、DeterministicSeedPolicy、ExploreBudget；呈现层
  RegisterRunOptionsRequest、SettingsWriteRequest、SetSettingsKey、
  ClearSettingsKey、RuntimeSettingsDetail）；`BlobRef/SpatialOptions/
  ExportOptions/ExportOptionSet/DependencyVersionRef/DesignSpaceRef/
  SiteLayoutRef/VersionedSpecRef` 已在库同名零差别。
- 实际生成客户端的三详情成功类型扩大为 `Detail | string`、两判别联合四/两
  action 必选、`api_version` 字面 3.0.0——原来不收窄即取 `.snapshot_seq` 的
  源码不能无改编译（design §5：按真实消费影响上提，不称字节/类型全兼容）；
  前端随波次 3 同一提交再生并消除类型错误。
- 限额/版本支持表为送审初值（64/32 KiB、30/6 每分、四 kind 各 1.0.0），非
  既有业务政策推导；B10 实测改变公开边界须再走契约变更流程与锁面报批。
- 回退路径：撤回同一候选契约＋ADR＋测试与消费变更，恢复上次已核的完整制品
  /生成输入；不保留第二契约或第二客户端（design §8 回退条款）。
