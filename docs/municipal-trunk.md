# municipal 契约主干现状（municipal-trunk）

> 定位：本文件是 WP1 新主干（municipal-only 契约面）的**仓内现状叙述**——
> U-5 严格制品口径；与旧面双时态并存，旧面退役按台账逐波办理（§6）。
> 决策详情：ADR-029（领域模型）/ADR-030（canonical 与哈希）/ADR-031
> （municipal-only 与矿井水冻结）/ADR-032（ConditionPlan）/ADR-039（契约
> 单源）。回链：架构总览见 [docs/architecture.md](architecture.md)；旧面
> 挂账见 [docs/known-issues.md](known-issues.md)。
> **本文不内联任何制品摘要值**：wheel/OCI/发布清单的摘要、版本与镜像引用
> 以 `deploy/municipal-release-manifest.json`（现态 released）为唯一权威
> 登记处（一事实一处维护）。

## 1. 定位与边界

- 新主干＝municipal-only：只注册市政污水；sludge/conveyance 以市政产品域
  支持性类型归入 municipal 定义集（U-6）；矿井水冻结（ADR-031：不注册、
  不依赖、不构建、不验收）。
- U-5 严格制品口径：新主干发布产物（wheel/镜像/发布清单）零矿井水功能
  代码、数据、测试或验收条目——不允许 dormant bytes 放宽口径；旧版镜像只
  作为明确区分的旧面制品存续分发。
- 矿井水冻结语义：源码与在档测试物理保留原位（不是删除、不用长期 feature
  flag 维持双轨）；正式保留位置登记归 WP8（ADR-031 待定 #2）。
- 旧面四线（municipal/mine_water/sludge/conveyance，32 物理包＋_template）
  按方案 A 冻结存续至各退役波次（目录面@WP2、计算链@WP3/WP4、空间@WP5；
  registry-boundary §3）；退役台账＝wp0 `retirement-ledger.md`（过程档）。

## 2. 契约层结构

L0 contracts（自下而上，ADR-029/030）：

```
canonical JSON v1（唯一 canonicalizer＋公开向量，ADR-030）
  → 公共基座（schema_common：受限 JSON 值域/日历真实时间戳/不可变深冻结）
  → 领域 Schema（五主对象/DesignRevision/CaseVersion/boundary_signature/
    ConditionPlan/Run/Result/Draft/ViewState——domain-schemas §3~§12）
  → 事件与状态机（事件类型全目录 events §2；Run/AiTurn/Approval/Artifact
    状态机与取消/重启对账——state-machines §1~§5）
  → 评价验证（CandidateEvaluation/验证依赖/ArtifactDescriptor/交付门——
    evaluation §3~§6）
  → AI 会话与空间（ai_schema/spatial_schema）
  → 来源集与前像指纹（ResultSourceSet 防环＋跨 kind 一致性＋export 前像
    ——hashing §8；前像件 preimages_*/derived_preimages/result_fingerprints）
```

- L1 registry：municipal 装载——注册快照
  `data/municipal/registry-structure-1.0.json`（registry_version=
  municipal-structure-1.0；24 类结构目录，definition_status=pending；171
  参数槽经 parameter_spec_refs 引用；quantity_policies 数量政策件伴生）。
  重放依据＝registry_version + unit_definition_hash + actual_dependency_index
  （registry-boundary §6.1）。
- 实现边界：WP1 只落契约基座（含深冻结/值域/来源一致性执法，S6-R 整改后）；
  SQLite/CAS/Repository/UoW 与重算执行归 WP2（ADR-029 实现锚点节）。

## 3. API 契约面

- 单文档混合导出（ADR-039；版本迁移＝ADR-040）：`api-contracts/openapi.json`
  ＝OpenAPI 3.2.0（WP2-b1 2026-12-10 迁移，原 3.1.1——3.1 的 Media Type
  Object 不允许 itemSchema，两条 v2 SSE 声明形状零改随版本合法化），
  **76 paths／87 operations**＝/api/v2 **34 paths/40 新操作**＋旧面 42
  paths/47 operations 逐值保全并存；`info.version`=3.0.0；组件规模以文件
  现值为准。b1 时点数 74/84/37 系该批交付时的历史记述，非现值（WP2-b2
  D2/B 扩展后清单轴为 34/40）。唯一生成入口＝server
  `dump_openapi`（反射面 ∪ 声明清单；禁手改）；运行期 `/openapi.json` 仍为
  纯反射面。
