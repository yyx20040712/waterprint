"""municipal 独立备份覆盖核验：可信副本、连续 ACK、原事件/版本/CAS/回执对拍。

输入:  活动运行根、受协调者保护的独立备份根、本次拟核验序号上限
输出:  BackupCoverage（备份 ID、清单摘要、备份连续确认位置 Db）；备份不可信
       或迁移错误→StorageUnavailable，活动根自身损坏→StoreIntegrityError
"""

# WP2-B4 §6.2：备份不是可信布尔值；清单、路径和文件字节由
# municipal_backup_manifest 核验。活动库使用普通 mode=ro＋显式快照；封闭副本
# 使用 mode=ro&immutable=1，避免新建侧车。两库均复用迁移 SQL 开根核验与
# ArchiveStore 已承诺段核验。C/tip 必须一致，备份 W 可较旧；目标逐号核 ACK、
# 原信封/作用域，关联版本存在时核其原请求、winning_request_id、CAS 和完整回执，
# 不存在时不从事件虚构版本。

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, NoReturn

from waterprint.contracts.event_payloads_domain import (
    CaseVersionCreated,
    DesignRevisionCreated,
    SiteLayoutRevisionCreated,
)

from waterprint_server.services.municipal_backup_manifest import (
    _SCHEMA_COLUMNS,
    BackupManifest,
    _hash_file,
    _integrity,
    _prepare_roots,
    _safe_path,
    _unavailable,
    _valid_digest,
    _verify_manifest_files,
    read_backup_manifest,
)
from waterprint_server.services.municipal_event_archive import ArchiveStore
from waterprint_server.services.municipal_event_store import (
    EventBounds,
    EventRow,
    _read_bounds,
    verify_event_row,
)
from waterprint_server.services.municipal_migration import _verify_health, _verify_open_connection
from waterprint_server.services.municipal_runtime import StoreFormatError, StoreIntegrityError

__all__ = ["BackupCoverage", "verify_backup_coverage"]

_VERSION_COLUMNS: Final[tuple[str, ...]] = (
    "version_id", "project_id", "kind", "aggregate_id", "revision", "prior_id", "blob_digest",
    "byte_length", "edit_digest", "domain_hash", "token", "actor_id", "created_at",
    "winning_request_id", "boundary_signature", "source_design_version_id", "geometry_fingerprint",
)
_RECEIPT_COLUMNS: Final[tuple[str, ...]] = (
    "actor_id", "operation_id", "project_scope", "idempotency_key", "request_fingerprint",
    "original_request_id", "original_status", "stored_result_ref", "media_type", "response_bytes",
    "response_headers", "receipt_id",
)
_SEGMENT_COLUMNS: Final[tuple[str, ...]] = (
    "segment_id", "first_seq", "last_seq", "count", "format_version", "previous_id",
    "ordered_sha256", "data_sha256", "backup_id", "backup_manifest_sha256",
)
_SUBSET_TABLES: Final[dict[str, tuple[tuple[str, ...], tuple[str, ...]]]] = {
    "store_meta": (("id", "format", "root_id"), ("id",)),
    "schema_version": (_SCHEMA_COLUMNS, ("version",)),
    "event_segments": (_SEGMENT_COLUMNS, ("segment_id",)),
    "blob_refs": (("digest", "byte_length"), ("digest",)),
    "versions": (_VERSION_COLUMNS, ("version_id",)),
    "receipts": (
        _RECEIPT_COLUMNS, ("actor_id", "operation_id", "project_scope", "idempotency_key"),
    ),
}
_SEGMENT_FILES: Final[tuple[str, ...]] = (
    "events.ndjson", "index.ndjson", "manifest.json", "SEALED",
)


@dataclass(frozen=True)
class BackupCoverage:
    """本次真实备份证据及该副本可证明的连续已确认位置 Db。"""

    backup_id: str
    backup_manifest_sha256: str
    delivered_through: int


@dataclass(frozen=True)
class _Association:
    version_id: str
    project_id: str
    kind: str
    aggregate_id: str
    revision: int
    prior_id: str | None
    domain_hash: str
    actor_id: str
    request_id: str


def _fail(active: bool, reason: str) -> NoReturn:
    if active:
        _integrity(reason)
    _unavailable(reason)


def _connect(path: Path, *, immutable: bool, active: bool) -> sqlite3.Connection:
    options = "mode=ro&immutable=1" if immutable else "mode=ro"
    try:
        conn = sqlite3.connect(f"{path.as_uri()}?{options}", uri=True, isolation_level=None)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA query_only = ON")
        return conn
    except sqlite3.DatabaseError as exc:
        if active:
            _integrity("活动 DB 无法只读打开", exc)
        _unavailable("备份 DB 无法只读打开", exc)


