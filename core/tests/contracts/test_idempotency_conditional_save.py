"""WP1 idempotency_conditional_save 契约测试：作用域、记录与幂等判定（S4a2，C-13）。

覆盖:  events §6.1（键格式、唯一作用域、保留期行）、§6.2 第 1～3 条与第 7 条
       （重放、冲突、作用域可见性、组合次序）、§5.2（idempotency_conflict／
       idempotency_key_invalid 的 HTTP 映射）；test-plan §2.6 ID-T01／ID-T02／
       ID-T05、CS-T06。版本头判定（If-Match 文法、CS-T01～T03、409 details）
       另见 test_conditional_save_version_head.py。
期望来源: events §5.2／§6.1／§6.2 条文与主控裁定 C-13（integration-notes §7.16）
       的手写决策表；键格式＝canonical UUIDv4 小写连字符形式（events §6.1 格式行）。
       期望不取自产品代码。
"""

from __future__ import annotations

from http import HTTPStatus

import pytest

from waterprint.contracts.error_catalog import ERROR_HTTP_STATUS, ErrorCode

_NAMES = (
    "ConditionalSaveRejected",
    "IdempotencyDecision",
    "IdempotencyRecord",
    "IdempotencyScope",
    "VersionHead",
    "VersionHeadDecision",
    "VersionPublishCommand",
    "VersionPublishPlan",
    "decide_idempotency",
    "decide_version_publish",
    "plan_version_publish",
)
KEY_A = "0f8f2c1e-3b6d-4a7b-9c2e-5d1f0a4b6c7e"
KEY_B = "7e6c5b4a-3928-4176-85d4-c3b2a1f0e9d8"
FP_1 = "11" * 32
FP_2 = "22" * 32
DESIGN_ID = "11111111-1111-4111-8111-111111111111"
VERSION_ID = "22222222-2222-4222-8222-222222222222"
TS = "2026-11-23T08:00:00.000000Z"
# events §6.1 保留期行：键、作用域、请求摘要、原响应状态与结果引用
_RECORD_KEYS = {
    "scope", "request_fingerprint", "original_request_id", "original_status", "stored_result_ref",
}
# events §6.2 第 2 条：details 至少含三键
_CONFLICT_DETAILS = {
    "conflict_type": "idempotency_payload_mismatch",
    "original_request_id": "req-0",
    "stored_result_ref": "design-revision-9",
}


def _api():
    """延迟取用 S4a2 公开名：缺位时报断言失败（不以 ImportError 充红）。"""
    from waterprint.contracts import idempotency_conditional_save as module

    missing = [name for name in _NAMES if not hasattr(module, name)]
    assert not missing, f"幂等/条件保存判定模块缺位：{missing}"
    return module


def _scope(key: str = KEY_A, **override):
    fields = {
        "actor_id": "actor-1",
        "operation_id": "publishDesignRevision",
        "project_scope": "project-1",
        "idempotency_key": key,
    } | override
    return _api().IdempotencyScope(**fields)


def _record(scope=None, fingerprint: str = FP_1, status: HTTPStatus = HTTPStatus.CREATED):
    return _api().IdempotencyRecord(
        scope=scope or _scope(),
        request_fingerprint=fingerprint,
        original_request_id="req-0",
        original_status=status,
        stored_result_ref="design-revision-9",
    )


def _head(token: str = '"etag-1"'):
    return _api().VersionHead(
        resource_type="ProcessDesign",
        resource_id=DESIGN_ID,
        base_version_token=token,
        version_id=VERSION_ID,
        content_hash="ab" * 32,
        updated_by="actor-7",
        updated_at=TS,
        winning_request_id="req-7",
    )


def _decide(*, scope=None, fingerprint: str = FP_1, records=None):
    return _api().decide_idempotency(
        scope or _scope(), fingerprint, [] if records is None else records, request_id="req-1"
    )


