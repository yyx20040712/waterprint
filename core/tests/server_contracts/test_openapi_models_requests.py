"""WP1 server_contracts 呈现层请求体测试：五主对象的创建与发布、AI 会话/轮次/审批决定（S4b，C-14）。

覆盖:  api-contract §4.2（请求 Schema 工作名列）；AC-5（pydantic 单源）；主控裁定
       C-14 Q1（#17 直接用 L0 RunCreateRequest）与 Q2（批准提案请求体字段集；请求体
       只携客户端可得字段）。读模型包装另见 test_openapi_models.py。
期望来源: C-14 批准的方案 §4.2 十件请求体字段集手写；复用字段以 L0 同名字段定义为参照
       逐字段比对（L0 是单源）。期望不取自呈现层自身。
授权注记链: U-2 2026-11-23 → api-contract AC-4/AC-5 → 主控裁定 C-14。
执行:  cd server && uv run pytest -c pyproject.toml --noconftest ../core/tests/server_contracts
       （同步用例、不用 conftest fixture；本件不建 app）。
"""

from __future__ import annotations

import pytest
from pydantic import BaseModel, ValidationError
from waterprint_server.services.openapi_models_requests import (
    AiSessionCreateRequest,
    AiTurnCreateRequest,
    ApprovalDecisionRequest,
    CaseCreateRequest,
    CaseVersionCreateRequest,
    DesignRevisionCreateRequest,
    ProcessDesignCreateRequest,
    ProjectCreateRequest,
    SiteLayoutCreateRequest,
    SiteLayoutRevisionCreateRequest,
)

from waterprint.contracts.ai_schema import AiSession, AiTurn
from waterprint.contracts.case_schema import Case, CaseVersion
from waterprint.contracts.design_schema import DesignRevision, ProcessDesign, Project
from waterprint.contracts.run_schema import RunCreateRequest
from waterprint.contracts.schema_common import StrictFrozenModel
from waterprint.contracts.site_layout import SiteLayout

ID = "11111111-1111-4111-8111-111111111111"

# 方案 §4.2（C-14 Q2 批准）：请求体字段集（顺序即 L0 字段序）
REQUEST_FIELDS: dict[type[BaseModel], tuple[str, ...]] = {
    ProjectCreateRequest: ("label_zh",),
    ProcessDesignCreateRequest: ("label_zh",),
    DesignRevisionCreateRequest: (
        "registry_version", "instances", "edges", "boundaries", "process_assumptions",
        "method_selections",
    ),
    CaseCreateRequest: ("label_zh",),
    CaseVersionCreateRequest: (
        "boundary_signature", "influent_bindings", "effluent_bindings", "discharge_standard",
        "project_constraints", "evaluation_metrics", "optimization_objectives",
    ),
    SiteLayoutCreateRequest: (),
    SiteLayoutRevisionCreateRequest: (
        "based_on_design_revision", "geometry_fingerprint", "coordinate_basis", "placements",
    ),
    AiSessionCreateRequest: ("project_id",),
    AiTurnCreateRequest: (
        "user_text", "consent_receipt_id", "turn_confirmation_receipt_id", "context_snapshot",
    ),
    ApprovalDecisionRequest: ("decision", "reason"),
}
# 复用字段：取 L0 同名字段定义（类型与约束）；ApprovalDecisionRequest 无 L0 来源（提案值）
REUSED_FIELDS: dict[type[BaseModel], type[BaseModel]] = {
    ProjectCreateRequest: Project,
    ProcessDesignCreateRequest: ProcessDesign,
    DesignRevisionCreateRequest: DesignRevision,
    CaseCreateRequest: Case,
    CaseVersionCreateRequest: CaseVersion,
    SiteLayoutRevisionCreateRequest: SiteLayout,
    AiSessionCreateRequest: AiSession,
    AiTurnCreateRequest: AiTurn,
}
# 服务端赋值字段不进请求体
SERVER_ASSIGNED_ABSENT: dict[type[BaseModel], tuple[str, ...]] = {
    ProjectCreateRequest: ("project_id", "created_at", "updated_at"),
    ProcessDesignCreateRequest: ("design_id", "project_id", "head_revision", "created_at"),
    DesignRevisionCreateRequest: (
        "design_revision_id", "design_id", "project_id", "revision", "created_at",
        "process_hash", "boundary_signature",
    ),
    CaseCreateRequest: ("case_id", "project_id", "head_revision", "created_at"),
    CaseVersionCreateRequest: (
        "case_version_id", "case_id", "project_id", "revision", "created_at", "case_hash",
    ),
    SiteLayoutRevisionCreateRequest: (
        "layout_id", "project_id", "revision", "layout_hash", "created_at",
    ),
    AiSessionCreateRequest: ("session_id", "created_at", "bindings"),
    AiTurnCreateRequest: (
        "turn_id", "session_id", "status", "provider", "origin", "model", "context_hash",
        "created_at",
    ),
}


