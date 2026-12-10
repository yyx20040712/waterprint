"""WP1 server_contracts 呈现层读模型测试：包装、snapshot_seq 规则、校验器与投影（S4b，C-14）。

覆盖:  api-contract §4.2（响应包装名）、§4.3（一致读模型与 snapshot_seq 顶层规则）、
       #21（ResultDetail 判别）；AC-5（pydantic 单源）；test-plan §2.9.1 第 2 条（判别
       字段必填禁 default）；主控裁定 C-14 Q2～Q4。清单数据另见 test_openapi_catalog.py；
       请求体另见 test_openapi_models_requests.py；组件 schema 另见 test_openapi_schema.py。
期望来源: C-14 批准的提案字段集（方案 §4.1）手写；投影字段以 L0 字段定义为参照逐字段
       比对（L0 是单源）；枚举与约束 spot-check 为字面量。期望不取自呈现层自身。
授权注记链: U-2 2026-11-23 → api-contract AC-4/AC-5 → 主控裁定 C-14。
执行:  cd server && uv run pytest -c pyproject.toml --noconftest ../core/tests/server_contracts
       （同步用例、不用 conftest fixture；本件不建 app）。
"""

from __future__ import annotations

import typing
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError
from pydantic_core import PydanticUndefined
from waterprint_server.services.openapi_models import (
    AiRunLinkPage,
    AiSessionDetail,
    AiSessionSummary,
    AiSessionSummaryPage,
    AiTurnDetail,
    ApiMeta,
    ApprovalRequestDetail,
    ApprovalResult,
    ArtifactDetail,
    ArtifactSummary,
    ArtifactSummaryPage,
    CandidateEvaluationPage,
    CaseDetail,
    CaseIndexItem,
    CaseSummary,
    CaseSummaryPage,
    CaseVersionContent,
    CaseVersionDetail,
    DesignRevisionContent,
    DesignRevisionDetail,
    ProcessDesignDetail,
    ProcessDesignIndexItem,
    ProcessDesignSummary,
    ProcessDesignSummaryPage,
    ProjectDetail,
    ProjectSnapshotIndex,
    ProjectSummary,
    ProjectSummaryPage,
    ResultDetail,
    RunDetail,
    RunSummary,
    RunSummaryPage,
    SiteLayoutDetail,
    SiteLayoutIndexItem,
    SiteLayoutRevisionDetail,
)

from waterprint.contracts.ai_schema import AiRunLink, AiSession
from waterprint.contracts.artifact import ArtifactDescriptor
from waterprint.contracts.candidate_evaluation import CandidateEvaluation
from waterprint.contracts.case_schema import Case
from waterprint.contracts.design_schema import ProcessDesign, Project
from waterprint.contracts.event_envelope import EventEnvelope
from waterprint.contracts.result import (
    CalculateResult,
    ExploreResult,
    Result,
    SpatialResult,
)
from waterprint.contracts.run_options import (
    BlobRef,
    CalculateOptions,
    ExploreOptions,
    ExportOptions,
    SpatialOptions,
)
from waterprint.contracts.run_schema import Run
from waterprint.contracts.schema_common import Id, SiteLayoutRef, StrictFrozenModel

ID = "11111111-1111-4111-8111-111111111111"
HASH = "ab" * 32
TIMESTAMP = "2026-11-24T08:00:00.000000Z"

# ── snapshot_seq 顶层规则（api-contract §4.3；C-14 Q3）────────────────

