"""WP1 条件保存版本头判定契约测试：If-Match 文法、决策表与 409 details（S4a2，C-13）。

覆盖:  events §7.1（If-Match／ETag 口径、首发布例外）、§7.3（409 details 十字段）、
       §5.2（save_base_required／save_base_conflict 的 HTTP 映射）、§7.4 与
       test-plan §2.6（CS-T01～T03、CS-T05、CS-E2E-01 的可执行部分）；C-12 第 10 条
       移交项（SaveBaseConflictDetails 的 extra=forbid）。幂等判定另见
       test_idempotency_conditional_save.py。
期望来源: events §5.2／§7.1／§7.3 条文、主控裁定 C-13（integration-notes §7.16）与
       用户裁决 U-8 的手写决策表；If-Match 文法＝RFC 9110 §8.8.3 强 entity-tag 的
       ASCII 非空子集（etagc 只取 %x21 / %x23-7E，内部至少一个字符——主控对提案 F6
       的更正）。期望不取自产品代码。
"""

from __future__ import annotations

from http import HTTPStatus

import pytest
from pydantic import ValidationError

from waterprint.contracts.error_catalog import (
    ERROR_HTTP_STATUS,
    ErrorCode,
    ErrorEnvelope,
    SaveBaseConflictDetails,
)

DESIGN_ID = "11111111-1111-4111-8111-111111111111"
VERSION_ID = "22222222-2222-4222-8222-222222222222"
TS = "2026-11-23T08:00:00.000000Z"
KEY_2 = "7e6c5b4a-3928-4176-85d4-c3b2a1f0e9d8"
KEY_3 = "3a3a3a3a-3b3b-4c3c-8d3d-3e3e3e3e3e3e"
# events §7.3 十字段（手写自契约表首列）
_TEN_FIELDS = {
    "conflict_type", "resource_type", "resource_id", "expected_base", "current_base",
    "current_version_id", "current_content_hash", "updated_by", "updated_at",
    "winning_request_id",
}
_CODE_OF = {
    "publish": None,
    "save_base_required": ErrorCode.SAVE_BASE_REQUIRED,
    "save_base_conflict": ErrorCode.SAVE_BASE_CONFLICT,
}
# C-13 决策表：(基线 token 的内部文本, If-Match, outcome, reason)
_TABLE = [
    (None, None, "publish", None),
    (None, "*", "save_base_required", "if_match_any"),
    (None, '"etag-1"', "save_base_required", "version_head_absent"),  # U-8
    ("etag-1", None, "save_base_required", "if_match_absent"),
    ("etag-1", "*", "save_base_required", "if_match_any"),
    ("etag-1", '"etag-1"', "publish", None),
    ("etag-1", '"etag-2"', "save_base_conflict", None),
]
_TABLE_IDS = [
    "first-publish", "any-zero-version", "u8-valid-zero-version", "absent",
    "any-has-version", "matching", "stale",
]
# 格式非法（C-13 If-Match 口径；与版本头无关；星号另测）：弱校验值、多值列表、无引号、空头值、
# 空 opaque-tag、引号内非法字符（DQUOTE／SP／控制字符／DEL）、obs-text（U+0080～U+00FF）及以上
_MALFORMED = [
    pytest.param('W/"etag-1"', id="weak"),
    pytest.param('"etag-1", "etag-2"', id="list"),
    pytest.param("etag-1", id="unquoted"),
    pytest.param("", id="empty"),
    pytest.param('""', id="empty-opaque-tag"),
    pytest.param(" \t ", id="ows-only"),
    pytest.param('"etag 1"', id="space-inside"),
    pytest.param('"etag-1', id="unterminated"),
    pytest.param('etag-1"', id="no-opening-dquote"),
    pytest.param('"etag-1""etag-2"', id="two-tags-no-separator"),
    pytest.param('"etag\t1"', id="tab-inside"),
    pytest.param('"etag-\x7f"', id="del"),
    pytest.param('"\x80"', id="obs-text-first"),
    pytest.param('"etag-é"', id="obs-text-latin1"),
    pytest.param('"\xff"', id="obs-text-last"),
    pytest.param('"etag-中"', id="above-latin1"),
]