def _plan(*, key: str = KEY_A, fingerprint: str = FP_1, if_match='"etag-1"', records=None,
          head=None):
    """组合判定：scope＝(KEY_A 默认键)，records 默认为空，head 默认 None（零版本目标）。"""
    module = _api()
    command = module.VersionPublishCommand(
        scope=_scope(key), request_fingerprint=fingerprint, if_match=if_match, request_id="req-1"
    )
    return module.plan_version_publish(command, [] if records is None else records, head)


# ── 公开面与「只判定」约束 ─────────────────────────────────────────────
def test_public_names_are_the_approved_surface() -> None:
    assert tuple(_api().__all__) == _NAMES


def test_module_is_pure_decision_no_second_envelope_no_sha256() -> None:
    """C-13 第 4 条：只做判定；复用 error_catalog 信封，不另立第二信封；不计算 SHA-256。"""
    import ast
    import inspect

    module = _api()
    tree = ast.parse(inspect.getsource(module))
    classes = [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
    assert not [name for name in classes if name.endswith(("Envelope", "Repository", "Store"))]
    imported = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
    for node in imported:
        names = [getattr(node, "module", "") or ""] + [alias.name for alias in node.names]
        assert not [n for n in names if "hashlib" in n or n.startswith("json") or "sqlite" in n]
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr == "sha256"]
    assert not [
        n for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "open"
    ]


# ── Idempotency-Key 格式（events §6.1；§5.2 422「未进入业务执行」）────────
def test_scope_accepts_canonical_uuid4_key() -> None:
    scope = _scope()
    assert scope.idempotency_key == KEY_A
    assert scope.actor_id == "actor-1"
    assert scope.operation_id == "publishDesignRevision"
    assert scope.project_scope == "project-1"


@pytest.mark.parametrize(
    "bad_key",
    [
        pytest.param(KEY_A.upper(), id="uppercase"),
        pytest.param("0f8f2c1e3b6d4a7b9c2e5d1f0a4b6c7e", id="no-hyphens"),
        pytest.param(f"{{{KEY_A}}}", id="braced"),
        pytest.param(f"urn:uuid:{KEY_A}", id="urn"),
        pytest.param("0f8f2c1e-3b6d-1a7b-9c2e-5d1f0a4b6c7e", id="version-1"),
        pytest.param("0f8f2c1e-3b6d-4a7b-cc2e-5d1f0a4b6c7e", id="variant-c"),
        pytest.param("00000000-0000-0000-0000-000000000000", id="nil"),
        pytest.param(f" {KEY_A}", id="leading-space"),
        pytest.param(f"{KEY_A}\t", id="trailing-tab"),
        pytest.param("", id="empty"),
        pytest.param(KEY_A[:-1], id="short"),
        pytest.param(KEY_A + "0", id="long"),
        pytest.param("gf8f2c1e-3b6d-4a7b-9c2e-5d1f0a4b6c7e", id="non-hex"),
    ],
)
def test_non_canonical_idempotency_key_is_coded_rejection(bad_key: str) -> None:
    """带码拒绝＝构造 IdempotencyScope 即抛 ConditionalSaveRejected；作用域无法构造，
    故先于任何幂等记录查找（events §5.2：未进入业务执行）。"""
    with pytest.raises(_api().ConditionalSaveRejected) as excinfo:
        _scope(bad_key)
    assert excinfo.value.code is ErrorCode.IDEMPOTENCY_KEY_INVALID
    assert excinfo.value.path == "/idempotency_key"
    assert excinfo.value.message  # 非空、面向人
    assert KEY_A not in excinfo.value.message  # 不回显键值
    assert ERROR_HTTP_STATUS[excinfo.value.code] == HTTPStatus.UNPROCESSABLE_ENTITY


@pytest.mark.parametrize("bad_key", [None, 5, KEY_A.encode()], ids=["none", "int", "bytes"])
def test_idempotency_key_must_be_a_string(bad_key: object) -> None:
    with pytest.raises(_api().ConditionalSaveRejected) as excinfo:
        _scope(bad_key)  # type: ignore[arg-type]
    assert excinfo.value.code is ErrorCode.IDEMPOTENCY_KEY_INVALID