@pytest.mark.parametrize("request_model", tuple(REQUEST_FIELDS))
def test_request_body_field_set_matches_the_approved_proposal(
    request_model: type[BaseModel],
) -> None:
    """C-14 Q2：字段集逐件等于提案；全部必填（可空不等于可省略）；extra=forbid＋strict＋frozen。"""
    assert tuple(request_model.model_fields) == REQUEST_FIELDS[request_model]
    assert all(info.is_required() for info in request_model.model_fields.values())
    config = request_model.model_config
    assert config["extra"] == "forbid"
    assert config["strict"] is True
    assert config["frozen"] is True
    assert issubclass(request_model, StrictFrozenModel)


@pytest.mark.parametrize("request_model", tuple(REUSED_FIELDS))
def test_request_body_fields_reuse_l0_definitions(request_model: type[BaseModel]) -> None:
    """复用字段：类型、约束与默认值逐字段等于 L0 同名字段。"""
    source = REUSED_FIELDS[request_model]
    for name in REQUEST_FIELDS[request_model]:
        reused = request_model.model_fields[name]
        origin = source.model_fields[name]
        assert reused.annotation == origin.annotation, name
        assert reused.metadata == origin.metadata, name
        assert reused.default == origin.default, name


def test_server_assigned_fields_stay_out_of_request_bodies() -> None:
    """请求体只携客户端可得字段：ID、时间、哈希、版本号与清单不进请求体。"""
    for request_model, absent in SERVER_ASSIGNED_ABSENT.items():
        assert not set(absent) & set(request_model.model_fields), request_model.__name__
    assert REQUEST_FIELDS[SiteLayoutCreateRequest] == ()  # 空对象（L0 无聚合属性）
    schema = SiteLayoutCreateRequest.model_json_schema()
    assert schema["type"] == "object"
    assert schema["properties"] == {}
    assert not schema.get("required")
    assert schema["additionalProperties"] is False


def test_run_create_uses_the_l0_request_model() -> None:
    """C-14 Q1＝方案 A：#17 请求体直接是 L0 RunCreateRequest，不新造呈现层模型。"""
    assert RunCreateRequest.__module__ == "waterprint.contracts.run_schema"
    assert tuple(RunCreateRequest.model_fields) == (
        "schema_version", "kind", "input_snapshot", "result_source_set",
    )
    assert "RunCreateRequest" not in {model.__name__ for model in REQUEST_FIELDS}


def test_request_body_validation_examples() -> None:
    assert ProjectCreateRequest(label_zh="项目").label_zh == "项目"
    with pytest.raises(ValidationError):  # L0 label_zh 的 min_length=1
        ProjectCreateRequest(label_zh="")
    with pytest.raises(ValidationError):  # 服务端赋值字段不入请求体
        ProjectCreateRequest(label_zh="项目", project_id=ID)
    assert SiteLayoutCreateRequest().model_dump() == {}
    with pytest.raises(ValidationError):
        SiteLayoutCreateRequest(layout_id=ID)
    assert ApprovalDecisionRequest(decision="approve", reason=None).reason is None
    with pytest.raises(ValidationError):
        ApprovalDecisionRequest(decision="maybe", reason=None)
    with pytest.raises(ValidationError):  # 可空不等于可省略
        ApprovalDecisionRequest(decision="approve")
    turn = AiTurnCreateRequest(
        user_text="你好", consent_receipt_id=ID, turn_confirmation_receipt_id=None,
        context_snapshot=[],
    )
    assert turn.context_snapshot == []
    with pytest.raises(ValidationError):  # strict：ID 不收非 UUIDv4 文本
        AiSessionCreateRequest(project_id="not-a-uuid")
