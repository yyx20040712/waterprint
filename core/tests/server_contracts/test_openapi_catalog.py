"""WP1 server_contracts 清单数据测试：声明操作、契约常量、模型引用与自检（S4b，C-14）。

覆盖:  方案 §3（37 操作登记项、参数与头、错误档）、§5（清单结构、validate_catalog 自检、
       公开面不 import fastapi／registry）；api-contract §4.2、§5；AC-4/AC-6；
       呈现层模型与请求体、段生成与合并分别见 test_openapi_models*.py 与
       test_openapi_schema.py。
期望来源: api-contract §4.2 手写的编号序、operationId、实现波次与 spot-check 文案；
       方案 §3.2/§3.3 的错误档与头参数字面量。期望不取自产品代码。
授权注记链: U-2 2026-11-23 → api-contract AC-4/AC-6 → 主控裁定 C-14。
执行:  cd server && uv run pytest -c pyproject.toml --noconftest ../core/tests/server_contracts
       （同步用例、不用 conftest fixture；本件不建 app）。
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import FrozenInstanceError, replace
from http import HTTPStatus
from pathlib import Path

import pytest
from waterprint_server.services import openapi_catalog as catalog_module
from waterprint_server.services.openapi_catalog import DECLARED_OPERATIONS, validate_catalog
from waterprint_server.services.openapi_catalog_ai import (
    AI_APPROVAL_OPERATIONS,
    AI_RUN_LINK_OPERATIONS,
    AI_SESSION_OPERATIONS,
    AI_TURN_OPERATIONS,
)
from waterprint_server.services.openapi_catalog_common import (
    API_VERSION,
    ERR_CONFLICT_READ,
    ERR_CREATE,
    ERR_CREATE_NESTED,
    ERR_EVENT_STREAM,
    ERR_META,
    ERR_READ_BY_ID,
    ERR_READ_LIST,
    EXPECTED_DECLARED_OPERATIONS,
    EXPECTED_DECLARED_PATHS,
    EXTRA_FORBIDDEN,
    EXTRA_RATE_LIMITED,
    EXTRA_RUN_SERVICE_503,
    EXTRA_SERVICE_503,
    OPENAPI_VERSION,
    PAGE_DEFAULT_LIMIT,
    PAGE_MAX_LIMIT,
    REQUIRED_SECURITY_SCHEMES,
    V2_PATH_PREFIX,
    V2_TAGS,
    AfterSeqParam,
    CacheControlNoStoreResponseHeader,
    CursorParam,
    DeclaredOperation,
    EtagResponseHeader,
    IdempotencyKeyHeader,
    IdempotencyReplayedHeader,
    IfMatchHeader,
    LimitParam,
    OpenapiContractError,
    PageQuery,
    RequestUnionSpec,
    ResponseKind,
    RetryAfterOptionalResponseHeader,
    RetryAfterResponseHeader,
    SecurityMode,
)
from waterprint_server.services.openapi_catalog_projects import (
    CASE_OPERATIONS,
    PROCESS_DESIGN_OPERATIONS,
    PROJECT_OPERATIONS,
    SITE_LAYOUT_OPERATIONS,
)
from waterprint_server.services.openapi_catalog_revisions import (
    CASE_VERSION_OPERATIONS,
    DESIGN_REVISION_OPERATIONS,
    SITE_LAYOUT_REVISION_OPERATIONS,
)
from waterprint_server.services.openapi_catalog_runs import (
    ARTIFACT_OPERATIONS,
    OPTIONS_OPERATIONS,
    RUN_OPERATIONS,
)
from waterprint_server.services.openapi_models_requests import (
    RegisterRunOptionsRequest,
    SettingsWriteRequest,
)

SERVICES_DIR = Path(__file__).resolve().parents[3] / "server" / "waterprint_server" / "services"

# api-contract §4.2 编号序（#30 两 GET 相邻）与 37 个 operationId
EXPECTED_OPERATION_IDS: tuple[str, ...] = (
    "createProject", "listProjects", "getProject",
    "createProcessDesign", "listProcessDesigns",
    "publishDesignRevision", "getDesignRevision", "getDesignRevisionContent",
    "createCase", "listCases",
    "publishCaseVersion", "getCaseVersion", "getCaseVersionContent",
    "createSiteLayout", "publishSiteLayoutRevision", "getLayoutRevision",
    "createRun", "listRuns", "getRun", "cancelRun", "getRunResult", "listRunCandidates",
    "listArtifacts", "getArtifact", "downloadArtifactContent", "downloadArtifactAuditView",
    "getEventStream", "pullEventLog",
    "createAiSession", "listAiSessions", "getAiSession", "createAiTurn", "streamAiTurn",
    "getApprovalRequest", "decideApproval", "listAiRunLinks",
    "getApiMeta",
    "registerRunOptions", "getRuntimeSettings", "updateRuntimeSettings",  # WP2-b2 #37～#39
)
EXPECTED_NUMBERS: tuple[str, ...] = (
    *(str(number) for number in range(1, 30)), "30a", "30b",
    *(str(number) for number in range(31, 37)),
    "37", "38", "39",  # WP2-b2
)
# 「实现波次」列：缺省 WP2；下列为原样记录的例外（括注保留）
EXCEPTIONAL_WAVES = {
    "createSiteLayout": "WP2（首消费 WP5）",
    "publishSiteLayoutRevision": "WP2（WP5 载荷细化）",
    "getLayoutRevision": "WP2（WP5 载荷细化）",
    "createRun": "WP2；calculate 首实装 WP3、explore WP4、spatial/export WP5",
    "getRunResult": "WP2（结构）；内容 WP3～WP5",
    "listRunCandidates": "WP4（载荷与分页语义归 WP4）",
    "listArtifacts": "WP5",
    "getArtifact": "WP5",
    "downloadArtifactContent": "WP5",
    "downloadArtifactAuditView": "WP5（行为规格归 evaluation-verification-artifact-schemas.md）",
    "pullEventLog": "WP2（序号作用域归 events-errors-idempotency.md）",
    "createAiSession": "WP7（Schema 名归 ai-contracts.md）",
    "listAiSessions": "WP7",
    "getAiSession": "WP7",
    "createAiTurn": "WP7",
    "streamAiTurn": "WP7",
    "getApprovalRequest": "WP7",
    "decideApproval": "WP7",
    "listAiRunLinks": "WP7",
    "registerRunOptions": "WP2（登记/校验语义归 B5；限额初值待 B10 实测复核）",
    "getRuntimeSettings": "WP2（消费 B7）",
    "updateRuntimeSettings": "WP2（消费 B7；限额初值待 B10 实测复核）",
}
# WP2-b2 三行的授权锚（真实 b2 ADR 链——不伪称 U-2 授权新操作）
_B2_AUTHORITY = "WP2-b2 D2/D3=B（ADR-041；wp2/b2-design/design.md §1 #{number}）"
B2_AUTHORITIES = {
    "registerRunOptions": _B2_AUTHORITY.format(number="37"),
    "getRuntimeSettings": _B2_AUTHORITY.format(number="38"),
    "updateRuntimeSettings": _B2_AUTHORITY.format(number="39"),
}
# 「用途」列 spot-check（单元格内 a6 处置注记不入公开文案；#30 拆两条）
EXPECTED_SUMMARIES = {
    "createProject": "创建项目",
    "createRun": "创建 Run（四 kind 判别联合请求体；幂等键头；Run 创建时冻结完整快照）",
    "getRunResult": "Result 读取（按 kind 分型；无隐式 latest——只经显式 run_id）",
    "downloadArtifactContent": "产物文件下载（binary；服务端 formal gate fail closed+来源校验）",
    "listAiSessions": "会话列表",
    "getAiSession": "会话详情（含 turns 索引）",
    "streamAiTurn": "AiTurn 流式事件（SSE）",
    "getApiMeta": "API/data 版本握手",
    "registerRunOptions": "登记 Run kind 选项（四 kind 判别联合请求体；幂等键头；BlobRef 回执）",
    "getRuntimeSettings": "全局部署/本机设置读取（脱敏状态投影；不是项目字段；不缓存）",
    "updateRuntimeSettings": "全局设置只写命令（set/clear 严格 action 联合；幂等键头；回执同一脱敏状态）",
}
STREAM_OPERATIONS = frozenset({"getEventStream", "streamAiTurn"})
BINARY_OPERATIONS = frozenset({"downloadArtifactContent", "downloadArtifactAuditView"})
# 方案 §3.2「错误状态码」列的字母组 → 状态码集
ERROR_TIERS: tuple[tuple[tuple[HTTPStatus, ...], set[int]], ...] = (
    (ERR_CREATE, {400, 401, 409, 422, 500}),
    (ERR_CREATE_NESTED, {400, 401, 404, 409, 422, 500}),
    (ERR_READ_LIST, {401, 422, 500}),
    (ERR_READ_BY_ID, {401, 404, 422, 500}),
    (ERR_CONFLICT_READ, {401, 404, 409, 422, 500}),
    (ERR_EVENT_STREAM, {401, 404, 422, 500, 502}),
    (ERR_META, {401, 500}),
)
UUID_V4_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
L0_ALLOWLIST = {
    "RunCreateRequest": "waterprint.contracts.run_schema",
    "EventEnvelopePage": "waterprint.contracts.event_envelope",
    "BlobRef": "waterprint.contracts.run_options",  # WP2-b2：#37 命令回执
}
PRESENTATION_MODULES = {
    "waterprint_server.services.openapi_models",
    "waterprint_server.services.openapi_models_requests",
}
OPENAPI_MODULES = (
    "openapi_catalog", "openapi_catalog_ai", "openapi_catalog_common",
    "openapi_catalog_projects", "openapi_catalog_revisions", "openapi_catalog_runs",
    "openapi_models", "openapi_models_requests", "openapi_normalize", "openapi_schema",
)


def _by_id(operation_id: str) -> DeclaredOperation:
    matches = [
        operation for operation in DECLARED_OPERATIONS if operation.operation_id == operation_id
    ]
    assert len(matches) == 1
    return matches[0]


# ── H：清单结构 ─────────────────────────────────────────────────────


def test_h_catalog_has_37_operations_on_32_paths_in_number_order() -> None:
    """H：条数 40、路径 34（WP2-b2：37/32→40/34，白名单常量同值）、编号序与 operationId 逐条等于字面。

    历史函数名/ID 保留（基线 nodeid 不迁移；先例＝arch 金丝雀同名口径）。
    """
    operations = DECLARED_OPERATIONS
    assert len(operations) == EXPECTED_DECLARED_OPERATIONS == 40
    assert len({operation.path for operation in operations}) == EXPECTED_DECLARED_PATHS == 34
    assert tuple(operation.operation_id for operation in operations) == EXPECTED_OPERATION_IDS
    assert tuple(operation.number for operation in operations) == EXPECTED_NUMBERS
    assert len({(operation.method, operation.path) for operation in operations}) == 40
    assert all(operation.path.startswith(V2_PATH_PREFIX) for operation in operations)
    assert all(operation.wave and operation.authority for operation in operations)
    assert not any(operation.implemented for operation in operations)
    validate_catalog(DECLARED_OPERATIONS)  # 真实清单自检通过


def test_h_domain_groups_compose_the_catalog() -> None:
    """H：全清单＝四个域件＋事件、握手两域的顺序拼接。"""
    groups = (
        PROJECT_OPERATIONS, PROCESS_DESIGN_OPERATIONS, DESIGN_REVISION_OPERATIONS, CASE_OPERATIONS,
        CASE_VERSION_OPERATIONS, SITE_LAYOUT_OPERATIONS, SITE_LAYOUT_REVISION_OPERATIONS,
        RUN_OPERATIONS, ARTIFACT_OPERATIONS, catalog_module.EVENT_OPERATIONS,
        AI_SESSION_OPERATIONS, AI_TURN_OPERATIONS, AI_APPROVAL_OPERATIONS, AI_RUN_LINK_OPERATIONS,
        catalog_module.META_OPERATIONS,
        OPTIONS_OPERATIONS,  # WP2-b2 #37（runs 域件组；装配序在 36 之后）
        catalog_module.SETTINGS_OPERATIONS,  # WP2-b2 #38/#39
    )
    flattened = tuple(operation for group in groups for operation in group)
    assert flattened == DECLARED_OPERATIONS
    assert [len(group) for group in groups] == [3, 2, 3, 2, 3, 1, 2, 6, 4, 2, 3, 2, 2, 1, 1, 1, 2]


def test_h_entries_record_wave_authority_and_success_status() -> None:
    """H：wave 按「实现波次」列原样记录；授权锚指向行号（#30 两 GET 同指 #30）；成功码仅 createRun 为 202。

    WP2-b2 三行按真实 b2 ADR 键单独断言（不伪称 U-2 授权新操作）。
    """
    assert len(DECLARED_OPERATIONS) == 40  # 非空集——逐条断言不空转
    for operation in DECLARED_OPERATIONS:
        assert operation.wave == EXCEPTIONAL_WAVES.get(operation.operation_id, "WP2")
        row = "30" if operation.number in {"30a", "30b"} else operation.number
        expected_authority = B2_AUTHORITIES.get(
            operation.operation_id, f"api-contract §4.2 #{row}（AC-4；U-2 2026-11-23）"
        )
        assert operation.authority == expected_authority
        assert operation.method in {"GET", "POST"}
        expected = HTTPStatus.ACCEPTED if operation.operation_id == "createRun" else HTTPStatus.OK
        assert operation.success_status == expected
        assert operation.summary and "【" not in operation.summary
        assert operation.tag in V2_TAGS


def test_h_summaries_are_the_purpose_column_text() -> None:
    """H：summary spot-check——「用途」列单元格首个 a6 注记前的原文。"""
    for operation_id, summary in EXPECTED_SUMMARIES.items():
        assert _by_id(operation_id).summary == summary


def test_h_response_shape_and_security_per_operation() -> None:
    """H：SSE 两条（双通道）／binary 两条／其余 JSON 带 response_model。"""
    assert len(DECLARED_OPERATIONS) == 40  # 非空集——逐条断言不空转（WP2-b2）
    for operation in DECLARED_OPERATIONS:
        operation_id = operation.operation_id
        if operation_id in STREAM_OPERATIONS:
            expected_kind, security = ResponseKind.SSE, SecurityMode.BEARER_OR_SSE_TOKEN_QUERY
        elif operation_id in BINARY_OPERATIONS:
            expected_kind, security = ResponseKind.BINARY, SecurityMode.BEARER
        else:
            expected_kind, security = ResponseKind.JSON, SecurityMode.BEARER
        assert operation.response_kind is expected_kind
        assert operation.security is security
        assert (operation.response_model is None) == (expected_kind is not ResponseKind.JSON)


def test_h_error_tiers_per_operation() -> None:
    """H：错误档按行归属（502 仅 streamAiTurn；#36 无 422；读面 404）。"""
    assert _by_id("createProject").error_statuses == ERR_CREATE
    assert _by_id("listProjects").error_statuses == ERR_READ_LIST
    assert _by_id("getProject").error_statuses == ERR_READ_BY_ID
    assert _by_id("publishDesignRevision").error_statuses == ERR_CREATE_NESTED
    assert _by_id("createRun").error_statuses == ERR_CREATE_NESTED
    assert _by_id("cancelRun").error_statuses == ERR_CONFLICT_READ
    assert _by_id("downloadArtifactContent").error_statuses == ERR_CONFLICT_READ
    assert _by_id("downloadArtifactAuditView").error_statuses == ERR_READ_BY_ID
    assert _by_id("getEventStream").error_statuses == ERR_CONFLICT_READ
    assert _by_id("pullEventLog").error_statuses == ERR_CONFLICT_READ
    assert _by_id("streamAiTurn").error_statuses == ERR_EVENT_STREAM
    assert _by_id("getApiMeta").error_statuses == ERR_META
    # WP2-b2（ADR-041）：三新操作基础档＋§2 附加集合（逐操作登记，含空集对照）
    assert _by_id("registerRunOptions").error_statuses == ERR_CREATE_NESTED
    assert _by_id("getRuntimeSettings").error_statuses == ERR_META
    assert _by_id("updateRuntimeSettings").error_statuses == ERR_CREATE
    for operation_id, extra in {
        "registerRunOptions": (EXTRA_FORBIDDEN, EXTRA_RATE_LIMITED, EXTRA_SERVICE_503),
        "getRuntimeSettings": (EXTRA_FORBIDDEN, EXTRA_SERVICE_503),
        "updateRuntimeSettings": (EXTRA_FORBIDDEN, EXTRA_RATE_LIMITED, EXTRA_SERVICE_503),
        "createRun": (EXTRA_FORBIDDEN, EXTRA_RATE_LIMITED, EXTRA_RUN_SERVICE_503),
        "cancelRun": (EXTRA_FORBIDDEN, EXTRA_SERVICE_503),
        "getProject": (EXTRA_SERVICE_503,),
        "publishDesignRevision": (EXTRA_FORBIDDEN, EXTRA_SERVICE_503),
        "getDesignRevision": (EXTRA_SERVICE_503,),
        "getEventStream": (EXTRA_SERVICE_503,),
        "listRunCandidates": (),
        "getApiMeta": (),
    }.items():
        assert _by_id(operation_id).extra_errors == extra
    # 新头（§2/§1）：429 必带 Retry-After、503 可选；设置面 Cache-Control
    for header, required in (
        (RetryAfterResponseHeader, True), (RetryAfterOptionalResponseHeader, False),
    ):
        assert header.required is required
        assert header.schema == {"type": "integer", "minimum": 1}
    assert _by_id("getRuntimeSettings").response_headers == (CacheControlNoStoreResponseHeader,)


