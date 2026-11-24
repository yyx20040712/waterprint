"""幂等键与条件保存的 L0 纯判定（WP1 S4a2）。

输入:  events-errors-idempotency §5.2（idempotency_conflict、
       idempotency_key_invalid、save_base_required、save_base_conflict 四码）、
       §6.1（键格式与唯一作用域）、§6.2（重复、冲突与组合次序）、§7.1
       （If-Match 口径）、§7.3（409 details 十字段）
输出:  IdempotencyScope、IdempotencyRecord、VersionHead、VersionPublishCommand
       输入模型；IdempotencyDecision、VersionHeadDecision、VersionPublishPlan
       结果模型；decide_idempotency、decide_version_publish、
       plan_version_publish 三个纯判定函数；ConditionalSaveRejected 带码拒绝
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4a2，2026-11-24；events §5.2、§6.1～§6.3、§7.1、§7.3；
#           主控裁定 C-13；用户裁决 U-7、U-8）
#
# 【公开接口】11 名（TOML 登记；check_structure 双向校验）
#   IdempotencyScope{actor_id,operation_id,project_scope,idempotency_key}：
#     幂等唯一作用域四元组（§6.1）。idempotency_key 须为 canonical UUIDv4
#     小写连字符形式，否则构造期抛 ConditionalSaveRejected（先于幂等查找）。
#   IdempotencyRecord{scope,request_fingerprint,original_request_id,
#     original_status,stored_result_ref}：已存幂等记录的最小判定投影（§6.1
#     保留期行：键、作用域、请求摘要、原响应状态与结果引用）。
#   VersionHead{resource_type,resource_id,base_version_token,version_id,
#     content_hash,updated_by,updated_at,winning_request_id}：目标聚合的
#     当前版本头（§7.1 base_version_token；§7.3 details 十字段的来源）。
#     base_version_token 适用强 entity-tag 文法，构造期拒绝非法值。
#   VersionPublishCommand{scope,request_fingerprint,if_match,request_id}：
#     一次显式版本发布命令的判定输入；if_match=None 表示未携带该头。
#   decide_idempotency(scope, request_fingerprint, records, *, request_id)
#     -> IdempotencyDecision{outcome,record,error}（replayed 只读属性）。
#   decide_version_publish(head, if_match, *, request_id)
#     -> VersionHeadDecision{outcome,reason,error}。
#   plan_version_publish(command, records, head) -> VersionPublishPlan
#     {idempotency,version_head}：先幂等判定，仅 proceed 时才有版本头判定。
#   ConditionalSaveRejected{code,message,path}：带码拒绝（非运行错误）。
#
# 【行为规格】
#   R1 幂等判定（§6.2 第 1～3 条）：记录只在作用域四元组精确匹配时可见；
#     无匹配→proceed；匹配且请求指纹相同→replay（record 携带原状态与结果
#     引用，replayed=true）；匹配而指纹不同→conflict（409
#     idempotency_conflict，details 含 conflict_type=
#     idempotency_payload_mismatch、original_request_id、stored_result_ref）。
#     只按作用域查记录、不按指纹查（ID-T05）；同一作用域出现多条记录属
#     存储损坏（§6.2 第 4 条唯一约束被破坏），以 internal_error 拒绝。
#   R2 Idempotency-Key（§6.1 格式行；§5.2 422 行"未进入业务执行"）：非
#     canonical UUIDv4 小写连字符形式以 idempotency_key_invalid 带码拒绝，
#     path=/idempotency_key；作用域无法构造，故先于任何记录查找。
#   R3 If-Match 格式（C-13 第 4 条 If-Match 口径；RFC 9110 §8.8.3、§5.5）：
#     先去首尾 OWS（§5.5 字段值不含首尾空白），再按强 entity-tag 文法的
#     ASCII 非空子集判定——双引号包裹、内部至少一个字符、字符属 etagc 的
#     ASCII 部分（%x21 / %x23-7E）的单值；"*"、弱校验值 W/"…"、多值列表、
#     无引号、空头值、空 opaque-tag（""）、含 obs-text（U+0080～U+00FF）的
#     值均为格式非法。与 request_fingerprint 对白名单头值的非 ASCII 判定
#     同口径（主控 F6 更正：提案草稿曾把空 opaque-tag 与 obs-text 判合法）。
#   R4 版本头判定（head=None 表示目标尚无任何版本）：
#     无版本头且 If-Match 缺省→publish（首发布）；If-Match 为 "*" 或格式
#     非法→422 save_base_required（与版本头无关）；无版本头而 If-Match 为
#     合法值→422（U-8）；有版本头而 If-Match 缺省→422；If-Match 等于当前
#     基线 token→publish；不等于→409 save_base_conflict（details＝§7.3 十
#     字段，conflict_type=version_head_advanced，expected_base＝本次 If-Match
#     去首尾 OWS 后的原值）。
#   R5 422 的原因落在判定模型 reason（四值，见 _SaveBaseRequiredReason）；
#     信封 details 保持 {}（events §5.2 未给该码的 details 键）。
#   R6 本模块不产生 conflict_type=content_changed（C-13：触发条件未定义，
#     登记为契约待决项）。
#   R7 错误结果一律复用 error_catalog 的 ErrorEnvelope／ErrorCode／
#     SaveBaseConflictDetails，不另立第二信封；retryable=false（§7.3 对 409
#     明文；同键同体重试对其余两种同样不可能成功）。
#   R8 只做判定：不落盘、不做 I/O、不含 HTTP 框架与客户端逻辑；摘要一律
#     取入参，本模块不计算 SHA-256。
#   R9 数值约定：本文件不在魔法数字声明面白名单，源码整数只出现 0/1/2；
#     HTTP 状态经 http.HTTPStatus 成员表达；字符集以字符串常量声明。
#
# 【禁止】import 内部其他模块（error_catalog、schema_common 除外）；直接调用
#   hashlib；属性名 latest/current（闭包 source 哈希卫生拦截）；标识符
#   base_hash（同上）。
# 【测试要求】tests/contracts/test_idempotency_conditional_save.py（镜像件；
#   作用域/记录/键格式/幂等判定/组合次序）；
#   tests/contracts/test_conditional_save_version_head.py（If-Match 文法、
#   版本头判定表、409 details 与 extra=forbid、端到端链可执行部分）。
# 【参照】events §5.2、§6、§7.1、§7.3；RFC 9110 §5.5、§8.8.3；
#   integration-notes §7.16（C-13）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import re
from collections.abc import Sequence
from http import HTTPStatus
from typing import Annotated, Literal

from pydantic import (
    BeforeValidator,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from waterprint.contracts.error_catalog import (
    ErrorCode,
    ErrorEnvelope,
    SaveBaseConflictDetails,
)
from waterprint.contracts.schema_common import (
    HashHex,
    Id,
    JsonObject,
    StrictFrozenModel,
    Timestamp,
)

__all__ = [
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
]

# Idempotency-Key 文法＝schema_common 的 Id（canonical UUIDv4 小写连字符；events §6.1 格式行
# 与 domain §2.1 同一句式）——单源复用，不另抄正则
_IdAdapter = TypeAdapter(Id)
# RFC 9110 §8.8.3 强 entity-tag：DQUOTE 1*etagc DQUOTE；etagc 取 ASCII 部分
# （%x21 / %x23-7E）——不含 DQUOTE、SP、控制字符、DEL 与 obs-text
_STRONG_ETAG = re.compile(r'"[\x21\x23-\x7e]+"')
# HTTP 字段值首尾可去的空白（OWS＝SP / HTAB；RFC 9110 §5.5）
_OWS = " \t"
# If-Match 的通配取值（events §7.1：禁止 "*"）
_ANY_IF_MATCH = "*"
_KEY_PATH = "/idempotency_key"
_RECORDS_PATH = "/records"
_NonEmpty = Annotated[str, StringConstraints(min_length=1)]
# save_base_required 的四种成因（R5）
_SaveBaseRequiredReason = Literal[
    "if_match_absent", "if_match_any", "if_match_malformed", "version_head_absent"
]


class ConditionalSaveRejected(Exception):  # noqa: N818
    """幂等/条件保存判定的带码拒绝（events §5.2）：code＋message＋path。

    名称不带 Error 后缀：本类承载"纯判定拒绝"而非运行错误（state-machines
    §0.1 二分；N818 豁免同 run_state_machine.RunTransitionRejected 先例）。
    """

    def __init__(self, code: ErrorCode, message: str, path: str = "") -> None:
        super().__init__(f"[{code.value}] path={path!r} {message}")
        self.code = code
        self.message = message
        self.path = path


def _invalid_key() -> ConditionalSaveRejected:
    return ConditionalSaveRejected(
        ErrorCode.IDEMPOTENCY_KEY_INVALID,
        "Idempotency-Key 须为 canonical UUIDv4 小写连字符形式",
        _KEY_PATH,
    )


def _canonical_uuid4(value: object) -> str:
    """Idempotency-Key 格式执法（R2）：非 canonical UUIDv4 小写连字符即带码拒绝。"""
    if isinstance(value, str):
        try:
            return _IdAdapter.validate_python(value)
        except ValidationError as exc:
            raise _invalid_key() from exc
    raise _invalid_key()


def _strong_etag(value: object) -> str:
    """强 entity-tag 文法执法（R3）；VersionHead 的基线 token 与 If-Match 共用。"""
    if isinstance(value, str) and _STRONG_ETAG.fullmatch(value):
        return value
    raise ValueError("须为强 entity-tag（双引号包裹、内部至少一个 etagc 字符的单值）")


class IdempotencyScope(StrictFrozenModel):
    """幂等唯一作用域（events §6.1）：四元组精确匹配，不按键或指纹单独匹配。"""

    actor_id: _NonEmpty
    operation_id: _NonEmpty
    project_scope: _NonEmpty
    idempotency_key: Annotated[str, BeforeValidator(_canonical_uuid4)]


class IdempotencyRecord(StrictFrozenModel):
    """已存幂等记录的最小判定投影（events §6.1 保留期行、§6.2 第 1～2 条）。"""

    scope: IdempotencyScope
    request_fingerprint: HashHex
    original_request_id: _NonEmpty
    original_status: HTTPStatus
    stored_result_ref: _NonEmpty


class IdempotencyDecision(StrictFrozenModel):
    """幂等判定结果（R1）：proceed／replay／conflict。

    record＝命中的已存记录（proceed 时为 null）；error＝conflict 的 409 信封
    （其余为 null）。
    """

    outcome: Literal["proceed", "replay", "conflict"]
    record: IdempotencyRecord | None
    error: ErrorEnvelope | None

    @model_validator(mode="after")
    def _check_shape(self) -> IdempotencyDecision:
        if (self.outcome == "proceed") != (self.record is None):
            raise ValueError("proceed 不携带记录，replay/conflict 必须携带命中记录")
        if (self.outcome == "conflict") != (self.error is not None):
            raise ValueError("只有 conflict 携带错误信封")
        return self

    @property
    def replayed(self) -> bool:
        """重放标记（events §6.1 重放标记行：命中已存结果时为 true）。"""
        return self.outcome == "replay"


class VersionHead(StrictFrozenModel):
    """目标聚合的当前版本头（events §7.1、§7.3）。

    base_version_token 是服务端发出的不透明强校验值；§7.3 details 的
    current_base／current_version_id／current_content_hash／updated_by／
    updated_at／winning_request_id 均取自本对象。
    """

    resource_type: Literal["ProcessDesign", "Case", "SiteLayout"]
    resource_id: Id
    base_version_token: Annotated[str, BeforeValidator(_strong_etag)]
    version_id: Id
    content_hash: HashHex
    updated_by: _NonEmpty
    updated_at: Timestamp
    winning_request_id: _NonEmpty


class VersionPublishCommand(StrictFrozenModel):
    """显式版本发布命令的判定输入：作用域＋请求指纹＋If-Match＋追踪标识。"""

    scope: IdempotencyScope
    request_fingerprint: HashHex
    if_match: str | None
    request_id: _NonEmpty


class VersionHeadDecision(StrictFrozenModel):
    """版本头判定结果（R4）：publish／save_base_required／save_base_conflict。

    reason＝422 的成因（其余为 null）；error＝422／409 信封（publish 为 null）。
    """

    outcome: Literal["publish", "save_base_required", "save_base_conflict"]
    reason: _SaveBaseRequiredReason | None
    error: ErrorEnvelope | None

    @model_validator(mode="after")
    def _check_shape(self) -> VersionHeadDecision:
        if (self.outcome == "publish") != (self.error is None):
            raise ValueError("publish 不携带错误信封，其余两种必须携带")
        if (self.outcome == "save_base_required") != (self.reason is not None):
            raise ValueError("只有 save_base_required 携带 reason")
        return self


class VersionPublishPlan(StrictFrozenModel):
    """组合判定（events §6.2 第 7 条）：幂等判定＋（仅 proceed 时）版本头判定。"""

    idempotency: IdempotencyDecision
    version_head: VersionHeadDecision | None

    @model_validator(mode="after")
    def _check_order(self) -> VersionPublishPlan:
        if (self.idempotency.outcome == "proceed") != (self.version_head is not None):
            raise ValueError("只有幂等判定 proceed 时才有版本头判定")
        return self


def _envelope(
    code: ErrorCode, message: str, details: JsonObject, request_id: str
) -> ErrorEnvelope:
    """统一错误信封（R7）：判定类拒绝一律 retryable=false。"""
    return ErrorEnvelope(
        code=code, message=message, details=details, request_id=request_id, retryable=False
    )


def decide_idempotency(
    scope: IdempotencyScope,
    request_fingerprint: HashHex,
    records: Sequence[IdempotencyRecord],
    *,
    request_id: str,
) -> IdempotencyDecision:
    """幂等判定（events §6.2 第 1～3 条；R1）。

    只按作用域四元组在 records 中精确匹配；不按指纹查记录（ID-T05）。
    """
    matched = [record for record in records if record.scope == scope]
    if not matched:
        return IdempotencyDecision(outcome="proceed", record=None, error=None)
    if len(matched) > 1:
        raise ConditionalSaveRejected(
            ErrorCode.INTERNAL_ERROR, "同一幂等作用域存在多条已存记录", _RECORDS_PATH
        )
    record = matched[0]
    if record.request_fingerprint == request_fingerprint:
        return IdempotencyDecision(outcome="replay", record=record, error=None)
    return IdempotencyDecision(
        outcome="conflict",
        record=record,
        error=_envelope(
            ErrorCode.IDEMPOTENCY_CONFLICT,
            "同一幂等键已对应不同的请求内容",
            {
                "conflict_type": "idempotency_payload_mismatch",
                "original_request_id": record.original_request_id,
                "stored_result_ref": record.stored_result_ref,
            },
            request_id,
        ),
    )


def _save_base_required(
    reason: _SaveBaseRequiredReason | None, request_id: str
) -> VersionHeadDecision:
    return VersionHeadDecision(
        outcome="save_base_required",
        reason=reason,
        error=_envelope(
            ErrorCode.SAVE_BASE_REQUIRED, "缺少可用的条件保存基线", {}, request_id
        ),
    )


_Verdict = tuple[
    Literal["publish", "save_base_required", "save_base_conflict"],
    _SaveBaseRequiredReason | None,
]


def _judge(head: VersionHead | None, candidate: str | None) -> _Verdict:
    """决策表（R4）：candidate 为去首尾 OWS 后的 If-Match，None 表示缺省。

    前三行与版本头无关；第四行是 U-8；其后比较当前基线 token。
    """
    reason: _SaveBaseRequiredReason | None = None
    if candidate is None:
        if head is not None:
            reason = "if_match_absent"
    elif candidate == _ANY_IF_MATCH:
        reason = "if_match_any"
    elif not _STRONG_ETAG.fullmatch(candidate):
        reason = "if_match_malformed"
    elif head is None:
        reason = "version_head_absent"
    if reason is not None:
        return "save_base_required", reason
    if head is not None and candidate is not None and candidate != head.base_version_token:
        return "save_base_conflict", None
    return "publish", None


def decide_version_publish(
    head: VersionHead | None,
    if_match: str | None,
    *,
    request_id: str,
) -> VersionHeadDecision:
    """版本头判定（events §7.1；C-13；U-8；R3、R4）。

    head=None 表示目标尚无任何版本；if_match=None 表示未携带 If-Match 头。
    """
    candidate = if_match.strip(_OWS) if if_match is not None else None
    outcome, reason = _judge(head, candidate)
    if outcome == "publish":
        return VersionHeadDecision(outcome="publish", reason=None, error=None)
    if outcome == "save_base_required":
        return _save_base_required(reason, request_id)
    assert head is not None and candidate is not None
    return VersionHeadDecision(
        outcome="save_base_conflict",
        reason=None,
        error=_envelope(
            ErrorCode.SAVE_BASE_CONFLICT,
            "条件保存基线已前进",
            SaveBaseConflictDetails(
                conflict_type="version_head_advanced",
                resource_type=head.resource_type,
                resource_id=head.resource_id,
                expected_base=candidate,
                current_base=head.base_version_token,
                current_version_id=head.version_id,
                current_content_hash=head.content_hash,
                updated_by=head.updated_by,
                updated_at=head.updated_at,
                winning_request_id=head.winning_request_id,
            ).model_dump(mode="json"),
            request_id,
        ),
    )


def plan_version_publish(
    command: VersionPublishCommand,
    records: Sequence[IdempotencyRecord],
    head: VersionHead | None,
) -> VersionPublishPlan:
    """组合次序（events §6.2 第 7 条；C-13）：先幂等判定，仅 proceed 时才做版本头判定。"""
    idempotency = decide_idempotency(
        command.scope, command.request_fingerprint, records, request_id=command.request_id
    )
    version_head = (
        decide_version_publish(head, command.if_match, request_id=command.request_id)
        if idempotency.outcome == "proceed"
        else None
    )
    return VersionPublishPlan(idempotency=idempotency, version_head=version_head)
