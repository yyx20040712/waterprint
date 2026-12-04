"""closure source 判定 registry_catalog 的 pytest 件：结构文件形状与独立快照全等。

输入:  scripts/check_municipal_closure.py（入口编排）＋真实仓数据包与独立快照（只读）
       ＋tmp_path 下的数据包副本（变异后同步摘要，使变异只命中被测判定）
输出:  断言结果（结构文件信封、目录成员、逐定义字面量、规格槽、端口、快照投影、
       四类规格槽的引用形状）；夹具绝不向仓内写文件
覆盖:  test-plan §2.7～§2.8；registry-boundary §4.2～§4.3、§1.1.1；主控裁定 C-11；
       拆分见 C-13 第 7 条与再拆裁定（主控：单件实测超过 400 行时按判定阶段再拆
       一个主题件，变异表随用例走）。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest


def _load_fixtures() -> ModuleType:
    """共用助手单一来源装载（importlib 路径加载——condition_mapping_facts.py 先例同款）。"""
    path = Path(__file__).resolve().parent / "municipal_closure_fixtures.py"
    spec = importlib.util.spec_from_file_location("municipal_closure_fixtures", path)
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_FIXTURES = _load_fixtures()
MANIFEST = _FIXTURES.MANIFEST
STRUCTURE = _FIXTURES.STRUCTURE
Edit = _FIXTURES.Edit
# 局部别名：沿用原私有名，使用例体保持拆分前的断言原文
_edit = _FIXTURES.edit
_judge = _FIXTURES.judge
_hit = _FIXTURES.hit
_definition = _FIXTURES.definition
_cases = _FIXTURES.cases


@pytest.fixture()
def pkg(tmp_path: Path) -> Path:
    """数据包副本（仓外）：夹具只改副本。"""
    return _FIXTURES.copy_package(tmp_path)


# ═══ S 段：结构文件形状与独立快照全等 ═══
_REF = {
    "ref_kind": "PendingSpecRef",
    "expected_spec_kind": "formula",
    "expected_spec_key": None,
    "status": "pending_formal_text",
    "since": "2026-11-23",
}

# 结构文件顶层（信封）：键集精确、版本一致、definitions 为对象数组
_ENVELOPE_CASES = (
    (
        "envelope_extra_key",
        lambda d: d.update(note="x"),
        "结构文件: 顶层键集须精确为",
    ),
    (
        "envelope_missing_key",
        lambda d: d.pop("schema_version"),
        "结构文件: 顶层键集须精确为",
    ),
    (
        "envelope_version_mix",
        lambda d: d.update(registry_version="municipal-structure-1.1"),
        "结构文件/registry_version",
    ),
    (
        "definitions_not_list",
        lambda d: d.update(definitions={}),
        "结构文件/definitions: 须为数组",
    ),
)

# 目录成员：数量、unit_type 序与成员、unit_type 唯一、定义须为对象
_MEMBERSHIP_CASES = (
    (
        "drop_one",
        lambda d: d["definitions"].pop(5),
        "定义数量 23 ≠ 独立快照 24",
    ),
    (
        "add_one",
        lambda d: d["definitions"].append({**_definition(d), "unit_type": "extra_unit"}),
        "定义数量 25 ≠ 独立快照 24",
    ),
    (
        "swap_one",
        lambda d: _definition(d, 5).update(unit_type="aao_tank"),
        "definitions/5/unit_type: 与独立快照不符",
    ),
    (
        "duplicate_type",
        lambda d: _definition(d, 5).update(unit_type=_definition(d, 4)["unit_type"]),
        "unit_type 须全目录唯一",
    ),
    (
        "definition_not_object",
        lambda d: d["definitions"].__setitem__(3, "pending"),
        "definitions/3: 定义须为对象",
    ),
)

# 逐定义：键集、字面量、标签、矿井水缺席、自带摘要、端口非空、数值叶、来源引用两键
_DEFINITION_CASES = (
    (
        "definition_extra_key",
        lambda d: _definition(d).update(note="x"),
        "definitions/0: 定义键集须精确",
    ),
    (
        "business_line",
        lambda d: _definition(d).update(business_line="sludge"),
        "definitions/0/business_line: 须为",
    ),
    (
        "status",
        lambda d: _definition(d).update(definition_status="resolved"),
        "definitions/0/definition_status: 须为",
    ),
    (
        "label_empty",
        lambda d: _definition(d).update(label_zh=""),
        "/label_zh: 须为非空字符串",
    ),
    (
        "label_mine",
        lambda d: _definition(d).update(label_zh="粗格栅（mine）"),
        "/label_zh: 含矿井水标识",
    ),
    (
        "type_mine",
        lambda d: _definition(d).update(unit_type="mine_cugeshan"),
        "/unit_type: 含矿井水标识",
    ),
    (
        "version_mix",
        lambda d: _definition(d).update(registry_version="municipal-structure-2.0"),
        "definitions/0/registry_version",
    ),
    (
        "own_hash",
        lambda d: _definition(d).update(unit_definition_hash="0" * 64),
        "不得自带摘要",
    ),
    (
        "no_ports",
        lambda d: _definition(d).update(ports=[]),
        "/ports: 须为非空数组",
    ),
    (
        "numeric_leaf",
        lambda d: _definition(d).update(default=0),
        "definitions/0/default: 结构版本不得出现数值",
    ),
    (
        "source_extra_key",
        lambda d: _definition(d)["source_refs"][0].update(norm="GB"),
        "/source_refs/0: 来源引用须恰为两键",
    ),
)

# 规格槽：须为引用数组（非裸 pending）、公式/约束槽恰一条、expected_spec_kind 与槽一致、工况映射槽数
_SLOT_CASES = (
    (
        "bare_string",
        lambda d: _definition(d).update(formula_spec_refs="pending"),
        "/formula_spec_refs: 规格槽须为引用数组",
    ),
    (
        "bare_null",
        lambda d: _definition(d).update(constraint_spec_refs=None),
        "/constraint_spec_refs: 规格槽须为引用数组",
    ),
    (
        "bare_object",
        lambda d: _definition(d).update(condition_mapping_spec_refs={}),
        "规格槽须为引用数组",
    ),
    (
        "bare_bool",
        lambda d: _definition(d).update(parameter_spec_refs=True),
        "规格槽须为引用数组",
    ),
    (
        "formula_zero",
        lambda d: _definition(d).update(formula_spec_refs=[]),
        "/formula_spec_refs: 公式槽须恰一条",
    ),
    (
        "constraint_two",
        lambda d: _definition(d).update(constraint_spec_refs=[dict(_REF), dict(_REF)]),
        "/constraint_spec_refs: 约束槽须恰一条",
    ),
    (
        "mapping_zero",
        lambda d: _definition(d).update(condition_mapping_spec_refs=[]),
        "工况映射槽数 0 ≠ 快照 1",
    ),
    (
        "mapping_two",
        lambda d: _definition(d)["condition_mapping_spec_refs"].append(
            dict(_REF, expected_spec_kind="condition_mapping")
        ),
        "工况映射槽数 2 ≠ 快照 1",
    ),
    (
        "kind_mismatch",
        lambda d: _definition(d)["formula_spec_refs"][0].update(expected_spec_kind="constraint"),
        "/formula_spec_refs/0/expected_spec_kind: 须为 'formula'",
    ),
)

# 端口：恰三键、fluid/direction 字面量、port_id 非空且定义内唯一
_PORT_CASES = (
    (
        "port_extra_key",
        lambda d: _definition(d)["ports"][0].update(recycle=True),
        "/ports/0: 端口须恰为三键",
    ),
    (
        "port_missing_key",
        lambda d: _definition(d)["ports"][0].pop("fluid"),
        "/ports/0: 端口须恰为三键",
    ),
    (
        "port_bad_fluid",
        lambda d: _definition(d)["ports"][0].update(fluid="GAS"),
        "/ports/0/fluid: 须为",
    ),
    (
        "port_bad_direction",
        lambda d: _definition(d)["ports"][0].update(direction="THROUGH"),
        "/ports/0/direction: 须为",
    ),
    (
        "port_empty_id",
        lambda d: _definition(d)["ports"][0].update(port_id=""),
        "/ports/0/port_id: 须为非空字符串",
    ),
    (
        "port_duplicate_id",
        lambda d: _definition(d)["ports"][1].update(
            port_id=_definition(d)["ports"][0]["port_id"]
        ),
        "/ports/1/port_id: 定义内重复",
    ),
)

# 独立快照投影：label、端口序、参数槽键序、来源引用 clause
_SNAPSHOT_CASES = (
    (
        "port_order",
        lambda d: _definition(d)["ports"].reverse(),
        "/ports: 与独立快照不符",
    ),
    (
        "parameter_key_drift",
        lambda d: _definition(d)["parameter_spec_refs"][2].update(
            expected_spec_key="coarse_bar_screen.other"
        ),
        "参数槽键与序",
    ),
    (
        "parameter_order_drift",
        lambda d: _definition(d)["parameter_spec_refs"].reverse(),
        "参数槽键与序",
    ),
    (
        "source_clause",
        lambda d: _definition(d)["source_refs"][0].update(clause="§9.9"),
        "/source_refs: 与独立快照不符",
    ),
    (
        "label_drift",
        lambda d: _definition(d).update(label_zh="细格栅"),
        "/label_zh: 与独立快照不符",
    ),
)

# 结构文件类变异总表（按判定阶段分六张主题表；并入一张参数表的收紧写法已还原）
_STRUCTURE_CASES = (
    *_ENVELOPE_CASES,
    *_MEMBERSHIP_CASES,
    *_DEFINITION_CASES,
    *_SLOT_CASES,
    *_PORT_CASES,
    *_SNAPSHOT_CASES,
)


@pytest.mark.parametrize(("mutation", "expected"), **_cases(_STRUCTURE_CASES))
def test_structure_mutation_fails_closed(pkg: Path, mutation: Edit, expected: str) -> None:
    """结构文件任一变异（信封/目录成员/字面量/规格槽/端口/快照投影）→ registry_catalog 拒；数据包判定不受影响。"""
    _edit(pkg, STRUCTURE, mutation)
    verdicts = _judge(pkg)
    _hit(verdicts["registry_catalog"], expected)
    assert verdicts["data_package"].status == "pass"


_REF_CASES = (
    (
        "extra_key",
        lambda ref: ref.update(note="x"),
        "引用键集须精确为五键",
    ),
    (
        "missing_key",
        lambda ref: ref.pop("since"),
        "引用键集须精确为五键",
    ),
    (
        "forged_spec_key",
        lambda ref: ref.update(spec_key="aao.k"),
        "伪造 VersionedSpecRef",
    ),
    (
        "forged_version",
        lambda ref: ref.update(version="1.0.0"),
        "伪造 VersionedSpecRef",
    ),
    (
        "forged_spec_hash",
        lambda ref: ref.update(spec_hash="0" * 64),
        "伪造 VersionedSpecRef",
    ),
    (
        "wrong_ref_kind",
        lambda ref: ref.update(ref_kind="VersionedSpecRef"),
        "/ref_kind: 须为 'PendingSpecRef'",
    ),
    (
        "wrong_status",
        lambda ref: ref.update(status="formal"),
        "/status: 须为 'pending_formal_text'",
    ),
    (
        "since_timestamp",
        lambda ref: ref.update(since="2026-11-23T00:00:00Z"),
        "/since: 须为 ISO 日期字符串",
    ),
    (
        "since_bad_calendar",
        lambda ref: ref.update(since="2026-02-30"),
        "/since: 须为 ISO 日期字符串",
    ),
    (
        "since_low_width",
        lambda ref: ref.update(since="2026-1-1"),
        "/since: 须为 ISO 日期字符串",
    ),
    (
        "empty_key",
        lambda ref: ref.update(expected_spec_key=""),
        "/expected_spec_key: 须为 null 或非空字符串",
    ),
    (
        "numeric_leaf",
        lambda ref: ref.update(default=0),
        "结构版本不得出现数值",
    ),
)
_SLOTS = (
    "parameter_spec_refs",
    "formula_spec_refs",
    "constraint_spec_refs",
    "condition_mapping_spec_refs",
)


@pytest.mark.parametrize("slot", _SLOTS)
@pytest.mark.parametrize(("mutation", "expected"), **_cases(_REF_CASES))
def test_reference_shape_fail_closed(pkg: Path, slot: str, mutation: Edit, expected: str) -> None:
    """四类规格槽的每条引用恰五键＋字面量：额外键/缺键/伪造 VersionedSpecRef/数值叶等一律拒。"""
    _edit(pkg, STRUCTURE, lambda document: mutation(_definition(document)[slot][0]))
    _hit(_judge(pkg)["registry_catalog"], f"definitions/0/{slot}/0", expected)


def test_snapshot_unavailable_fails_and_registers_not_run(pkg: Path) -> None:
    """S5c 补（S7a 待处置清单闭合）：独立快照不可用 → 判定 fail＋「独立快照不可用」未执行项登记（不冒充通过）。"""
    verdicts = _judge(pkg, pkg.parent / "absent-snapshot.json")
    catalog = verdicts["registry_catalog"]
    assert catalog.status == "fail"
    assert any("独立快照" in hit for hit in catalog.hits), catalog.hits
    assert any(
        "结构目录比对未执行：独立快照不可用" in note for note in catalog.not_run
    ), catalog.not_run
    assert verdicts["data_package"].status == "pass"
