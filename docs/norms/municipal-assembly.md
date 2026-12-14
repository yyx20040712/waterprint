# municipal 装配与登记规范摘录（B2 批测试期望登记处）

> 用途：municipal B2 批新增测试（ARCH/L/S）的期望值唯一登记处（AGENTS「测试
> 期望值唯一合法来源=docs/norms 规范摘录与手算对照表」）。本册只登记「读哪
> 份独立受审输入、哪个指针、哪种相等关系」与手排输入/预期判定；逐 operation
> 字段值仍读唯一入库 OpenAPI（api-contracts/openapi.json），启用状态仍读唯一
> 运行清单（api-contracts/municipal-implemented.toml），不另抄第二份规范。
> 2026-12-11 B2 W1 建立；四个摘录组与四个测试文件一一对应（REG/PAR/MEDIA/
> START），四件均已建立并消费本册（ARCH 7／parity 6／media 4／S 5 nodeid，
> 2026-12-11 锁面获批波次；摘录为本批测试期望唯一登记处）。

## 生效规则与历史样本

- REG 中的登记行、双次同步、WP1 零漂、拒绝集、分册索引、缺件与导出面规则，
  PAR 中的证人指针、三层比较、缺挂/多挂/隐藏/重复/非业务面拒绝、原始字段
  先于归一化规则，及 MEDIA 和 START 继续生效。当前准入面和五列清册以
  [存储规范 REG3](municipal-storage.md) 为准。
- B2 的 11 条记录、分类计数、五列样本和空运行清单（C 为空元组、A 为空集）
  是历史对照，不是生产期望。`core/tests/arch/wp2_registry_samples.py` 保存样本，
  仅测试用受控空实例验证同一真实工厂；非空实例仍须 I⊆D、成品等于 D[I]，
  对照工厂的期望是 D[I]∪{getApiMeta}。

## REG（登记/分册闭合——对应 core/tests/arch/test_wp2_file_contracts.py）

来源：AGENTS.md「代码组织」、ADR-016、docs/file-contracts.md §8 与
docs/file-contracts-clients.md / docs/file-contracts-wp2.md、
scripts/wp2_contract_registry.py 与 scripts/wp2_contract_volumes.py 规格头。
手排判定：
- 合法登记行六列样态：`` | `路径` | 类别 | 层 | 唯一职责 | 来源契约 | 计划导出
  名 | ``（路径=仓库相对 posix 首列反引号；导出名=公开标识符顿号连接）；
  INVENTORY 行五列、无导出名格。
- 两次 `--sync-wp2` 主表与各分册逐文件字节相等；WP1 三标记块与
  wp1_file_contracts.toml 字节零变（设计 §3.8 四 SHA 为基准）。
- 登记源拒绝集（任一即非零退出且不写盘）：未知类别/字段、空必填值、单元格
  注入（竖线/反引号/换行）、越命名空间（py-tool 出 scripts/wp2_* 与
  scripts/contract_lines_wp1_registry.py 之外；py 出
  server/waterprint_server/municipal* 之外）、重复路径、册内重复导出名、
  非 Python 类别填 exports、登记面整体为空。
- 分册索引：每成员恰一行 `| [链接文本](file-contracts-*.md) | 角色 |`；缺索引、
  断/重/倒序锚、坏行、角色重复、固定角色集（clients、wp2）外角色、缺必需
  角色、缺册、docs/ 下 file-contracts-*.md 孤册、斜杠/片段/非 .md/回指主表/
  符号链接，均判失败（非空问题清单）。
- 缺件过渡：已登记未创建文件逐项 [PENDING]；check_structure 默认对 WP2 严格
  （--allow-wp2-pending 仅过渡，且 --require-wp2-complete 组合下仍 fail
  closed）；gen_contract_lines --check-wp2 只核渲染/索引，不代替结构完整性。
- 导出面：静态公开面（`__all__` 优先，非字面 `__all__` 按空面）与登记 exports
  双向恰等；字面 `__all__` 逐名须有顶层定义/绑定或明确再导出（伪/重复拒）。

## PAR（路由与已实现清单对账——对应 core/tests/server_contracts/test_wp2_route_parity.py）

来源：P/wp1/api-contract.md §3/§4/§7、ADR-040/041、B2 设计 §4。手排输入：
- B2 运行清单恰为 `schema_version = 1` 加空 `[implemented]` 表（明确存在的
  空表，不是文件缺省）；提供方 C=空元组；实际挂载 A=空集。期望 I⊆IDs(D)、
  IDs(C)==I、A==D[I] 在三者皆空时仍执行核对（空集不跳过、不冒充已实现）。
- getApiMeta（指针=入库 OpenAPI `paths./api/v2/meta.get`）：有效方式 GET；
  错误 401/500 引用 ErrorEnvelope；安全 httpBearer；可达组件/安全方案非空
  且与入库同名同形。
- 有效前缀=iter_route_contexts 展开 include 后的 path_format；缺挂/多挂/
  隐藏/重复 ID 或方法路径/错方法逐一有可辨诊断，不得以 set() 归并或前置
  筛 v2/可见路由吞掉。
- 有业务意义的原始字段先于归一化比较：状态码全集、逐操作 security、错误
  信封、逐操作错误与 Retry-After、请求/响应头默认、媒体对象；框架默认 422
  不得充当已声明 ErrorEnvelope。

## MEDIA（H5 媒体反射——对应 core/tests/server_contracts/test_wp2_media_reflection.py）

来源：P/wp1/api-contract.md §3/§4.2（#25/#26/#27/#32）、入库 200.content 指针。
- 两条 SSE（getEventStream、streamAiTurn）：200.content `text/event-stream`
  的 data contentSchema 必为 EventEnvelope 引用；`AsyncIterator[str]` 变体
  不相等；两操作各自独立对拍，不以一处通过代证另一处。
- 两条 binary（downloadArtifactContent、downloadArtifactAuditView）：仅显式
  octet-stream 加 `format: binary` 与入库相等；FileResponse 原生（content
  缺席）与普通 Octets（仅 string）均不相等；逐操作独立去 format 变体均判不等。
- 相等关系=完整媒体对象深度相等（含 contentSchema 指针与可达组件），不做
  媒体名归一放宽。

## START（启动安全屏障——对应 server/tests/wp2/test_municipal_entry.py）

来源：docs/architecture.md §4.1/§4.2、P/wp2/implementation-plan.md §3.5、
RFC 9110 §15.5.5/.6。手排输入与预期判定：
- 回环集={127.0.0.1, ::1, localhost}；非回环（含通配绑定）加空 token →
  配置拒绝、非零退出、零 bind（地址不可用导致的非零不得顶替配置拒绝）。
- 回环加空 token、回环加达下限 token → 通过同一配置闸，传给监听层者=
  重验后的原 host/port；非回环正例在测试侧 bind 观测并于系统调用前截停。
- 短非空 token 两类绑定均拒且 stdout/stderr 均不含该标记。
- 公开工厂对传入 Settings 取字段、用同一模型重验：`model_construct(...)`
  与 `model_copy(update=…)` 造出的非法对象（非回环加空 token）均在装配/
  监听前拒绝、不返回 app、零 bind。
- 合法标记 token 加坏运行清单（缺件/坏版本/有 ID 无提供方）逐例以清单或
  装配原因非零退出、零 bind，stdout 与 stderr 各自不含标记。
- 未挂操作（D−I 负例）按其正确方法与安全样本路径取 404 而非 501/成功；
  仅存在其他方法时 405 加 Allow；旧 /api/meta、/api/runtime、/docs、
  /openapi.json 不回旧内容。