def _api():
    """延迟取用 S4a2 公开名：缺位时报断言失败（不以 ImportError 充红）。"""
    from waterprint.contracts import idempotency_conditional_save as module

    names = ("VersionHead", "IdempotencyScope", "IdempotencyRecord", "VersionPublishCommand",
             "VersionHeadDecision", "decide_version_publish", "plan_version_publish")
    missing = [name for name in names if not hasattr(module, name)]
    assert not missing, f"幂等/条件保存判定模块缺位：{missing}"
    return module


def _head(token: str = '"etag-1"', resource_type: str = "ProcessDesign"):
    return _api().VersionHead(
        resource_type=resource_type,
        resource_id=DESIGN_ID,
        base_version_token=token,
        version_id=VERSION_ID,
        content_hash="ab" * 32,
        updated_by="actor-7",
        updated_at=TS,
        winning_request_id="req-7",
    )


def _head_or_none(token: str | None):
    return None if token is None else _head(f'"{token}"')


def _decide(if_match: str | None, head=None):
    return _api().decide_version_publish(head, if_match, request_id="req-1")


def _plan(key: str, fingerprint: str, if_match: str | None, records, head):
    module = _api()
    command = module.VersionPublishCommand(
        scope=module.IdempotencyScope(
            actor_id="actor-1", operation_id="publishDesignRevision", project_scope="project-1",
            idempotency_key=key,
        ),
        request_fingerprint=fingerprint, if_match=if_match, request_id="req-1",
    )
    return module.plan_version_publish(command, records, head)


# ── VersionHead：版本头模型与基线 token 文法（C-13：构造期拒绝非法值）────
def test_version_head_holds_the_conflict_sources() -> None:
    head = _head()
    assert set(head.model_dump(mode="json")) == {
        "resource_type", "resource_id", "base_version_token", "version_id", "content_hash",
        "updated_by", "updated_at", "winning_request_id",
    }
    with pytest.raises(Exception):
        head.version_id = VERSION_ID  # type: ignore[misc]
    with pytest.raises(Exception):
        _api().VersionHead(**head.model_dump(), extra="x")


@pytest.mark.parametrize(
    "token",
    [
        pytest.param("etag-1", id="unquoted"),
        pytest.param('W/"etag-1"', id="weak"),
        pytest.param('"etag-1", "etag-2"', id="list"),
        pytest.param('"etag 1"', id="space-inside"),
        pytest.param('"etag-1', id="unterminated"),
        pytest.param('"etag-1"\n', id="trailing-newline"),
        pytest.param("", id="empty"),
        pytest.param('""', id="empty-opaque-tag"),
        pytest.param('"etag-é"', id="obs-text"),
    ],
)
def test_version_head_rejects_non_strong_etag_token(token: str) -> None:
    with pytest.raises(ValidationError):
        _head(token)


# ── If-Match 文法（RFC 9110 §8.8.3 的 ASCII 非空子集；C-13）──────────────
@pytest.mark.parametrize("if_match", _MALFORMED)
@pytest.mark.parametrize("head_token", [None, "etag-1"], ids=["no-version", "has-version"])
def test_malformed_if_match_is_422_regardless_of_version_head(
    if_match: str, head_token: str | None
) -> None:
    decision = _decide(if_match, _head_or_none(head_token))
    assert decision.outcome == "save_base_required"
    assert decision.reason == "if_match_malformed"


@pytest.mark.parametrize("head_token", [None, "etag-1"], ids=["no-version", "has-version"])
def test_any_if_match_is_422_regardless_of_version_head(head_token: str | None) -> None:
    """events §7.1：禁止 "*"（新主干不保留无基线强写）。"""
    decision = _decide("*", _head_or_none(head_token))
    assert decision.outcome == "save_base_required"
    assert decision.reason == "if_match_any"