SNAPSHOT_SEQ_MODELS: tuple[type[BaseModel], ...] = (
    ProjectDetail, ProjectSnapshotIndex, ProjectSummaryPage,
    ProcessDesignDetail, ProcessDesignSummaryPage, DesignRevisionDetail,
    DesignRevisionContent, CaseDetail, CaseSummaryPage, CaseVersionDetail,
    CaseVersionContent, SiteLayoutDetail, SiteLayoutRevisionDetail, RunDetail,
    RunSummaryPage, ResultDetail, CandidateEvaluationPage, ArtifactDetail,
    ArtifactSummaryPage, AiSessionDetail, AiSessionSummaryPage, AiTurnDetail,
    ApprovalRequestDetail, ApprovalResult, AiRunLinkPage,
)
# 不带 snapshot_seq：Summary 投影、三个清单项与 ApiMeta（请求体另件）
NO_SNAPSHOT_SEQ_MODELS: tuple[type[BaseModel], ...] = (
    ProjectSummary, ProcessDesignSummary, CaseSummary, RunSummary, ArtifactSummary,
    AiSessionSummary, ProcessDesignIndexItem, CaseIndexItem, SiteLayoutIndexItem, ApiMeta,
)
# 方案 §4.1：投影字段集（顺序即 L0 字段序）
PROJECTIONS: dict[type[BaseModel], tuple[type[BaseModel], tuple[str, ...]]] = {
    ProjectSummary: (
        Project, ("project_id", "label_zh", "created_at", "updated_at"),
    ),
    ProcessDesignSummary: (
        ProcessDesign,
        ("design_id", "project_id", "label_zh", "head_revision", "created_at", "updated_at"),
    ),
    CaseSummary: (
        Case, ("case_id", "project_id", "label_zh", "head_revision", "created_at", "updated_at"),
    ),
    RunSummary: (
        Run,
        ("run_id", "project_id", "kind", "mode", "status", "run_fingerprint", "created_at",
         "finished_at"),
    ),
    ArtifactSummary: (
        ArtifactDescriptor,
        ("artifact_id", "export_run_id", "artifact_type", "file_format", "lifecycle_state",
         "delivery_class_at_creation", "formal_allowed", "stale"),
    ),
    AiSessionSummary: (AiSession, ("session_id", "project_id", "created_at")),
}
# 方案 §4.1：包装的顶层键（顺序即声明序）
WRAPPER_FIELDS: dict[type[BaseModel], tuple[str, ...]] = {
    ProjectDetail: ("snapshot_seq", "project", "project_snapshot_index"),
    ProcessDesignDetail: ("snapshot_seq", "process_design"),
    CaseDetail: ("snapshot_seq", "case"),
    RunDetail: ("snapshot_seq", "run"),
    ArtifactDetail: ("snapshot_seq", "artifact"),
    AiSessionDetail: ("snapshot_seq", "session", "turn_ids"),
    AiTurnDetail: ("snapshot_seq", "turn"),
    ApprovalRequestDetail: ("snapshot_seq", "approval_request"),
    DesignRevisionDetail: ("snapshot_seq", "design_revision"),
    CaseVersionDetail: ("snapshot_seq", "case_version"),
    SiteLayoutRevisionDetail: ("snapshot_seq", "site_layout_revision"),
    DesignRevisionContent: ("snapshot_seq", "content"),
    CaseVersionContent: ("snapshot_seq", "content"),
    SiteLayoutDetail: ("snapshot_seq", "site_layout_id", "project_id", "head"),
    ResultDetail: ("snapshot_seq", "result_type", "result"),
    ApprovalResult: (
        "snapshot_seq", "approval_id", "status", "execution_result", "execution_error",
    ),
    ApiMeta: ("api_version", "data_version"),
}
PAGE_ITEM_MODELS: dict[type[BaseModel], type[BaseModel]] = {
    ProjectSummaryPage: ProjectSummary,
    ProcessDesignSummaryPage: ProcessDesignSummary,
    CaseSummaryPage: CaseSummary,
    RunSummaryPage: RunSummary,
    ArtifactSummaryPage: ArtifactSummary,
    AiSessionSummaryPage: AiSessionSummary,
    CandidateEvaluationPage: CandidateEvaluation,
    AiRunLinkPage: AiRunLink,
}


def _project() -> Project:
    return Project(
        schema_version="1.0.0", project_id=ID, label_zh="项目", created_at=TIMESTAMP,
        updated_at=TIMESTAMP, design_ids=[], case_ids=[], layout_ids=[], run_ids=[],
        ai_session_ids=[], artifact_ids=[],
    )


def _index(snapshot_seq: int) -> ProjectSnapshotIndex:
    return ProjectSnapshotIndex(
        snapshot_seq=snapshot_seq, process_designs=[], cases=[], site_layouts=[]
    )


def _blob() -> BlobRef:
    return BlobRef(content_digest=HASH, schema_version="1.0.0")


def _calculate() -> CalculateResult:
    return CalculateResult(
        schema_version="1.0.0", engineering_status="feasible", instance_observations=(),
        warnings=(), actual_dependency_index=_blob(),
    )


def _explore() -> ExploreResult:
    return ExploreResult(
        schema_version="1.0.0", candidate_summary_pages=(), comparison_semantics_hash=HASH,
        evaluation_stage="complete_final",
    )


def _spatial() -> SpatialResult:
    # 仅作分支身份载体：绕过重校验构造（几何载荷归 WP5）
    return SpatialResult.model_construct(
        schema_version="1.0.0", spatial_check_conclusions=(), geometry_projection=None,
        artifact_refs=(),
    )


# ── snapshot_seq 顶层规则与包装形状 ──────────────────────────────────


@pytest.mark.parametrize("model", SNAPSHOT_SEQ_MODELS)
def test_snapshot_seq_is_required_at_top_level(model: type[BaseModel]) -> None:
    """§4.3 第 1 条：读模型包装顶层必带 snapshot_seq（integer ≥ 0）。"""
    info = model.model_fields["snapshot_seq"]
    assert info.is_required()
    assert info.default is PydanticUndefined
    # api-contract §4.3 第 1 条：integer ≥ 0（字面期望——不由 SnapshotSeq 别名派生）
    assert model.model_json_schema()["properties"]["snapshot_seq"] == {
        "type": "integer", "minimum": 0, "title": "Snapshot Seq",
    }


