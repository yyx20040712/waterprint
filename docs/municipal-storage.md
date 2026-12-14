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
- W1 起 lifespan 在服务就绪前开根/迁移（失败不提供服务）；不复制旧数
  据、不启进程池；默认 127.0.0.1:8000（Settings 缺省）；监听红线（回环
  缺省、token 门禁）以 AGENTS.md「安全与边界禁令」与 architecture §4.1
  为准。反射面（create_app/app.openapi()）保持零磁盘副作用——存储操作
  仅发生在 lifespan（WP2-B3 设计 §2.2/§7 W1）。
- 服务单进程契约（api replicas=1 + calc workers=N），不可水平扩副本。
- 测试通道：正式启动屏障与回环 HTTP 镜像＝server/tests/wp2/
  test_municipal_entry.py（S 通道）；装配核对镜像＝core/tests/arch 与
  core/tests/server_contracts（ARCH/L 通道）。

## 3. 存储格式与运行时资源

- 运行根只取工厂重验后的 `Settings.municipal_store_root`（lifespan 开根
  前核验父链：拒符号链接/非目录分量，并按词法拒与 data/projects/exports
  三基点重叠）；根独占=ownership.lock（advisory flock 到关机；锁或目录
  fsync 不支持的部署拒可写模式）。列表分页签名密钥按根身份隔离，首次签发时
  落在 `Settings.municipal_state_dir` 下的 `cursor-signing/<root_id>.key`；
  持久事件续传用全局序号，不消费这个签名游标。
- 根内布局：`waterprint.db`（WAL）＋`blobs/sha256/`＋`staging/`＋`tmp/`。
  迁移账本按顺序记录 001_root、002_versions 和 003_event_checkpoint，
  逐项复核随包 SQL 的 SHA-256。升级前用 SQLite 一致备份核原库记录和 CAS 引用，
  升至 v3 时按连续已确认前缀初始化事件检查点。空根在同卷临时库建完整新版→checkpoint→
  os.link 不可覆盖发布；已有库只读全清单核对（表闭集/连续链/摘要/
  user_version 全等），未来版/降级/坏库/身份不明根拒启或隔离。侧车清理
  前先经读写连接 checkpoint(TRUNCATE) 合入崩溃残留 WAL 的已提交帧，零未
  合入才清文件；合入失败或 checkpoint 未净＝保守拒启，不做有损删除。
- CAS 发布协议：staging 随机名→写全→文件 fsync→os.link 同卷不可覆盖
  →桶目录 fsync→unlink staging→staging 目录 fsync；既有对象一致仅去重、
  不符=隔离根（拒读封新写、坏字节原样保留）。手排清单/SHA 对照/F1 断点
  差集＝docs/norms/municipal-storage.md SQL/CAS 组；镜像测试＝server/
  tests/wp2/test_storage.py（S 通道；W1 15 nodeid）。
- 写入使用 `UnitOfWork`，以 `BEGIN IMMEDIATE` 取得写许可；从受理到取得
  许可之间占预备名额，取得许可即释放。名额和等待预算取自
  `data/assumptions/municipal-storage.toml`。幂等键按主体、操作、项目作用域和
  键值查找，原请求重放使用保存的响应字节、状态码和适用响应头，不重新写业务。
- 项目快照给出当前设计、案例和布局的版本头及同一读事务的 `snapshot_seq`。
  发布版本时，事件、摘要证据、发件箱与业务变更同事务提交。事件号由
  `event_clock` 分配；事务回滚后未提交的序号可以再用。

## 4. 事件读取与恢复

每个运行根只有一个投递任务。W 是已经提交的全局事件末号，D 是按序完成
分发并持久确认的末号，C 是已完整归档并移出热表的末号。始终满足
`0 ≤ C ≤ D ≤ W`。确认表示已对每个相关订阅完成入队、重复核验或明确断开，
不表示客户端已经应用。无订阅也能确认。某个订阅队列满时只断开该订阅，
其他订阅继续接收。分页补读不按是否确认过滤。

- `getEventStream` 无游标时只接收新事件；单独的 `after_seq=0` 从最早保留处
  读取。`Last-Event-ID` 表示已应用的续传位点，带头的 0 不表示首次读取。
  同传两个游标时必须数值相同，否则返回 422。订阅在响应头发送前终止时返回
  503 `storage_unavailable`；开流后终止则断开，不再交付缓存帧或发送第二个状态。
- `pullEventLog` 缺省或传 0 从最早保留处读取。读下一页时使用上一页最后一条
  已处理事件的序号，不能用该页的全局水位跳过剩余条目。
- 普通续传位点等于 C 时从 C 后读取；早于 C 时返回 409 `event_cursor_expired`。
  先重读授权项目快照，再从该快照的 `snapshot_seq` 续传。不能从错误响应的
  水位开始，也不能把过期位点清零冒充首次读取。详见 [ADR-036](adr/ADR-036-durable-events-and-sse.md)。

## 5. 运行范围

已挂载的业务入口见 [运行清单](../api-contracts/municipal-implemented.toml)。
当前服务不执行工程计算，不迁移旧项目。升级前副本不等于整根灾备；整根恢复
演练和容量验证分别由 B6、B10 承担，在此之前不启用运营轮转。
