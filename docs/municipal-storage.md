# municipal 存储与运行边界（municipal-storage）

> 定位：municipal 新主干装配根与存储的操作口径文档。本文承接
> docs/architecture.md §2.1/§3.1/§4.1 中 municipal 装配与启动的细节表述
> （原处保留约束与指针）；WP2-B3 起随批次逐波补存储格式生效段。
> 规则权威＝AGENTS.md；模块规格头＝各源文件第一 docstring；测试期望登记
> 处＝docs/norms/municipal-storage.md。

## 1. 装配根与层（承接 architecture §2.1/§3.1 municipal 细节）

- 装配形态（2026-12-12 WP2-B3 W0 拆件后）：`municipal.py`＝隔离生产装配
  工厂（Settings 边界重验、按清单序完整挂载提供方、正式启动入口），
  `municipal_assembly.py`＝D/I/C/A 的解析、双向校验与装配阻断异常拆件
  （接受显式文件路径与提供方入参）。不新建第二工厂。
- 运行清单驱动挂载：每次新建工厂在装配前读一次
  api-contracts/municipal-implemented.toml；D（入库契约 /api/v2 段）→I
  （清单键集）→C（提供方显式 ID）→A（成品有效路由）四向核对，任一双向
  不等即拒；清单为空也执行全部核对，业务挂载为零不冒充已实现（首批业务
  挂载自 WP2-B3 W2 起）。
- 层序（依赖只许向下）：L5.main（`main`｜`municipal` 双装配根，互不调用
  ——同层独立）→ L5.assembly（`municipal_assembly`，单列于两装配根之下
  ，旧 main 不依赖它）→ L5.routers → L5.services → L5.jobs →
  L5.settings。routers 只调 services；services 不 import FastAPI/
  routers；municipal→assembly/routers/services/settings 的组件内调用
  方向登记于 docs/structure-graph.md §1b。
- 旧面隔离：municipal 装配根不 import/调用 legacy `create_app`、
  merge_openapi、build_declared_section；HTTP 不发布第二份规范——
  FastAPI(openapi_url=None, docs_url=None, redoc_url=None)，内存
  app.openapi() 仍是其自身真实反射；version/openapi_version 读
  services.openapi_catalog_common 两版本常量；无模块级 app。

## 2. 启动入口与监听边界（承接 architecture §4.1 municipal 段细节）

- 正式启动＝`python -m waterprint_server.municipal`：main() 只经
  get_settings() 得到一次配置；create_app 四向核对全过才
  `uvicorn.run(app, host=重验值, port=重验值)`——同一份已验证 host/port
  传监听层（配置与监听同源），无独立 --host/UVICORN_* 绑定覆盖通道，
  不支持 "module:app" 字符串形态（不触发二次装配）。
- 非法配置/清单在任何监听/目录/worker 副作用之前以配置或装配错误非零
  退出，stderr 单行脱敏提示（不输出 ValidationError 原文、整个 settings、
  凭据、traceback 中的输入值）。
- 正常启动不建 DB、不复制旧数据、不启进程池；默认 127.0.0.1:8000
  （Settings 缺省）；监听红线（回环缺省、token 门禁）以 AGENTS.md
  「安全与边界禁令」与 architecture §4.1 为准。
- 服务单进程契约（api replicas=1 + calc workers=N），不可水平扩副本。
- 测试通道：正式启动屏障与回环 HTTP 镜像＝server/tests/wp2/
  test_municipal_entry.py（S 通道）；装配核对镜像＝core/tests/arch 与
  core/tests/server_contracts（ARCH/L 通道）。

## 3. 存储格式（WP2-B3 W1 起生效；本波状态）

- W0 时点：存储产品面（SQLite/CAS/迁移/运行时资源）尚未建立；
  `create_app`/`app.openapi()` 对存储路径零磁盘副作用（不建目录、不开
  连接、不签发密钥）——机器核验随 W1
  （ST::municipal_paths_reflection_no_io，期望见 docs/norms/
  municipal-storage.md SETTINGS 组）。
- 规划口径（WP2-B3 设计 §3，未生效）：每个已批准 municipal 运行根含
  waterprint.db（WAL）与 blobs/staging/tmp 子目录；根只取工厂重验后的
  Settings.municipal_store_root；游标签名等运行状态只取
  Settings.municipal_state_dir；两基点的缺省、覆盖与拒绝面见 norms
  SETTINGS 组。W1 落地后本节改写为已验证边界。

## 4. 已验证边界（W0 时点申报）

- 真实运行清单仍为显式空表（I=∅）：ARCH/L 活态断言机制已就位——生产
  挂载恰等于 D[I]、证人期望 D[I]∪{getApiMeta}、I⊆D 独立核对；B2 历史
  样本（恰 11 条/类别计数/五列清册行、显式空集基准）冻结于
  core/tests/arch/wp2_registry_samples.py 与仅测试侧受控实例。
- 未验证（不得宣称）：持久化行为、迁移、CAS 完整性、分页与幂等回执、
  注册适配装载（ADR-043 的四条装配边随 W3 落地）。
