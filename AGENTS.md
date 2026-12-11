# AGENTS.md —— WaterPrint

规则以本正文为准。门禁脚本只承担正文无法承载的执法（信任根、
标准工具封装、登记通道、领域对拍、发布链），由 scripts/run_gates.py
聚合执行；正文与门禁冲突时停下报告，不静默改任何一边。历史沿革
与被替代决策归 git 提交与 docs/archive/，不写入规则正文。发现规则
与实际需要不符时，报告后修订规则；不就地自创语义。

## 项目

WaterPrint：污水处理工艺设计计算平台。core 为 Python 计算内核，
server 为 FastAPI 契约面，webapp 为 React 前端，desktop 为静态宿主，
deploy 以双容器对外。现行开发主线是 municipal 新主干：契约先行，
发布制品（wheel 与契约 OCI）经发布清单受验；旧矿井水面冻结待退役。
规格说明与架构横切约定均无答案的问题，先问再动手。

## 安全与边界禁令（无条件，违反即返工）

- server 监听按部署形态区分：裸机缺省 127.0.0.1:8000；legacy 容器
  内 0.0.0.0:8000 且不向宿主发布——禁止任何宿主端口发布 server
  容器的 8000，compose 对外唯一入口是 nginx 的 8080；desktop
  服务端角色缺省 0.0.0.0:8621 且须 token。新增监听面或其他放宽
  须先报告
- webapp 网络请求默认经 src/shared/api 输运层；既有绕行直连
  （fetch/XHR/EventSource）逐处登记于 docs/known-issues.md，新增
  绕行须先报告并登记。远程服务器基址是用户配置的合法 HTTP(S)
  origin，不新增硬编码第三方 host，确需新增须先写 ADR
- 产品源码禁 eval/exec；禁以运行期数据决定模块名的动态导入与任意
  代码装载；固定路径 lazy import、由代码或登记表限定候选的装载属
  既定机制。测试夹具的受控注入除外，并在该件规格头注明
- 凭据与密钥不入库、不入日志、不入提交信息；真实云调用、对外
  上传与付费服务须单独批准，不在任何批次的默认授权内

## 代码组织

- 分层单向：server 依赖 core，webapp 只经生成客户端与输运层访问
  API。机器执法＝各 pyproject 中的 import-linter 契约（core、server
  与 agent）；改依赖先声明，真实 import 落在声明范围内的核对由审查
  承载
- 每个模块文件首个 docstring 含三段：职责（首行一句话）、输入、
  输出；__init__.py 同样受此约束
- 新源码文件先登记 docs/file-contracts.md 职责表再创建；WP1 冻结
  通道为 scripts/wp1_file_contracts.toml 预登记经 gen_contract_lines.py
  渲染。生成物禁手编：OpenAPI 契约由 dump_openapi 导出，orval 客户端
  由 pnpm orval 再生，职责表路径与导出列由渲染器维护
- 行数预算：入扫描范围的手写 .py/.ts/.tsx/.md ≤500 行，units_lib 的
  compute.py ≤400 行；生成区、构建输出与锁文件不在人工源码超限
  判定内，手写文件不因自称生成物获豁免。只以按职责拆分同目录新
  文件满足，不得删减注释、规格说明或测试夹具；文件出现第二职责
  即拆
- 跨包类型单源：契约类型以 core 公开名为准；server 呈现层与 webapp
  生成类型不得手写等价副本
- 死代码即删；方案切换时删除旧方案；提交前确认新文件被引用
- 同一逻辑第三次出现时抽函数
- 数值字面量只许来自 registry、单元 manifest、假设清单与系数库；
  真源区与声明面允许集逐路径唯一登记于 docs/architecture.md
  §4.3「单位制与数值」。上述真源区之外的源码仅允许 [0, 1, 2, 10]
- 产品源码与提交材料零外部模型代号（负锚扫描，词表单源＝
  scripts/check_model_names.py）
- 禁止占位实现；placeholder 是过载词，UI 属性名与既有合法标识不算。
  TODO/FIXME/XXX 按整词标记计入完成定义；裸 except: 与 except
  Exception 等宽捕获不得无理由、无登记（唯一登记面＝docs/known-
  issues.md「已批准的宽异常处理器」）；可预期错误仍用领域异常表达，
  不许静默；禁乱码字节
- 全部文件 UTF-8；Python 写文件显式 encoding="utf-8"

## 设计先行

- 涉及持久状态、异步与用户输入交织的行为改动，动手前先列出状态
  与迁移的完整枚举，再实现
- 跨模块、跨时间的行为不变量登记于模块规格头或镜像测试（镜像
  测试是正确行为的定义）；登记与代码冲突时报告差异，不静默改
  任何一边
- 同一模块同类缺陷第二次出现时，停止增量补丁，先写设计再实现
- 考虑防御性补丁时，先核对该分支是否承载必要的业务语义、其上游
  谁能真实产生该状态、既有机制是否已覆盖；核不清不动产品码。
  对不太可能被用户触发的业务逻辑，先与用户讨论再实现
- 改动模块 A 时核对相邻模块 B 对同一行为的声明；两处互斥即停下
  报告

## 测试纪律

- 测试目录由 test-lock.manifest.json 哈希锁定（core/tests、
  server/tests、units_lib 包内 tests、agent/tests、desktop/tests）：
  测试变更属显式流程——批末由主控携全根清单重锁
  （scripts/lock_tests.py；键集只增不减守卫强制，已批准的条目删除
  须以全根清单＋显式 --prune 放行，漏根挤出即拒写），独立提交且首行带
  [TEST-LOCK]；触碰三信任根（manifest/lock_tests/check_readonly）
  的提交同样受此标记约束（信任根守卫强制）
