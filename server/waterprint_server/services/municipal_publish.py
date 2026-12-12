"""municipal 版本发布编排：受理观察→CAS→L0/事务内竞争→回执（三族同一全序）。

输入:  发布上下文（连接/回执/授权/CAS/根身份/注册端口）；发布命令（幂等四
       元组、请求指纹、If-Match 原值、请求 ID、主体、目标聚合 ID、已严格校
       验的请求模型）；本族差异投影（VersionFamily——事件/DTO/受理校验/
       prepare 唯一差异面）
输出:  publish_version（§4.2–4.3 全序——design/case/layout 三族同一仲裁
       UoW：同一条件 SQL/竞争/no-op/回执路径，不另造判定）；_PublishOutcome
       （终态投影：HTTP 状态/体字节/响应头/重放标记——HTTP 形归 routers 胶
       水；本件不 import fastapi/routers）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §4.2–4.3/§5 #6/11/15——镜像测试 V 族与 I::f2_cut）
# 【幂等作用域】#6/#11/#15 走聚合路径（无 {project_id}）：受理读内经聚合门
#   同一存储读解析聚合→真实父项目 ID，在回执快查/受理读使用 scope 之前把
#   IdempotencyScope.project_scope 解析为该父项目（跨项目同键独立——B1 整改
#   裁定）；解析不新增存在性泄漏（404/403 语义仍由聚合门授权链决定）；
#   RequestFingerprint 与作用域独立，零改。
# 【名额】已知回执快查先于占名额；新意图在预备段（canonical/哈希/CAS 发布）之前
#   经 connections.reserve_admission() 占有名额→取得写许可（BEGIN IMMEDIATE 成功）
#   即恰释放一次→写事务本身不占名额；预备段异常出口由预留 with 块出口释放（B2/M1）。
# 【全序】鉴权/目标与请求有效（wire 前置）→短读同快照：聚合门（不可见 404/
#   只读 403）→本族受理校验（设计=注册表 R7；case=签名目录精确查＋完整键；
#   layout=来源 ref 四字段＋实例归属——未知/伪造/不完整 422，零回执面）→
#   已知回执先 replay/conflict（原状态/原体/原 ETag＋Replayed）→L0
#   plan_version_publish 判原头/If-Match——明显无效者不备 CAS，可能推进者
#   先按族 prepare 纯准备并发布不可变 CAS（观察期已可判 no-op 者免发布）→
#   关读事务→BEGIN IMMEDIATE 重查授权/回执/实际头，唯一权威判定→proceed
#   仲裁：条件 UPDATE 恰一行→版本插入/头更新/blob_refs/接口目录登记（仅
#   设计族）/event/outbox/回执同 commit（本族唯一版本创建事件，首版 base
#   ID=null；项目/空壳创建不发版本事件；水位=写事务内最后取值）。
# 【no-op】只在基线合法且版本字节完整时复用（保留原 head/winning_request_id，
#   本次新键得自己回执；无新版本/事件）；同版本已承诺字节不符＝介质损坏
#   （StoreIntegrityError 隔离），不是 content_changed。条件守卫 rowcount
#   ≠1＝先回滚再以完整性面归类（不留半行）；禁把 DB 锁错误当实际竞争。
# 【首发竞争】真实观察无头且原 L0 判首发可行、写时已有另一已提交首版＝
#   ADR-041 决策 3：输家 409，expected_base 为长度 0 字符串（非 null/引号
#   头/可重发 token），十格从同一已提交头取（SaveBaseConflictDetails 公开
#   表达，绝不把伪 If-Match 传给 L0 诱发 409）。已有头普通漏头/任态 */弱/
#   空/非法单标签/无头携合法 token→422 save_base_required；合法强 token 不
#   同→409 save_base_conflict（conflict_type=version_head_advanced，即使内
#   容恰同也先冲突）。终局拒绝只写该请求自己的安全回执（不写版本/头/事件；
#   stored_result_ref 指自己回执，不假造 version_id）。
# 【错误翻译】RegistryError→ERROR_HTTP_STATUS 目录态信封（L0 单源映射）；
#   受理校验 InputRejection→422 validation_failed（零回执面）；锁/盘不可
#   用沿 StorageUnavailable→503、未预期事务错误沿 sqlite3.Error→500
#   （install_error_handlers 承接）。
# ══════════════════════════════════════════════════════════════════

import uuid
from dataclasses import dataclass, replace
from http import HTTPStatus
from typing import Literal, cast

from waterprint.contracts.canonical_json import canonicalize_json
from waterprint.contracts.error_catalog import (
    ERROR_HTTP_STATUS,
    ErrorCode,
    ErrorEnvelope,
    SaveBaseConflictDetails,
)
from waterprint.contracts.idempotency_conditional_save import (
    IdempotencyScope,
    VersionPublishCommand,
    decide_idempotency,
    plan_version_publish,
)

from waterprint_server.services.municipal_access import ProjectAccess
from waterprint_server.services.municipal_blob import BlobStore
from waterprint_server.services.municipal_events import EventWriter, committed_watermark
from waterprint_server.services.municipal_projects import _utc_now
from waterprint_server.services.municipal_receipts import ReceiptRepository, StoredResponse
from waterprint_server.services.municipal_registry_port import (  # type: ignore[attr-defined]  # 孔位再导出面（__all__ 冻结为登记值）
    MunicipalRegistryPort,
    RegistryError,
)
from waterprint_server.services.municipal_revision_data import InputRejection, PreparedVersion
from waterprint_server.services.municipal_runtime import StoreIntegrityError
from waterprint_server.services.municipal_uow import (
    StoreConnections,
    UnitOfWork,
    _WriteAdmissionReserve,  # 同包私有面先例（municipal_projects._utc_now 同型）
)
from waterprint_server.services.municipal_version_families import (
    FamilyProbe,
    VersionFamily,
    family_aggregate,
)
from waterprint_server.services.municipal_versions import ObservedHead, VersionRepository

__all__ = ["publish_version"]

_EMPTY_BASE = ""  # ADR-041 决策 3：首发无基线（长度零诊断串）


@dataclass(frozen=True)
class _PublishContext:
    """发布组件束（lifespan 已开面；注册端口已装载）。"""

    connections: StoreConnections
    receipts: ReceiptRepository
    access: ProjectAccess
    blobs: BlobStore
    root_id: str
    port: MunicipalRegistryPort


@dataclass(frozen=True)
class _PublishCommand:
    """发布命令受理输入（wire 已完成鉴权/严格 JSON/指纹与幂等作用域）。"""

    principal_id: str
    aggregate_id: str
    payload: object
    if_match: str | None
    scope: IdempotencyScope
    fingerprint: str
    request_id: str


@dataclass(frozen=True)
class _PublishOutcome:
    """发布终态投影（HTTP 形归 routers；headers=白名单头并集）。"""

    status: HTTPStatus
    body: bytes
    headers: dict[str, str]
    replayed: bool = False


def _envelope_bytes(
    code: ErrorCode, message: str, request_id: str, details: dict[str, object]
) -> bytes:
    """L0 信封 canonical 字节（判定类拒绝 retryable=False——§4.1 口径）。"""
    cause = ErrorEnvelope(
        code=code, message=message, details=details,  # type: ignore[arg-type]
        request_id=request_id, retryable=False,
    )
    return canonicalize_json(cause.model_dump(mode="json"))


def _error_outcome(
    code: ErrorCode, message: str, request_id: str, details: dict[str, object]
) -> _PublishOutcome:
    """按 L0 目录态翻译错误（canonical 字节体；无 ETag）。"""
    return _PublishOutcome(
        status=ERROR_HTTP_STATUS[code],
        body=_envelope_bytes(code, message, request_id, details),
        headers={},
    )


def _l0_outcome(error: ErrorEnvelope) -> _PublishOutcome:
    """L0 携带信封的终态（幂等冲突/条件基线拒绝——不改写 details）。"""
    return _PublishOutcome(
        status=ERROR_HTTP_STATUS[error.code],
        body=canonicalize_json(error.model_dump(mode="json")),
        headers={},
    )


def _registry_outcome(error: RegistryError, request_id: str) -> _PublishOutcome:
    """RegistryError→目录态信封（L0 单源映射；details.field=pointer）。"""
    details: dict[str, object] = {"field": error.path} if error.path else {}
    return _error_outcome(error.code, error.message, request_id, details)


def _replay_outcome(
    receipts: ReceiptRepository, tx: UnitOfWork, scope: IdempotencyScope
) -> _PublishOutcome:
    """已知回执重放（原状态/原体/原白名单头＋Replayed:true；不改原行）。"""
    raw = receipts.raw_response(tx, scope)
    if raw is None:  # pragma: no cover  # 四元组命中行必可读（存储损坏面）
        raise StoreIntegrityError("回执行不可读——存储根异常（设计 §3.2）")
    return _PublishOutcome(
        status=raw.original_status, body=raw.response_bytes,
        headers=dict(raw.response_headers), replayed=True,
    )


def _l0_command(command: _PublishCommand) -> VersionPublishCommand:
    """L0 判定输入（指纹/If-Match/作用域/请求 ID 原样——server 不抄判定表）。"""
    return VersionPublishCommand(
        scope=command.scope, request_fingerprint=command.fingerprint,
        if_match=command.if_match, request_id=command.request_id,
    )


def _gate(
    versions: VersionRepository, access: ProjectAccess, tx: UnitOfWork,
    command: _PublishCommand, family: VersionFamily,
) -> tuple[str, _PublishOutcome | None]:
    """聚合门：不可见 404（不泄露存在性）、可见无写权 403；返回（归属, 终态）。"""
    field = (family.field,)
    project_id = versions.aggregate_project(tx, command.aggregate_id, family.kind)
    if project_id is None:
        return "", _error_outcome(
            ErrorCode.RESOURCE_NOT_FOUND, "资源不存在或不可见", command.request_id,
            {"field": field[0]},
        )
    level = access.level(tx, command.principal_id, project_id)
    if level == "invisible":
        return "", _error_outcome(
            ErrorCode.RESOURCE_NOT_FOUND, "资源不存在或不可见", command.request_id,
            {"field": field[0]},
        )
    if level != "write":
        return "", _error_outcome(
            ErrorCode.PERMISSION_DENIED, "该项目对该主体只读", command.request_id,
            {"field": field[0]},
        )
    return project_id, None


def _validate_input(  # noqa: PLR0913, PLR0917  # 受理校验差异收口（族钩子＋拒绝翻译）
    context: _PublishContext, versions: VersionRepository, tx: UnitOfWork,
    command: _PublishCommand, project_id: str, family: VersionFamily,
) -> _PublishOutcome | None:
    """本族受理校验（§4.2.3：先于回执查找/If-Match；零回执面）。"""
    probe = FamilyProbe(tx=tx, versions=versions, blobs=context.blobs, port=context.port)
    try:
        family.validate(probe, project_id, command.aggregate_id, command.payload)
    except RegistryError as error:  # 注册判定拒绝（设计族）
        return _registry_outcome(error, command.request_id)
    except InputRejection as rejection:  # 未知签名/不完整/伪造 ref（case/layout 族）
        return _error_outcome(
            ErrorCode.VALIDATION_FAILED, rejection.message, command.request_id,
            {"field": rejection.field},
        )
    return None


def _decide_receipt(
    context: _PublishContext, tx: UnitOfWork, command: _PublishCommand,
) -> _PublishOutcome | None:
    """已知回执精查（先 replay/conflict；conflict 不插第二条、不替换原行）。"""
    record = context.receipts.find(tx, command.scope)
    if record is None:
        return None
    decision = decide_idempotency(
        command.scope, command.fingerprint, [record], request_id=command.request_id
    )
    if decision.outcome == "conflict":
        assert decision.error is not None  # L0 conflict 必携带信封
        return _l0_outcome(decision.error)
    return _replay_outcome(context.receipts, tx, command.scope)


def _scoped_command(command: _PublishCommand, project_id: str) -> _PublishCommand:
    """B1 作用域解析：把 project_scope 解析为聚合真实父项目 ID（受理读内完成）。

    经聚合门同一存储读取得父项目，在回执快查/受理读使用 scope 之前；不新增
    存在性泄漏（404/403 仍由聚合门授权链决定）；指纹与作用域独立，零改。
    """
    scope = command.scope.model_copy(update={"project_scope": project_id})  # 同型同源覆写
    return replace(command, scope=scope)


def publish_version(  # §4.3 全序冻结面（三族同一入口八参）
    context: _PublishContext, command: _PublishCommand, family: VersionFamily,
) -> _PublishOutcome:
    """三族发布全序（受理观察→CAS→写事务权威仲裁→回执；提交成功才交网络）。"""
    versions = VersionRepository()
    with context.connections.read_uow() as tx:
        project_id, rejection = _gate(versions, context.access, tx, command, family)
        if rejection is not None:
            return rejection
        command = _scoped_command(command, project_id)  # 回执快查前解析父项目作用域
        invalid = _validate_input(context, versions, tx, command, project_id, family)
        if invalid is not None:
            return invalid
        replay = _decide_receipt(context, tx, command)
        if replay is not None:
            return replay
        head = versions.read_head(
            tx, root_id=context.root_id, project_id=project_id,
            kind=family.kind, aggregate_id=command.aggregate_id,
        )
        verdict = plan_version_publish(_l0_command(command), [], head.to_l0_head()).version_head
        assert verdict is not None  # 无命中回执=proceed，版本头判定必在
        may_advance = verdict.outcome == "publish" or verdict.reason == "version_head_absent"
    if not may_advance:  # 明显无效（any/弱/空/非法标签/漏头/旧 token）——不备 CAS
        assert verdict.error is not None
        return _terminal_reject(context, command, verdict.error)
    with context.connections.reserve_admission() as reserve:  # 名额：快查后、预备前
        try:
            prepared = family.prepare(
                context.port, payload=command.payload, aggregate_id=command.aggregate_id,
                project_id=project_id, prior_version_id=head.version_id,
                prior_revision=head.revision, actor_id=command.principal_id,
                occurred_at=_utc_now(),
            )
        except RegistryError as error:  # 注册判定拒绝→目录态信封（L0 单源映射）
            return _registry_outcome(error, command.request_id)  # 预留随 with 出口释放
        may_noop = (
            verdict.outcome == "publish" and head.version_id is not None
            and head.content_hash == prepared.edit_digest
        )
        if not may_noop:  # 可能推进：受理观察已毕，先发布不可变 CAS（排队/写前）
            handle = context.blobs.publish(prepared.cas_bytes)
            if handle.digest != prepared.blob_digest:  # pragma: no cover  # 发布返回核验
                raise StoreIntegrityError("CAS 发布返回摘要与候选不符（存储根异常）")
        return _arbitrate(  # 持预留进仲裁：write_uow 恰在 BEGIN IMMEDIATE 成功后释放
            context, command, versions, family, project_id, prepared, may_noop, reserve)


def _arbitrate(  # noqa: PLR0913, PLR0917  # §4.3 全序冻结面（受理→仲裁八参）
    context: _PublishContext, command: _PublishCommand, versions: VersionRepository,
    family: VersionFamily, project_id: str, prepared: PreparedVersion | None, may_noop: bool,
    reserve: _WriteAdmissionReserve,
) -> _PublishOutcome:
    """写事务权威仲裁：重查门/回执/实际头→L0 proceed→条件守卫→原子提交。"""
    with context.connections.write_uow(reserve) as tx:
        regate, rejection = _gate(versions, context.access, tx, command, family)
        if rejection is not None:
            return rejection
        if regate != project_id:  # pragma: no cover  # 聚合行不可变（FK；损坏面）
            return _error_outcome(
                ErrorCode.RESOURCE_NOT_FOUND, "资源不存在或不可见", command.request_id,
                {"field": family.field},
            )
        replay = _decide_receipt(context, tx, command)
        if replay is not None:
            return replay
        head = versions.read_head(
            tx, root_id=context.root_id, project_id=project_id,
            kind=family.kind, aggregate_id=command.aggregate_id,
        )
        verdict = plan_version_publish(_l0_command(command), [], head.to_l0_head()).version_head
        assert verdict is not None
        if verdict.outcome == "publish":
            if prepared is None:  # pragma: no cover  # 稳定拒绝不翻盘（判定表单调）
                raise StoreIntegrityError("proceed 判定缺候选准备——受理/仲裁不一致")
            return _commit_publish(
                context, command, versions, tx, family, project_id, prepared, head, may_noop,
            )
        assert verdict.error is not None
        race = (
            verdict.reason == "if_match_absent"
            and prepared is not None and prepared.prior_id is None
            and head.version_id is not None
        )
        if race:  # 真首发竞争：ADR-041 决策 3 桥接（不传伪 If-Match 给 L0）
            return _race_reject(context, command, head, tx)
        return _terminal_reject(context, command, verdict.error, tx)


def _commit_publish(  # noqa: PLR0913, PLR0917  # §4.3 全序冻结面（原子提交十参）
    context: _PublishContext, command: _PublishCommand, versions: VersionRepository,
    tx: UnitOfWork, family: VersionFamily, project_id: str, prepared: PreparedVersion,
    head: ObservedHead, may_noop: bool,
) -> _PublishOutcome:
    """proceed 分支：no-op 复用或新版本原子提交（版本/头/引用/事件/回执）。"""
    if may_noop and head.content_hash == prepared.edit_digest:
        return _commit_noop(context, command, versions, tx, family, head)
    versions.register_blob(tx, digest=prepared.blob_digest, byte_length=prepared.byte_length)
    if prepared.interface_digest is not None:  # 仅设计族随版本冻结接口 canonical 结构
        assert prepared.boundary_signature is not None  # 设计族两摘要同源成对
        versions.register_boundary_interface(
            tx, project_id=project_id, signature=prepared.boundary_signature,
            interface_digest=prepared.interface_digest, occurred_at=prepared.created_at,
        )
    versions.insert_version(
        tx, prepared, project_id=project_id, kind=family.kind,
        aggregate_id=command.aggregate_id,
        actor_id=command.principal_id, winning_request_id=command.request_id,
    )
    if versions.advance_head(
        tx, observed=head, new_version_id=prepared.version_id,
        new_revision=prepared.revision, updated_at=prepared.created_at,
    ) != 1:
        tx.rollback()  # 守卫不符先回滚（不留半行）——一致性快照归类归完整性面
        raise StoreIntegrityError("条件头推进守卫不符（恰一行被破坏）——存储根异常")
    EventWriter().append(
        tx, project_id=project_id, event_type=family.event,
        aggregate=family_aggregate(family, command.aggregate_id),
        payload=family.payload(
            project_id=project_id, aggregate_id=command.aggregate_id, prepared=prepared,
            actor_id=command.principal_id, request_id=command.request_id,
        ),
        occurred_at=prepared.created_at,
    )
    detail = family.detail(
        committed_watermark(tx), prepared.version_id, command.aggregate_id,
        prepared.revision, prepared.domain_hash,
    )
    body = canonicalize_json(detail.model_dump(mode="json"))
    context.receipts.write(
        tx, command.scope,
        StoredResponse(
            request_fingerprint=command.fingerprint,
            original_request_id=command.request_id, original_status=HTTPStatus.OK,
            stored_result_ref=prepared.version_id, media_type="application/json",
            response_bytes=body, response_headers={"ETag": prepared.token},
        ),
    )
    tx.commit()  # 提交成功才把结果交网络（§3.1.4）
    return _PublishOutcome(status=HTTPStatus.OK, body=body, headers={"ETag": prepared.token})


def _commit_noop(  # noqa: PLR0913, PLR0917  # no-op 复用冻结面（六参全序）
    context: _PublishContext, command: _PublishCommand, versions: VersionRepository,
    tx: UnitOfWork, family: VersionFamily, head: ObservedHead,
) -> _PublishOutcome:
    """无变化复用（基线合法且版本字节完整；原 head/winning_request_id 不动）。"""
    assert head.version_id is not None and head.token is not None
    row = versions.version_row(tx, head.version_id)
    if row is None:  # pragma: no cover  # 头引用行必在（复合外键；损坏面）
        raise StoreIntegrityError("当前头版本行缺失——存储根异常（设计 §3.2）")
    versions.committed_bytes(tx, context.blobs, row)  # 字节不完整=介质损坏隔离
    detail = family.detail(
        committed_watermark(tx), row.version_id, row.aggregate_id, row.revision, row.domain_hash,
    )
    body = canonicalize_json(detail.model_dump(mode="json"))
    context.receipts.write(
        tx, command.scope,
        StoredResponse(
            request_fingerprint=command.fingerprint,
            original_request_id=command.request_id, original_status=HTTPStatus.OK,
            stored_result_ref=row.version_id, media_type="application/json",
            response_bytes=body, response_headers={"ETag": head.token},
        ),
    )
    tx.commit()
    return _PublishOutcome(status=HTTPStatus.OK, body=body, headers={"ETag": head.token})


def _race_reject(
    context: _PublishContext, command: _PublishCommand, head: ObservedHead, tx: UnitOfWork,
) -> _PublishOutcome:
    """ADR-041 决策 3 真首发竞争（输家 409；expected_base 恰零长串；十格同头）。

    输家 409＝已进入业务判定的确定性终局拒绝——同事务保存自己的安全回执
    （§4.2.4；同键重试重放同一十格）。
    """
    assert head.version_id is not None and head.token is not None
    assert head.content_hash is not None and head.updated_by is not None
    assert head.updated_at is not None and head.winning_request_id is not None
    details = SaveBaseConflictDetails(
        conflict_type="version_head_advanced",
        resource_type=cast(Literal["ProcessDesign", "Case", "SiteLayout"], head.kind),
        resource_id=head.aggregate_id, expected_base=_EMPTY_BASE,
        current_base=head.token, current_version_id=head.version_id,
        current_content_hash=head.content_hash, updated_by=head.updated_by,
        updated_at=head.updated_at, winning_request_id=head.winning_request_id,
    ).model_dump(mode="json")
    body = _envelope_bytes(ErrorCode.SAVE_BASE_CONFLICT, "条件保存基线已前进",
                           command.request_id, details)
    terminal_ref = uuid.uuid4().hex
    context.receipts.write(
        tx, command.scope,
        StoredResponse(
            request_fingerprint=command.fingerprint,
            original_request_id=command.request_id, original_status=HTTPStatus.CONFLICT,
            stored_result_ref=terminal_ref, media_type="application/json",
            response_bytes=body, response_headers={},
        ),
        receipt_id=terminal_ref,
    )
    tx.commit()
    return _PublishOutcome(status=HTTPStatus.CONFLICT, body=body, headers={})


def _terminal_reject(
    context: _PublishContext, command: _PublishCommand, error: ErrorEnvelope,
    tx: UnitOfWork | None = None,
) -> _PublishOutcome:
    """确定性终局拒绝（422/409）：一次提交保存自己的安全回执（零版本/头/事件）。

    tx=None＝受理段稳定拒绝（自开写事务）；仲裁段传入当前写事务（同一事务
    落回执——不得嵌套第二写许可）。
    """
    body = canonicalize_json(error.model_dump(mode="json"))
    status = ERROR_HTTP_STATUS[error.code]
    if tx is None:
        with context.connections.write_uow() as owned:
            return _persist_reject(context, command, owned, body, status)
    return _persist_reject(context, command, tx, body, status)


def _persist_reject(
    context: _PublishContext, command: _PublishCommand, tx: UnitOfWork,
    body: bytes, status: HTTPStatus,
) -> _PublishOutcome:
    """终局拒绝回执落盘并提交（自引用 stored_result_ref——§4.2.4）。"""
    terminal_ref = uuid.uuid4().hex  # 自引用：stored_result_ref 指自己回执（§4.2.4）
    context.receipts.write(
        tx, command.scope,
        StoredResponse(
            request_fingerprint=command.fingerprint,
            original_request_id=command.request_id, original_status=status,
            stored_result_ref=terminal_ref, media_type="application/json",
            response_bytes=body, response_headers={},
        ),
        receipt_id=terminal_ref,
    )
    tx.commit()
    return _PublishOutcome(status=status, body=body, headers={})
