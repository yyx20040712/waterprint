# data —— 版本化数据资产

> 一切数据带**版本与出处**；内核零硬编码（公式数值的真相要么在规范条文，
> 要么在这里）。数据包只读：写入走版本化发布流程，不在运行时修改。
> 双时态注记（2026-12-08）：下表旧面五包走「数据包通用规则」；
> `municipal/` 为 WP1 新主干注册快照，走另列「municipal 数据规则」，
> 两套身份与版本字段不互通。

| 目录 | 内容 | 消费方 |
|------|------|--------|
| `assumptions/` | 设计假设条目（六键带出处；引擎/安全/高程/管网四域） | registry/assumptions.py |
| `unit_prices/` | 定额单价（YAML，每条带出处；2019 黑龙江迁移，抽验 10%） | cost/prices.py |
| `constraint_kb/` | 约束知识库 | solution/constraints.py |
| `coefficients/` | 去除率/经验系数/指标带（随规范版本演进） | registry/coefficients.py |
| `templates/` | Excel 模板（计算书/管网，禁公式） | trace/calcbook.py、network/excel_io.py |
| `municipal/` | WP1 新主干注册快照（registry-structure-1.0＋数量政策；见下「municipal 数据规则」） | core registry municipal 装载 |

## 数据包通用规则（旧面五包：assumptions/unit_prices/constraint_kb/coefficients/templates）

1. 每个包目录含 `manifest.yaml`：`data_version`（语义化版本）+ 变更记录；
   `data_version` 进入可复算三元组（§16 A8）——本条为旧面口径。
2. 每条数据必须带 `source`（定额子目号/规范条文/手册页码）；
   无 source 条目加载即失败（代码侧强制）。
3. 迁移旧数据时人工抽验并记录在包 manifest（谁、何时、抽验比例）。
4. 文件 UTF-8；数值单位在字段名或 `unit` 字段显式声明（规范单位）。

## municipal 数据规则（WP1 新主干；ADR-031/032，registry-boundary §6）

1. 清单文件＝`manifest.json`（非 yaml）；身份字段＝`schema_version` +
   `registry_version`——**无 `data_version`，不套旧面可复算三元组**
   （不补造 `manifest.yaml`／`data_version`）。
2. `registry-structure-1.0.json`＝注册快照：24 类结构目录
   （definition_status=pending）＋171 参数槽（`parameter_spec_refs` 引用）
   ＋来源引用（`source_refs`）；`quantity-policies-1.0.0.json` 数量政策件
   伴生（非 yaml 规则面）。
3. 只读版本化：升级走 `registry_version` 换版，不就地改写；
   重放依据＝`registry_version + unit_definition_hash +
   actual_dependency_index`（registry-boundary §6.1）。
4. 消费方＝core registry municipal 装载（`docs/municipal-trunk.md` §2）；
   矿井水内容不进入本目录（ADR-031 冻结口径）。