# ── 模型严格性（判别/必填字段无 default；frozen；extra=forbid）──────────
def test_scope_and_record_are_strict_frozen_models() -> None:
    module = _api()
    scope = _scope()
    with pytest.raises(Exception):
        scope.actor_id = "actor-2"  # type: ignore[misc]
    with pytest.raises(Exception):
        module.IdempotencyScope(**scope.model_dump(), extra="x")
    with pytest.raises(Exception):
        module.IdempotencyScope(actor_id="actor-1", operation_id="o", project_scope="p")  # 缺键
    with pytest.raises(Exception):
        module.IdempotencyScope(actor_id=1, operation_id="o", project_scope="p", idempotency_key=KEY_A)
    record = _record()
    for model in (module.IdempotencyScope, module.IdempotencyRecord, module.VersionPublishCommand):
        # 基座三性质不被子类覆盖：extra=forbid＋strict＋frozen
        config = model.model_config
        assert (config["extra"], config["strict"], config["frozen"]) == ("forbid", True, True)
    with pytest.raises(Exception):  # strict：状态须为 HTTPStatus 成员，不收裸整数
        module.IdempotencyRecord(
            **(record.model_dump(mode="json") | {"original_status": int(HTTPStatus.CREATED)})
        )
    with pytest.raises(Exception):
        record.original_status = HTTPStatus.OK  # type: ignore[misc]
    with pytest.raises(Exception):
        module.IdempotencyRecord(**record.model_dump(), extra="x")
    assert set(record.model_dump(mode="json")) == _RECORD_KEYS
    assert record.scope == scope


@pytest.mark.parametrize("field", ["actor_id", "operation_id", "project_scope"])
def test_scope_identity_fields_must_be_non_empty(field: str) -> None:
    with pytest.raises(Exception):
        _scope(**{field: ""})


def test_command_model_shape() -> None:
    module = _api()
    command = module.VersionPublishCommand(
        scope=_scope(), request_fingerprint=FP_1, if_match=None, request_id="req-1"
    )
    assert set(command.model_dump(mode="json")) == {
        "scope", "request_fingerprint", "if_match", "request_id",
    }
    assert command.if_match is None  # None＝未携带 If-Match 头（可空不等于可省略）
    with pytest.raises(Exception):
        module.VersionPublishCommand(scope=_scope(), request_fingerprint=FP_1, request_id="req-1")
    with pytest.raises(Exception):
        module.VersionPublishCommand(
            scope=_scope(), request_fingerprint="11" * 31, if_match=None, request_id="req-1"
        )
    with pytest.raises(Exception):
        module.VersionPublishCommand(
            scope=_scope(), request_fingerprint=FP_1, if_match=None, request_id=""
        )


def test_decision_models_reject_inconsistent_shapes() -> None:
    """结果模型自带耦合校验：proceed 不带记录/信封，conflict 必带信封。"""
    module = _api()
    record = _record()
    with pytest.raises(Exception):  # proceed 却携带记录
        module.IdempotencyDecision(outcome="proceed", record=record, error=None)
    with pytest.raises(Exception):  # replay 却不带记录
        module.IdempotencyDecision(outcome="replay", record=None, error=None)
    conflict = _decide(fingerprint=FP_2, records=[record]).error
    with pytest.raises(Exception):  # replay 却携带信封
        module.IdempotencyDecision(outcome="replay", record=record, error=conflict)
    with pytest.raises(Exception):  # outcome 字面量外
        module.IdempotencyDecision(outcome="maybe", record=None, error=None)
    with pytest.raises(Exception):
        module.IdempotencyDecision(outcome="proceed")