- 冻结面字节锁：CI 常驻"重生成与入库件逐字节比对"零漂移步（ADR-039 决策 7）。
- 契约 lint：Redocly CLI 钉版 2.82.0（WP2-b1 实测识 3.2 文档，维持钉版）；
  R8 批准面三向精确相等；指针级豁免现值恰 8 条（原 10 条中 2×struct
  itemSchema 豁免随 3.2 合法化删除；消费命令＝webapp `pnpm lint:contract`；
  api-contracts/README 有登记细目）。
- 判别键：28 判别器逐一断言判别键必选（`kind?` 仅允许出现在 GET
  /api/v2/runs 查询过滤参数模型）。
- orval 生成客户端一致性（WP2-b1 收口）：orval 精确钉 8.52.0，对 3.2 冻结
  件生成 exit 0，首次产出完整 v2 客户端；AC-11 双干净检出生成逐文件
  SHA-256 全等＋build/vitest 绿（当时词法门 check_webapp 亦绿——该门已随
  2026-12-11 宪法收敛批退役，现行 AC-11＝生成一致性＋build/vitest＋
  生成客户端契约测试）；mutator SSE 分轨（原始
  Response 直通）经环回输运夹具验收。**SSE 负载类型面已处置**（主控追问
  裁决规则 2，2026-12-10）：8.52.0 流类型＝itemSchema 整帧、`data.contentSchema`
  $ref EventEnvelope 未解（上游 #4696 未进任何已发布版，内联对照同形；
  #4693 transformEvent/jsonReviver 均无输出侧类型配置面且类型保持）——
  处置＝唯一适配点类型桥 `http.ts parseSseEventEnvelope`（最小运行时形状
  校验＋generated EventEnvelope 类型交还，生成物零改；v2 SSE 消费一律经
  桥——B7–B9 前置约定）；类型面红绿对＝无桥 TS2740 vs 经桥 exit 0，
  运行时负载形态夹具实证正确。
- 运行时实现（B2 W2 起装配通道；B3 W2–W4 2026-12-12 起逐波挂载 16 操作）：
  隔离生产装配工厂 `server/waterprint_server/municipal.py`——
  `create_app(settings)` 按运行清单 `api-contracts/municipal-implemented.toml`
  驱动挂载，装配前四向核对（D＝入库契约目录、I＝运行清单实现 ID、
  C＝静态业务提供方、A＝成品有效路由；要求 I⊆D、C=I 双向、A＝D[I] 投影），
  任一不符即阻断。清单自 B2 显式空表逐波登记至 16 键，每键值＝可实发
  HTTP 的 S nodeid：W2 八项（#1–5/9/10/14 项目与分页）、W3 三项（#6/7/8
  设计版本）、W4 五项（#11/12/13/15/16 案例与布局；#序号＝WP1 api-contract
  §4.2 操作行号）。未挂 24 项运行期仍按不存在取 404（无 501/health/握手，
  不使 40 条声明自动变为路由），旧面工厂（main.py）零共享；契约先行
  （先契约后实现）为有意设计，非"已实现未登记"。存储运行时锚点见
  ADR-029「实现锚点」。
- 正式启动入口（B2 W4 2026-12-11 起）：`python -m waterprint_server.municipal`
  （main()）——get_settings 一次配置→create_app 四向核对→uvicorn 监听同一份
  重验通过的 host/port（配置与监听同源，无独立绑定覆盖通道，不支持
  "module:app" 字符串形态）；配置或运行清单非法在任何监听副作用之前以
  配置/装配原因非零退出，stderr 单行脱敏提示（不输出 ValidationError 原文、
  整个 settings、凭据与 traceback 输入值）；正常启动经 lifespan 在监听前
  开运行根并迁移（存储就绪才提供服务，失败不提供服务——W1 起，见
  ADR-029「实现锚点」与 docs/municipal-storage.md §2），不启进程池；
  默认 127.0.0.1:8000。启动屏障与回环 HTTP 由 S 件
  `server/tests/wp2/test_municipal_entry.py`（5 nodeid）实测：非回环（含通配）
  ＋空 token、短 token、坏运行清单（缺件/坏版本/有 ID 无提供方）逐例零 bind
  且 stdout/stderr 均无标记，公开工厂对 model_construct/model_copy 非法对象
  在装配前拒绝；回环真 HTTP 冷启动对 D−I GET 负例取 404（非 501/成功），
  旧面 /api/meta、/api/runtime、/docs、/openapi.json 隔离。