def _check_database(root: Path, conn: sqlite3.Connection, *, active: bool) -> EventBounds:
    try:
        if active:
            conn.execute("BEGIN")
        _verify_health(conn)
        _verify_open_connection(conn, require_latest=True)
        bounds = _read_bounds(conn)
        ArchiveStore(root).verify_chain(conn)
        return bounds
    except StoreIntegrityError as exc:
        if active:
            raise
        _unavailable("备份 DB 开根或已承诺段核验失败", exc)
    except (StoreFormatError, sqlite3.DatabaseError, OSError) as exc:
        if active:
            _integrity("活动 DB 开根或已承诺段核验失败", exc)
        _unavailable("备份 DB 开根或已承诺段核验失败", exc)


def _verify_manifest_state(
    manifest: BackupManifest, backup: sqlite3.Connection, current: EventBounds, copied: EventBounds
) -> None:
    actual_ledger = tuple(
        tuple(row) for row in backup.execute(
            f"SELECT {', '.join(_SCHEMA_COLUMNS)} FROM schema_version ORDER BY version"
        ).fetchall()
    )
    if manifest.ledger != actual_ledger:
        _unavailable("清单账本与备份 DB 完整行不符")
    observed = (
        manifest.archived_through, manifest.delivered_through, manifest.watermark, manifest.tip_id,
    )
    expected = (copied.archived_through, copied.delivered_through, copied.watermark, copied.tip_id)
    root_row = backup.execute("SELECT root_id FROM store_meta WHERE id = 0").fetchone()
    if observed != expected or root_row is None or manifest.root_id != str(root_row[0]):
        _unavailable("清单根身份或 C/D/W/tip 与备份 DB 不符")
    if (copied.archived_through, copied.tip_id) != (current.archived_through, current.tip_id):
        _unavailable("备份 C/tip 与当前根不一致")
    if copied.watermark > current.watermark:
        _unavailable("备份 W 晚于当前根")


def _expected_files(conn: sqlite3.Connection, manifest: BackupManifest) -> set[str]:
    expected = {"waterprint.db"}
    for digest, byte_length in conn.execute("SELECT digest, byte_length FROM blob_refs"):
        if not _valid_digest(digest) or type(byte_length) is not int:
            _unavailable("备份 CAS 引用摘要或 byte_length 物理类型不符")
        relative = f"blobs/sha256/{digest[:2]}/{digest}"
        evidence = manifest.files.get(relative)
        if evidence is None or evidence != (byte_length, digest):
            _unavailable(f"备份 CAS 清单长度/摘要与 SQL 引用不符：{relative}")
        expected.add(relative)
    for (segment_id,) in conn.execute("SELECT segment_id FROM event_segments"):
        if not _valid_digest(segment_id):
            _unavailable("备份段 ID 文法不符")
        for name in _SEGMENT_FILES:
            expected.add(f"event-archive/segments/{segment_id}/{name}")
    return expected


def _compare_subsets(backup: sqlite3.Connection, active: sqlite3.Connection) -> None:
    for table, (columns, keys) in _SUBSET_TABLES.items():
        selected = ", ".join(columns)
        order = ", ".join(keys)
        where = " AND ".join(f"{key} = ?" for key in keys)
        indexes = tuple(columns.index(key) for key in keys)
        for row in backup.execute(f"SELECT {selected} FROM {table} ORDER BY {order}"):
            identity = tuple(row[index] for index in indexes)
            original = active.execute(
                f"SELECT {selected} FROM {table} WHERE {where}", identity,
            ).fetchone()
            if original is None or tuple(original) != tuple(row):
                _unavailable(f"备份 {table} 全字段身份与活动库不符：{identity}")


def _verify_active_cas(root: Path, conn: sqlite3.Connection) -> None:
    for digest, byte_length in conn.execute(
        "SELECT digest, byte_length FROM blob_refs ORDER BY digest"
    ):
        if not _valid_digest(digest) or type(byte_length) is not int:
            _integrity("活动 CAS 引用摘要或 byte_length 物理类型不符")
        relative = f"blobs/sha256/{digest[:2]}/{digest}"
        path = _safe_path(root, relative, active=True)
        size, actual = _hash_file(path, active=True)
        if (size, actual) != (byte_length, digest):
            _integrity(f"活动 CAS 对象长度或摘要损坏：{digest}")


