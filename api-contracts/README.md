# api-contracts —— OpenAPI 契约源（单一事实源）

前后端唯一耦合面（§1 架构图）：FastAPI 自动生成 → 导出入库 → orval
生成前端 TS 客户端。**禁止手写双份类型**（教训 A2：任何"手动保持
两处一致"的约定注定失守）。

## 流水线

```
server (FastAPI)                     CI 契约漂移检查
  │ uv run python -m                     │ openapi.json 与服务端实际
  │ waterprint_server.dump_openapi       │ schema diff，漂移 = 失败
  ▼                                      ▼
api-contracts/openapi.json    ────►    webapp `pnpm orval`
                                         │
                                         ▼
                            webapp/src/shared/api/generated/
                            （TS 类型 + TanStack Query hooks，禁手改）
```

## 文件规划

- `openapi.json`：服务端导出的契约快照（M2 服务实现后首次生成入库；
  **WP2-b1 2026-12-10 起为 OpenAPI 3.2.0**——3.1.1 时代 Media Type Object
  不允许 itemSchema、两条 v2 SSE 声明被生成链拒绝，3.2 正式定义之；
  决策＝ADR-040，根因与实验＝wp2 c15-research/report.md）；
- `municipal-implemented.toml`：**municipal 运行清单（B2 W2 2026-12-11）**
  ——获准上线的 /api/v2 operationId 与 S 证据定位索引；消费方＝
  `server/waterprint_server/municipal.py`（装配前读一次，与入库契约
  目录和静态提供方四向核对，任一不符阻断装配）；B2 为显式空表；
  **不是第二份 OpenAPI**——路由与方法形状只读入库 openapi.json，
  本清单只登记实现状态（哪些 ID 已验收），不含 path/响应/模型；
  现役状态：B3 期 16 存储操作全量在役；**WP2-B4 W4（2026-12-13）起
  `pullEventLog` 随真实实现同批在役（值=回环真 HTTP 锚
  test_event_replay.py::test_pull_event_log）、W5（2026-12-13）起
  `getEventStream` 同批在役（值=test_event_replay.py::test_get_event_stream，
  共 18 键）——未登即不入役**；
- 服务端启动期契约自检（main.py R3）+ CI 漂移检查双防线；
- `redocly.yaml`：契约 lint 配置（WP1 S4c，implementation-plan §3.3/§5.3，
  AC-10/AC-11）——`recommended` 加严：security-defined、operation-operationId、
  operation-operationId-unique、operation-summary、operation-4xx-response、
  no-ambiguous-paths 六项 error；`no-empty-servers`/`info-license` 关闭并随行
  注理由；`no-unused-components: warn`。版本事实：@redocly/cli 2.82.0 的
  结构校验规则名为 `struct`（1.x 名 `spec`），规则级 excludePaths 特性已在
  2.x 移除；**WP2-b1 实测 2.82.0 识别 OpenAPI 3.2 文档**（结构校验按 3.2
  元模式放行 itemSchema），维持精确钉版不升级。消费方＝webapp
  `pnpm lint:contract`（退出码非 0 即门禁红）；
- `.redocly.lint-ignore.yaml`：指针级豁免清单（S4c 主控批复 Q2/(a) 与机制
  替换批复 2026-11-25）——现值恰 8 条精确 JSON Pointer（8×
  operation-4xx-response 旧面无 4xx 集合端点），逐条随行注释写理由；
  规则 severity 全保 error，其余位置强检不变。沿革：原另有 2×struct
  FastAPI 原生 SSE itemSchema 豁免，契约迁 3.2 后 itemSchema 合法、不再
  违规，WP2-b1 随迁删除（删除后 lint 实跑 exit 0 在档；2.82.0 对已失效
  条目无未使用警告输出，豁免面与文档对账由 R8 批准面精确相等测试承担）。
  防呆：本文件再生成会整文件覆写（禁在仓配置上重跑 --generate-ignore-file）；
  lint 输出出现未使用条目类警告＝豁免面与文档漂移，须停批处置；
