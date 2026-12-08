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

- `openapi.json`：服务端导出的契约快照（M2 服务实现后首次生成入库）；
- 服务端启动期契约自检（main.py R3）+ CI 漂移检查双防线；
- `redocly.yaml`：契约 lint 配置（WP1 S4c，implementation-plan §3.3/§5.3，
  AC-10/AC-11）——`recommended` 加严：security-defined、operation-operationId、
  operation-operationId-unique、operation-summary、operation-4xx-response、
  no-ambiguous-paths 六项 error；`no-empty-servers`/`info-license` 关闭并随行
  注理由；`no-unused-components: warn`。版本事实：@redocly/cli 2.82.0 的
  结构校验规则名为 `struct`（1.x 名 `spec`），规则级 excludePaths 特性已在
  2.x 移除。消费方＝webapp `pnpm lint:contract`（退出码非 0 即门禁红）；
- `.redocly.lint-ignore.yaml`：指针级豁免清单（S4c 主控批复 Q2/(a) 与机制
  替换批复 2026-11-25）——恰 10 条精确 JSON Pointer（8×operation-4xx-response
  旧面无 4xx 集合端点＋2×struct FastAPI 原生 SSE itemSchema），逐条随行注释
  写理由；规则 severity 全保 error，其余位置强检不变。防呆：本文件再生成会
  整文件覆写（禁在仓配置上重跑 --generate-ignore-file）；lint 输出出现未使用
  条目类警告＝豁免面与文档漂移，须停批处置；
- `redocly-approved-surface.json`：**R8 批准面（唯一维护处，WP1-b1 S5c
  2026-12-04）**——机器可读登记批准的规则集（extends＋9 规则条目）与指针
  豁免清单（10 条）；`redocly.yaml` 与 `.redocly.lint-ignore.yaml` 是被对账
  对象，必须与本文件**逐条精确相等**（少一项、同数错指针、多一项均红），
  对账测试＝`core/tests/arch/test_redocly_surface_parity.py`（R8，
  implementation-plan §8 S5c 行）。规则/豁免变更先改本 JSON（一处维护），
  再同批改实际配置与 lint 实跑复核；人审依据＝C-15（integration-notes
  §7.18）与本登记段，理由散文不复制进 JSON。

## WP1 契约面现状（2026-12-08 落记；仓内现状叙述＝docs/municipal-trunk.md §3，决策＝ADR-039）

- **混合导出全貌**：`openapi.json` 为单文档 OpenAPI 3.1.1＝生产 app 反射面
  ∪ WP1 声明清单（merge 三断言：路径/operationId/组件）。现值 74 paths／
  84 operations（组件规模以文件现值为准）＝旧面 42 paths/47 operations
  逐值保全＋/api/v2 **37 新操作**；运行期 `/openapi.json` 仍为纯反射面，
  合并只发生在 dump 落点。唯一生成入口＝`python -m
  waterprint_server.dump_openapi`（server 目录；禁手改）。
- **冻结面字节锁**：openapi.json 只能由 dump 入口重生成；CI server job 常驻
  「重生成与入库件逐字节比对」零漂移步（dump_openapi R1——即上图"CI 契约
  漂移检查"）。
- **orval 生成客户端一致性三断言＝not_run，随 WP2 移交**（AC-11/C-15 口径，
  不冒充通过）：orval 输入校验拒绝两条 v2 SSE 路径 itemSchema（与 Redocly
  struct 规则同源同因；8.31/8.48 同形拒绝、7.21 缺 tslib 不可执行、
  unsafeDisableValidation 致 mutator 坏路径），按批准回退复原（build+vitest
  绿），全事实链在档；判别键检查已精化——28 判别器逐一断言判别键必选，
  `kind?` 仅允许出现在 GET /api/v2/runs 查询过滤参数模型（required:false
  合法可选）。WP2 接收条件＝orval/解析器对 FastAPI 原生 SSE itemSchema
  兼容解决后补跑三断言＋判别键口径验收。

## 规则

1. openapi.json 只能由 `dump_openapi` 重新生成，禁手改；
   - 知情决策注记（EXPD 挂账收口·ENG-L 2026-09-09）：`GET /api/exports/{file_name}`
     的 200 面 application/json 为空 schema——文件流端点无 JSON 响应模型可声明，
     生成形态如此，非缺陷；orval 生成物不受影响。响应形态变更须走契约面流程
     （openapi 漂移检查会如实拦截）。
2. 前端引用的任何类型必须来自 generated/（评审拒绝手写 interface
   复制服务端模型）；
3. 契约变更 = 重新导出 + orval 重跑 + 前端类型错误清零，一个提交内完成。
