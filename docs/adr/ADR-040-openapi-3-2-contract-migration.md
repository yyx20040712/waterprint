# ADR-040：契约文档版本迁移 OpenAPI 3.1.1→3.2.0（SSE itemSchema 合法化）

- 状态：**已接受（WP2-b1 契约迁移批，2026-12-10）**——用户批准 D1=B（WP2
  立项 §10 裁决记录）；修订 ADR-039 决策 2（文档版本字面）、决策 3（指针
  豁免 10→8 条）、决策 5（AC-11 移交状态）；无被替代者。
  2026-12-11 注记：D4 提及的 check_webapp 为 WP2-b1 当批实测（该词法门
  已随宪法收敛批退役）；后续网络检查口径见 ADR-042。本件不替代 3.2
  迁移、不改写历史通过结果。
- 引用约定：根因与实验＝wp2 `c15-research/report.md`（C-15 研究报告）；
  裁决记录＝wp2 `implementation-plan.md` §10（D1=B）；其余同 ADR-039。

## 背景

- 冻结契约（3.1.1）的两条 v2 SSE 声明（#27/#32）复刻 FastAPI 原生形状：
  `text/event-stream` 媒体对象用 `itemSchema` 承载事件壳，
  `data.contentSchema=$ref EventEnvelope` 描述负载。OAS **3.1.1** 的
  Media Type Object 以 `unevaluatedProperties:false` 拒绝 `itemSchema`
  （未定义字段）；该形状在 3.1 下自始非法，Redocly struct 规则与 orval
  输入校验（@scalar/openapi-parser）同源拒绝——CI 前端构建与镜像构建
  两红挂账 C-15，随 WP2 处置。
- OAS **3.2.0** 正式定义 Media Type Object 的 `itemSchema`，并明确 SSE
  `data` 可用 `contentMediaType`/`contentSchema` 描述负载；声明形状无需
  任何改写即合法。
- C-15 研究给定两条路线（生成器内存投影 vs 唯一契约正式迁 3.2），用户
  裁决取 B：唯一契约正式迁移 3.2（含必要锁测/闭包/Redocly/制品链处置）。

## 决策

