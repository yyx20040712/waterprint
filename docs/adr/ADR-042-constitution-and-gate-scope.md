# ADR-042：宪法收敛与门禁范围（规则权威迁回正文、门禁收敛与退役件语义裁决）

- 状态：**已接受（2026-12-11 宪法收敛批）**——用户批准门禁处置清单与
  AGENTS.md 终版稿（approval-transcript 在档），六项语义取舍全按推荐项
  裁决；授权链＝wp2 宪法收敛批整改设计（规划审核 PASS）→用户裁决。
- 背景：门禁脚本与 AGENTS.md 正文分工重划——可由审查核实的规则写回
  正文，正文即权威；门禁只保留正文无法承载的执法。本件记录规则权威
  迁移决定、退役件清单与语义裁决，不复制活登记表（允许集与例外表
  只链接）、不复制当次摘要或过程日志。

## 决策

- **D1 规则权威迁回正文**：AGENTS.md 正文是规则权威；门禁脚本只承担
  正文无法承载的执法，由 `scripts/run_gates.py` 聚合。`docs/architecture.md`
  §1.3 分清三类承载：机器强制（门禁）、正文承载（AGENTS.md）、审查承载；
  活文档与 README 中把已退役件写为现行机制的表述同批清理。
- **D2 门禁收敛**：GATES 聚合 19→14，五类＝信任根、标准工具封装、
  登记通道、领域对拍、发布链（清单见 `scripts/run_gates.py`）。退役
  5 门（contract_headers/grep_gates/magic_numbers/module_graph/webapp）
  与 8 个生成器/辅助件（gen_status/gen_structure_nodes/gen_same_layer_edges/
  draft_lock_manifest/gate_patterns/webapp_network_lexer/same_layer_lib/
  structure_nodes_lib），`docs/status.md` 生成物删除；被退役件的规范
  承接关系见 `docs/architecture.md` §1.3/§4.4/§4.6 与 AGENTS.md 对应
  条款。非语义整改决定：数值字面量的逐路径真源区与声明面允许集
  （原 check_magic_numbers 的 13 个精确声明文件）唯一登记＝
  architecture §4.3「单位制与数值」，AGENTS.md 与 business-logic §9
  共同引用该节，不复制清单。不恢复已删脚本、不以新测试替代图谱校验。
- **D3 六项语义裁决**（用户 2026-12-11，均取推荐项）：
  1. 动态导入禁令收窄：禁以运行期数据决定模块名的动态导入与任意代码
     装载；固定路径 lazy import、由代码或登记表限定候选的装载属既定
     机制（AGENTS「安全与边界禁令」）。
  2. 监听边界按部署形态分写：裸机缺省 127.0.0.1:8000；legacy 容器内
     0.0.0.0:8000 且不发布宿主——禁止任何宿主端口发布 server 容器的
     8000（AGENTS/architecture §4.1）；desktop 服务端缺省 0.0.0.0:8621
     且须 token。
  3. webapp 出网：默认经 src/shared/api 输运层；既有直连逐处登记于
     docs/known-issues.md「网络直连站点登记」；远程服务器基址是用户
     配置的合法 HTTP(S) origin，新增硬编码第三方 host 须先写 ADR。
  4. 结构图谱降为手维护文档：import-linter 只执行各 pyproject 中的
     契约，不消费手维护图谱；图谱↔契约↔真实 import 一致性、desktop
     越层与同层边核对由审查承载；剩余风险登记 known-issues。
  5. 占位与宽异常：禁占位实现（placeholder 是过载词——UI 属性名与
     既有合法标识不封）；TODO/FIXME/XXX 按整词标记；宽捕获（裸
     `except:` 与 `except Exception`）须逐处理由并登记——唯一登记面＝
     known-issues「已批准的宽异常处理器」。
  6. 重锁保护：删除既有测试条目不再由裸 `--prune` 放行——prune 必须
     携带主控持有的显式批准删除清单，漏根或删除集超出批准清单即
     拒写；AGENTS 正文表述与脚本行为一致（实现口径见 D4）。
- **D4 测试信任链保全**：`check_readonly.py` 常驻扫描根在 core/tests、
  server/tests、units_lib 包内 tests 之外纳入 agent/tests 与 desktop/tests；
  `lock_tests.py` 的 `--prune` 改为全根前置＋独立批准删除清单
  （`--approved-deletions`）＋写前删除差集验证，漏根或删除集超批准即
  拒写；全仓 UTF-8 严格解码测试（九后缀）迁回
  `core/tests/arch/test_file_budgets.py`。三者均按 [TEST-LOCK] 独立
  提交、先红后绿；锁面键集 480 不增不减（迁回仅改该测试件哈希，
  批末由主控重锁）。验证责任＝各整改块的仓外夹具红绿证据与独立实现
  审核。
- **D5 旧 ADR 状态关系**（本件不改各 ADR 历史正文与原授权链；反向
  链接见各件状态行）：
  - superseded：ADR-015（锁面草稿器/CI 辅助工序）、ADR-017（节点
    生成/对照机制）——锁定/人审本体与分层事实不废止。
  - 部分替代：ADR-014（D1–D3 机器声明/生成/双校；同层边理由与 D4
    通配语义仍有效）、ADR-023（D1–D3/D5 status 生成、路由与计数
    消费；D4 sunset 历史决定不重审）。
  - 部分修订：ADR-009（仅数值执法/声明面归属）、ADR-013（仅词法
    执法与过载词口径）、ADR-027（仅 D5 的 L6 图校承诺）、ADR-028
    （「分层与执法面」自动扫描；桌面角色/监听/token 不变）、ADR-039
    （仅 D8 前端网络扫描→站点登记＋审查）。
  - 注记：ADR-040 状态行注明 D4 提及的检查为 WP2-b1 当批实测。
  - 不受影响：ADR-016、ADR-018、ADR-020、ADR-022、ADR-041 及其余
    ADR 不因共同出现某名而改状态。

## 影响

- 规范执行面由门禁改为正文＋审查后：漏同步、desktop 越层、同层例外、
  图谱漂移、placeholder 过载词、直连站点等不再机器执法，复核触发
  条件与登记面见 known-issues 与 AGENTS.md 对应条款；失去的机器面
  逐项登记于 known-issues「图谱一致性剩余风险」等条。
- 发布链登记件（core/pyproject.toml、八件 core、两件 server 说明）
  中引用已退役件的注释随同窗制品链重建清理（挂账见 known-issues
  产品面陈旧注释条）；制品链行为、契约与依赖零改变。
- 本件不新增脚本、不新增运行时依赖、不改 CI 工作流与验收基线。
