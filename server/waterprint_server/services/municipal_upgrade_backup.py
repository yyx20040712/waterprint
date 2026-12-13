"""municipal 升级前一致备份：Connection.backup 复制、隔离重开与逐项对拍。

输入:  运行根 Path（waterprint.db 所在；调用方持根独占锁）、升级前账本
       版本 source_version、迁移器注入的只读核对函数 verify（db_path ->
       已核版本；迁移器与备份器不互调——设计 §2.2，核对函数作参数传入）
输出:  backup_before_upgrade(root, source_version=, verify=) -> Path（受控
       backup-pre-upgrade-v<旧版>.db）；StoreFormatError（错根/同根但旧/
       半件/链接/不完整/不可还原——保留现场拒升，绝不把不合格副本当合格
       备份自动覆盖）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP2-B4 设计 §3.2.2——镜像测试 server/tests/wp2/test_event_migration.py
# ::test_upgrade_backup_identity）：
# 【新建】独占临时库（O_EXCL 建空文件）→ sqlite3 Connection.backup() 一致
#   复制（不用文件拷贝 .db）→ 副本连接净关闭合并 WAL → checkpoint
#  (TRUNCATE) 核零未合入帧 → fsync 副本文件与根目录 → os.link 不可覆盖
#   发布（目标已存在即失败）→ 撤临时件。升级副本不等同 §6 轮转备份——
#   不承载归档段覆盖承诺。
# 【既有副本】同名副本先逐项核对（lstat 拒链接、SQLite 头、verify 版本、
#   根身份、原账本、W、表集合、全部受保护记录）：错根/同根但旧/半件/
#   不完整或不可还原＝保留现场拒升；合格者复用（不重写、不改名）。
# 【对拍】源库与副本各开只读连接：逐表显式列序、主键序、fetchmany 批次
#   流式对拍（BLOB 先比长度再比字节——含回执 response_bytes 与 events
#   信封）；blob_refs 逐引用核原 CAS 对象实际长度与 hash_evidence_bytes
#   摘要（原 CAS 只增不改，副本不复制 CAS）。本件不改源库（源连接只读
#   语义使用 backup API 快照），发布目标只许全新路径。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import os
import secrets
import sqlite3
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Final

from waterprint.contracts.canonical_json import hash_evidence_bytes

from waterprint_server.services.municipal_blob import _fsync_directory
from waterprint_server.services.municipal_runtime import StoreFormatError

__all__ = ["backup_before_upgrade"]

_DB_NAME: Final[str] = "waterprint.db"
_SQLITE_HEADER: Final[bytes] = b"SQLite format 3\x00"
_BACKUP_NAME: Final[str] = "backup-pre-upgrade-v{version}.db"
_TEMP_PATTERN: Final[str] = ".backup-building-{token}.db"
_BATCH_ROWS: Final[int] = 10  # 流式对拍批行数（内存有界；非容量承诺）
_CAS_DIGEST_HEX: Final[int] = 64  # SHA-256 小写 hex 长度（L0 HashHex 文法）
# 受保护记录对拍面：表名 ->（显式列序, 主键序）——静态清单，不测运行期表。
_TABLE_COLUMNS: Final[dict[str, tuple[tuple[str, ...], str]]] = {
    "schema_version": (
        ("version", "name", "sql_sha256", "applied_at", "min_reader", "min_writer"), "version",
    ),
    "store_meta": (("id", "format", "root_id"), "id"),
    "event_clock": (("id", "high"), "id"),
    "insert_clock": (("id", "generation"), "id"),
    "actor_acl_epoch": (("actor_id", "generation"), "actor_id"),
    "projects": (
        ("project_id", "owner_id", "label_zh", "created_at", "updated_at", "born_ord"),
        "project_id",
    ),
    "project_access": (("actor_id", "project_id", "can_write"), "actor_id, project_id"),
    "aggregates": (
        ("aggregate_id", "project_id", "kind", "label_zh", "created_at", "updated_at",
         "born_ord", "head_version_id", "head_revision"),
        "aggregate_id",
    ),
    "versions": (
        ("version_id", "project_id", "kind", "aggregate_id", "revision", "prior_id",
         "blob_digest", "byte_length", "edit_digest", "domain_hash", "token", "actor_id",
         "created_at", "winning_request_id", "boundary_signature",
         "source_design_version_id", "geometry_fingerprint"),
        "version_id",
    ),
    "blob_refs": (("digest", "byte_length"), "digest"),
    "boundary_catalog": (("project_id", "signature", "interface_digest", "created_at"),
                         "project_id, signature"),
    "receipts": (
        ("actor_id", "operation_id", "project_scope", "idempotency_key",
         "request_fingerprint", "original_request_id", "original_status",
         "stored_result_ref", "media_type", "response_bytes", "response_headers",
         "receipt_id"),
        "actor_id, operation_id, project_scope, idempotency_key",
    ),
    "events": (("seq", "project_id", "envelope_bytes"), "seq"),
    "outbox": (("seq", "delivered_at"), "seq"),
}


def _read_connection(path: Path) -> sqlite3.Connection:
    """只读隔离连接（mode=ro；副本须为已合并 WAL 的封闭库）。"""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _table_set(conn: sqlite3.Connection) -> set[str]:
    """命名表集合（剔 SQLite 内部表）。"""
    return {
        str(row[0])
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        if not str(row[0]).startswith("sqlite_")
    }


def _rows_equal(
    source_row: tuple[object, ...], backup_row: tuple[object, ...], context: str
) -> None:
    """单行对拍（BLOB 先比长度再比字节——长度分隔；其余逐列相等）。"""
    if len(source_row) != len(backup_row):
        raise StoreFormatError(f"{context} 列数漂移——拒升（设计 §3.2.2）")
    for index, (left, right) in enumerate(zip(source_row, backup_row, strict=True)):
        if isinstance(left, bytes) and isinstance(right, bytes):
            if len(left) != len(right) or left != right:  # 长度分隔：先长度后内容
                raise StoreFormatError(
                    f"{context} 第 {index} 列字节不一致——拒升（长度分隔对拍失配）"
                )
        elif left != right:
            raise StoreFormatError(
                f"{context} 第 {index} 列不一致——拒升（设计 §3.2.2）"
            )


def _compare_table(source: sqlite3.Connection, backup: sqlite3.Connection, table: str) -> None:
    """逐表显式列序＋主键序＋批次流式对拍（行数不等即拒）。"""
    columns, order = _TABLE_COLUMNS[table]
    statement = f"SELECT {', '.join(columns)} FROM {table} ORDER BY {order}"
    left, right = source.execute(statement), backup.execute(statement)
    index = 0
    while True:
        source_batch = left.fetchmany(_BATCH_ROWS)
        backup_batch = right.fetchmany(_BATCH_ROWS)
        if len(source_batch) != len(backup_batch):
            raise StoreFormatError(f"{table} 行数不一致——拒升（设计 §3.2.2）")
        if not source_batch:
            return
        for source_row, backup_row in zip(source_batch, backup_batch, strict=True):
            _rows_equal(tuple(source_row), tuple(backup_row), f"{table}[{index}]")
            index += 1


def _verify_cas_references(root: Path, backup: sqlite3.Connection) -> None:
    """blob_refs 逐引用核原 CAS 对象实际长度与摘要（原 CAS 只增不改）。

    v1 原态无 blob_refs 表（按版本闭集缺表是合法旧态）——跳过引用核对。
    """
    if "blob_refs" not in _table_set(backup):
        return
    rows = backup.execute("SELECT digest, byte_length FROM blob_refs").fetchall()
    for raw_digest, raw_length in rows:
        digest, byte_length = str(raw_digest), int(raw_length)
        if len(digest) != _CAS_DIGEST_HEX or digest != digest.lower():
            raise StoreFormatError(f"blob_refs 摘要文法不符：{digest[:6]}…——拒升")
        target = root / "blobs" / "sha256" / digest[:2] / digest
        try:
            payload = target.read_bytes()
        except OSError as exc:
            raise StoreFormatError(f"CAS 引用对象不可读（{digest[:6]}…）——拒升：{exc}") from exc
        if len(payload) != byte_length:
            raise StoreFormatError(
                f"CAS 引用对象长度不符（{digest[:6]}… 声明 {byte_length}"
                f" 实际 {len(payload)}）——拒升"
            )
        if hash_evidence_bytes(payload) != digest:
            raise StoreFormatError(f"CAS 引用对象摘要不符（{digest[:6]}…）——拒升")


def _compare_with_source(root: Path, backup: Path) -> None:
    """副本与源库全量身份/内容对拍（错根/内容漂移/同根但旧在此收口）。"""
    source = _read_connection(root / _DB_NAME)
    copy = _read_connection(backup)
    try:
        if _table_set(source) != _table_set(copy):
            raise StoreFormatError("备份表集合与源库不一致——拒升（设计 §3.2.2）")
        if not set(_TABLE_COLUMNS) >= _table_set(source):
            raise StoreFormatError("源库含未登记对拍面的表——拒升（设计 §3.2.2）")
        for table in sorted(_table_set(source)):
            _compare_table(source, copy, table)
        _verify_cas_references(root, copy)
    finally:
        source.close()
        copy.close()


def _verify_existing(
    root: Path, backup: Path, source_version: int, verify: Callable[[Path], int]
) -> None:
    """既存同名副本逐项核对（链接/半件/错根/同根但旧/不可还原＝拒升）。"""
    info = os.lstat(backup)
    if stat.S_ISLNK(info.st_mode):
        raise StoreFormatError("既存同名备份是符号链接——保留现场拒升（设计 §3.2.2）")
    if not backup.is_file() or backup.stat().st_size == 0:
        raise StoreFormatError("既存同名备份为半件/空文件——保留现场拒升（设计 §3.2.2）")
    with backup.open("rb") as handle:
        if handle.read(len(_SQLITE_HEADER)) != _SQLITE_HEADER:
            raise StoreFormatError("既存同名备份非 SQLite 文件——保留现场拒升（设计 §3.2.2）")
    verified = verify(backup)
    if verified != source_version:
        raise StoreFormatError(
            f"既存同名备份版本 {verified} 与升级前账本 {source_version}"
            " 不符（同根但旧/未来）——拒升"
        )
    _compare_with_source(root, backup)


def _copy_consistently(root: Path, backup: Path) -> None:
    """独占临时库一致复制→合并 WAL→fsync→不可覆盖发布（全新路径）。"""
    token = secrets.token_hex(8)
    temp = root / _TEMP_PATTERN.format(token=token)
    handle = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(handle)
    try:
        source = sqlite3.connect(root / _DB_NAME)
        sink = sqlite3.connect(temp)
        try:
            source.backup(sink)  # 一致复制（不用文件拷贝 .db——设计 §3.2.2）
        finally:
            sink.close()  # 净关闭合并副本 WAL
            source.close()
        checkpoint = sqlite3.connect(temp, isolation_level=None)
        try:
            status = checkpoint.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        finally:
            checkpoint.close()
        if status is None or status[0] != 0:
            raise StoreFormatError("副本 WAL 合并未净——中止发布（设计 §3.2.2）")
        file_handle = os.open(temp, os.O_RDONLY)
        try:
            os.fsync(file_handle)
        finally:
            os.close(file_handle)
        _fsync_directory(root)
        try:
            os.link(temp, backup)  # 不可覆盖发布（目标已存在即失败）
        except OSError as exc:
            raise StoreFormatError(f"备份发布失败（不可覆盖语义）：{exc}") from exc
    finally:
        if temp.exists():
            temp.unlink()
        _fsync_directory(root)


def backup_before_upgrade(
    root: Path, *, source_version: int, verify: Callable[[Path], int]
) -> Path:
    """升级前一致备份：新建（Connection.backup）或核对复用既存同名副本。"""
    backup = root / _BACKUP_NAME.format(version=source_version)
    if backup.exists():
        _verify_existing(root, backup, source_version, verify)  # 合格复用；错根/过期保留现场拒升
        return backup
    _copy_consistently(root, backup)
    verified = verify(backup)  # 隔离重开核对（完整性/FK/账本/user_version）
    if verified != source_version:
        raise StoreFormatError(
            f"新建备份版本 {verified} 与升级前账本 {source_version} 不符——拒升"
        )
    _compare_with_source(root, backup)
    return backup