def _verify_heads(conn: sqlite3.Connection, *, active: bool) -> None:
    """各自核头五项和连续最高版本；绝不把旧备份头与已推进活动头相比。"""
    aggregates = conn.execute(
        "SELECT aggregate_id, project_id, kind, head_version_id, head_revision"
        " FROM aggregates ORDER BY aggregate_id"
    )
    for aggregate_id, project_id, kind, head_id, head_revision in aggregates:
        identity = (project_id, kind, aggregate_id)
        versions = conn.execute(
            "SELECT revision FROM versions WHERE project_id = ? AND kind = ?"
            " AND aggregate_id = ? ORDER BY revision",
            identity,
        )
        expected_revision = 1
        for (revision,) in versions:
            if type(revision) is not int or revision != expected_revision:
                _fail(active, f"聚合 {aggregate_id} 版本号非整数或连续 1..N")
            expected_revision += 1
        highest = expected_revision - 1
        if head_id is None:
            if head_revision is not None or highest != 0:
                _fail(active, f"聚合 {aggregate_id} 空头须无版本且 head_revision 同为空")
            continue
        if type(head_id) is not str or type(head_revision) is not int or head_revision != highest:
            _fail(active, f"聚合 {aggregate_id} 头非空且必须等于连续版本链最高版")
        head = conn.execute(
            "SELECT project_id, kind, aggregate_id, revision FROM versions WHERE version_id = ?",
            (head_id,),
        ).fetchone()
        if head is None or tuple(head) != (*identity, head_revision):
            _fail(active, f"聚合 {aggregate_id} 头 ID 与版本四元组不符")


def _compare_hot_events(
    backup: sqlite3.Connection, active: sqlite3.Connection, bounds: EventBounds
) -> None:
    statement = (
        "SELECT e.seq, e.project_id, e.envelope_bytes, v.envelope_sha256, v.scope_key,"
        " o.delivered_at FROM events e JOIN event_evidence v ON v.seq = e.seq"
        " JOIN outbox o ON o.seq = e.seq WHERE e.seq = ?"
    )
    for seq in range(bounds.archived_through + 1, bounds.watermark + 1):
        copied = backup.execute(statement, (seq,)).fetchone()
        current = active.execute(statement, (seq,)).fetchone()
        if copied is None or current is None:
            _unavailable(f"备份热事件 {seq} 三表身份不完整")
        if tuple(copied[:-1]) != tuple(current[:-1]):
            _unavailable(f"备份热事件 {seq} 原信封/作用域与活动库不符")
        if seq <= bounds.delivered_through and copied[-1] != current[-1]:
            _unavailable(f"备份热事件 {seq} ACK 与活动库不符")


def _association(event: EventRow) -> _Association | None:
    payload = event.envelope.payload
    if isinstance(payload, DesignRevisionCreated):
        return _Association(
            payload.design_revision_id, payload.project_id, "ProcessDesign",
            payload.process_design_id, payload.revision, payload.base_revision_id,
            payload.process_hash, payload.actor_id, payload.request_id,
        )
    if isinstance(payload, CaseVersionCreated):
        return _Association(
            payload.case_version_id, payload.project_id, "Case", payload.case_id,
            payload.revision, payload.base_version_id, payload.case_hash,
            payload.actor_id, payload.request_id,
        )
    if isinstance(payload, SiteLayoutRevisionCreated):
        return _Association(
            payload.layout_revision_id, payload.project_id, "SiteLayout", payload.site_layout_id,
            payload.revision, payload.base_revision_id, payload.layout_hash,
            payload.actor_id, payload.request_id,
        )
    return None


def _unique_request_receipt(conn: sqlite3.Connection, request_id: str) -> tuple[Any, ...] | None:
    cursor = conn.execute(
        f"SELECT {', '.join(_RECEIPT_COLUMNS)} FROM receipts WHERE original_request_id = ?",
        (request_id,),
    )
    row = cursor.fetchone()
    if row is None or cursor.fetchone() is not None:
        return None
    return tuple(row)