@pytest.mark.parametrize("model", NO_SNAPSHOT_SEQ_MODELS)
def test_no_snapshot_seq_outside_read_model_wrappers(model: type[BaseModel]) -> None:
    """不带：Summary 投影、清单项与 ApiMeta（握手面非业务读模型——C-14 Q3）。"""
    assert "snapshot_seq" not in model.model_fields


def test_wrapper_top_level_keys_are_resource_names() -> None:
    """包装不平铺：顶层 snapshot_seq＋内层整体引用（键名＝资源名单数）。"""
    for model, names in WRAPPER_FIELDS.items():
        assert tuple(model.model_fields) == names, model.__name__


def test_wrapper_inner_types_follow_the_rulings() -> None:
    """C-14 Q2/Q3：turn_ids 为 list[Id]；SiteLayoutDetail.head 可空；内层整体引用 L0 模型。"""
    assert AiSessionDetail.model_fields["turn_ids"].annotation == list[Id]
    assert typing.get_args(SiteLayoutDetail.model_fields["head"].annotation) == (SiteLayoutRef, type(None))
    id_constraints = list(typing.get_args(Id)[1:])  # L0 Id 别名的 UUIDv4 约束
    approval_id = ApprovalResult.model_fields["approval_id"]
    assert approval_id.annotation is str and approval_id.metadata == id_constraints
    assert SiteLayoutDetail.model_fields["project_id"].metadata == id_constraints
    assert ProjectDetail.model_fields["project"].annotation is Project
    assert RunDetail.model_fields["run"].annotation is Run


def test_page_shells_carry_items_and_nullable_next_cursor() -> None:
    """页壳：snapshot_seq＋items＋next_cursor（可空、必填）。"""
    for page, item in PAGE_ITEM_MODELS.items():
        assert tuple(page.model_fields) == ("snapshot_seq", "items", "next_cursor"), page.__name__
        assert page.model_fields["items"].annotation == list[item]
        schema = page.model_json_schema()
        assert schema["properties"]["next_cursor"]["anyOf"][1] == {"type": "null"}
        assert set(schema["required"]) == {"snapshot_seq", "items", "next_cursor"}


def test_project_snapshot_index_items() -> None:
    """§4.3 表：三个清单数组，每项固定两键，current_* 显式可空。"""
    assert tuple(ProjectSnapshotIndex.model_fields) == (
        "snapshot_seq", "process_designs", "cases", "site_layouts",
    )
    for item, keys in (
        (ProcessDesignIndexItem, ("process_design_id", "current_revision_id")),
        (CaseIndexItem, ("case_id", "current_version_id")),
        (SiteLayoutIndexItem, ("site_layout_id", "current_revision_id")),
    ):
        assert tuple(item.model_fields) == keys
        nullable = item.model_json_schema()["properties"][keys[1]]
        assert {"type": "null"} in nullable["anyOf"]
    index = ProjectSnapshotIndex(
        snapshot_seq=3,
        process_designs=[ProcessDesignIndexItem(process_design_id=ID, current_revision_id=None)],
        cases=[CaseIndexItem(case_id=ID, current_version_id=ID)],
        site_layouts=[SiteLayoutIndexItem(site_layout_id=ID, current_revision_id=None)],
    )
    assert index.process_designs[0].current_revision_id is None
    assert index.cases[0].current_version_id == ID


def test_read_model_wrappers_use_the_l0_strict_frozen_base() -> None:
    for model in SNAPSHOT_SEQ_MODELS:
        assert issubclass(model, StrictFrozenModel), model.__name__
        schema = model.model_json_schema()
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"])


# ── 模型校验（ProjectDetail、ResultDetail、ApiMeta）─────────────────


def test_project_detail_requires_equal_snapshot_seq() -> None:
    """§4.3 第 3 条：顶层与索引内 snapshot_seq 必须相等（同一读事务）。"""
    detail = ProjectDetail(snapshot_seq=0, project=_project(), project_snapshot_index=_index(0))
    assert detail.snapshot_seq == detail.project_snapshot_index.snapshot_seq == 0
    with pytest.raises(ValidationError, match="snapshot_seq"):
        ProjectDetail(snapshot_seq=5, project=_project(), project_snapshot_index=_index(4))


Branch = Callable[[], BaseModel]


@pytest.mark.parametrize(
    ("result_type", "build"),
    [("calculate", _calculate), ("explore", _explore), ("spatial", _spatial)],
)
def test_result_detail_accepts_each_matching_branch(result_type: str, build: Branch) -> None:
    """C-14 Q4：result_type 必填三值判别，result 三型联合，分支一致。"""
    detail = ResultDetail(snapshot_seq=1, result_type=result_type, result=build())
    assert detail.result_type == result_type
    assert type(detail.result) is type(build())


