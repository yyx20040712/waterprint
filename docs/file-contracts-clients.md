# 客户端职责分册（file-contracts 职责分册·clients 角色）

> 原主表 §§5–7 整块迁入（章节号/标题与登记内容零改动；主表保留节跳转，
> 经 docs/file-contracts.md §8 职责分册索引定位）。本册为手写职责区（非生成
> 块）：webapp 契约头/分层规范、agent 面、desktop 面。

## 5. webapp（TS 契约头/分层规范由 AGENTS.md 正文承载；行数预算仍由 check_file_budgets 机检，契约头与分层由审查核对）

- **契约头**：`webapp/src` 下每个 .ts/.tsx 首块 `/** … */` 必含 职责/输入/输出
  （`shared/api/generated/` 生成物与 `vite-env.d.ts` 豁免）——由审查核对；
- **分层**：features 互不 import、features 不向上 import app、
  shared 不 import features/app、入口 main.tsx 只 import app/**——
  由审查核对（含相对路径、别名与固定路径 lazy import）；既有直连
  网络站点登记见 `docs/known-issues.md`「网络直连站点登记」；生成
  客户端的 mutator 唯一/零直连局部断言仍由 vitest 运行
  （generatedContract.wp2b2.test.ts），全 `webapp/src` 无词法网络机检
  （原 check_webapp 词法门 2026-12-11 退役）；
- 逐文件职责见 `webapp/src/app/README.md` 与各 feature/shared README 的
  文件清单（M0.5 已全部落地为规格骨架）；硬规则（≤500 行、类型单源）
  另由行数门禁与 CI 构建强制；
- **样式底座（C1 2026-09-10；b1 主题地基批 2026-11-19 三主题化）**：
  `webapp/src/app/global.css` 为全库唯一全局 CSS（变量轴 `--wp-*` 三主题
  块——`:root`=正常·亮色基线+`html[data-theme="warm"/"dark"]` 护眼/夜间
  覆写+滚动骨架+滚动条——职责登记在 app/README；模式真源=
  `webapp/src/shared/store/themeStore.ts`，antd 配置面=app/themeModes）；
  .css 不入契约头/行数门禁扫描面（行数门禁 check_file_budgets 只
  扫 .ts/.tsx/.py/.md）——新 CSS 文件的准入判据=GR-39 变量轴纪律+app
  清单登记，禁止绕过 token/变量轴另起散写样式面。

## 6. agent 面（2026-09-13 批立，ADR-027 起本地 chat CLI+说明书管线；机器检查=check_structure 规则 d+agent/pyproject import-linter；L6 节点面与越层核对由审查承载）

| 路径 | 唯一职责 | 输入 | 输出 |
|------|----------|------|------|
| `agent/waterprint_agent/chat/__init__.py` | chat 编排包门面（环入口懒导出——顶层零重依赖） | PEP 562 属性别名 | run_turn/single_shot |
| `agent/waterprint_agent/chat/loop.py` | 编排环（LLM 步→工具步→回填→终止/上限 12/连续 2 失败降级+事件流+单发入口；治理批 2026-11-19：决策工具 session_id 强制注入防跨会话写+_truncate 头 2800/尾 1000 保尾截断+system 确定性注入决策纪要——W2 无摘要调用不破） | 会话+用户文本+可注入 LLM | TurnResult+事件回调 |
| `agent/waterprint_agent/chat/sessions.py` | 会话存储（sessions/chat/ 追加式 JSONL+滑动窗口投影+项目绑定+决策纪要——R4 消费面=decisions 工具+loop system 注入，治理批接线） | 会话 ID/消息/决策四键 | ChatSession+窗口投影 |
| `agent/waterprint_agent/chat/llm.py` | LLM 客户端（OpenAI 兼容 urllib 零新依赖+三中性键 env+不可用族收敛——密钥零泄漏） | ChatConfig+messages+tools | LlmReply/LlmUnavailableError |
| `agent/waterprint_agent/chat/toolspec.py` | 环工具清单（25 工具 JSON schema+懒加载分发——签名自适应 ctx，经 run_tool 记账；#24/#25 决策组治理批入列） | 工具名+arguments | schema 列表/结果 dict |
| `agent/waterprint_agent/chat/prompts.py` | 系统提示唯一构造面（中性中文——零模型代号零数字主张；治理批：决策纪要块 8 条上限+120 字符行截断+超限尾注） | 绑定态+降级态+决策纪要 | system 文本 |
| `agent/waterprint_agent/chat/fallback.py` | 关键词直译回退（话术→种子计划——B4-4a 蓝图沿承，非设计域显式拒绝） | 话术 | FallbackPlan/None |
| `agent/waterprint_agent/chat/__main__.py` | Chat CLI 入口（单发/交互/worker 桥 JSONL 事件流/历史/清单五模式） | argv+env | stdout+退出码 |
| `agent/waterprint_agent/tools/solution.py` | 方案组 #22（B4-4b 子批 3：wp_run_joint_enumeration 进程内同步联合枚举——core 正门与 worker 同一装配口径[flows 条件/标准+RunEnv]；护栏族捕获转 rejected dict 可解释回显；unit_ids<2 域下界拒） | project_id+unit_ids+top_n | top-N 组合投影 dict |
| `agent/waterprint_agent/tools/overview.py` | 观测组 #23（B4-4b 子批 3：wp_get_ops_overview 跨项目聚合——results 区 mtime 降序 limit 件+stale 计数[结果 digest vs 项目 content_hash 同源判定]+诊断摘要；results.py 500 顶墙故独立模块；server ops-chain 互补非替代——沙箱任务表恒空事实） | limit | 聚合概览 dict |
| `agent/waterprint_agent/tools/decisions.py` | 决策组 #24~#25（治理批 2026-11-19 轨道丙接线：wp_record_decision 决策纪要落盘[sessions.append_decision 四键，session_id 由 loop 强制注入当前会话——防跨会话写]+wp_draft_narrative 叙述草稿[read_decisions→narrative.draft_process_selection 纯模板]；旧终裁 §五「环内函数非工具」随本批调整为工具面暴露（挂空无消费者）；chat.sessions/chat.narrative 懒加载——同 tools 懒加载铁律） | session_id+topic/conclusion/rationale | 记录确认/草稿 dict |
| `agent/waterprint_agent/chat/narrative.py` | 轨道丙扩展（B4-4b 子批 3：决策纪要→process_selection 叙述草稿——纯模板零计算，经 narrative_fills 人工采用；verify 门零动；治理批 2026-11-19 接线 wp_draft_narrative 工具面——旧终裁 §五「环内函数非工具」口径 superseded） | 决策四键列表 | 叙述建议文本 |
| `agent/waterprint_agent/context.py` | AgentContext 装配束（私有 Manager/绝对路径 Settings/PathGuard/SessionLog/run_tool 统一包装+异常兜底） | 沙箱根+数据包路径 | AgentContext |
| `agent/waterprint_agent/pathguard.py` | 沙箱唯一 IO 门（realpath+normcase 归一后前缀判定；拒 ../UNC/跨盘符；正式区只读门） | 相对路径+area | 解析后绝对路径/PathGuardError |
| `agent/waterprint_agent/sandbox.py` | 沙箱根解析（env 覆盖）+五区目录树幂等初始化+workspace.toml | 沙箱根 | 初始化目录树 |
| `agent/waterprint_agent/sessionlog.py` | 会话追溯日志（jsonl 逐事件+seq 续接+脱敏三条款——先路径后 env 顺序铁律） | 事件 | sessions/*.jsonl |
| `agent/waterprint_agent/tools/knowledge.py` | 知识组 #1~#3（单元目录/manifest 裁剪投影/系数与约束检索） | 查询参数 | 摘要 dict |
| `agent/waterprint_agent/tools/projects.py` | 项目组 #4~#7（建项目[blank+golden 四种子]/outline/结构校验/params_guard 清单式改参+undo 快照） | project_id/patches | 状态 dict |
| `agent/waterprint_agent/tools/calc.py` | 计算组 #8~#10+结果簿记真源（全厂计算/枚举/可行域；digest 命名落盘+.diag；stale 门） | project_id | 摘要+产物路径 |
| `agent/waterprint_agent/tools/results.py` | 结果组 #11~#16（压缩摘要/三源诊断/单元切片/迹切片/概算摘要/布置摘要——_SandboxResultView 服务聚合适配器） | project_id | 摘要 dict |
| `agent/waterprint_agent/tools/exports.py` | 导出组 #17~#21（flows.export_flow 单一真源+确定性命名+八键边车；#21 说明书管线入口） | project_id/options | 产物路径+verify |


## 7. desktop 面（联机第七批 b7 2026-11-19，ADR-028；机器检查=check_structure 规则 e；真实 import 面为声明边子集由审查核对，零 waterprint_server import 为既有事实——剩余风险登记 known-issues）

| 路径 | 唯一职责 | 输入 | 输出 |
|------|----------|------|------|
| `desktop/waterprint_desktop/__init__.py` | 包聚合门面（版本串） | 无 | `__version__` |
| `desktop/waterprint_desktop/config.py` | 角色配置持久化正门：desktop.json 读写（原子写+UTF-8+确定性形态）+配对 token 生成保管（secrets≥16，重启稳定）+配置/数据根路径解析（WATERPRINT_DESKTOP_CONFIG/DATA_DIR env 覆盖） | 配置文件路径+角色/token | DesktopConfig、ConfigStore（load/save/ensure_server_token）、generate_api_token、default_config_path、default_data_root、VALID_ROLES、SCHEMA_VERSION |
| `desktop/waterprint_desktop/roles.py` | 三角色装配决策单源（纯逻辑）：四角色→引擎绑定/静态壳/UI 挂载/token 门槛五槽方案；端口约定常量（壳 8620=CORS 契约值/引擎缺省 8621） | DesktopRole | AssemblyPlan、plan_for、SHELL_BIND_HOST、SHELL_PORT、DEFAULT_ENGINE_PORT、ENGINE_LOOPBACK_BIND、ENGINE_LAN_BIND |
| `desktop/waterprint_desktop/server_thread.py` | uvicorn 显式启停线程件（引擎与静态壳共用句柄）：守护线程承载 Server.serve()+started 就绪轮询+should_exit 优雅停+actual_port 探测（port=0 临时端口形态） | ASGI app+host/port | UvicornServeHandle（start/stop/actual_port/is_running） |
| `desktop/waterprint_desktop/engine.py` | 引擎装配件：角色化 Settings 构造（绑定/token=角色派生；数据基点=桌面数据根+五数据包根 env 通道）+server 应用工厂消费+UI 静态面同源挂载（dist 缺席=API-only 诚实降级） | AssemblyPlan+token+端口+数据基点+dist | build_engine_settings、build_engine_app、resolve_engine_port、resolve_data_dir |
| `desktop/waterprint_desktop/static_shell.py` | 客户端模式静态壳：webapp dist 本地静态服务（127.0.0.1:8620 固定绑定；零 waterprint_server import——客户端「本地不起引擎」由 import 面结构保证） | webapp dist 目录 | build_static_app、serve_static、resolve_webapp_dist |
| `desktop/waterprint_desktop/runtime.py` | 运行监督件：角色→引擎/静态壳生命周期编排（首启装配/角色切换活体重启〔引擎角色间=全量重启换绑定〕/停机幂等）+origin 探询面（桥与窗口导航消费）+测试注入位（临时端口/tmp 数据根/线程池替身） | ConfigStore+dist+端口/基点参数 | RuntimeSupervisor（start/apply_role/shutdown/engine_origin/shell_origin） |
| `desktop/waterprint_desktop/bridge.py` | 桌面壳桥（pywebview js_api——方法名 camelCase 与 webapp desktopBridge.ts 冻结契约逐名对齐）：getConfig 四角色快照/setNetworkRole 三合法角色切换（活体重启壳侧承担；装配失败=ok False+restartRequired True 诚实信号） | ConfigStore+RuntimeSupervisor+on_role_applied 回调 | DesktopBridge（getConfig/setNetworkRole）、SWITCHABLE_ROLES |
| `desktop/waterprint_desktop/main.py` | 薄窗口层（不进测试——pywebview 装配+角色切换窗口导航回调+GUI 后端缺席诚实退出；全部逻辑在上述六件） | 无（模块入口） | 进程退出码、bootstrap_origin（起始 origin 决策纯函数） |