# ── ID-T01：同键同请求→重放原响应 ──────────────────────────────────────
@pytest.mark.parametrize(
    ("status", "ref"),
    [(HTTPStatus.CREATED, "design-revision-9"), (HTTPStatus.ACCEPTED, "run-7")],
    ids=["version-publish-201", "run-create-202"],
)
def test_id_t01_same_key_same_request_replays_original(status: HTTPStatus, ref: str) -> None:
    """events §6.2 第 1 条：返回原状态与结果引用，replayed=true。"""
    module = _api()
    record = module.IdempotencyRecord(
        scope=_scope(), request_fingerprint=FP_1, original_request_id="req-0",
        original_status=status, stored_result_ref=ref,
    )
    decision = _decide(fingerprint=FP_1, records=[record])
    assert decision.outcome == "replay"
    assert decision.replayed is True
    assert decision.error is None
    assert decision.record == record
    assert decision.record.original_status == status
    assert decision.record.stored_result_ref == ref
    assert set(decision.model_dump(mode="json")) == {"outcome", "record", "error"}  # 无副作用/事件槽


# ── ID-T02：同键异体→409，零新效果计划 ─────────────────────────────────
def test_id_t02_same_key_different_request_is_409_conflict() -> None:
    """events §6.2 第 2 条：不执行第二次副作用；details 至少含三键。"""
    decision = _decide(fingerprint=FP_2, records=[_record(fingerprint=FP_1)])
    assert decision.outcome == "conflict"
    assert decision.replayed is False
    error = decision.error
    assert error is not None
    assert error.code is ErrorCode.IDEMPOTENCY_CONFLICT
    assert ERROR_HTTP_STATUS[error.code] == HTTPStatus.CONFLICT
    assert error.retryable is False
    assert error.request_id == "req-1"  # 本次请求的追踪标识（非原请求）
    assert dict(error.details) == _CONFLICT_DETAILS
    assert error.message  # 非空、面向人


def test_id_t02_conflict_carries_no_new_effect_plan() -> None:
    """零新效果计划：结果模型只有判定三键（无发布/事件槽），且未进入版本头判定。"""
    decision = _decide(fingerprint=FP_2, records=[_record()])
    assert set(decision.model_dump(mode="json")) == {"outcome", "record", "error"}
    plan = _plan(fingerprint=FP_2, if_match='"etag-1"', records=[_record()], head=_head())
    assert plan.idempotency.outcome == "conflict"
    assert plan.version_head is None


# ── ID-T05：指纹分离——只按作用域查记录，不按指纹查 ───────────────────
def test_id_t05_same_fingerprint_different_key_proceeds() -> None:
    """不同键、相同指纹：不读取隐式最近结果，服从显式命令（events §6.3）。"""
    decision = _decide(
        scope=_scope(KEY_B), fingerprint=FP_1, records=[_record(_scope(KEY_A), FP_1)]
    )
    assert decision.outcome == "proceed"
    assert decision.record is None and decision.error is None and decision.replayed is False


def test_id_t05_same_key_different_fingerprint_conflicts() -> None:
    """同键、不同指纹：幂等冲突（两个概念互不派生）。"""
    decision = _decide(
        scope=_scope(KEY_A), fingerprint=FP_2, records=[_record(_scope(KEY_A), FP_1)]
    )
    assert decision.outcome == "conflict"


def test_no_record_means_proceed() -> None:
    decision = _decide(records=[])
    assert decision.outcome == "proceed"
    assert decision.record is None and decision.error is None and decision.replayed is False


@pytest.mark.parametrize(
    "override",
    [
        pytest.param({"operation_id": "publishCaseVersion"}, id="operation"),
        pytest.param({"project_scope": "project-2"}, id="project-scope"),
        pytest.param({"idempotency_key": KEY_B}, id="key"),
        pytest.param({"actor_id": "actor-2"}, id="actor"),
    ],
)
def test_record_visible_only_on_exact_four_tuple(override: dict) -> None:
    """events §6.1 唯一作用域：四元组任一分量不同即不可见、各自独立执行。

    actor 分量是 ID-T08① 的 L0 判定部分；ID-T08 整例（含②错配拒绝）本轮 not_run。
    """
    stored = _record(_scope(KEY_A), FP_2)
    decision = _decide(scope=_scope(KEY_A, **override), fingerprint=FP_2, records=[stored])
    assert decision.outcome == "proceed"