@pytest.mark.parametrize(
    "if_match",
    [
        pytest.param('"etag-9"', id="plain"),
        pytest.param('"1"', id="single-char"),
        pytest.param("\"!#$%&'()*+,-./:;<=>?@[]^_`{|}~\"", id="etagc-punctuation"),
        pytest.param('"\x21\x7e"', id="etagc-boundaries"),
        pytest.param('"a,b"', id="comma-inside"),
    ],
)
def test_grammar_valid_if_match_is_not_malformed(if_match: str) -> None:
    """文法合法值在零版本目标上落 version_head_absent（U-8），证明未被当作格式非法。"""
    decision = _decide(if_match, None)
    assert decision.outcome == "save_base_required"
    assert decision.reason == "version_head_absent"


@pytest.mark.parametrize(
    "if_match",
    [' "etag-1" ', '\t"etag-1"\t', '"etag-1"\t', '  "etag-1"  '],
    ids=["spaces", "tabs", "trailing-tab", "both-sides"],
)
def test_if_match_outer_whitespace_is_stripped_before_grammar(if_match: str) -> None:
    """RFC 9110 §5.5：字段值不含首尾空白，按文法求值前先剔除。"""
    assert _decide(if_match, _head('"etag-1"')).outcome == "publish"


def test_star_with_outer_whitespace_is_still_any() -> None:
    assert _decide(" \t* \t", _head()).reason == "if_match_any"


def test_inner_whitespace_is_not_stripped() -> None:
    assert _decide('" etag-1"', _head('"etag-1"')).reason == "if_match_malformed"


# ── 版本头决策表（C-13；U-8）──────────────────────────────────────────
@pytest.mark.parametrize(("head_token", "if_match", "outcome", "reason"), _TABLE, ids=_TABLE_IDS)
def test_version_head_decision_table(
    head_token: str | None, if_match: str | None, outcome: str, reason: str | None
) -> None:
    decision = _decide(if_match, _head_or_none(head_token))
    assert decision.outcome == outcome
    assert decision.reason == reason
    code = _CODE_OF[outcome]
    if code is None:
        assert decision.error is None
    else:
        assert decision.error is not None
        assert type(decision.error) is ErrorEnvelope  # 唯一信封
        assert decision.error.code is code
        assert decision.error.retryable is False
        assert decision.error.request_id == "req-1"
        assert decision.error.message


@pytest.mark.parametrize(
    ("outcome", "status"),
    [("save_base_required", HTTPStatus.UNPROCESSABLE_ENTITY), ("save_base_conflict", HTTPStatus.CONFLICT)],
    ids=["422", "409"],
)
def test_error_codes_map_to_contract_http_status(outcome: str, status: HTTPStatus) -> None:
    assert ERROR_HTTP_STATUS[_CODE_OF[outcome]] == status  # type: ignore[index]


# ── CS-T01／CS-T02：成功与 422 ────────────────────────────────────────
def test_cs_t01_matching_if_match_publishes() -> None:
    """CS-T01 判定部分：正确 If-Match＋新键→publish（版本头推进/新 ETag 归 WP2）。"""
    decision = _decide('"etag-1"', _head('"etag-1"'))
    assert decision.outcome == "publish"
    assert decision.reason is None and decision.error is None


def test_cs_t02_missing_if_match_is_422_when_target_has_versions() -> None:
    """CS-T02：已有版本的目标缺基线→422（首发布省略 If-Match 的合法性见首发行）。"""
    decision = _decide(None, _head())
    assert decision.outcome == "save_base_required"
    assert decision.reason == "if_match_absent"
    assert decision.error is not None
    assert decision.error.code is ErrorCode.SAVE_BASE_REQUIRED
    assert ERROR_HTTP_STATUS[decision.error.code] == HTTPStatus.UNPROCESSABLE_ENTITY
    assert decision.error.retryable is False
    assert dict(decision.error.details) == {}  # events §5.2 未给该码的 details 键


def test_first_publish_without_if_match_is_publish() -> None:
    decision = _decide(None, None)
    assert decision.outcome == "publish"
    assert decision.reason is None and decision.error is None


