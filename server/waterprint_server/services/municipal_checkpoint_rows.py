"""municipal 检查点轻量行证据：时间资格、流式供行与最终逐号复比。

输入:  同一读/写事务、候选序号闭区间、UTC 截止时刻与轻量 RowEvidence
输出:  连续合格证据元组；供封存的逐条 (EventRow, ACK) 流；最终事务逐号核验
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B4 设计 §6.3；镜像 test_checkpoint.py）
# RowEvidence 只保留 seq/scope_key/原信封 SHA-256/ACK，不保留信封模型或原字节。
# 每次读取仍经 verify_event_row 全量核验；occurred_at 与 ACK 均按 L0 UTC 文本
# 解析，二者严格早于截止时刻才合格，恰好临界或首个不合格即停止连续前缀。
# 供封存与最终事务复核都不累计大信封；同号作用域、摘要、ACK 或时间不符即
# StoreIntegrityError，不能以 JOIN 缺行、后续合格行或轻量证据本身代替原行。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from waterprint_server.services.municipal_event_archive import SealedSegment
from waterprint_server.services.municipal_event_backup import BackupCoverage
from waterprint_server.services.municipal_event_store import (
    EventBounds,
    EventRow,
    _read_bounds,
    verify_event_row,
)
from waterprint_server.services.municipal_runtime import StorageUnavailable, StoreIntegrityError

if TYPE_CHECKING:
    from collections.abc import Generator

    from waterprint_server.services.municipal_uow import StoreConnections, UnitOfWork

__all__ = ["RowEvidence", "eligible_rows", "verify_final_rows"]


class _SourceIntegrityError(StoreIntegrityError):
    """源热区行不可信；与新段物理封存/半段失败严格分流。"""


@dataclass(frozen=True)
class RowEvidence:
    """一条已核事件的轻量裁剪证据；原字节只在本行作用域内短暂存在。"""

    seq: int
    scope_key: str
    envelope_sha256: str
    delivered_at: str


def _utc_text(value: str, *, field: str) -> datetime:
    """L0 Timestamp 的固定 UTC 文本形；拒绝 naive、本地日历和其他偏移。"""
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)
    except (ValueError, TypeError) as exc:
        raise StoreIntegrityError(f"事件 {field} 不是可核验 UTC 时间") from exc
    return parsed


def _eligible(row: EventRow, delivered_at: str, cutoff: datetime) -> bool:
    occurred = _utc_text(row.envelope.occurred_at, field="occurred_at")
    delivered = _utc_text(delivered_at, field="delivered_at")
    return occurred < cutoff and delivered < cutoff


def _evidence(row: EventRow, delivered_at: str, cutoff: datetime) -> RowEvidence | None:
    if not _eligible(row, delivered_at, cutoff):
        return None
    return RowEvidence(row.seq, row.scope_key, row.envelope_sha256, delivered_at)


def _ack(tx: UnitOfWork, seq: int) -> str | None:
    row = tx.execute("SELECT delivered_at FROM outbox WHERE seq = ?", (seq,)).fetchone()
    return None if row is None or row[0] is None else str(row[0])


def eligible_rows(
    tx: UnitOfWork, *, archived_through: int, upper_through: int, cutoff: datetime
) -> tuple[RowEvidence, ...]:
    """从 C+1 逐号核到上限；首个未 ACK/时间不合格号之前形成连续证据前缀。"""
    result: list[RowEvidence] = []
    for seq in range(archived_through + 1, upper_through + 1):
        delivered_at = _ack(tx, seq)
        if delivered_at is None:
            break
        row = verify_event_row(tx.connection, seq)
        item = _evidence(row, delivered_at, cutoff)
        if item is None:
            break
        result.append(item)
    return tuple(result)


def _check(row: EventRow, item: RowEvidence, cutoff: datetime) -> None:
    if (
        row.seq != item.seq
        or row.scope_key != item.scope_key
        or row.envelope_sha256 != item.envelope_sha256
        or not _eligible(row, item.delivered_at, cutoff)
    ):
        raise StoreIntegrityError(f"事件 {item.seq} 与轻量封存证据或时间窗不符")


def _iter_source_rows(
    connections: StoreConnections, evidence: tuple[RowEvidence, ...], cutoff: datetime
) -> Generator[tuple[EventRow, str], None, None]:
    """生成器自身持有读事务；close/异常出口释放连接，不包裹后续文件发布。"""
    with connections.read_uow() as tx:
        for item in evidence:
            try:
                row = verify_event_row(tx.connection, item.seq)
                _check(row, item, cutoff)
            except StoreIntegrityError as exc:
                raise _SourceIntegrityError(f"源热区事件 {item.seq} 不可信") from exc
            yield row, item.delivered_at


def verify_final_rows(
    tx: UnitOfWork, evidence: tuple[RowEvidence, ...], cutoff: datetime
) -> None:
    """最终写事务逐号重读原行，复核作用域/摘要/ACK/时间，绝不扩展既定 E。"""
    for item in evidence:
        if _ack(tx, item.seq) != item.delivered_at:
            raise StoreIntegrityError(f"事件 {item.seq} 最终 ACK 与原封存不符")
        row = verify_event_row(tx.connection, item.seq)
        _check(row, item, cutoff)


@dataclass(frozen=True)
class _FinalRotation:
    """最终事务所需的轻量边界束；不含信封模型或归档原字节。"""

    segment: SealedSegment
    evidence: tuple[RowEvidence, ...]
    original: EventBounds
    current: EventBounds
    rotation_id: str
    cutoff: datetime
    hot_seq: int
    root_id: str


def _check_final_identity(tx: UnitOfWork, final: _FinalRotation) -> None:
    segment, original, current = final.segment, final.original, final.current
    root = tx.execute("SELECT root_id FROM store_meta WHERE id = 0").fetchone()
    if (
        root is None or str(root[0]) != final.root_id
        or current.archived_through != original.archived_through
        or current.tip_id != original.tip_id
        or current.rotation_id != final.rotation_id
        or current.delivered_through < segment.last_seq
        or current.watermark - segment.last_seq < final.hot_seq
        or segment.first_seq != original.archived_through + 1
        or segment.previous_id != original.tip_id
        or segment.last_seq != original.archived_through + len(final.evidence)
        or segment.count != len(final.evidence)
    ):
        raise StoreIntegrityError("最终事务 root/rotation/C/tip/D/W 或段身份不符")


def _insert_segment(tx: UnitOfWork, segment: SealedSegment) -> None:
    cursor = tx.execute(
        "INSERT INTO event_segments (segment_id, first_seq, last_seq, count,"
        " format_version, previous_id, ordered_sha256, data_sha256, backup_id,"
        " backup_manifest_sha256) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            segment.segment_id, segment.first_seq, segment.last_seq, segment.count,
            segment.format_version, segment.previous_id, segment.ordered_sha256,
            segment.data_sha256, segment.backup_id, segment.backup_manifest_sha256,
        ),
    )
    if cursor.rowcount != 1:
        raise StoreIntegrityError("段索引条件插入未恰一行")


def _verify_new_boundary(tx: UnitOfWork, watermark: int, archived: int) -> None:
    for table in ("events", "event_evidence", "outbox"):
        row = tx.execute(f"SELECT count(*), min(seq), max(seq) FROM {table}").fetchone()
        if tuple(row) != (watermark - archived, archived + 1, watermark):
            raise StoreIntegrityError(f"裁剪后 {table} 相邻边界或连续性不符")
    if tx.execute("PRAGMA foreign_key_check").fetchall():
        raise StoreIntegrityError("裁剪后外键复核失败")


def _apply_final_segment(tx: UnitOfWork, final: _FinalRotation) -> None:
    """同事务逐号复核后插段、推进 C、裁三表并重核边界；COMMIT 归调用方。"""
    _check_final_identity(tx, final)
    verify_final_rows(tx, final.evidence, final.cutoff)
    _insert_segment(tx, final.segment)
    segment, original = final.segment, final.original
    cursor = tx.execute(
        "UPDATE event_checkpoint SET archived_through = ?, tip_id = ?,"
        " rotation_id = NULL, write_hold = NULL WHERE id = 0"
        " AND archived_through = ? AND rotation_id = ? AND tip_id IS ?",
        (
            segment.last_seq, segment.segment_id, original.archived_through,
            final.rotation_id, original.tip_id,
        ),
    )
    if cursor.rowcount != 1:
        raise StoreIntegrityError("检查点条件推进未恰更新一行")
    amount = segment.last_seq - original.archived_through
    for table in ("outbox", "event_evidence", "events"):
        condition = " AND delivered_at IS NOT NULL" if table == "outbox" else ""
        cursor = tx.execute(
            f"DELETE FROM {table} WHERE seq BETWEEN ? AND ?{condition}",
            (original.archived_through + 1, segment.last_seq),
        )
        if cursor.rowcount != amount:
            raise StoreIntegrityError(f"{table} 原子裁剪行数不符")
    _verify_new_boundary(tx, final.current.watermark, segment.last_seq)


def _check_coverage(
    coverage: BackupCoverage, expected: tuple[str | None, str | None, int]
) -> None:
    """备份 ID、清单摘要和 Db 必须满足已绑定目标；ID 本身不按字符集解释。"""
    backup_id, manifest_sha256, through = expected
    if (
        coverage.backup_id != backup_id
        or coverage.backup_manifest_sha256 != manifest_sha256
        or coverage.delivered_through < through
    ):
        raise StorageUnavailable("备份身份、摘要或连续覆盖与原绑定不符")


def _abandon_rotation(tx: UnitOfWork, *, archived_through: int, rotation_id: str) -> None:
    """健康轮转无损延期只清本尝试；原 C 与未决号必须仍未变化。"""
    cursor = tx.execute(
        "UPDATE event_checkpoint SET rotation_id = NULL WHERE id = 0"
        " AND archived_through = ? AND rotation_id = ?",
        (archived_through, rotation_id),
    )
    if cursor.rowcount != 1:
        raise StoreIntegrityError("无损延期时未决尝试状态已变化")


def _bind_rotation(
    tx: UnitOfWork, *, original: EventBounds, current: EventBounds,
    rotation_id: str, previous_rotation_id: str,
) -> None:
    """备份首验后绑定精确目标；只能更新本次登记的未决号，不推进 C。"""
    if (
        current.rotation_id != previous_rotation_id
        or current.archived_through != original.archived_through
    ):
        raise StorageUnavailable("绑定精确目标时未决尝试已变化")
    cursor = tx.execute(
        "UPDATE event_checkpoint SET rotation_id = ? WHERE id = 0"
        " AND archived_through = ? AND rotation_id = ?",
        (rotation_id, original.archived_through, previous_rotation_id),
    )
    if cursor.rowcount != 1:
        raise StorageUnavailable("精确目标与备份绑定失败")


def _register_rotation(
    tx: UnitOfWork, *, original: EventBounds, current: EventBounds,
    rotation_id: str, preserve_hold: bool,
) -> None:
    """备份验证前登记唯一尝试号；C/tip 不变，持久条件必须全部符合。"""
    if (
        current.archived_through != original.archived_through
        or current.tip_id != original.tip_id
        or current.rotation_id is not None
        or (current.write_hold is not None and not preserve_hold)
    ):
        raise StorageUnavailable("登记时检查点已被其他维护尝试改变")
    cursor = tx.execute(
        "UPDATE event_checkpoint SET rotation_id = ? WHERE id = 0"
        " AND archived_through = ? AND rotation_id IS NULL",
        (rotation_id, original.archived_through),
    )
    if cursor.rowcount != 1:
        raise StorageUnavailable("轮转尝试号条件登记失败")


def _require_pending(tx: UnitOfWork, rotation_id: str) -> None:
    """hold 兜底必须以同一 SQL 未决号为前提，不能只信进程内字符串。"""
    if _read_bounds(tx.connection).rotation_id != rotation_id:
        raise StoreIntegrityError("SQL 缺少与故障操作相同的 rotation_id")


def _write_hold(tx: UnitOfWork, rotation_id: str, reason: str) -> None:
    """同事务再核未决号并持久阻断原因；条件更新必须恰一行。"""
    _require_pending(tx, rotation_id)
    cursor = tx.execute(
        "UPDATE event_checkpoint SET write_hold = ? WHERE id = 0 AND rotation_id = ?",
        (reason, rotation_id),
    )
    if cursor.rowcount != 1:
        raise StoreIntegrityError("write_hold 条件更新未恰一行")