def test_duplicate_records_for_one_scope_fail_closed() -> None:
    """同一作用域多条记录＝唯一约束被破坏（存储损坏）：不任取其一，带 internal_error 拒绝。"""
    with pytest.raises(_api().ConditionalSaveRejected) as excinfo:
        _decide(records=[_record(), _record()])
    assert excinfo.value.code is ErrorCode.INTERNAL_ERROR
    assert ERROR_HTTP_STATUS[excinfo.value.code] == HTTPStatus.INTERNAL_SERVER_ERROR


def test_decide_does_not_mutate_records_input() -> None:
    records = [_record()]
    snapshot = [record.model_dump(mode="json") for record in records]
    _decide(fingerprint=FP_1, records=records)
    _decide(fingerprint=FP_2, records=records)
    assert [record.model_dump(mode="json") for record in records] == snapshot


# ── 组合次序（events §6.2 第 7 条；CS-T06）─────────────────────────────
def test_cs_t06_original_key_retry_replays_before_version_head_check() -> None:
    """保存成功后版本头前进，再以原键原体重试：返回原保存结果而非 409。"""
    stored = _record(_scope(KEY_A), FP_1)  # 以 If-Match "etag-1" 成功的那次发布
    plan = _plan(records=[stored], head=_head('"etag-2"'))
    assert plan.idempotency.outcome == "replay"
    assert plan.idempotency.record == stored
    assert plan.version_head is None  # 版本头判定未执行（执行则会得 409）
    # 对照：同一版本头下，若没有幂等记录，旧基线必得 409——证明上一步确因重放而短路
    alone = _plan(head=_head('"etag-2"'))
    assert alone.idempotency.outcome == "proceed"
    assert alone.version_head.outcome == "save_base_conflict"


@pytest.mark.parametrize(
    ("stored_fingerprint", "request_fingerprint", "expected"),
    [(FP_1, FP_1, "replay"), (FP_1, FP_2, "conflict"), (None, FP_1, "proceed")],
    ids=["replay", "conflict", "proceed"],
)
def test_plan_runs_version_head_only_on_proceed(
    stored_fingerprint: str | None, request_fingerprint: str, expected: str
) -> None:
    records = [] if stored_fingerprint is None else [_record(fingerprint=stored_fingerprint)]
    # 版本头与 If-Match 故意取会让版本头判定报错/冲突的组合：非 proceed 时不得出现任何版本头结果
    plan = _plan(fingerprint=request_fingerprint, if_match="*", records=records, head=_head())
    assert plan.idempotency.outcome == expected
    if expected == "proceed":
        assert plan.version_head is not None
        assert plan.version_head.outcome == "save_base_required"
    else:
        assert plan.version_head is None


def test_plan_proceed_then_publish() -> None:
    """CS-T01 的判定部分：新键、正确 If-Match→publish（新 ETag/版本落盘归 WP2）。"""
    plan = _plan(head=_head())
    assert plan.idempotency.outcome == "proceed"
    assert plan.version_head is not None
    assert plan.version_head.outcome == "publish"
    assert plan.version_head.error is None


def test_plan_rejects_inconsistent_composition() -> None:
    module = _api()
    replay = _decide(records=[_record()])
    head_decision = module.decide_version_publish(_head(), '"etag-1"', request_id="req-1")
    with pytest.raises(Exception):  # 幂等未 proceed 却带版本头判定
        module.VersionPublishPlan(idempotency=replay, version_head=head_decision)
    with pytest.raises(Exception):  # 幂等 proceed 却缺版本头判定
        module.VersionPublishPlan(idempotency=_decide(), version_head=None)