def _verify_source_association(
    conn: sqlite3.Connection, event: EventRow, *, active: bool
) -> tuple[Any, ...] | None:
    """单库自证事件关联；无对应版本的手排事件不虚构版本或回执。"""
    association = _association(event)
    if association is None:
        return None
    row = conn.execute(
        f"SELECT {', '.join(_VERSION_COLUMNS)} FROM versions WHERE version_id = ?",
        (association.version_id,),
    ).fetchone()
    if row is None:
        return None
    version = dict(zip(_VERSION_COLUMNS, row, strict=True))
    expected = (
        ("project_id", association.project_id), ("kind", association.kind),
        ("aggregate_id", association.aggregate_id), ("revision", association.revision),
        ("prior_id", association.prior_id), ("domain_hash", association.domain_hash),
        ("actor_id", association.actor_id), ("winning_request_id", association.request_id),
    )
    if any(version[column] != value for column, value in expected):
        _fail(active, f"事件 {event.seq} 关联版本与原请求/prior_id 字段不符")
    byte_length = version["byte_length"]
    blob = conn.execute(
        "SELECT byte_length FROM blob_refs WHERE digest = ?", (version["blob_digest"],),
    ).fetchone()
    if (
        type(byte_length) is not int or blob is None
        or type(blob[0]) is not int or blob[0] != byte_length
    ):
        _fail(active, f"事件 {event.seq} 关联版本/CAS 长度或物理类型不符")
    receipt_row = _unique_request_receipt(conn, association.request_id)
    if receipt_row is None:
        _fail(active, f"事件 {event.seq} 原请求没有唯一完整四元组回执")
    receipt = dict(zip(_RECEIPT_COLUMNS, receipt_row, strict=True))
    if type(receipt["response_bytes"]) is not bytes or type(receipt["response_headers"]) is not str:
        _fail(active, f"事件 {event.seq} 回执原字节/头的物理类型不符")
    if (
        receipt["actor_id"] != association.actor_id
        or receipt["project_scope"] != association.project_id
        or receipt["stored_result_ref"] != association.version_id
    ):
        _fail(active, f"事件 {event.seq} 四元组回执与关联版本不符")
    return tuple(row)


def _verify_association(
    backup: sqlite3.Connection, active: sqlite3.Connection, event: EventRow
) -> None:
    """活动已单独自证后，再核旧副本的关联版本和原回执全字段身份。"""
    association = _association(event)
    if association is None:
        return
    row = _verify_source_association(backup, event, active=False)
    original = active.execute(
        f"SELECT {', '.join(_VERSION_COLUMNS)} FROM versions WHERE version_id = ?",
        (association.version_id,),
    ).fetchone()
    if row is None:
        if original is not None:
            _unavailable(f"事件 {event.seq} 的活动关联版本在备份中缺失")
        return
    if original is None or tuple(original) != row:
        _unavailable(f"事件 {event.seq} 备份/活动关联版本全字段不符")
    receipt_row = _unique_request_receipt(backup, association.request_id)
    active_receipt = _unique_request_receipt(active, association.request_id)
    if receipt_row is None or active_receipt is None:
        _unavailable(f"事件 {event.seq} 原请求在备份/活动库中没有唯一完整回执")
    if active_receipt != receipt_row:
        _unavailable(f"事件 {event.seq} 备份/活动回执全字段或原字节不符")


def verify_backup_coverage(root: Path, backup: Path, through: int) -> BackupCoverage:
    """同步验证独立备份，并证明 ``C+1..min(through,Db)`` 的逐号覆盖。"""
    if isinstance(through, bool) or not isinstance(through, int) or through < 0:
        _unavailable("拟核验序号上限非法")
    root, backup = _prepare_roots(root, backup)
    manifest = read_backup_manifest(backup)
    _verify_manifest_files(backup, root, manifest)
    active = _connect(root / "waterprint.db", immutable=False, active=True)
    copied: sqlite3.Connection | None = None
    try:
        current = _check_database(root, active, active=True)
        _verify_heads(active, active=True)
        _verify_active_cas(root, active)
        copied = _connect(backup / "waterprint.db", immutable=True, active=False)
        bounds = _check_database(backup, copied, active=False)
        _verify_heads(copied, active=False)
        _verify_manifest_state(manifest, copied, current, bounds)
        if set(manifest.files) != _expected_files(copied, manifest):
            _unavailable("清单文件闭集与备份 DB 的 CAS/已承诺段引用不符")
        target = min(through, bounds.delivered_through)
        for seq in range(current.archived_through + 1, target + 1):
            active_event = verify_event_row(active, seq)
            _verify_source_association(active, active_event, active=True)
        _compare_subsets(copied, active)
        _compare_hot_events(copied, active, bounds)
        for seq in range(bounds.archived_through + 1, target + 1):
            event = verify_event_row(copied, seq)
            _verify_association(copied, active, event)
        active.execute("ROLLBACK")
        return BackupCoverage(
            backup_id=manifest.backup_id,
            backup_manifest_sha256=manifest.manifest_sha256,
            delivered_through=bounds.delivered_through,
        )
    finally:
        if copied is not None:
            copied.close()
        active.close()