@pytest.mark.parametrize("if_match", [None, "*", '"etag-1"', 'W/"x"', "bad"])
def test_zero_version_target_never_yields_409(if_match: str | None) -> None:
    """U-8 的不变量：返回 409 即存在可比较的当前版本（零版本时 details 十字段无从填全）。"""
    assert _decide(if_match, None).outcome != "save_base_conflict"


# ── CS-T03：旧基线→409，details 十字段 ────────────────────────────────
@pytest.mark.parametrize("resource_type", ["ProcessDesign", "Case", "SiteLayout"])
def test_cs_t03_stale_baseline_is_409_with_ten_named_fields(resource_type: str) -> None:
    decision = _decide(' "etag-1" ', _head('"etag-2"', resource_type))
    assert decision.outcome == "save_base_conflict"
    assert decision.reason is None
    error = decision.error
    assert error is not None
    assert error.code is ErrorCode.SAVE_BASE_CONFLICT
    assert ERROR_HTTP_STATUS[error.code] == HTTPStatus.CONFLICT
    assert error.retryable is False  # events §7.3
    details = dict(error.details)
    assert set(details) == _TEN_FIELDS  # §7.3 全部具名字段齐全
    assert details == {
        "conflict_type": "version_head_advanced",
        "resource_type": resource_type,
        "resource_id": DESIGN_ID,
        "expected_base": '"etag-1"',  # 本次 If-Match 原值（去首尾 OWS 后）
        "current_base": '"etag-2"',
        "current_version_id": VERSION_ID,
        "current_content_hash": "ab" * 32,
        "updated_by": "actor-7",
        "updated_at": TS,
        "winning_request_id": "req-7",
    }
    assert SaveBaseConflictDetails.model_validate(details).model_dump(mode="json") == details


def test_baseline_comparison_is_exact_and_case_sensitive() -> None:
    assert _decide('"ETAG-1"', _head('"etag-1"')).outcome == "save_base_conflict"
    assert _decide('"etag-1', _head('"etag-1"')).outcome == "save_base_required"


@pytest.mark.parametrize(("head_token", "if_match"), [(row[0], row[1]) for row in _TABLE])
def test_module_never_produces_content_changed(head_token: str | None, if_match: str | None) -> None:
    """C-13：content_changed 的触发条件未定义，本模块不产生该值。"""
    decision = _decide(if_match, _head_or_none(head_token))
    if decision.error is not None:
        assert "content_changed" not in decision.error.model_dump_json()


def test_save_base_conflict_details_forbid_extra() -> None:
    """C-12 第 10 条移交项：SaveBaseConflictDetails 的 extra=forbid 须有用例守。

    S4a 探针 K79 证明放开 extra 时既有用例全过；本断言补上缺口。
    """
    valid = {
        "conflict_type": "version_head_advanced", "resource_type": "ProcessDesign",
        "resource_id": DESIGN_ID, "expected_base": '"etag-1"', "current_base": '"etag-2"',
        "current_version_id": VERSION_ID, "current_content_hash": "ab" * 32,
        "updated_by": "actor-7", "updated_at": TS, "winning_request_id": "req-7",
    }
    assert set(SaveBaseConflictDetails.model_validate(valid).model_dump(mode="json")) == _TEN_FIELDS
    with pytest.raises(ValidationError):
        SaveBaseConflictDetails.model_validate({**valid, "unexpected": 1})
    with pytest.raises(ValidationError):
        SaveBaseConflictDetails(**valid, unexpected="x")  # type: ignore[call-arg]
    # 经判定函数产出的 details 同样恰为十字段、无额外键
    produced = _decide('"etag-1"', _head('"etag-2"')).error
    assert produced is not None
    assert set(dict(produced.details)) == _TEN_FIELDS
    assert SaveBaseConflictDetails.model_validate(dict(produced.details)).conflict_type == (
        "version_head_advanced"
    )


