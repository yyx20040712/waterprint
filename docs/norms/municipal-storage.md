# municipal 存储规范摘录（WP2-B3 批测试期望登记处）

> 用途：municipal WP2-B3 批新增测试（ARCH/ST/S/L）的期望值唯一登记处
> （AGENTS「测试期望值唯一合法来源=docs/norms 规范摘录与手算对照表」）。
> 本册只登记「读哪份独立受审输入、哪个指针、哪种相等关系」与手排输入/
> 预期判定；逐 operation 字段值仍读唯一入库 OpenAPI（api-contracts/
> openapi.json），启用状态仍读唯一运行清单
> （api-contracts/municipal-implemented.toml），不另抄第二份规范。
> 2026-12-12 WP2-B3 W0 建立。分组：REG3／SETTINGS／SQL/CAS／VER／ID/WIRE／
> PAGE／PAR3；W0 只写生效段（REG3 与 SETTINGS 期望），其余组留后续波次
> 生效段——未生效组的摘录落位前，对应测试不得写期望。

## REG3（WP2 登记通道生效行——对应 core/tests/arch/test_wp2_file_contracts.py）

来源：AGENTS.md「代码组织」、ADR-016、docs/file-contracts.md §8、
docs/file-contracts-clients.md / docs/file-contracts-wp2.md、
scripts/wp2_contract_registry.py 规格头、WP2-B3 设计 §2.1（准入扩面）。
手排判定（通用不变量，沿承 docs/norms/municipal-assembly.md REG 摘录）：

- 合法登记行六列样态：`` | `路径` | 类别 | 层 | 唯一职责 | 来源契约 | 计划导出
  名 | ``（路径=仓库相对 posix 首列反引号；导出名=公开标识符顿号连接）；
  INVENTORY 行五列、无导出名格。
- 两次 `--sync-wp2` 主表与各分册逐文件字节相等；WP1 三标记块与
  wp1_file_contracts.toml 字节零变（B2 设计 §3.8 四 SHA 为基准）。
- 登记源拒绝集（任一即非零退出且不写盘）：未知类别/字段、空必填值、单元格
  注入（竖线/反引号/换行）、越准入面、重复路径、册内重复导出名、非 Python
  类别填 exports、登记面整体为空。
- 准入面（WP2-B3 设计 §2.1 扩面，W0 生效）：py 类别＝
  server/waterprint_server/municipal* 前缀（B2 原命名空间不变）＋
  waterprint_server/routers/ 与 waterprint_server/services/ 两目录直置的
  municipal_*.py（同目录准入：拒子目录、拒越目录、拒错前缀）；migration
  类别＝恰两条精确 SQL（services/municipal_migrations/001_root.sql 与
  002_versions.sql，精确枚举——拒任意 SQL、拒目录通配、拒错后缀、拒子
  目录、拒跨类冒充）；packaging 等未开放类别显式「尚未核定命名空间」拒。
- 分册索引、缺件过渡（[PENDING] 显式＋严格口径 fail closed）、导出面双向
  恰等与伪 `__all__` 拒：与 municipal-assembly.md REG 摘录同规则，仍是
  通用不变量。
- 活态期望＝**全部已生效受审规范行**的路径、分类计数和五列渲染全等
  （下表手排行是期望唯一登记处，测试不从产品 TOML 自算；恰等不是子集）。
  B2 历史 11 条的身份/类别/渲染样本冻结于
  core/tests/arch/wp2_registry_samples.py（非活态期望）；旧条只允许上述
  两条已声明职责演进（municipal-implemented.toml 与 municipal.py），
  其余旧条职责逐字保留。