def test_h_error_tiers_are_the_status_sets_of_the_contract() -> None:
    """H：七个错误档的状态码集（方案 §3.2「错误状态码」列的字母组）。"""
    for tier, expected in ERROR_TIERS:
        assert {status.value for status in tier} == expected
        assert HTTPStatus.UNAUTHORIZED in tier
        assert HTTPStatus.INTERNAL_SERVER_ERROR in tier


# ── I：常量与具名参数/头 ────────────────────────────────────────────


def test_i_contract_constants() -> None:
    """I：版本、前缀、十个 tag、清单计数、分页上限、安全方案名（C-14 Q6/Q8/Q11；WP2-b2）。"""
    assert API_VERSION == "3.0.0"  # WP2-b2（ADR-041）：2.0.0→3.0.0（与 ApiMeta/制品联动）
    assert OPENAPI_VERSION == "3.2.0"  # WP2-b1 C-15/D1 迁移（红绿在档）；WP2-b2 不改方言
    assert V2_PATH_PREFIX == "/api/v2/"  # WP2-b2 不改 URL 前缀
    assert V2_TAGS == (
        "v2-projects", "v2-process-designs", "v2-cases", "v2-site-layouts", "v2-runs",
        "v2-artifacts", "v2-events", "v2-ai", "v2-settings", "v2-meta",  # +v2-settings（WP2-b2）
    )
    assert EXPECTED_DECLARED_OPERATIONS == 40
    assert EXPECTED_DECLARED_PATHS == 34
    assert PAGE_DEFAULT_LIMIT == 100
    assert PAGE_MAX_LIMIT == 1000
    assert REQUIRED_SECURITY_SCHEMES == ("httpBearer", "sseTokenQuery")