def test_result_detail_rejects_mismatch_and_non_result_kinds() -> None:
    with pytest.raises(ValidationError, match="分支不一致"):
        ResultDetail(snapshot_seq=1, result_type="explore", result=_calculate())
    with pytest.raises(ValidationError):  # export 无 Result 信封（api-contract #21）
        ResultDetail(snapshot_seq=1, result_type="export", result=_calculate())
    with pytest.raises(ValidationError):  # extra=forbid
        ResultDetail(snapshot_seq=1, result_type="calculate", result=_calculate(), extra=1)
    with pytest.raises(ValidationError):  # strict：字符串不隐式转 int
        ResultDetail(snapshot_seq="1", result_type="calculate", result=_calculate())


def test_result_detail_reuses_the_l0_type_definitions() -> None:
    """Q4：result_type 与 result 的类型即 L0 result 模块的内联定义本体。"""
    hints = typing.get_type_hints(Result)
    detail_type = ResultDetail.model_fields["result_type"].annotation
    detail_content = ResultDetail.model_fields["result"].annotation
    assert detail_type == hints["result_type"]
    assert detail_content == hints["content"]
    assert typing.get_args(detail_type) == ("calculate", "explore", "spatial")


def test_api_meta_pins_api_version_and_has_no_snapshot_seq() -> None:
    """WP2-b2（ADR-041）：api_version Literal 随 API_VERSION 抬至 3.0.0；旧值仍拒。"""
    meta = ApiMeta(api_version="3.0.0", data_version="data-2026.11")
    assert meta.api_version == "3.0.0"
    assert ApiMeta.model_json_schema()["properties"]["api_version"]["const"] == "3.0.0"
    with pytest.raises(ValidationError):
        ApiMeta(api_version="1.9.9", data_version="x")
    assert "snapshot_seq" not in ApiMeta.model_fields


# ── 投影：字段集与 L0 字段定义 ───────────────────────────────────────


@pytest.mark.parametrize("summary_model", tuple(PROJECTIONS))
def test_projection_takes_field_set_and_definitions_from_l0(
    summary_model: type[BaseModel],
) -> None:
    """投影＝只取 L0 已有同名字段；类型与约束取自 L0 字段定义（不重声明）。"""
    source, names = PROJECTIONS[summary_model]
    assert tuple(summary_model.model_fields) == names
    for name in names:
        projected = summary_model.model_fields[name]
        origin = source.model_fields[name]
        assert projected.annotation == origin.annotation, name
        assert projected.metadata == origin.metadata, name
        assert projected.default == origin.default, name
        assert projected.is_required(), name


def test_projection_schema_spot_checks() -> None:
    properties = RunSummary.model_json_schema()["properties"]
    assert properties["kind"] == {
        "enum": ["calculate", "explore", "spatial", "export"], "title": "Kind", "type": "string",
    }
    assert ProjectSummary.model_json_schema()["properties"]["label_zh"] == {
        "type": "string", "minLength": 1, "title": "Label Zh",
    }
    lifecycle = ArtifactSummary.model_json_schema()["properties"]["lifecycle_state"]
    assert lifecycle["enum"] == ["creating", "ready", "failed", "superseded"]


def test_site_layout_detail_head_is_nullable() -> None:
    """Q2：SiteLayoutDetail 的 head 可空（已创建未发布）；其余顶层键必填。"""
    schema = SiteLayoutDetail.model_json_schema()
    assert schema["properties"]["head"]["anyOf"][1] == {"type": "null"}
    detail = SiteLayoutDetail(snapshot_seq=0, site_layout_id=ID, project_id=ID, head=None)
    assert detail.head is None
    wrapper: dict[str, Any] = ApprovalResult.model_json_schema()
    assert set(wrapper["required"]) == set(WRAPPER_FIELDS[ApprovalResult])


# ── K：判别字段必填禁 default（D3）──────────────────────────────────


@pytest.mark.parametrize(
    ("model", "field"),
    [
        (CalculateOptions, "kind"),
        (ExploreOptions, "kind"),
        (SpatialOptions, "kind"),
        (ExportOptions, "kind"),
        (Run, "kind"),
        (Result, "result_type"),
        (EventEnvelope, "type"),
        (ResultDetail, "result_type"),
    ],
)
def test_k_discriminator_field_is_required_without_default(
    model: type[BaseModel], field: str
) -> None:
    """K：判别字段必填、无 default，且在组件 required 内（TS 生成不得出现可选判别键）。"""
    info = model.model_fields[field]
    assert info.is_required()
    assert info.default is PydanticUndefined
    assert field in model.model_json_schema()["required"]