| # | 决策 | 内容与锚点 |
|---|------|------|
| 1 | **唯一契约版本 3.2.0**：`api-contracts/openapi.json` 的 `openapi` 字段 3.1.1→3.2.0；声明层唯一版本源＝`server/waterprint_server/services/openapi_catalog_common.py` 的 `OPENAPI_VERSION`（merge 形状检查同源），装配处 `app.openapi_version` 同步。两条 SSE 声明形状**零改**（dump 双跑 cmp 逐字节一致，diff 恰为版本一行）。运行期 `/openapi.json` 纯反射面与 `info.version=2.0.0`（Q11 双时态）不变 | dump 唯一入口不变（ADR-039 决策 7）；wp2-b1 dump 证据 |
| 2 | **锁测/闭包门最小随迁**：server_contracts 五件的版本字面与合成反射面、merge 拒绝消息、`scripts/wp1_closure_openapi.py` 版本面字面、验收基线恰一行参数化 nodeid 随迁；红绿证据在档（旧断言 6 红→改后 119 绿）。其余 481 键零改零删；重锁归主控批末 `[TEST-LOCK]` | wp2/b1/raw 红绿记录；锁面差量清单随批呈报 |
| 3 | **Redocly 维持 2.82.0 钉版**：实测 2.82.0 识别 3.2 文档（结构校验按 3.2 元模式放行 itemSchema），**不升级**；原 2 条 struct itemSchema 豁免因不再违规而**删除**（红线＝删除后 lint 实跑 exit 0 且恰报 8 条豁免；反向探针证 operation-4xx 规则仍命中），指针豁免面 10→8 条；R8 批准面三向精确相等对账随迁 | api-contracts/redocly-approved-surface.json（唯一维护处）；对账测试 3 红→5 绿在档 |
| 4 | **orval 精确钉 8.52.0 并再生**：3.2 冻结件生成 exit 0，首次产出完整 v2 客户端（生成树 158→463 文件；旧树系 S4c 回退复原的 legacy 面）。AC-11 双干净检出（同一 commit 两个 worktree，用后即清）锁定安装→生成→逐文件 SHA-256 全等（463 文件 0 差）→生成检出 build/vitest/check_webapp 绿——AC-11 三断言中"生成一致性/判别键口径"闭合 | webapp/package.json（去 ^）；AC-11 证据 |
| 5 | **SSE mutator 契约适配（唯一新前端行为改动）**：orval 8.52 生成的 SSE 函数要求 mutator 返回**未读 body 的原始 Response**（生成侧自证 bodyUsed/locked，非原始即 orvalSseFatal TypeError；错误体解析、流式解析与 Last-Event-ID 重连归生成侧）。`webapp/src/shared/api/http.ts` 增 SSE 分轨：Accept: text/event-stream 请求直通原始 Response（401 先派发 AUTH_EVENT 再交还），JSON 请求路径行为零变；环回 node:http 输运夹具验收（流负载=data 字段解析、首帧即时、认证、401、重连、abort、JSON 零劫持） | http.sse.test.ts 五测；旧面 EventSource 直连轨道不变（双时态） |
| 6 | **已知缺口如实挂账（#4696）→ 类型桥处置（主控追问裁决，2026-12-10）**：orval 8.52.0 生成的 TS 流类型＝itemSchema 整帧（`GetEventStream200.data: string`），`data.contentSchema` 的 `$ref EventEnvelope` 未解引用（负载类型面）；上游修复 #4696（2026-12-06 合入）未进任何已发布版（npm latest=8.52.0，本批实测），且对照实验证明内联 contentSchema 同形（缺陷非 $ref 特异）。**配置面事实**：#4693 的逐事件转换（transformEvent）无输出侧类型配置面（生成调用不从配置接线）且签名 `(data:T)=>T` 类型保持；`override.fetch.jsonReviver` 可接线但同为类型保持——原生机制不解类型面。**处置＝唯一适配点类型桥**：http.ts `parseSseEventEnvelope`（最小运行时形状校验＋generated EventEnvelope 类型交还；兼容整帧+data 字符串过渡形态），生成物零改；消费面约定＝v2 SSE 消费一律经桥（B7–B9 前置），非法形状抛 WaterprintApiError(SseEnvelopeMalformed)；类型面红绿对＝无桥直用 TS2740 vs 经桥 exit 0 | C-15 研究报告 §1/主控补注 1；wp2/b1/raw 对照实验＋config-surface＋red-green；http.sse.test.ts 桥单测 |
| 7 | **制品链同窗重建**：openapi 输入槽字节必变 → 同一串行变更窗重建正允许上下文→唯一 wheel（core 零改动→wheel 逐字节复现，wheel_sha256 槽不变）→仓外隔离安装复核→同摘要 wheel 的契约 OCI→逐层扫描→发布清单摘要槽回填（released 口径） | WP1 计划 §7.2/§7.4；deploy/municipal-release-manifest.json |

## 后果

- CI 前端构建/镜像构建两红的根因（orval 对 3.1.1+itemSchema 校验拒绝）在
  本批消除——本地生成/构建/测试全绿；远端实证（2026-12-10 run
  48554638989@5d6d349，推送后实跑）12 job 全绿，两红转绿（C-15 销账
  终值）。
- AC-11 客户端一致性门闭合；SSE 负载类型面经唯一适配点类型桥闭合（决策 6）：
  消费方（B7–B9 起）经 `parseSseEventEnvelope` 取类型化负载，禁把生成流元素
  当整帧消费；上游 #4696 修复（生成类型自然对齐）后桥体兼容无害，仅作
  观察位。
- 3.1.1 时代的历史记录（WP1 过程档、C-14/C-15）不改写；本件与
  municipal-trunk/architecture 按双时态措辞描述版本迁移，不写旧版本面
  "即时停用"。
- 回退路径：git revert 版本迁移提交组＋dump 重入库＋orval 生成树复原旧
  legacy 面（回退即回到 C-15 挂账态，CI 两红复现——仅在上游兼容问题
  恶化时由主控裁决执行）。
