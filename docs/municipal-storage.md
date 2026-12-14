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
  逐项复核随包 SQL 的 SHA-256，并按对应版本核必要索引的列顺序和筛选条件。
  升级前用 SQLite 一致备份核原库记录，拒绝与源库同一文件的副本。升级和
  轮转都逐级检查活动根中的 CAS 路径，再按实际文件核对长度与摘要。对象或上级
  目录是符号链接时，即使目标字节相同也不能作为恢复证据。升至 v3 时，先在
  迁移事务中核对事件时钟与从 1 开始的完整序列，再按连续已确认前缀初始化检查点；
  水位缺失或不一致则保留 v2。空根在同卷临时库建完整新版→checkpoint→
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

确认事务按原批通知逐条重读信封，核对序号、作用域和实际字节摘要。一条不符就
整批回滚并隔离运行根。取得写锁超时时，投递器保留已分发批次，只重试确认，
不再入队，也不把后续事件并入该批。进程退出时尚未确认的事件从 D+1 重新分发。

投递任务从运行态退出只有两种结果：正常停机，或者故障隔离。扫描建连失败或
任务意外退出时，先封闭运行根的写入和订阅，终止所有在册流；不能只记录异常
而继续接受新命令。根的隔离原因立即可查，投递器的终态故障在任务结束后可查。
停机须等待在途线程结束再释放根锁，程序异常仍向生命周期调用方传播。

- `getEventStream` 无游标时只接收新事件；单独的 `after_seq=0` 从最早保留处
  读取。`Last-Event-ID` 表示已应用的续传位点，带头的 0 不表示首次读取。
  同传两个游标时必须数值相同，否则返回 422。订阅在响应头发送前终止时返回
  503 `storage_unavailable`。每条非空帧交给 ASGI 发送前重验权限与授权代次；
  变更即断流，已经缓冲的业务帧也不再交付，不发送第二个状态。
- `pullEventLog` 在工作线程中用一个短读事务完成授权、位点判定和整页查询。
  缺省或传 0 从最早保留处读取。读下一页使用上一页最后一条已处理事件的序号，
  不能用该页的全局水位跳过剩余条目。
- 普通续传位点等于 C 时从 C 后读取；早于 C 时返回 409 `event_cursor_expired`。
  先重读授权项目快照，再从该快照的 `snapshot_seq` 续传。不能从错误响应的
  水位开始，也不能把过期位点清零冒充首次读取。详见 [ADR-036](adr/ADR-036-durable-events-and-sse.md)。

## 5. 事件保留、归档与故障处理

轮转仅供受信的内部维护程序调用。正常启动只重验已有承诺，不扫描目录挑选新段，
不定时裁剪，没有 HTTP 轮转入口。热区同时保留最近 30 天和最近 50,000 个全局
序号，两者取并集。发生时间或确认时间正好落在时间边界的事件仍保留。只有从
C+1 开始连续满足保留、分发确认、独立备份覆盖和读者保护约束的前缀才能移出。

独立副本必须在操作期间保持可读且不被替换；迁移前的数据库副本和活动根的硬链接
都不能代替。先在数据库持久登记尝试，再在 `event-archive/segments/` 不可覆盖地
发布原始信封、索引、清单与封存标记。通过最终路径重读后，服务在与新订阅登记
互斥的事务中再次检查读者位置，写入段索引、推进 C 并移除对应的发件箱、事件
证据与热事件。事务成功前不把目录中的文件视为已归档。版本、回执与 CAS 不裁剪。

| 情况 | 处理 |
|---|---|
| 没有可移出的前缀、未提供运营备份或仍有读者需要原记录 | 保持旧边界，允许正常读写 |
| 备份或新段校验失败、空间不足、发现上次未决尝试 | 拒绝新写入，返回 503；保留正常读取、补发和已授权的原键重放。同键异体仍拒绝，不写新回执。仅受控复验成功后恢复写入 |
| 已承诺段或热事件损坏、确认位置不连续、提交结果不明 | 隔离运行根，停止分发与新写入，保留 DB、WAL、段和独立备份；重开不能证明一致时拒绝启动 |

### 进程中断的验证范围

`server/tests/wp2/test_checkpoint_cuts.py` 只在隔离根上运行。父进程等到子进程
报告指定操作已经到达后强停，先保全数据库、WAL 和段文件，再用副本独立读出
持久状态。重开两次后，核对原请求重放、项目隔离、冷段和热表的逐号内容及
已应用位点。事务内的观察只用于定位切点，提交结果以重启可见的记录为准。

这组验证覆盖进程退出，不等同于存储设备断电或整根异机恢复。样本与判据见
[归档对照](norms/municipal-events-archive.md#f5-双项目手排对照)；运行策略及
异常退出后的交付约束见[投递对照](norms/municipal-events-delivery.md)。

## 6. 运行范围

已挂载的业务入口见 [运行清单](../api-contracts/municipal-implemented.toml)。
当前服务不执行工程计算，不迁移旧项目。整根恢复演练和容量验证分别由 B6、B10
承担，在此之前不启用运营轮转。