- H5 媒体反射常驻对照（B2 W5 2026-12-11 起）：`core/tests/server_contracts/
  test_wp2_media_reflection.py`（4 nodeid）按附录 A 原生路由声明形态
  （SSE＝AsyncIterator[EventEnvelope]＋EventSourceResponse；binary＝显式
  application/octet-stream＋format: binary）与入库 200.content 逐对象对拍——
  两条 SSE（getEventStream/streamAiTurn）data contentSchema 必为
  EventEnvelope 引用、AsyncIterator[str] 变体不等；两条 binary
  （downloadArtifactContent/downloadArtifactAuditView）仅精确声明相等，
  FileResponse 原生（content 缺席）/普通 Octets（仅 string）/去 format 变体
  均不等；期望登记＝docs/norms/municipal-assembly.md MEDIA 组。

## 4. 闭包与发布链

- 闭包门禁四子命令（`scripts/check_municipal_closure.py`）：source／wheel／
  image／acceptance；**无参缺省＝manifest 驱动 source 门**（16 入口闭包，
  实测 exit 0）。正允许清单与扫描规则细目见 `scripts/README.md`。
- 制品链（S6-R 二轮链重建后现态，摘要不内联）：prepared 上下文 → wheel
  构建 → 仓外隔离安装复核（`python -I` 16 入口探针＋SHA 对账）→ 契约 OCI
  构建（`deploy/Dockerfile.municipal-contracts`）→ image 预扫 → released
  三槽对账登记 → 归档（仓外归档 tar 以 -rN 后缀追加不覆盖，校验和记录在
  档——过程区证据，不进本仓）。
- **OCI 性质＝契约交付物，非运行镜像**：无 Cmd/Entrypoint，不承载可运行
  服务；与 legacy 双容器运行镜像（`deploy/compose.yml`）是两类制品，不混写。
  唯一 wheel 与契约 OCI 的摘要、版本、镜像引用均以发布清单为唯一权威登记处。
- **运行入口与契约制品分记（B2 W2 起；W4 起入口可开发态真实启动）**：municipal
  运行工厂（`server/waterprint_server/municipal.py`）与其运行清单
  （`api-contracts/municipal-implemented.toml`）**不在**本契约 wheel/OCI
  制品内（发布清单 entries 未含，不宣称已在制品中）；W4 落地的正式启动入口
  仅经 S 回环测试实测（127.0.0.1 临时端口），可启动的 municipal 运行制品
  （含工厂的镜像/入口打包与冷启动验证）另批办理，届时按制品护栏重开允许
  上下文，不借契约槽签发。
- install_verify_tests：初版 47 件值集自 C-19 #3（2026-12-06）冻结；宪法
  收敛批（2026-12-11）随 boundary 测试件退役减至 46 件——现值以发布
  清单为准，增删须新裁决（连带 wheel/镜像重建链）。
- CI 接线（S5c）：gates job 经 run_gates 自动获得无参 source 门；server job
  契约零漂步；webapp job `lint:contract` 步；独立 wp1-closure job 单列全链
  ——acceptance 步 CI 不消费双 JUnit（U-4 基线已于 2026-12-09 批准落盘
  并入锁；CI 消费须以受控清单副本＋sha256 显式输入另行报批，fail-closed
  口径不降）；旧双容器镜像构建显式 legacy 标识。

## 5. 测试与验收现状

- 已落地面：契约镜像测试与公开向量在档（`core/tests/contracts/`＋
  `vectors/`；向量总数口径以 test_canonical_json 唯一 ID 断言为准）；常驻
  正负例与判别键断言；哈希卫生与闭包判定的 fixture 常驻件。
- 已知边界（C-19 #4 登记，非缺陷、不构成 FAIL 面）：
  1. 零字节目录头与同路径普通文件并存＝同行为 pass（050 冻结语义"纯目录
     披露即过"；无预登记义务要求拒、实际不可安装无泄漏面）；
  2. 版本不可得时 wheel 静默跳过与镜像不符命中两处口径不对称（既有行为，
     B4 件零 diff 保护）；
  3. 重名成员文本扫描逐头读字节系纵深防御（18 形态×两态实测重名命中必
     fail）。
- shim 对账工具既有缺陷（工具面，非制品面）：对账结论 DRIFT 13 条，全部为
  「成功记录 origin 须为字符串（dump 合同；实见 None）」双侧对称 origin 形状
  问题（S5 收尾波判定核收紧而 dump_faces 未同步处理 builtin-module 名）；
  **零真实 rig/dev 漂移**（比较器两侧数据逐名恒等）；工具零 diff 红线本波
  不修，修复归后续工具波（S6-R 复验 §6.1 记录在案）。