- 测试是合约：让实现迁就测试，而不是让测试迁就实现。发现测试
  本身有错，报告用户裁决，不自行修改测试使代码通过
- 每个新测试先跑红再跑绿；恒真断言比没有测试更危险
- 测试期望值唯一合法来源是 docs/norms 规范摘录与手算对照表；
  不得从产品常量导出期望
- 修核心模块（内核/契约面）前后各跑一遍其测试；server_contracts
  一律以 server venv 加 --noconftest 执行
- 非确定失败：单次复跑定绿可放行并记入 docs/known-issues.md；
  同一用例出现两次非确定失败即立案排查
- tests/**、门禁脚本、CI 工作流与 docs 契约表的变更，须在提交
  说明中显式申报理由——凭申报与 diff 审查承载
- 验收报告中的计数（用例数/文件数/行数）写入前经命令实测，不凭
  印象；命令链通过与否看退出码，不看 grep 是否命中
- 视觉与交互结论必须来自实际查看的图像或渲染文本，不接受几何
  全绿而内容不可见

## 工作流

- 复杂任务由主控（唯一对接用户的会话）编排：规划、规划审查、
  实现、独立审查、主控收尾（验证、提交、报告）；小任务主控直接
  做，不强制派发
- 实现岗不运行 git：交付工作树差量与验证记录，提交由主控执行；
  测试重锁仅主控。超出发范围的决定如实申报，不自行裁决
- 证据类任务探针先行：对框架或平台的新假设先实测探针取得红证
  再编码，修复后以同探针复测转绿；探针脚本写成文件后运行，
  python -c 仅限纯 ASCII 单行
- 对未提交的实现做临时变异验证时，禁用 git checkout 与 stash
  还原（会连带抹掉未提交工作）；用文件备份法：cp 备份、变异、
  测试、cp 还原、diff 确认为空后删备份
- 卡住就停下报告卡点；不删检查、不放宽断言、不引入新依赖
- 长任务一小时量级的运行与返回属常态，等待前先核对派工约定与
  产物位置；返工与评审尽量新开子代理，避免上下文污染
- 会话启动先读 docs/architecture.md；动代码前查 docs/
  file-contracts.md 与 docs/structure-graph.md，并读目标文件规格头
  及其镜像测试
- 多代理协作以 dev-troupe 插件现行命令与生效配置为唯一依据；
  工作区目录地图与环境事实见工作区根 AGENTS.md；过程文档放
  .zcode/dev-troupe/<task>/，不入本仓

## 文档

活文档集：docs/architecture.md（工程现状与横切约定）、
docs/known-issues.md（已知风险与挂账唯一权威）、
docs/municipal-trunk.md（municipal 主干现状）、docs/file-contracts.md
（逐文件职责表，机器校验）、docs/structure-graph.md（模块依赖与
调用链，手维护）、docs/adr/（决策记录）、docs/norms/（规范摘录与
手算对照）。行为或约束变化时在同批更新受影响的活文档；无文档
影响时不创建文档。

写作契约（对一切新写与重写生效）：直接说明对象、行为、条件和
结果；一个概念一个名称，沿用代码与项目已有术语；不用比喻、拟人
或口号代替技术定义；事实、推断、建议和决定分开；标题描述具体
内容，段落提供可核对的信息；修改时重写整个相关章节并删除失效
表述，不追加「最新说明」。平实中文，新术语先定义后使用。文档与
代码不一致时报告具体差异；用户刚修改的活文档代表最新设计意图，
代码和测试代表现状。

## 依赖与提交

- 禁止新增运行时依赖；确需新增，先写 ADR 并给提交加 [dep-change]
  尾注；core 与 server 的 pyproject 及锁文件变更必须带该尾注
- 一个逻辑单元一个 commit；提交前以 git diff --stat 自查范围，
  staging 显式列文件
- 提交信息用中文，首行为完整一句话，写明做了什么、为什么与
  验证结果
- 审计证据、探针工具件与过程材料写工作区 .zcode/dev-troupe/，
  不入本仓

## 完成定义

- python3 scripts/run_gates.py 全绿（余留门禁＝信任根、标准工具
  封装、登记通道、领域对拍、发布链）；core 与 server 全套测试及
  受影响的 webapp 构建、测试绿
- 源码无 TODO/FIXME/XXX 整词标记、无占位实现；宽捕获仅存于
  docs/known-issues.md 的宽异常登记；diff 无范围蔓延
- 触及其内容的架构段落或 ADR 已随批回写；无触及时如实申报
- 推送后确认 CI 结论为 success 才算收尾；推送与发布不随任何
  实现授权自动批准

## 常用命令

```bash
# 计算内核（uv）
cd core && uv sync && uv run pytest

# 门禁全跑（零依赖，系统 Python 直跑）
python3 scripts/run_gates.py

# 服务（默认只听 127.0.0.1:8000；数据包缺省自动定位 <仓库根>/data）
cd server && uv sync && uv run python -m waterprint_server.main

# 前端（pnpm）
pnpm install && pnpm -C webapp dev

# 部署（Docker 双容器，唯一对外入口 http://localhost:8080）
docker compose -f deploy/compose.yml up -d --build
```

## 环境事实（Linux）

- 主仓绝对路径 /home/yyx/work/智水蓝图/waterprint（独立 git 仓）；
  工作区根另载目录地图与代理配置
- git 仓库级身份 yyx / yyx@local；github 推取走宿主代理
- 本机无 Windows 只读属性屏障：测试完整性由 test-lock 哈希校验承担
- OCI 镜像构建禁用 attestation（--provenance=false），避免多 manifest
  层破坏摘要对账
- /tmp 大型验证装置用后即清