def test_decision_model_rejects_inconsistent_shapes() -> None:
    module = _api()
    conflict = _decide('"etag-1"', _head('"etag-2"')).error
    required = _decide(None, _head()).error
    with pytest.raises(Exception):  # publish 却携带信封
        module.VersionHeadDecision(outcome="publish", reason=None, error=conflict)
    with pytest.raises(Exception):  # publish 却携带 reason
        module.VersionHeadDecision(outcome="publish", reason="if_match_any", error=None)
    with pytest.raises(Exception):  # 422 却缺 reason
        module.VersionHeadDecision(outcome="save_base_required", reason=None, error=required)
    with pytest.raises(Exception):  # 409 却携带 reason
        module.VersionHeadDecision(
            outcome="save_base_conflict", reason="if_match_any", error=conflict
        )
    with pytest.raises(Exception):
        module.VersionHeadDecision(outcome="maybe", reason=None, error=None)


# ── CS-T05：发布暂停态是客户端本地状态名，不是服务端错误码 ─────────────
def test_cs_t05_client_pause_state_is_not_a_server_code() -> None:
    assert "draft_save_conflict_pending" not in {code.value for code in ErrorCode}
    for head_token, if_match, _outcome, _reason in _TABLE:
        decision = _decide(if_match, _head_or_none(head_token))
        assert decision.outcome != "draft_save_conflict_pending"
        if decision.error is not None:
            assert decision.error.code.value != "draft_save_conflict_pending"


# ── CS-E2E-01：显式发布端到端链的可执行部分（纯内存决策表）────────────
def test_cs_e2e_01_executable_decision_chain() -> None:
    """test-plan §2.6 CS-E2E-01：只走服务端可判定的 ②③④与成功后的重试。

    ④ 同时是 CS-T04「覆盖」的服务端判定部分（新基线＋新 Idempotency-Key→publish）。
    not_run（归 WP2 headless E2E）：①跨刷新后 Draft、撤销栈、恢复点指针与基线
    token 自 IndexedDB 恢复及期间零网络请求零版本事件；CS-T04「放弃」「稍后」
    （纯客户端）；⑤本地基线前移、版本事件恰一次与发布队列恢复；⑥⑦创建 Run 与
    真实端点。
    """
    local_base = '"v1"'  # 上次成功发布返回的 ETag，保存在本地 Draft（base_version_token）
    head = _head('"v2"')  # 另一写入者已推进版本头
    # ② 发布请求携带 If-Match＝本地基线 token 与 Idempotency-Key
    stale = _plan(KEY_2, "22" * 32, local_base, [], head)
    assert stale.idempotency.outcome == "proceed"
    # ③ 409：重读基线只来自 details.current_base；暂停是客户端本地状态
    conflict = stale.version_head
    assert conflict is not None and conflict.outcome == "save_base_conflict"
    details = dict(conflict.error.details)  # type: ignore[union-attr]
    assert details["expected_base"] == local_base and details["current_base"] == '"v2"'
    assert "draft_save_conflict_pending" not in {code.value for code in ErrorCode}
    # 三选未决期间同一发布再发仍是同一 409（服务端不自动覆盖、不自动重试）
    again = _plan(KEY_2, "22" * 32, local_base, [], head)
    assert again.version_head is not None
    assert again.version_head.outcome == "save_base_conflict"
    # ④ 覆盖：以 current_base 为新 If-Match＋新 Idempotency-Key（新意图，§7.4）
    overwrite = _plan(KEY_3, "33" * 32, details["current_base"], [], head)
    assert KEY_3 != KEY_2
    assert overwrite.idempotency.outcome == "proceed"
    assert overwrite.version_head is not None
    assert overwrite.version_head.outcome == "publish"
    # 发布成功后以原键原体重试：返回原结果而非 409（CS-T06；新 ETag／版本落盘归 WP2）
    stored = _api().IdempotencyRecord(
        scope=_api().IdempotencyScope(
            actor_id="actor-1", operation_id="publishDesignRevision", project_scope="project-1",
            idempotency_key=KEY_3,
        ),
        request_fingerprint="33" * 32,
        original_request_id="req-4",
        original_status=HTTPStatus.CREATED,
        stored_result_ref="design-revision-10",
    )
    retry = _plan(KEY_3, "33" * 32, details["current_base"], [stored], _head('"v3"'))
    assert retry.idempotency.outcome == "replay" and retry.version_head is None
