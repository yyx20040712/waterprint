"""municipal 内部检查点：资格并集、段封存、原子裁剪与受控恢复。

输入:  已装配 MunicipalRuntime、受信协调者持有的独立备份路径；无 HTTP/定时入口
输出:  CheckpointService.rotate/recover -> RotationResult；aclose 停止新维护并
       等待完整操作；故障写 hold，COMMIT 结果未知或承诺内容损坏时隔离整根
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B4 设计 §6.2–§6.4；镜像 test_checkpoint/test_event_admission）
# 状态与迁移完整枚举：
#   正常 --无候选/无备份/读者延期--> 正常（C 不动，不留 hold）；
#   正常 --短事务登记 rotation_id--> 轮转中（内存与 SQL 同号时业务写可继续）；
#   轮转中 --备份/新段/容量故障--> 拒新写（先内存 hold，再尽力持久化，保留未决号）；
#   轮转中 --COMMIT 确定未提交--> 拒新写（回滚后可由 recover 重试）；
#   任意非隔离态 --COMMIT 结果未知/已承诺内容不可信--> 隔离（不自动复原）；
#   拒新写/重开未决 --recover 重验旧链、热区、备份并完成原目标--> 正常；
# 候选上界是 D5 并集限制的最小值，再从 C+1 逐号核 ACK 与 UTC 严格时间窗，
# 首个不合格即停。首次备份验证前只登记候选上界和原时刻；验证成功后在另一短
# 事务绑定精确 E 与备份摘要。未绑定失败允许换证据复验，已绑定则只认原目标、
# 原备份；回退、无覆盖或读者阻挡不得清 hold。建段与长 IO 在写事务外；最终锁内重核保护。
# BEGIN IMMEDIATE 后重取 UTC 复核保留期，一次事务完成插段、推进 C、三表裁剪和显式 COMMIT。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import hashlib
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from waterprint_server.services.municipal_checkpoint_rows import (
    RowEvidence,
    _abandon_rotation,
    _apply_final_segment,
    _bind_rotation,
    _check_coverage,
    _FinalRotation,
    _iter_source_rows,
    _register_rotation,
    _require_pending,
    _SourceIntegrityError,
    _write_hold,
    eligible_rows,
)
from waterprint_server.services.municipal_event_archive import ArchiveStore, SealedSegment
from waterprint_server.services.municipal_event_backup import BackupCoverage, verify_backup_coverage
from waterprint_server.services.municipal_event_policy import StoragePolicy
from waterprint_server.services.municipal_event_store import (
    EventBounds,
    EventRepository,
    _read_bounds,
)
from waterprint_server.services.municipal_runtime import StorageUnavailable, StoreIntegrityError

if TYPE_CHECKING:
    from waterprint_server.services.municipal_runtime import MunicipalRuntime
    from waterprint_server.services.municipal_subscriptions import SubscriptionHub
    from waterprint_server.services.municipal_uow import StoreConnections, UnitOfWork

__all__ = ["CheckpointService", "RotationResult"]

_DIGEST_LENGTH = len(hashlib.sha256(b"").hexdigest())
_DIGEST_CHARS = frozenset("0123456789abcdef")


def _utc_now() -> datetime:
    """服务端唯一时钟接缝；轮转接口不接受调用方时刻。"""
    return datetime.now(UTC)


def _upper_bound(
    bounds: EventBounds, policy: StoragePolicy, backup_through: int,
    protected_through: int | None,
) -> int:
    """D5 并集的数量/确认/备份/段长/读者上限，结果永不回退 C。"""
    upper = min(
        bounds.watermark - policy.event_hot_seq, bounds.delivered_through, backup_through,
        bounds.archived_through + policy.event_segment_rows,
    )
    if protected_through is not None:
        upper = min(upper, protected_through)
    return max(bounds.archived_through, upper)


@dataclass(frozen=True)
class RotationResult:
    """本次受控调用后 SQL 已承诺的归档连续前缀末号。"""

    archived_through: int


@dataclass(frozen=True)
class _Identity:
    now: datetime
    observed: datetime
    cap: int | None
    backup_id: str | None
    backup_hash: str | None


@dataclass(frozen=True)
class _Plan:
    bounds: EventBounds
    now: datetime
    not_before: datetime
    through: int
    evidence: tuple[RowEvidence, ...]
    rotation_id: str
    recovering: bool
    backup_id: str | None = None
    backup_manifest_sha256: str | None = None


_Attempt = tuple[_Plan, SealedSegment]


class CheckpointService:
    """同根单维护尝试；构造仅保存组件与异步原语，不触盘、不启动任务。"""

    def __init__(self, runtime: MunicipalRuntime) -> None:
        self._runtime = runtime
        self._maintenance_lock = asyncio.Lock()
        self._operations: set[asyncio.Task[Any]] = set()
        self._closed = False

    @property
    def _connections(self) -> StoreConnections:
        connections = self._runtime.connections
        assert connections is not None
        return connections

    @property
    def _hub(self) -> SubscriptionHub:
        hub = self._runtime.hub
        assert hub is not None
        return hub

    @property
    def _policy(self) -> StoragePolicy:
        policy = self._runtime.policy
        assert policy is not None
        return policy

    async def rotate(self, backup: Path | None) -> RotationResult:
        """内部健康轮转；缺备份或资格不足是正常等待，不伪造轮转结果。"""
        return await self._submit(backup, recovering=False)

    async def recover(self, backup: Path) -> RotationResult:
        """受控复验未决尝试；重验通过前不清 rotation_id/write_hold。"""
        return await self._submit(backup, recovering=True)

    async def _submit(self, backup: Path | None, *, recovering: bool) -> RotationResult:
        """整次维护独立任务；重复取消也先等登记、封存和 COMMIT 得到定局。"""
        if self._closed:
            raise StorageUnavailable("检查点服务已停止接收新维护")
        operation = asyncio.create_task(self._execute(backup, recovering=recovering))
        self._operations.add(operation)
        cancelled = False
        try:
            while True:
                try:
                    result = await asyncio.shield(operation)
                    break
                except asyncio.CancelledError:
                    cancelled = True
                    if operation.cancelled():
                        raise
            if cancelled:
                raise asyncio.CancelledError
            return result
        finally:
            if operation.done():
                self._operations.discard(operation)

    async def aclose(self) -> None:
        """拒绝新维护并排空完整操作集，消除登记/预备/最终事务之间的停机空窗。"""
        self._closed = True
        cancelled = False
        while self._operations:
            try:
                operations = asyncio.gather(*tuple(self._operations), return_exceptions=True)
                await asyncio.shield(operations)
            except asyncio.CancelledError:
                cancelled = True
        if cancelled:
            raise asyncio.CancelledError

    async def _execute(self, backup: Path | None, *, recovering: bool) -> RotationResult:
        async with self._maintenance_lock:
            if self._closed:
                raise StorageUnavailable("检查点服务已停止接收新维护")
            protection = self._hub.protection()  # 事件循环读 slot，不交给工作线程
            started = await asyncio.to_thread(
                self._start, backup, recovering, protection.blocked, protection.through,
            )
            if isinstance(started, RotationResult):
                return started
            prepared = await asyncio.to_thread(self._prepare, started, backup)
            if isinstance(prepared, RotationResult):
                return prepared
            async with self._hub.checkpoint_lock:
                protection = self._hub.protection()
                return await asyncio.to_thread(
                    self._finalize, prepared, protection.blocked, protection.through,
                )

    # ── 快照、资格与尝试登记（线程内）─────────────────────────────
    def _verify_active(self) -> EventBounds:
        """旧 SQL 链、最终路径段和完整热区先验；恢复与普通轮转同一口径。"""
        conn = self._connections.connect_read()
        try:
            conn.execute("BEGIN")
            bounds = EventRepository.verify_open_state(conn)
            ArchiveStore(self._runtime.store_root).verify_chain(conn)
            conn.execute("ROLLBACK")
            return bounds
        finally:
            conn.close()

    def _start(
        self, backup: Path | None, recovering: bool, blocked: bool,
        protected_through: int | None,
    ) -> _Plan | RotationResult:
        try:
            bounds = self._verify_active()
            if not recovering and (bounds.rotation_id is not None or bounds.write_hold is not None):
                raise StorageUnavailable("存在未决轮转或 write_hold；须显式 recover")
            if recovering and bounds.rotation_id is None and bounds.write_hold is None:
                return RotationResult(bounds.archived_through)
            if backup is None:
                return RotationResult(bounds.archived_through)
            current_now = _utc_now()
            if current_now.tzinfo is None or current_now.utcoffset() != timedelta(0):
                raise StorageUnavailable("检查点时钟不是可核验 UTC")
            if recovering:
                self._connections.set_active_rotation(bounds.rotation_id)
                self._connections.set_write_hold(True)
                identity = self._recover_identity(bounds.rotation_id, current_now)
                protected = None  # 原目标重建不受新读者缩小；最终事务仍会保护
            else:
                identity = _Identity(current_now, current_now, None, None, None)
                protected = bounds.archived_through if blocked else protected_through
            plan = self._scan(bounds, identity, protected, recovering)
            if recovering and identity.backup_id is not None and plan.through != identity.cap:
                self._hold(plan.rotation_id)
                raise StorageUnavailable("恢复已绑定目标的原热区/时间证据不完整")
            if plan.through <= bounds.archived_through and not recovering:
                return RotationResult(bounds.archived_through)
            if bounds.rotation_id is None:
                try:
                    self._register(plan, preserve_hold=recovering)
                except StorageUnavailable:
                    self._hold(plan.rotation_id)
                    raise
            return plan
        except StoreIntegrityError:
            self._connections.isolate("检查点开验发现承诺链或热区不可信")
            raise
        except (OSError, sqlite3.Error) as exc:
            self._connections.set_write_hold(True)
            raise StorageUnavailable("检查点开验存储不可用") from exc

    def _recover_identity(self, rotation_id: str | None, current_now: datetime) -> _Identity:
        if rotation_id is None:
            return _Identity(current_now, current_now, None, None, None)
        try:
            _identity, raw_end, rest = rotation_id.split(":", 2)
            raw_now, marker, proof = rest.partition("|")
            end = int(raw_end)
            now = datetime.fromisoformat(raw_now)
            backup_id, backup_hash = (proof.rsplit(":", 1) if marker else (None, None))
        except (ValueError, TypeError) as exc:
            raise StorageUnavailable("未决 rotation_id 缺少可复验目标") from exc
        if now.tzinfo is None or now.utcoffset() != timedelta(0) or end < 0:
            raise StorageUnavailable("未决轮转目标或 UTC 时刻非法")
        if current_now < now:
            raise StorageUnavailable("服务端时钟相对未决轮转回退")
        if marker and (
            not backup_id
            or backup_hash is None
            or len(backup_hash) != _DIGEST_LENGTH
            or any(character not in _DIGEST_CHARS for character in backup_hash)
        ):
            raise StorageUnavailable("未决轮转的备份标识为空或摘要非法")
        return _Identity(now, current_now, end, backup_id, backup_hash)

    def _scan(
        self, bounds: EventBounds, identity: _Identity, protected_through: int | None,
        recovering: bool,
    ) -> _Plan:
        upper = _upper_bound(bounds, self._policy, bounds.watermark, protected_through)
        if identity.cap is not None:
            upper = min(upper, identity.cap)
        now = identity.now
        cutoff = now - timedelta(days=self._policy.event_hot_days)
        with self._connections.read_uow() as tx:
            evidence = eligible_rows(
                tx, archived_through=bounds.archived_through,
                upper_through=upper, cutoff=cutoff,
            )
        through = evidence[-1].seq if evidence else bounds.archived_through
        rotation_id = bounds.rotation_id or f"{uuid.uuid4()}:{through}:{now.isoformat()}"
        return _Plan(
            bounds, now, identity.observed, through, evidence, rotation_id, recovering,
            identity.backup_id, identity.backup_hash,
        )

    def _register(self, plan: _Plan, *, preserve_hold: bool) -> None:
        """实际备份验证前先持久唯一尝试号，不推进 C。"""
        self._connections.set_active_rotation(plan.rotation_id)
        with self._connections.maintenance_uow() as tx:
            current = _read_bounds(tx.connection)
            _register_rotation(
                tx, original=plan.bounds, current=current,
                rotation_id=plan.rotation_id, preserve_hold=preserve_hold,
            )
            self._commit(tx)

    # ── 备份、精确绑定、流式封存和二次核验（写事务外）─────────────
    def _prepare(self, original: _Plan, backup: Path | None) -> _Attempt | RotationResult:
        assert backup is not None
        plan = original
        try:
            coverage = verify_backup_coverage(self._runtime.store_root, backup, plan.through)
            if plan.backup_id is None:
                end = min(plan.through, coverage.delivered_through)
                if end <= plan.bounds.archived_through:
                    if plan.recovering:
                        raise StorageUnavailable("恢复证据不覆盖原目标；保留 hold")
                    return self._abandon(plan)
                plan = self._bind(plan, coverage, end)
            expected_coverage = (plan.backup_id, plan.backup_manifest_sha256, plan.through)
            _check_coverage(coverage, expected_coverage)
            store = ArchiveStore(self._runtime.store_root)
            cutoff = plan.now - timedelta(days=self._policy.event_hot_days)
            try:
                with closing(_iter_source_rows(
                    self._connections, plan.evidence, cutoff,
                )) as source_rows:
                    segment = store.seal(
                        root_id=self._root_id(), previous_id=plan.bounds.tip_id,
                        backup_id=coverage.backup_id,
                        backup_manifest_sha256=coverage.backup_manifest_sha256,
                        rows=source_rows,
                    )
                for item, (row, ack) in zip(
                    plan.evidence, store.iter_rows(segment), strict=True,
                ):
                    actual = (row.seq, row.scope_key, row.envelope_sha256, ack)
                    expected_row = (
                        item.seq, item.scope_key, item.envelope_sha256, item.delivered_at,
                    )
                    if actual != expected_row:
                        raise StoreIntegrityError("最终段重读与轻量证据不符")
            except _SourceIntegrityError:
                raise  # 仅真实源行损坏进入外层整根隔离，不伪装成新段/备份故障
            except (StoreIntegrityError, OSError, ValueError) as exc:
                raise StorageUnavailable("新段封存、半段或最终路径物理核验失败") from exc
            repeated = verify_backup_coverage(self._runtime.store_root, backup, plan.through)
            _check_coverage(repeated, expected_coverage)
            return (plan, segment)
        except StoreIntegrityError:
            self._connections.isolate("备份或活动根核验发现已承诺内容不可信")
            raise
        except StorageUnavailable:
            self._hold(plan.rotation_id)
            raise
        except (OSError, sqlite3.Error) as exc:
            self._hold(plan.rotation_id)
            raise StorageUnavailable("备份/封存阶段存储不可用") from exc

    def _bind(self, plan: _Plan, coverage: BackupCoverage, end: int) -> _Plan:
        """备份首验后持久绑定精确 E 与真实摘要；此事务仍不推进 C。"""
        identity = plan.rotation_id.split(":", 1)[0]
        rotation_id = f"{identity}:{end}:{plan.now.isoformat()}|" \
                      f"{coverage.backup_id}:{coverage.backup_manifest_sha256}"
        bound = replace(
            plan, through=end, evidence=plan.evidence[:end - plan.bounds.archived_through],
            rotation_id=rotation_id, backup_id=coverage.backup_id,
            backup_manifest_sha256=coverage.backup_manifest_sha256,
        )
        if len(bound.evidence) != end - plan.bounds.archived_through:
            raise StorageUnavailable("备份覆盖与已核验连续前缀不符")
        self._connections.set_active_rotation(rotation_id)
        with self._connections.maintenance_uow() as tx:
            current = _read_bounds(tx.connection)
            _bind_rotation(
                tx, original=plan.bounds, current=current, rotation_id=rotation_id,
                previous_rotation_id=plan.rotation_id,
            )
            self._commit(tx)
        return bound

    def _root_id(self) -> str:
        root_id = self._runtime.root_id
        if root_id is None:
            raise StoreIntegrityError("运行根身份未装配")
        return root_id

    # ── 最终短事务与正常延期 ─────────────────────────────────────
    def _finalize(
        self, attempt: _Attempt, blocked: bool, protected_through: int | None,
    ) -> RotationResult:
        plan, segment = attempt
        try:
            if blocked or (protected_through is not None and protected_through < segment.last_seq):
                if plan.recovering:
                    raise StorageUnavailable("恢复目标仍受读者保护；保留未决 hold")
                return self._abandon(plan)
            with self._connections.maintenance_uow() as tx:
                final_now = _utc_now()  # BEGIN IMMEDIATE 后的真实复核时刻
                if (
                    final_now.tzinfo is None or final_now.utcoffset() != timedelta(0)
                    or final_now < max(plan.now, plan.not_before)
                ):
                    raise StorageUnavailable("最终复核时钟回退或非 UTC；保留未决尝试")
                current = _read_bounds(tx.connection)
                cutoff = final_now - timedelta(days=self._policy.event_hot_days)
                final = _FinalRotation(
                    segment, plan.evidence, plan.bounds, current, plan.rotation_id,
                    cutoff, self._policy.event_hot_seq, self._root_id(),
                )
                _apply_final_segment(tx, final)
                self._commit(tx)
            self._connections.set_active_rotation(None)
            self._connections.set_write_hold(False)
            return RotationResult(segment.last_seq)
        except StoreIntegrityError:
            self._connections.isolate("最终裁剪核验或 COMMIT 结果未知")
            raise
        except StorageUnavailable:
            self._hold(plan.rotation_id)
            raise
        except (OSError, sqlite3.Error) as exc:
            self._hold(plan.rotation_id)
            raise StorageUnavailable("最终裁剪存储不可用") from exc

    def _abandon(self, plan: _Plan) -> RotationResult:
        """仅健康轮转的无候选/读者延期使用；recover 永不经此清原 hold。"""
        with self._connections.maintenance_uow() as tx:
            _abandon_rotation(
                tx, archived_through=plan.bounds.archived_through,
                rotation_id=plan.rotation_id,
            )
            self._commit(tx)
        self._connections.set_active_rotation(None)
        self._connections.set_write_hold(False)
        return RotationResult(plan.bounds.archived_through)

    # ── COMMIT 歧义与故障持久化 ──────────────────────────────────
    def _commit(self, tx: UnitOfWork) -> None:
        """仅 tx 仍在的 StorageUnavailable 视为确定未提交；其余异常先隔离。"""
        try:
            tx.commit()
        except StorageUnavailable as exc:
            if tx.is_active:
                try:
                    tx.rollback()
                except (StorageUnavailable, sqlite3.Error, OSError) as rollback_exc:
                    self._connections.isolate("COMMIT 失败后回滚结果未知")
                    raise StoreIntegrityError("COMMIT 后回滚失败，运行根已隔离") from rollback_exc
                raise
            self._connections.isolate("COMMIT 返回异常且结果未知")
            raise StoreIntegrityError("COMMIT 结果未知，运行根已隔离") from exc
        except (sqlite3.Error, OSError) as exc:
            self._connections.isolate("COMMIT 返回异常且结果未知")
            raise StoreIntegrityError("COMMIT 结果未知，运行根已隔离") from exc

    def _hold(self, rotation_id: str) -> None:
        """先内存封根；无 SQL 未决证据时，任何持久化失败都保守隔离。"""
        self._connections.set_write_hold(True)
        verified = False
        try:
            with self._connections.read_uow() as tx:
                _require_pending(tx, rotation_id)
            verified = True
            with self._connections.maintenance_uow() as tx:
                _write_hold(tx, rotation_id, "检查点备份、封存或边界提交未完成")
                self._commit(tx)
        except StoreIntegrityError:
            self._connections.isolate("write_hold 未决证据或持久化结果不可信")
            raise
        except (StorageUnavailable, OSError, sqlite3.Error) as exc:
            if not verified:
                self._connections.isolate("无法证明 SQL 未决号且 write_hold 持久化失败")
                raise StoreIntegrityError("检查点阻断证据不足，运行根已隔离") from exc
            # 已有同一 SQL 未决号；确定未提交时内存 hold 与未决号共同兜底。
