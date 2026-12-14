# municipal 事件投递与运行约束

本册承接[存储配置](municipal-storage.md)、[投递确认](municipal-events.md)和
[逐帧授权](municipal-events-stream.md)。运行假设用于资源限制，不改变业务位点。

## 事件运行假设

`load_storage_policy` 只加载一次，产出不可变策略。数值来源为
`data/assumptions/municipal-storage.toml`，`schema_version=1`，每条
`[[assumption]]` 恰六字段。下表为 `test_event_policy_fail_closed` 的独立手排对照。
两个写面键在存储规范 SQL/CAS 登记；除 D5 外均为待审初值。

| 键（组） | 缺省 | 单位 | 用途 |
|---|---|---|---|
| event_hot_days / event_hot_seq | 30 / 50000 | 天 / 条 | D5 方案 B 热区并集保留线 |
| event_batch_rows / event_idle_poll_seconds | 128 / 0.25 | 行 / 秒 | 待发扫描与补发块行上界；空闲轮询间隔 |
| event_stream_slots / event_live_slots | 32 / 256 | 名额 / 条 | 流读取名额；每订阅待处理通知上界 |
| event_send_timeout_seconds / event_replay_hold_seconds / event_shutdown_seconds | 10 / 120 / 30 | 秒 | 发送截止；补发保护上限；停机预算 |
| event_segment_rows / event_read_block_bytes | 1024 / 2097152 | 行 / 字节 | 每段最大记录数；补发软字节预算（完整信封不切断） |

同时核对键集、值域、单位、字段集。计数键为正整数，秒键为正有限实数。
布尔值冒充整数、非有限、非正、类型或单位不符、未知、同名、缺键或字段集不符
均抛 `StorageUnavailable`，拒绝启动，错误脱敏，零监听，失败开根释放锁。
测试缩窗使用隔离根显式清单，不增加生产开关。

## 投递器异常退出

`test_event_delivery.py` 对照 ADR-036 决策 2、8、9。空根创建项目和设计父对象后
W=D=0。已有一条实时订阅，若扫描时无法打开数据库，或投递任务因程序错误退出，
即使下一次数据库连接已经可用，也必须满足：

- 根已隔离、旧流已释放，新登记拒绝，新版本发布返回 503，W=D=0，无待发项；
- 隔离时立即记根原因，投递器的终态故障应与任务结束一致。程序错误在生命周期
  收敛时仍须传播，不能用正常停机或普通锁忙掩盖。停机后可以重新取得根锁。

## 读页和交付顺序

- `pullEventLog` 的本页权限、C、W、游标判定和事件读取使用同一工作线程内的
  短读事务。用实际请求记下事件循环和读页执行位置，两者不得相同；本项目只写过
  1 号事件时 `snapshot_seq=1`，`items` 中序号恰为 `[1]`。
- 同项目两次发布，W=D=2。从 0 补发，首帧交给 ASGI `send` 后，等同一订阅
  已完成补发读取，再提高授权代次。即使第二帧已经缓冲，也不得再交付。应用只能
  观察到一次 200、业务帧 `[1]` 和流终止；订阅与保护释放，持久序列仍是 `[1,2]`。