- not_run 清单（如实，未执行未宣称）：live Docker/远端 registry；
  released-image 摘要对账（传输替身在档）。acceptance 基线已经 U-4
  （2026-12-09）批准落盘（core/tests/arch/wp1_acceptance_baseline.txt），
  S7b（2026-12-10）入锁、S7c §7.3 正式验收 6/6 pass（core 1610＋server
  276，nodeid 双向恰等）；WP2-b1 版本迁移随迁基线恰一行参数化 nodeid
  （红绿在档），正式验收复跑 6/6 pass（core 70 文件 1610＋server 10 文件
  276，xunit1 双 JUnit，2026-12-10）。
- 远端 CI 终值（S7c 分列登记，2026-12-10 run 48457012461@de1a958，旧 CI 面
  与 WP1 独立验收分开记）：内核质量 3.12/3.13/3.14、服务层 3.13/3.14、
  架构门禁（含 `[TEST-LOCK]` 信任根守卫 CI push-range 实证）、WP1 闭包
  source/wheel/image、智能体套件、依赖审计、性能基准全绿；前端构建与
  镜像构建红＝pnpm orval 对 v2 SSE itemSchema 规格校验拒绝（两 job 同根，
  C-15 挂账 WP2，非 S7b/S7c 引入——dbc5e51 前已红）。
- 追修后终值（2026-12-10 run 48467098789@325af3b，arch 夹具时间熵 flake
  根除＝gzip `mtime=0`＋writestr 固定 `date_time`，本地 100/100 循环实证）：
  与上轮逐 job 同形——上述十 job 全绿（原偶发红位内核 3.12/3.13 远端转绿），
  仅前端构建/镜像构建两红维持（orval×itemSchema，C-15→WP2，非新增回归）。
- WP2-b1（2026-12-10）本地实证：契约 3.2 迁移＋orval 8.52.0 再生后，前端
  构建/镜像构建两红的根因（orval 对 3.1.1＋itemSchema 输入校验拒绝）在
  本地消除——生成 exit 0、build/vitest/check_webapp 绿、lint:contract 绿
  （8 豁免面）。
- WP2-b1 远端终值（2026-12-10 run 48554638989@5d6d349，推送后实跑）：
  12 job 全绿——前端构建/镜像构建两红转绿，orval×itemSchema 根因远端
  实证消除，C-15 销账终值；released-image 仓外归档随推送补齐（过程区
  `wp2/b1/raw/artifacts/`，tar 内 OCI digest＝清单槽＝daemon `.Id`
  三方恰等，image 门复跑 8 pass）。
- WP2-B3（2026-12-12/13）本地实证：`server/tests/wp2/` S 件 71 nodeid
  全绿、L 全目录 --noconftest 320 passed（运行清单 16 键活态断言 I＋契约
  切片 17 参数 C）、ARCH 7 passed、REG 完整（登记全建、PENDING=0）；16
  操作各恰一 S 锚（清单键值＝实发 HTTP nodeid，collect/JUnit/清单三方
  对账）。F1 迁移/CAS 七断点、F2 八断点（版本侧五＋提交边界三）与三族
  首发竞争（409 竞争桥接）原始记录在档。实现独立审核（两轮整改：幂等
  作用域按父项目解析、名额生命周期全出口恰释放、锁忙等转 503
  storage_unavailable、声明常量迁清单面外登记件）终局 PASS；CI 同序
  覆盖率两态 92.98%/94.37% 过 92% 门。证据指针＝工作区过程区
  `wp2/b3-impl/`（仓外，不入本仓）。
- 测试重锁：WP1 新增测试件已批末重锁（S7b 2026-12-10：37 根全清单，
  393→481 键，禁 `--prune`）；WP2-B2 批末 481→484（2026-12-11）；
  WP2-B3 批末 484→500＝16 新键＋2 改键（2026-12-13，主控 [TEST-LOCK]，
  机器核验 482 旧键哈希逐值全等）。

## 6. 与旧面关系

- 双时态纪律：本文件与 architecture.md 均不将旧面写为即时停用、即时退役或
  矿井水已全仓移除（docs-design §7.2 禁止措辞族）；旧面存续以台账为准
  （ADR-031 决策 7 方案 A）。
- 退役三要件：新切片验收、引用归零、人工批准（台账 §1）；逐波办理，本文不
  预告删除动作。
- 旧注册器冻结（U-3）：`UNIT_LINES`/`discover_units` 四线行为冻结保留至各
  旧面退役波次；WP1 不改旧注册常量、不触碰锁定测试。
- 过程区指针：退役台账、注册边界细化（registry-boundary）、集成裁定
  （C-15/C-19/C-20，integration-notes）均在工作区过程档（wp0/wp1/），
  正文不复制进本仓。