def test_i_named_query_parameters() -> None:
    """I：limit＝1～1000 缺省 100（有默认值即写出——K2）；cursor 与 after_seq 无默认值。"""
    assert LimitParam.name == "limit"
    assert LimitParam.schema == {
        "type": "integer", "minimum": 1, "maximum": 1000, "default": 100,
    }
    assert CursorParam.name == "cursor"
    assert CursorParam.schema == {"type": "string", "minLength": 1}
    assert AfterSeqParam.name == "after_seq"
    assert AfterSeqParam.schema == {"type": "integer", "minimum": 0}
    assert "default" not in CursorParam.schema
    assert "default" not in AfterSeqParam.schema
    assert PageQuery == (CursorParam, LimitParam)
    assert LimitParam.required is False
    assert CursorParam.required is False


def test_i_named_headers() -> None:
    """I：Idempotency-Key 必填且与 L0 Id 同形；If-Match 可选；ETag 必填；重放标记可选。"""
    assert IdempotencyKeyHeader.required is True
    assert IdempotencyKeyHeader.schema["pattern"] == UUID_V4_PATTERN
    assert IfMatchHeader.required is False
    assert IfMatchHeader.schema == {"type": "string"}
    assert EtagResponseHeader.required is True
    assert EtagResponseHeader.schema == {"type": "string"}
    assert IdempotencyReplayedHeader.required is False
    assert IdempotencyReplayedHeader.schema == {"type": "boolean"}


