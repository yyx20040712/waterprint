# scripts —— CI 门禁脚本（纯标准库，系统 Python 直接可跑）

零第三方依赖：不装任何环境即可本地执行，与 CI 完全同口径。

```bash
python scripts/run_gates.py     # 一键跑全部门禁
```

| 脚本 | 门禁内容 | 规则出处 |
|------|----------|----------|
| check_file_budgets.py | 文件 ≤500 行；units_lib compute.py ≤400 | AGENTS 硬约束 |
| check_contract_headers.py | 每个 .py 契约头含 职责/输入/输出 | AGENTS 启动约束 / 硬约束 |
| check_grep_gates.py | grep 门禁：占位/裸 except/乱码 = 0；UTF-8 合法；compose 端口守卫（8000 不出容器网桥）。AUDIT-#20（b30）agent/ 全量纳管；联机第七批 b7 desktop/ 全量纳管；宽族 except 精确豁免=gate_patterns.WIDE_EXCEPT_WAIVERS（键=文件+函数限定名〔含类链〕+异常族〔AST 精确类型名，前缀连写不冒充〕，reason 非空强制，行号不作键；未消费豁免=腐烂报警；一条豁免至多消费一个处理器〔同键第二处必红〕；第四处宽族不在表必红，无整文件/整目录排除形态） | AGENTS 硬约束 |
| check_structure.py | 源码树 ↔ docs/file-contracts.md 双向同步；单元包固定结构（包计数 33 含 _template 模板登记行——实单元 32 口径见 check_module_graph.EXPECTED_UNIT_COUNT，AUDIT-#21 b30）；b7 起 desktop/waterprint_desktop 同款双向强制（规则 e）；WP1 预登记面四向校验（标记块 ↔ 登记源 ↔ 标记段外旧行 ↔ 源码导出面——手编/幽灵行/双重登记/缺导出/未登记公开名即红）；已登记未创建=可审计过渡态，逐项 [PENDING] 并计入汇总行，`--require-wp1-complete` 批末口径下 fail closed | AGENTS 硬约束 / implementation-plan §2.1 |
| check_readonly.py | 测试只读（manifest 哈希 + 只读属性 + 无未登记文件） | AGENTS 硬约束（测试只读） |
| check_trust_root.py | 信任根守卫：三信任根（manifest/lock_tests/check_readonly）变更必带 [TEST-LOCK]（CI 查 push range；本地查工作树+HEAD） | AGENTS 硬约束（测试只读；外审整改#3 H1） |
| check_module_graph.py | 结构图谱：依赖沿层序向下/无环/与 import-linter 双源一致/单元包三方互验/调用链路径存在（b7 起 SCAN_PY_ROOTS 含 desktop 面——desktop 分层执法=§1b 边声明子集校验） | AGENTS 硬约束（分层依赖）/ docs/structure-graph.md |
| check_webapp.py | 检查 TS 契约头、feature 分层与直接网络调用白名单，报告文件及源行号；生成物只排除 `shared/api/generated/` 子树 | file-contracts §5 |
| webapp_network_lexer.py | 在 TS/TSX 代码中定位 `fetch` 和 `new EventSource` 直接调用；忽略注释、普通字符串、模板及 JSX 的显示文本，保留插值和 JSX 表达式中的调用 | implementation-plan §8 S4c-R |
| check_magic_numbers.py | 魔法数字：代码数值字面量仅限 registry/quantity 真源区（白名单值 0/1/2/10） | AGENTS 硬约束 / business-logic §9 |
| check_constraint_sync.py | 约束键同步：constraint_kb 键集与单元消费面一致 | file-contracts §4 |
| check_deprecation_gate.py | 弃用闸：被替代符号/路径的过渡期执法 | ADR |
| check_dim_labels_mirror.py | 出图表 dims 标签镜像：出图取数表与 registry 显示键镜像一致 | UF-32 |
| check_family_parity.py | 同族双胞胎结构恒等（aao/cass energy 族等；family_parity_lib 共享） | ADR-024 |
| check_lint_imports.py | import-linter 包装器（两 pyproject 契约实跑） | AGENTS 硬约束（分层依赖） |
| check_model_names.py | 仓内 markdown 禁 AI 模型代号 | AGENTS 硬约束 |
| check_mypy.py | mypy strict 包装器（venv 工具链） | — |
| check_out_dims_consistency.py | 单元 manifest out_dims 声明与实际输出键一致 | file-contracts §3 |
| check_ruff.py | ruff 包装器（venv 工具链；三根 core/server/agent——desktop 暂不入：锁面迭代器钉三根，扩面随锁面解锁批） | — |
| run_gates.py | 门禁聚合入口（一键跑全部，CI gates job 同口径） | — |
| lock_tests.py | 生成锁定清单并设置只读属性（测试变更批末独立 commit 执行；键集只增不减守卫：漏根挤出既有条目 → 拒写 return 2；`--prune` 显式放行） | AGENTS 硬约束（测试只读） |
| draft_lock_manifest.py | 锁面草稿器（只读，AI 可跑）：工作树实测 vs manifest 三类差异+全根清单重锁命令；CI gates 红面时自动输出 | ADR-015 |
| gen_contract_lines.py | file-contracts 派生面生成器：①「N 行」注记数字刷新（幂等；在场/缺席人审定夺）；②`--sync-wp1` 自 scripts/wp1_file_contracts.toml 渲染三个 WP1 标记块（core→§1、server→§2、scripts→§4；幂等；登记源 fail-closed——幽灵路径/重复路径/双重登记/禁入字符/导出名非法一律拒写出）；③`--check-wp1` 标记块零漂校验（漂移/标记损坏退 1）。解析与渲染函数单源，供 check_structure.py 复用 | ADR-016 / implementation-plan §2.1 |
| wp1_file_contracts.toml | WP1 新源码预登记源（登记源，非脚本；自身无 FC 行）：路径/层级/唯一职责/来源契约/计划导出名/登记注记；`exports`=契约已命名且落点已定，`exports_pending`=契约提及但未确证（源码创建时须定稿为空）；经 gen_contract_lines.py --sync-wp1 渲染为职责表三个 WP1 标记块 | implementation-plan §2.1 |
| check_municipal_closure.py | municipal 新主干闭包门禁（U-5 严格口径，fail-closed）：`source`/`wheel`/`image`/`acceptance` 四子命令，JSON 报告含命中/排除/扫描起点/未执行项；退出码 0=全过、1=有 fail、2=有 not_implemented 或输入缺失/不可解析。S0 落地参数框架、输入校验与 AST import 闭包遍历（运行期可达口径，TYPE_CHECKING 不入闭包）；S1 起 source 判定接线 wp1_closure_sources（禁入闭包执法＋哈希卫生为 pass/fail 实检）；S3b 起注册目录与 data 包接线 wp1_closure_registry（registry_catalog/data_package 为 pass/fail 实检；可选 `--registry-snapshot` 覆盖独立快照路径），OpenAPI 由 `wp1_closure_openapi` 实检；S5a 起发布清单由 `wp1_closure_release_manifest` 实检——16 入口 source 现态全判定 pass、exit 0；S4a2 起 source 两项判定的编排函数 `registry_data_checks` 落本入口（manifest 读一次喂两项；判定规则在 wp1_closure_registry／wp1_closure_registry_structure／wp1_closure_data_package，共用基座在 wp1_closure_common）；**S5c 起（2026-12-04）：无参缺省行为＝manifest 驱动的 source 门**（16 入口与选项字面写死模块内——run_gates 以无参 subprocess 调用即命中本门，门禁数 18→19；显式 §7.2 命令形状不变）；acceptance 判定接线 `wp1_closure_acceptance`（outcome 全通过/计数/nodeid 基线 fail-closed，基线＝§7.3 三步人审批准面，批准前一律拒） | registry-boundary §4.2～§4.3 / implementation-plan §7 / U-4 |
| wp1_closure_sources.py | closure `source` 子命令判定规则模块（C-03 §7.6.1 拆件形态：入口 check_municipal_closure 只留编排与报告，判定规则归本模块）：新主干模块集（真源=wp1_file_contracts.toml core 块＋server 块）、禁入 import 闭包执法（C-14 起双区：core 入口闭包须 ⊆ core 正向允许清单＝core 登记新模块+包根 __init__+quantity.py，server 文件在 core 区即 §6.2 方向禁令命中；全量闭包另允许 TOML server 块登记件与 server 包根 __init__；清单外即 fail，命中输出 import 链与归因）、哈希卫生 AST 扫描（对象=core＋server 登记件：sha1/json.dumps(sort_keys=True)/round( 哈希预处理/latest-current 选择器/base_hash 兼容映射/第二 ErrorEnvelope/hashlib.sha256 出 canonical_json 之外） | implementation-plan §6.2 / C-03 §7.6.1 / C-14 |
| wp1_closure_common.py | closure 判定基座（C-03 §7.6.1 拆件形态；S4a2 第二提交自 wp1_closure_registry.py 拆出，主控裁定 C-13）：纯标准库。`Verdict` 判定数据（status／hits／excluded／not_run）；严格 JSON 解析（UTF-8、重复键拒、NaN/Infinity 拒）；JSON Pointer 转义；键集差；登记路径助手（拒绝对路径、`..`、反斜杠、符号链接逃逸）；`PASS`/`FAIL` 状态常量与 role 常量。无同目录兄弟依赖；其余助手保持私有名，供同目录兄弟模块 import | registry §4.2～§4.3 / C-11 / C-13 |
| wp1_closure_data_package.py | closure `source` 子命令判定规则模块（C-03 §7.6.1 拆件形态；S4a2 第二提交自 wp1_closure_registry.py 拆出，C-13）：纯标准库，不 import pydantic 或 waterprint 包；自 wp1_closure_common 取 `Verdict` 与严格解析、路径助手。`data_package`＝数据包内全部文件恰等于「manifest 登记文件 ∪ {manifest.json}」（未登记即休眠内容，拒）/全部 UTF-8 可解码/JSON 结构遍历键与字符串值禁入 `mine_water*`、`factor.mine_*`、`removal.mine_*`、`mine_43836` 与 `unit_kinds` 含 mine 条目（命中报文件与 JSON Pointer；令牌按含式、不区分大小写匹配，覆盖命名空间组合键）/非 JSON 文本文件按同组令牌文本扫描并在 detail 标注；输入缺失或不可解析即 fail 并登记未执行项；运行期 actual_dependency_index 归 WP3，记入该 Check 的 excluded；入口函数 `data_package_check` | registry §4.2～§4.3 / test-plan §2.7～§2.8 / C-11 |
| wp1_closure_registry.py | closure `source` 子命令判定规则模块（C-03 §7.6.1 拆件形态，S3b 创建；S4a2 第二提交拆出共用基座与结构段，C-13）：纯标准库对已解析 JSON 做结构判定（口径同 L0 模型与装载器，不复用其代码）。`registry_catalog` 判定链的 manifest 段、登记文件段与链编排：manifest.json 由入口严格解析一次后传入（重复键拒绝、不可解析即 fail 并登记未执行项）/键集精确/绑定版本＝`--registry-version`/角色规则（unit_definitions 恰一条、quantity_policies 至少一条）→ 登记文件路径（拒绝对路径、`..`、反斜杠、符号链接逃逸）/在场/原始字节 sha256 → 调用结构段 `structure_catalog_hits`；入口函数 `registry_catalog_check`，缺省独立快照路径 `DEFAULT_REGISTRY_SNAPSHOT`（`--registry-snapshot` 可覆盖） | registry §4.2～§4.3 / test-plan §2.7～§2.8 / C-11 |
| wp1_closure_registry_structure.py | closure `source` 子命令判定规则模块（C-03 §7.6.1 拆件形态；S4a2 第二提交自 wp1_closure_registry.py 拆出，C-13）：`registry_catalog` 判定链的结构段。结构文件顶层与逐定义形状、字面量（pending＋五键 PendingSpecRef；裸 pending、额外键、缺键、伪造 VersionedSpecRef、数值叶一律拒）→ 与独立快照全等（数量、unit_type 序、label、端口、参数槽键序、工况映射槽数、来源引用），另直接拒 unit_type/label_zh 含 mine；独立快照行可用性判定随本段，快照不可用或结构文件不可读/不可解析即 fail 并登记未执行项；入口函数 `structure_catalog_hits`，仅依赖 wp1_closure_common | registry §4.2～§4.3、§1.1.1 / test-plan §2.7～§2.8 / C-11 |
| wp1_closure_openapi_structure.py | 遍历 OpenAPI 路径与操作，排除规范扩展，按完整路径段区分 v2 与邻接命名空间；保留结构错误的 JSON Pointer | implementation-plan §7.2 |
| wp1_closure_openapi.py | 基于遍历结果逐面检查 v2 声明，包括操作 ID 归属、通道、标签及错误响应的实际 schema 引用；各面诊断汇成一个 Verdict | implementation-plan §7.2 |
| wp1_closure_release_manifest.py | closure `source` 子命令发布清单判定（S5a）：schema/键集/status（仅认 prepared/released，骨架即拒）/artifact 冻结身份/摘要槽空态（prepared 态三槽与 version、image_ref 必须空串——不得虚构摘要；released 态须 64 位十六进制）/entries≡闭包双向恰等（多=清单外休眠内容，缺=闭包文件未登记）/allowlist 正允许清单包含/public_modules 逐名解析∈entries/包根 shim∈entries 且为 `__init__.py`/三输入槽 path＋sha256（目录=聚合摘要：路径升序行拼接后取 SHA-256；不符即疑似被篡改拒）。纯标准库；`prepare_municipal_context` 消费同一判定面（单源） | registry §4；implementation-plan §7.2；U-5 |
| prepare_municipal_context.py | 严格构建上下文生成器（S5a）：按正允许清单把 entries＋inputs 复制到空的显式 `--out`（保持仓库相对路径；包根 `__init__` 随 entries 复制即最小包根 shim），写 `context-manifest.json` 逐文件 SHA-256 清单（S5b 据此登记 context_manifest_sha256）；清单判定不过（复用 `wp1_closure_release_manifest`）、闭包复算残缺、`--out` 已存在且非空、`--out` 落在主仓内、符号链接逃逸均拒绝；只写显式 `--out`，不写主仓源码，不构建 wheel（S5b） | registry §4；U-5 |
| gen_structure_nodes.py | §1a 节点表标记段展开（两 pyproject layers 契约+固定三叶；忘跑检测器=check_module_graph） | ADR-017 |
| structure_nodes_lib.py | §1a 取数/渲染/标记段共享库（校验端+生成端单源） | ADR-017 |
| gen_same_layer_edges.py | §1c 同层边声明块生成（same_layer_lib 共享） | ADR-014 |
| same_layer_lib.py | 同层边取数/渲染共享库 | ADR-014 |
| family_parity_lib.py | 同族结构恒等共享库（check_family_parity 消费） | ADR-024 |
| gen_status.py | docs/status.md 计数再生成为（门禁/锁面/OpenAPI/ADR/单元包/测试计数单源） | ADR-023 |
| gate_patterns.py | 特征串集中定义（供上面脚本与 pytest 复用）+ 宽族 except 豁免登记面 WIDE_EXCEPT_WAIVERS（AUDIT-#20，b30） | — |

> venv 内工具链（ruff/mypy/import-linter/pytest/coverage）在 CI 与
> `uv run` 环境中执行，不在本目录重复实现。

## WP1 职责表生成工序（预登记源 → 标记块 → 源码）

WP1 新源码的职责行不经手编：真源=`scripts/wp1_file_contracts.toml`，
由 `gen_contract_lines.py` 渲染进 `docs/file-contracts.md` 的三个标记块
（`WP1-FILE-CONTRACTS:CORE/SERVER/SCRIPTS`，分落 §1/§2/§4 末尾）。

```bash
python3 scripts/gen_contract_lines.py --sync-wp1             # TOML → 三个 WP1 标记块（幂等；缺标记则落脚手架）
python3 scripts/gen_contract_lines.py --check-wp1            # 标记块零漂校验（漂移/标记损坏退 1，不写出）
python3 scripts/check_structure.py                           # 双向同步 + WP1 面（过渡态逐项 [PENDING]）
python3 scripts/check_structure.py --require-wp1-complete    # 批末口径：预登记文件须全部已创建，否则红
```

- **工序**：先改 TOML → `--sync-wp1` 渲染职责行 → 再创建源码；文件创建后
  重跑 `--sync-wp1`、`check_structure.py` 与无参 `gen_contract_lines.py`
  （刷新既有「N 行」注记）。路径、导出名与表行禁手编。
- **登记源 fail-closed**：TOML 不可解析、未知表/字段、空清单、幽灵路径
  （绝对路径/`..`/反斜杠/越出块命名空间）、重复路径、与标记段外旧行双重
  登记、单元格含 `|`/反引号/换行或「N 行」注记形态、导出名非公开标识符
  或与 pending 交叠——一律拒写出。标记单边/重复/颠倒=标记损坏，报人工修复。
- **过渡态**：登记后、源码创建前的"登记文件不存在"是可审计过渡态——
  `check_structure.py` 默认逐项列 `[PENDING]` 并计入汇总行，不判红；
  批末口径加 `--require-wp1-complete`（CI/run_gates 接线归实现批 S5）。
- **导出面校验**（源码已存在时）：AST 静态公开面（`__all__` 优先；否则
  模块级非下划线 def/class/type 别名/赋值名，import 不计）须与登记
  `exports` 逐名相等——缺导出、未登记公开名、`exports_pending` 非空均红。
- **municipal 闭包门禁**（`check_municipal_closure.py`，四子命令）：

```bash
python3 scripts/check_municipal_closure.py source --entry <新主干入口模块> \
  --registry-version <显式版本> --openapi api-contracts/openapi.json \
  --data-root data/municipal --release-manifest deploy/municipal-release-manifest.json
python3 scripts/check_municipal_closure.py wheel --wheel <wheel> --require-no-mine-content
python3 scripts/check_municipal_closure.py image --image <镜像引用> --require-no-mine-content
python3 scripts/check_municipal_closure.py acceptance --junit <JUnit XML> \
  --require-complete-baseline <批准的 nodeid 基线>
```

  `--entry`/`--junit` 可重复；退出码 0=全部通过、1=有 fail、2=有
  `not_implemented` 或输入缺失/不可解析。报告须同时给出命中、排除、扫描
  起点、产物版本与未执行项；禁止只做 `grep` 后宣布合规。S3b 起 `source` 的
  `registry_catalog`（24 类结构注册目录↔独立快照全等＋manifest/登记文件/
  结构形状）与 `data_package`（文件清单恰等＋禁入令牌结构遍历）为 pass/fail
  实检；独立快照缺省 `core/tests/contracts/vectors/municipal_registry_v1.json`，
  可选 `--registry-snapshot <仓库相对路径>` 覆盖（测试夹具用），缺失或
  不可解析即 fail。`source` 的 `openapi_v2_section`（S4c）、
  `release_manifest_rules`（S5a）、`wheel`（S5b：archive 成员冻结面/RECORD
  对账/文本禁入令牌）与 `image`（S5b：docker save 逐层导出、顶层冻结面、
  whiteout 零容忍、无 Cmd/Entrypoint 配置面）已实检；**`acceptance` 已实装
  （S5c，2026-12-04）**：判定链＝`junit_readable`×N／
  `acceptance_baseline_present`／`junit_outcomes_all_passed`（skip 冒充
  passed、failure、error 均拒）／`junit_counts_vs_baseline`（Σ(tests 属性)
  对照基线行数，tests==0＝零收集拒）／`nodeid_baseline_match`（nodeid 集合
  双向恰等——少收/错收逐条命中）。**基线文件＝§7.3 三步人审批准面**
  （逐行一个完整 pytest nodeid，空行与 `#` 注释行允许；批准计数由基线行数
  派生——判定件不消费 manifest）：基线缺失或 null（零 nodeid 行）即
  fail-closed 且三项比对登记未执行——**未批准基线时真实 acceptance 不得
  通过（U-4）**；真实仓基线生成与批准归 S7a，本步不提前伪造。
  wheel/image 的 `--release-manifest <路径>` **必绑（S5ab 整改 M3，2026-12-04）**：
  无清单输出不得作为最终结果（argparse 拒）。两态显式区分——prepared 态＝
  **预扫**（内容判定＋闭包 equality 照常；`reconciliation_scope` 判定显式
  登记摘要对账未执行并执法空态纪律〔混槽即拒〕，报告 inputs.mode 标注）；
  released 态＝**最终全量执法**（wheel=闭包 equality＋`digests.wheel_sha256`
  ＋METADATA↔`artifact.version` 版本对账＋公开模块/shim 交叉约束；image=
  登记面 presence 恰等＋镜像内 context-manifest 受信基准逐件字节复核＋
  三槽摘要对账〔`oci_image_digest` 对照 `docker image inspect .Id`，且 .Id
  须等于归档 descriptor 链期望标识——save/inspect 绑定同一不可变对象〕＋
  `image_ref` 绑定＋版本对账＋交叉约束；登记与构建物不符即 fail，登记≠
  实算双值在案）。物理面按 ZipInfo/tar 头遍历：重名成员、目录形条目带
  字节、顶层普通文件、目录型 whiteout、符号链接、跨层重名均拒（B2/B3）。
  不能以 OpenAPI 局部通过代替整条 source 或制品验收。

  shim 对账工具（`wp1_closure_shim_reconcile.py`，S5ab 整改 B5）：安装态
  包根/公开模块导出面 dump（`--rig-python` 目标解释器 `-I` 子进程）＋严格
  比对（漂移即退出 1）；比对语义＝公开模块不可解析/面级安装来源不符/
  签名漂移、包根 __all__ 恒等、旧名来源不可证或落发布闭包内均拒；
  `--rig-dump/--dev-dump` 预置件供测试注入。

  S5a 严格上下文生成器（§7.2 命令块第一段；只写显式 `--out`，不构建 wheel；
  S5b 起上下文含构建配方槽 core/pyproject.toml 与
  deploy/Dockerfile.municipal-contracts——登记于清单 inputs.build_config/
  inputs.oci_recipe，正允许清单语义不放宽）：

```bash
python3 scripts/prepare_municipal_context.py \
  --manifest deploy/municipal-release-manifest.json --out <~/.cache 下新空目录>
```

  S5b 严格构建（§7.2/§7.4 命令块；上下文放 `~/.cache`，避开 /tmp——C-16
  第 8 条；不启动业务 server/UI、不推送 registry）：

```bash
WP1_CONTEXT=<~/.cache 下新空目录>/municipal
python3 scripts/prepare_municipal_context.py \
  --manifest deploy/municipal-release-manifest.json --out "$WP1_CONTEXT"
python3 scripts/check_municipal_closure.py source --entry <16 入口> …（同上）
( cd "$WP1_CONTEXT/core" && uv build --wheel --out-dir ../dist )
python3 scripts/check_municipal_closure.py wheel \
  --wheel "$WP1_CONTEXT"/dist/*.whl --require-no-mine-content
docker build -f "$WP1_CONTEXT/deploy/Dockerfile.municipal-contracts" \
  -t waterprint-municipal-contracts:wp1 "$WP1_CONTEXT"
python3 scripts/check_municipal_closure.py image \
  --image waterprint-municipal-contracts:wp1 --require-no-mine-content
```

  §7.4 仓外隔离安装复核四步（wheel 扫描绿后、OCI 构建前）：`uv venv`
  干净环境装实际 wheel＋锁定依赖（`uv export --project core --frozen
  --no-dev --no-emit-project` 取锁定版本）；仓外空目录 `python -I` 按
  `public_modules`（16 件）逐一 `import_module` 并记录 `__file__`（漏模块/
  依赖缺失/落回开发树即失败）；该环境复跑公开向量契约测试并单独保存
  JUnit；包根 shim 与开发态 `__all__`/导出对象来源/公开签名对账。

  清单判定与 `source` 门禁同一执法面（`wp1_closure_release_manifest` 单源）；
  `deploy/municipal-release-manifest.json` 现态 `status="released"`（S6-R
  二轮制品链重建后 digests 三槽与 artifact.version/image_ref 已填实——摘要
  值不在文档内联，以该清单为唯一权威登记处；仓外归档 tar 与校验和属过程区
  证据在档不进本仓）；entries＝16 入口闭包实态（以清单为准）。

  **CI 接线（S5c，2026-12-04）**：`.github/workflows/ci.yml`——gates job 经
  `run_gates.py`（GATES 19 门）自动获得无参 source 门；server job 增
  `server_contracts --noconftest --cov-append` 步（C-14 单独调用口径）；webapp
  job 增 `pnpm lint:contract` 步（R8 批准面对账另由
  `test_redocly_surface_parity.py` 执法）；独立 `wp1-closure` job 单列 §7.2
  全链（context→source→wheel→wheel 判定→OCI 构建→image 判定）——
  acceptance 步显式标注不执行（U-4 基线未批准，fail-closed 非静默跳过）；
  旧双容器镜像构建（deploy-build job）显式 legacy 标识。远端 CI 未跑＝
  not_run 如实登记；CI 零宿主 `.zcode` 依赖（16 入口为命令内字面、release
  manifest 为仓内受控件）。

## lock_tests.py 用法（AGENTS 硬约束·测试只读）

```bash
python scripts/lock_tests.py                    # 锁定两默认根（core/tests + server/tests）
python scripts/lock_tests.py <额外测试目录>...   # 追加锁定（如 units_lib 包内 tests）
python scripts/lock_tests.py --prune <路径...>   # 显式放行删除既有条目（慎用）
```

- **键集只增不减守卫**（COST2 事故设防）：写出前比对现有
  test-lock.manifest.json 键集——本次结果会删除既有条目（典型：
  裸跑默认两根，挤出 units_lib 包内 tests 条目）且未带 `--prune`
  时**拒绝写出**（return 2，manifest 字节不变），并提示携带覆盖
  旧条目的完整根清单重跑；确属有意删除才加 `--prune` 放行。
- **裸跑防呆警示**：无任何路径参数时打印一行警示（默认两根不含
  units_lib 包内 tests 条目——尾句随旗标条件化：未带 `--prune` 时
  "若既有条目被挤出将由守卫拦截"；带 `--prune` 时"--prune 已放行：
  本次可能直接删除既有条目"）。
