"""WP1 staleness 契约测试：30 格矩阵与上下文执法。

覆盖:  hashing §9.1～§9.3（判定步骤/最小矩阵/补充不变量）；SOURCE 域
       SM-R1～R6×五 target＋SM-X01/X02 全展开。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from waterprint.contracts.staleness import (
    ExplicitCurrentContext,
    ExplicitReference,
    FrozenHashContext,
    StaleContextError,
    judge_staleness,
)

VECTOR_FILE = Path(__file__).parent / "vectors" / "hashing_v1.json"
_FIELDS = (
    "process_hash", "design_space_hash", "case_hash", "layout_hash", "condition_hash",
    "evaluation_hash", "comparison_semantics_hash", "verification_snapshot_hash",
    "view_hash", "source_result_content_digest",
)


def _vectors():
    return json.loads(VECTOR_FILE.read_text(encoding="utf-8"))


def _ctx(raw: dict) -> FrozenHashContext | ExplicitCurrentContext:
    payload = {k: raw.get(k) for k in _FIELDS}
    payload["evaluation_stage"] = raw.get("evaluation_stage")
    return payload


def _reference(raw: dict) -> ExplicitReference:
    return ExplicitReference(
        ref=raw["ref"], kind=raw["kind"],
        frozen=FrozenHashContext(**_ctx(raw["frozen"])),
        current_context=ExplicitCurrentContext(**_ctx(raw["frozen"])),
        references=tuple(_reference(r) for r in raw.get("references", [])))


@pytest.mark.parametrize(
    "vector",
    _vectors()["stale_matrix_vectors"] + _vectors()["stale_additional_vectors"],
    ids=lambda v: v["id"] if isinstance(v, dict) else v,
)
def test_stale_matrix_cells(vector) -> None:
    inp = vector["input"]
    # explore 另传 evaluation_stage（§9.1）：输入顶层值注入 frozen 上下文
    frozen_raw = dict(inp["frozen_at_creation"])
    frozen_raw.setdefault("evaluation_stage", inp.get("evaluation_stage"))
    frozen = FrozenHashContext(**_ctx(frozen_raw))
    current_raw = dict(inp["current_context"])
    presentation = current_raw.pop("presentation", None)  # 无槽可放（SM-X01）
    current = ExplicitCurrentContext(**_ctx(current_raw))
    references = tuple(_reference(r) for r in inp.get("references", []))
    verdict = judge_staleness(frozen, current, references, inp["target"])
    expected = vector["expected_output"]
    assert verdict.status == expected["status"]
    assert list(verdict.reasons) == expected["reasons"]
    if "export_snapshot_changed" in expected:
        assert verdict.export_snapshot_changed == expected["export_snapshot_changed"]
    else:
        assert verdict.export_snapshot_changed is None
    # presentation 变化被丢弃且不影响判定（SM-X01：项目展示无任何槽位）
    if presentation is not None:
        assert presentation["project_name"] in ("甲", "乙")


def test_presentation_has_no_preimage_slot() -> None:
    """SM-X01 结构面：上下文模型无 presentation/theme/window 字段。"""
    model_fields = set(FrozenHashContext.model_fields) | set(ExplicitCurrentContext.model_fields)
    assert not model_fields & {"presentation", "theme", "window", "project_name"}


def test_missing_required_context_rejected_not_fresh() -> None:
    frozen = FrozenHashContext(
        process_hash=None, design_space_hash=None, case_hash="ab" * 32, layout_hash=None,
        condition_hash="ab" * 32, evaluation_hash=None, comparison_semantics_hash=None,
        verification_snapshot_hash=None, view_hash=None,
        source_result_content_digest=None, evaluation_stage=None)
    current = ExplicitCurrentContext(
        process_hash="cd" * 32, design_space_hash=None, case_hash="ab" * 32, layout_hash=None,
        condition_hash="ab" * 32, evaluation_hash="cd" * 32, comparison_semantics_hash=None,
        verification_snapshot_hash=None, view_hash=None,
        source_result_content_digest=None, evaluation_stage=None)
    with pytest.raises(StaleContextError) as excinfo:
        judge_staleness(frozen, current, (), "calculate")
    assert excinfo.value.code == "stale_context_unavailable"


def test_explore_complete_final_ignores_search_execution_change() -> None:
    """§9.3：完整真实终评 fresh——搜索执行段/设计空间变化只给新 Run 新指纹。"""
    base = dict.fromkeys(_FIELDS, None) | {"evaluation_stage": "complete_final"}
    frozen = FrozenHashContext(
        **base | {"process_hash": "ab" * 32, "case_hash": "ab" * 32,
                  "condition_hash": "ab" * 32, "comparison_semantics_hash": "ab" * 32,
                  "evaluation_hash": "ab" * 32, "design_space_hash": "ab" * 32})
    current = ExplicitCurrentContext(
        **base | {"process_hash": "ab" * 32, "case_hash": "ab" * 32,
                  "condition_hash": "ab" * 32, "comparison_semantics_hash": "ab" * 32,
                  "evaluation_hash": "cd" * 32, "design_space_hash": "cd" * 32})
    assert judge_staleness(frozen, current, (), "explore").status == "fresh"
    partial = frozen.model_copy(update={"evaluation_stage": "partial_final"})
    verdict = judge_staleness(partial, current, (), "explore")
    assert verdict.status == "stale"
    assert set(verdict.reasons) == {"design_space_changed", "explore_search_context_changed"}


def test_reasons_deduped_and_sorted() -> None:
    base = dict.fromkeys(_FIELDS, None) | {"evaluation_stage": None}
    frozen = FrozenHashContext(
        **base | {"process_hash": "ab" * 32, "case_hash": "ab" * 32,
                  "condition_hash": "ab" * 32, "evaluation_hash": "ab" * 32})
    current = ExplicitCurrentContext(
        **base | {"process_hash": "cd" * 32, "case_hash": "cd" * 32,
                  "condition_hash": "cd" * 32, "evaluation_hash": "cd" * 32})
    verdict = judge_staleness(frozen, current, (), "calculate")
    assert verdict.reasons == tuple(sorted(set(verdict.reasons)))
    assert verdict.reasons == ("calculate_evaluation_changed", "case_changed",
                               "condition_changed", "process_changed")