def test_i_declared_operation_is_frozen() -> None:
    operation = _by_id("getApiMeta")
    with pytest.raises(FrozenInstanceError):
        operation.summary = "改写"  # type: ignore[misc]


# ── J：模型引用与 import 边界 ────────────────────────────────────────


def test_j_model_references_resolve_to_presentation_models_or_l0_allowlist() -> None:
    """J：#17 用 L0 RunCreateRequest，#28 用 L0 EventEnvelopePage，#37 回执 L0 BlobRef，
    其余模型在两件 models；WP2-b2 判别联合根为联合定义件（成员落点另行断言）。"""
    seen = set()
    for operation in DECLARED_OPERATIONS:
        for model in (operation.request_model, operation.response_model):
            if model is None:
                continue
            if isinstance(model, RequestUnionSpec):  # WP2-b2：判别联合根（无类对象）
                assert model is RegisterRunOptionsRequest or model is SettingsWriteRequest
                seen.add(model.name)
                continue
            seen.add(model.__name__)
            if model.__name__ in L0_ALLOWLIST:
                assert model.__module__ == L0_ALLOWLIST[model.__name__]
            else:
                assert model.__module__ in PRESENTATION_MODULES
    assert seen >= set(L0_ALLOWLIST) | {"ProjectDetail", "ResultDetail", "ApiMeta"}
    # 联合成员落点：#37 四分支全部来自 L0 run_options；#39 两分支在本件呈现层
    union_member_modules = {
        "RegisterRunOptionsRequest": {"waterprint.contracts.run_options"},
        "SettingsWriteRequest": {"waterprint_server.services.openapi_models_requests"},
    }
    for name, modules in union_member_modules.items():
        union = next(operation.request_model for operation in DECLARED_OPERATIONS
                     if isinstance(operation.request_model, RequestUnionSpec)
                     and operation.request_model.name == name)
        assert {member.__module__ for member in union.members} == modules