<!-- REG3:EFFECTIVE:BEGIN（手排生效行清单——活态期望唯一登记处；五列=路径/类别/层/唯一职责/来源契约，组内按路径升序） -->
| 路径 | 类别 | 层 | 唯一职责 | 来源契约 |
|------|------|----|----------|----------|
| `api-contracts/municipal-implemented.toml` | config | CONTRACT | municipal 运行清单：获准上线 v2 operationId 与 S 证据定位索引（装配前读一次的显式 TOML 表） | B2 设计 §4.1 |
| `core/tests/arch/test_wp2_file_contracts.py` | test | ARCH | WP2 登记/分册闭合 ARCH 镜像测试（登记渲染零漂、分册索引、注册器拒绝集、类别门） | B2 设计 §3.6/§6.2 REG |
| `core/tests/arch/wp2_registry_samples.py` | test | ARCH | WP2 登记 ARCH 控制样本、期望读取与隔离副本夹具件（B2 手排历史样本、norms 生效行读取、登记/准入/注记探针控制样本、sync 与结构隔离副本直跑夹具；不收集 nodeid、不以工具结果作期望） | WP2-B3 设计 §6（ADR-029/041） |
| `core/tests/server_contracts/test_wp2_media_reflection.py` | test | L | municipal H5 媒体反射常驻对照（SSE 两条与 binary 两条的入库 200.content 正反对照） | B2 设计 §6.2 MEDIA/附录 A |
| `core/tests/server_contracts/test_wp2_route_parity.py` | test | L | municipal 真实入口路由 parity 比较基座（L1/L2/L3 与非空证人，期望独立读入库契约与运行清单） | B2 设计 §4.3/§6.2 PAR |
| `core/tests/server_contracts/wp2_parity_support.py` | test | L | municipal 路由 parity 通用支撑件（路由枚举、原字段与 L1/L2/L3 断言，复用 wp2_openapi_compare；不收集 nodeid） | WP2-B3 设计 §6（ADR-029/041） |
| `docs/adr/ADR-043-municipal-registry-port.md` | doc | ADR | municipal 注册适配裁决记录：registry_port 四条精确装配边、备选路线与限制（Accepted；ignore_imports 归 W3） | WP2-B3 设计 §2.2（ADR-029/041） |
| `docs/municipal-storage.md` | doc | DOCS | municipal 新格式存储架构承接文档（存储/启动/隔离操作口径与已验证边界，承接 architecture 正文细节） | WP2-B3 设计 §2–5（ADR-029/041） |
| `docs/norms/municipal-storage.md` | doc | NORMS | municipal 存储规范摘录与手排对照（REG3/SQL/CAS/VER/ID/WIRE/PAGE/PAR3 分组；本波生效段=REG3 与 settings 期望） | WP2-B3 设计 §6.2（ADR-029/041） |
| `scripts/contract_lines_wp1_registry.py` | py-tool | CI | 搬迁冻结 WP1 解析与字段守卫（数据类/常量/装载，不读 WP2） | B2 设计 §3.5 |
| `scripts/wp2_contract_registry.py` | py-tool | CI | 解析校验并渲染 WP2 登记记录 | B2 设计 §3.4 |
| `scripts/wp2_contract_sync.py` | py-tool | CI | WP2 通道编排入口（--sync-wp2/--check-wp2 命令：写前碰撞门与零漂校验的命令行编排） | B2 设计 §3.4；b3 整改 M1 拆件（2026-12-12） |
| `scripts/wp2_contract_volumes.py` | py-tool | CI | 由主表显式索引定位、读取并验证全部分册 | B2 设计 §3.5 |
| `scripts/wp2_openapi_compare.py` | py-tool | CI | municipal 路由 parity 的 L3 组件闭包比较助手（递归 $ref 闭包/断链/同名同形与工厂探针夹具；仅供测试消费，产品禁 import） | B2 设计 §4.3；b3 整改 B1/B2 拆件（2026-12-12 主控裁决 a） |
| `server/tests/wp2/test_municipal_entry.py` | test | S | municipal 正式启动屏障与回环 HTTP（真实模块入口、脱敏失败路径、D−I 负例矩阵） | B2 设计 §5/§6.2 START |
| `server/waterprint_server/municipal.py` | py | L5.main | municipal 隔离生产装配工厂：Settings 边界重验、按清单序完整挂载提供方与正式启动入口（D/I/C/A 解析与核对拆 municipal_assembly） | B2 设计 §4.1 |
| `server/waterprint_server/municipal_assembly.py` | py | L5.assembly | municipal 装配核对拆件：D/I/C/A 的解析、双向校验与装配阻断异常（接受显式文件路径与提供方入参） | WP2-B3 设计 §2.2（ADR-029/041） |
<!-- REG3:EFFECTIVE:END -->

## SETTINGS（municipal 路径配置期望——server/tests/wp2/test_storage.py 四 nodeid；W1 实装）

来源：WP2-B3 设计 §2.2/§6.1/§6.2。`server/waterprint_server/settings.py`
已在主表 docs/file-contracts.md 职责表既有行登记（不重复登记到 WP2 TOML/
分册，不为 Settings 创建 WP2 登记）；`municipal_store_root` 与
`municipal_state_dir` 两字段随 W1 落入该既有件，不新增模块公开名。配置
模型沿用 SettingsConfigDict（env_prefix=WATERPRINT_、env_file=.env、
frozen、extra=forbid）与 Field(default_factory=…)；显式构造值优先于进程
env，env 优先于 .env 和缺省；不另设 alias/配置模型。