- `redocly-approved-surface.json`：**R8 批准面（唯一维护处，WP1-b1 S5c
  2026-12-04）**——机器可读登记批准的规则集（extends＋9 规则条目）与指针
  豁免清单（10 条）；`redocly.yaml` 与 `.redocly.lint-ignore.yaml` 是被对账
  对象，必须与本文件**逐条精确相等**（少一项、同数错指针、多一项均红），
  对账测试＝`core/tests/arch/test_redocly_surface_parity.py`（R8，
  implementation-plan §8 S5c 行）。规则/豁免变更先改本 JSON（一处维护），
  再同批改实际配置与 lint 实跑复核；人审依据＝C-15（integration-notes
  §7.18）与本登记段，理由散文不复制进 JSON。

## 契约面现状（WP2-b1 更新 2026-12-10；仓内现状叙述＝docs/municipal-trunk.md §3，决策＝ADR-039/ADR-040）

- **混合导出全貌**：`openapi.json` 为单文档 **OpenAPI 3.2.0**（WP2-b1 迁移，
  原 3.1.1）＝生产 app 反射面 ∪ WP1 声明清单（merge 三断言：路径/
  operationId/组件）。现值 **76 paths／87 operations**（`info.version`=
  3.0.0；组件规模以文件现值为准）＝旧面 42 paths/47 operations 逐值保全
  ＋/api/v2 **34 paths/40 新操作**（b1 时点数 74/84/37 为历史记述，见
  docs/municipal-trunk.md §3）；运行期
  `/openapi.json` 仍为纯反射面，合并只发生在 dump 落点。唯一生成入口＝
  `python -m waterprint_server.dump_openapi`（server 目录；禁手改）。
- **冻结面字节锁**：openapi.json 只能由 dump 入口重生成；CI server job 常驻
  「重生成与入库件逐字节比对」零漂移步（dump_openapi R1——即上图"CI 契约
  漂移检查"）。
- **orval 生成客户端一致性（WP2-b1 收口）**：orval 精确钉 8.52.0（package.json
  去 ^），对 3.2 冻结件生成 exit 0，首次产出完整 v2 客户端（生成树 158→463
  文件）；AC-11 双干净检出（同 commit 两 worktree）生成逐文件 SHA-256 全等，
  生成检出 build/vitest/check_webapp 绿（check_webapp 词法门当时在册，已随
  2026-12-11 宪法收敛批退役——现行 AC-11＝双干净检出生成一致性＋build/
  vitest＋生成客户端契约测试，不含词法门）——生成一致性与判别键口径闭合
  （28 判别器逐一判别键必选、`kind?` 仅 GET /api/v2/runs 查询过滤合法可选）。
  **SSE 负载类型面（已处置，2026-12-10 主控追问裁决规则 2）**：8.52.0 生成的
  TS 流类型＝itemSchema 整帧（`GetEventStream200.data: string`），`data.contentSchema`
  的 `$ref EventEnvelope` 未解引用——上游 #4696 未进任何已发布版（内联
  contentSchema 对照实验同形，缺陷非 $ref 特异；#4693 的 transformEvent/
  jsonReviver 均无输出侧类型配置面且类型保持）。**处置＝唯一适配点类型桥**：
  `http.ts parseSseEventEnvelope`（最小运行时形状校验＋generated EventEnvelope
  类型交还；兼容整帧过渡形态），生成物零改；v2 SSE 消费（B7–B9 起）一律经桥，
  非法形状抛 SseEnvelopeMalformed；类型面红绿对＝无桥直用 TS2740 vs 经桥
  exit 0。运行时负载形态另经输运夹具验证正确（http.sse.test.ts 10 测）。

## 规则

1. openapi.json 只能由 `dump_openapi` 重新生成，禁手改；
   - 知情决策注记（EXPD 挂账收口·ENG-L 2026-09-09）：`GET /api/exports/{file_name}`
     的 200 面 application/json 为空 schema——文件流端点无 JSON 响应模型可声明，
     生成形态如此，非缺陷；orval 生成物不受影响。响应形态变更须走契约面流程
     （openapi 漂移检查会如实拦截）。
2. 前端引用的任何类型必须来自 generated/（评审拒绝手写 interface
   复制服务端模型）；
3. 契约变更 = 重新导出 + orval 重跑 + 前端类型错误清零，一个提交内完成。