def _imported_modules(module_name: str) -> set[str]:
    tree = ast.parse((SERVICES_DIR / f"{module_name}.py").read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.add(node.module)
    return imported


@pytest.mark.parametrize("module_name", OPENAPI_MODULES)
def test_j_openapi_modules_import_neither_fastapi_nor_registry(module_name: str) -> None:
    """J（AST）：十件不 import fastapi／starlette、不 import waterprint.registry、不回依赖 routers／main。"""
    imported = _imported_modules(module_name)
    assert not {name.split(".")[0] for name in imported} & {"fastapi", "starlette"}, sorted(imported)
    assert not [name for name in imported if name.startswith("waterprint.registry")]
    assert not [name for name in imported if name.startswith("waterprint_server.routers")]
    assert "waterprint_server.main" not in imported


# ── L：validate_catalog 负向 ─────────────────────────────────────────

Mutation = Callable[[list[DeclaredOperation]], None]


def _duplicate_id(operations: list[DeclaredOperation]) -> None:
    operations[1] = replace(operations[1], operation_id=operations[0].operation_id)


def _duplicate_endpoint(operations: list[DeclaredOperation]) -> None:
    operations[1] = replace(operations[1], method=operations[0].method, path=operations[0].path)


def _outside_prefix(operations: list[DeclaredOperation]) -> None:
    operations[0] = replace(operations[0], path="/api/projects")


def _latest_path(operations: list[DeclaredOperation]) -> None:
    operations[0] = replace(operations[0], path="/api/v2/projects/latest")


def _illegal_tag(operations: list[DeclaredOperation]) -> None:
    operations[0] = replace(operations[0], tag="projects")


def _extra_entry(operations: list[DeclaredOperation]) -> None:
    operations.append(replace(operations[0], operation_id="extraOperation", path="/api/v2/extra"))


def _too_few_paths(operations: list[DeclaredOperation]) -> None:
    # getProject 迁到另一路径（端点仍唯一，路径少一条）
    operations[2] = replace(operations[2], path=operations[0].path, method="DELETE")


def _root_clash(operations: list[DeclaredOperation]) -> None:
    first = operations[0]
    operations[0] = replace(first, response_model=first.request_model)


def _implemented(operations: list[DeclaredOperation]) -> None:
    operations[0] = replace(operations[0], implemented=True)


def _empty_texts(operations: list[DeclaredOperation]) -> None:
    operations[0] = replace(operations[0], summary="", wave="", authority="")


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (_duplicate_id, "operationId 重复"),
        (_duplicate_endpoint, "端点重复"),
        (_outside_prefix, "路径越出"),
        (_latest_path, "latest"),
        (_illegal_tag, "非法 tag"),
        (_extra_entry, "条数 41 != 40"),
        (_too_few_paths, "路径条数 != 34"),
        (_root_clash, "同一模型兼作请求根与响应根：ProjectCreateRequest"),
        (_implemented, "implemented"),
        (_empty_texts, "summary 为空"),
        (_empty_texts, "wave 与 authority 须非空"),
    ],
)
def test_l_validate_catalog_rejects_each_violation(mutation: Mutation, message: str) -> None:
    """L：对清单副本注入违反项，validate_catalog 逐个拒绝并列出违反项。"""
    operations = list(DECLARED_OPERATIONS)
    mutation(operations)
    with pytest.raises(OpenapiContractError, match=message):
        validate_catalog(operations)
    assert len(DECLARED_OPERATIONS) == 40  # 副本注入不触及真实清单（WP2-b2）