手排判定（四 nodeid，均不充当业务锚）：

- `test_municipal_paths_defaults`：隔离 CWD/HOME、清除两项 WATERPRINT 配置
  且 `_env_file=None` 下，分别给绝对/无/空串/相对 `XDG_STATE_HOME`（空串
  参数变体与未设同走 `Path.home()/.local/state` 回退）；把 CWD 固在模块
  导入时或总读真实 HOME 者红。绿证：`municipal_store_root` 缺省=构造时
  CWD 下 `waterprint-data`（词法绝对化，不用 resolve() 跟随链接），
  `municipal_state_dir` Linux 缺省=绝对的进程 `XDG_STATE_HOME` 下
  `waterprint/municipal`；两字段为手排绝对 Path，且未创建任何目录。
- `test_municipal_paths_overrides`：两项分别用 `.env`、进程 env 及显式
  构造覆盖（含带空格/中文的绝对状态路径及相对运行根），锁定「显式构造 >
  env > .env > 缺省」。用 `model_copy` 注入仍合法的相对 store 值，观察
  工厂重验把它定为绝对后再切 CWD/更改两项 env 并启动同一 app：实际
  DB/CAS 与捕获的 state 基点只认重验值；丢弃重验返回对象或运行时重读
  env 必红。
- `test_municipal_paths_reject_unsafe`：两字段逐测空白/空串、NUL、`..`、
  `.`/文件系统根（Path 转换前拒）；另测相对 state、两新基点相等/互含、
  与 data_dir/projects_dir/exports_dir 重叠（municipal 装配按同一构造时
  CWD 比较）。区分字段/模型 ValidationError 与 municipal 工厂脱敏
  MunicipalAssemblyError；`model_construct`/`model_copy` 绕构造仍在工厂
  被拒，零 bind/目录。对词法合法的运行根再置入链接或普通文件，核 lifespan
  开根时拒绝、不写链接目标（W1 实装后核验）；状态目录的实际签发拒绝归
  W2 实发。
- `test_municipal_paths_reflection_no_io`：对两个尚不存在的私有路径构造
  Settings，真实 `create_app`＋`app.openapi()`；同时查目录前后与
  mkdir/SQLite open/密钥创建/bind 观察点。工厂或缺省值工厂提前打开即红；
  绿证为反射成功且存储/监听操作为零（读取配置与既有运行清单/OpenAPI 是
  允许的）；不把「最终没有文件」当作未打开的充分证明。

## SQL/CAS（存储与内容寻址——W1 起生效段）

未生效。将登记：构造/反射/启动/签发各时点应有的文件清单手排、事务边界、
SQL 表差、SHA 外部对照与 F1 断点差集（不调用缺省工厂算期望）。

## VER（版本与 ETag——W3/W4 起生效段）

未生效。将登记：ADR-041 决策 2/3 的三发布/三详情两表示与真实竞争十格
（含布局三字段 ref）。

## ID/WIRE（幂等与原始线——W2 起生效段）

未生效。将登记：事件目录摘录、L0 H21 前像独立向量与手算 canonical bytes
（外部 sha256sum 对照）、F2 断点差集。

## PAGE（稳定集合分页——W2 起生效段）

未生效。将登记：同 timestamp 不同 ID 手排、迟到插入与权限边界、逐页序列
/签名拒绝。

## PAR3（§5 已批准 16 操作切片——W2–W4 起生效段）

未生效。将登记：逐 ID/方法/路径/S 锚的已批准集合、入库 JSON 指针及原字段
关系。

## 与 docs/norms/municipal-assembly.md 的关系（B2 样本标注）

- 仍为通用不变量（B2 测试继续执行，W0 改动不放宽）：municipal-assembly.md
  REG 摘录中的行样态/双 sync/WP1 零变/拒绝集/分册索引/PENDING 双口径/
  导出面规则；PAR 摘录中的证人指针与三层比较、缺挂/多挂/隐藏/重复/非业务
  面拒绝、原始字段先于归一化；MEDIA 与 START 摘录全部。
- 自 W0 起为历史样本（不再是活态期望）：REG 摘录中「真实登记恰 11 条/
  B2 类别计数/B2 五列清册行」（冻结样本在 core/tests/arch/
  wp2_registry_samples.py，活态期望=本册 REG3 生效行）；PAR 摘录中「B2
  运行清单恰为显式空表、提供方 C=空元组、实际挂载 A=空集」（历史基准移到
  仅测试侧的明确空提供方/空清单受控实例，仍用同一真实工厂；活态期望=
  D[I]∪{getApiMeta} 证人与 I⊆D 全等）。
