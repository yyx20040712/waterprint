"""municipal 存储迁移：固定清单、账本核对、升级前备份与事务建库。

输入:  运行根 Path（waterprint.db 所在；空根或已有库）；随包静态 SQL
       （services/municipal_migrations/001_root.sql、002_versions.sql）
输出:  migrate_store(root, target) -> int（就绪版本；已就绪=原版本无操作）；
       StoreFormatError（非 SQLite/未知表冒充/缺账/已应用字节摘要变动/
       未来版/非连续链/降级/身份不明非空根/已有 CAS 缺库——设计 §3.1.2）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §3.1——镜像测试 server/tests/wp2/test_storage.py）
# 【固定清单】恰两阶段（1=001_root 身份/账本/根级基础表；2=002_versions 业
#   务表/外键/索引），静态读取并记原字节 SHA-256，启动按当前包字节复核。
# 【根状态机】空根→独占初始化中（init 标记 O_EXCL）→已知版本→升级中→
#   ready。空根在同卷临时库逐版本建完整新版（BEGIN IMMEDIATE→逐条语句/种
#   子→自检→账本+user_version 同事务→COMMIT；禁 executescript），
#   checkpoint(TRUNCATE) 后 os.link 不可覆盖发布、fsync 根、撤标记；崩溃
#   只按同一标记核实后完成或隔离。已有库先只读全清单核对；升级前
#   Connection.backup() 一致库并隔离重开核旧态。user_version 值=静态清单
#   整数（PRAGMA 不收绑定参数），只随账本同一事务写。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from waterprint.contracts.canonical_json import hash_evidence_bytes

from waterprint_server.services.municipal_blob import _fsync_directory

__all__ = ["StoreFormatError", "migrate_store"]


class StoreFormatError(Exception):
    """存储格式不容（非 SQLite/账本矛盾/未来版/降级——拒写拒启或隔离）。"""

_MIGRATION_DIR: Final[Path] = Path(__file__).resolve().parent / "municipal_migrations"
_MIGRATIONS: Final[tuple[tuple[int, str], ...]] = ((1, "001_root.sql"), (2, "002_versions.sql"))
_DB_NAME: Final[str] = "waterprint.db"
_STORE_FORMAT: Final[str] = "municipal-store/1"
_INIT_MARKER: Final[str] = "init-in-progress.json"
_LOCK_NAME: Final[str] = "ownership.lock"
_LAYOUT_DIRS: Final[tuple[str, ...]] = ("blobs", "staging", "tmp")
_MIN_READER: Final[int] = 1  # schema 代号（§3.1.3 兼容下界；非工程数值）
_MIN_WRITER: Final[int] = 1
_SQLITE_HEADER: Final[bytes] = b"SQLite format 3\x00"
# 受控表名闭集（静态清单产出；未知表出现即拒——§3.1.2 未知表冒充新库）。
_KNOWN_TABLES: Final[frozenset[str]] = frozenset(
    {
        "schema_version", "store_meta", "event_clock", "insert_clock", "actor_acl_epoch",
        "projects", "project_access", "aggregates", "versions", "blob_refs",
        "boundary_catalog", "receipts", "events", "outbox",
    }
)


def _load_sql(version: int) -> tuple[str, str, tuple[str, ...]]:
    """静态读取迁移文件并按 complete_statement 拆条（名单/字节摘要/语句）。"""
    name = dict(_MIGRATIONS)[version]
    raw = (_MIGRATION_DIR / name).read_bytes()
    statements: list[str] = []
    buffer = ""
    for line in raw.decode("utf-8").splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            statements.append(buffer)
            buffer = ""
    return name, hash_evidence_bytes(raw), tuple(statements)


def _connect(path: Path, *, read_only: bool) -> sqlite3.Connection:
    """连接（isolation_level=None 显式 SQL；读检查面 URI 只读打开）。"""
    if read_only:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, isolation_level=None)
    else:
        conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA synchronous = FULL")
    return conn


def _verify_health(conn: sqlite3.Connection) -> None:
    """integrity_check/foreign_key_check（任一非净即 StoreFormatError）。"""
    if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise StoreFormatError("integrity_check 未通过——已有库不写（设计 §3.1.2）")
    if conn.execute("PRAGMA foreign_key_check").fetchall():
        raise StoreFormatError("foreign_key_check 未通过——已有库不写（设计 §3.1.2）")


def _ledger_versions(conn: sqlite3.Connection) -> list[tuple[int, str, str]]:
    """账本行（version/name/sql_sha256，按 version 升序）。"""
    return [
        (int(row[0]), str(row[1]), str(row[2]))
        for row in conn.execute(
            "SELECT version, name, sql_sha256 FROM schema_version ORDER BY version"
        ).fetchall()
    ]


def _check_existing(db_path: Path) -> int:
    """已有库只读核对（§3.1.2 全清单）；通过返回当前账本版本。"""
    if not db_path.is_file() or db_path.stat().st_size == 0:
        raise StoreFormatError("已存在坏/空 DB 文件——不当新项目初始化（设计 §3.1.2）")
    with db_path.open("rb") as handle:
        if handle.read(len(_SQLITE_HEADER)) != _SQLITE_HEADER:
            raise StoreFormatError("非 SQLite 文件冒充存储根——拒启（设计 §3.1.2）")
    try:
        conn = _connect(db_path, read_only=True)
    except sqlite3.DatabaseError as exc:  # 物理损坏面（连接/PRAGMA 即崩）
        raise StoreFormatError(f"已有库不可读——拒启（设计 §3.1.2）：{exc}") from exc
    try:
        _verify_health(conn)
    except sqlite3.DatabaseError as exc:
        raise StoreFormatError(f"已有库不可读（损坏面拒启）：{exc}") from exc
    try:
        tables = {
            str(row[0])
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        unknown = sorted(tables - _KNOWN_TABLES)
        if unknown:
            raise StoreFormatError(f"未知表冒充存储根：{'、'.join(unknown)}")
        ledger = _ledger_versions(conn)
        versions = [row[0] for row in ledger]
        if not versions or versions != list(range(1, len(versions) + 1)):
            raise StoreFormatError("迁移账本缺失或非连续链——不写（设计 §3.1.2）")
        if versions[-1] > _MIGRATIONS[-1][0]:
            raise StoreFormatError("未来版本（高于随包清单）——拒启不降级（设计 §3.1.2）")
        for version, name, sha in ledger:
            expected_name, expected_sha, _ = _load_sql(version)
            if (name, sha) != (expected_name, expected_sha):
                raise StoreFormatError(f"已应用迁移 {version} 名称/字节摘要与随包不符——拒")
        if int(conn.execute("PRAGMA user_version").fetchone()[0]) != versions[-1]:
            raise StoreFormatError(f"user_version 与账本 {versions[-1]} 不全等（设计 §3.1.3）")
        meta = conn.execute("SELECT format FROM store_meta").fetchall()
        if len(meta) != 1 or str(meta[0][0]) != _STORE_FORMAT:
            raise StoreFormatError("store_meta 格式标识缺失或不符——拒（设计 §3.1.2）")
        return versions[-1]
    finally:
        conn.close()


def _read_or_claim_marker(root: Path) -> tuple[str, str]:
    """读初始化标记（崩溃恢复核实面）；无标记则 O_EXCL 独占新立并 fsync 根。"""
    marker = root / _INIT_MARKER
    if marker.exists():
        try:
            payload = json.loads(marker.read_text(encoding="utf-8"))
            return str(payload["root_id"]), str(payload["temp"])
        except (OSError, ValueError, KeyError) as exc:
            raise StoreFormatError(f"初始化标记不可核验——隔离（设计 §3.1.2）：{exc}") from exc
    root_id = uuid.uuid4().hex
    temp = f".building-{root_id}.db"
    payload = json.dumps({"root_id": root_id, "temp": temp}, sort_keys=True)
    try:
        handle = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as writer:
            writer.write(payload)
            writer.flush()
            os.fsync(writer.fileno())
    except OSError as exc:
        raise StoreFormatError(f"初始化标记独占失败：{exc}") from exc
    _fsync_directory(root)
    return root_id, temp


def _checkpoint_building(temp: Path) -> None:
    """发布前 checkpoint(TRUNCATE)（无未合入 WAL 承诺——设计 §3.1.2）。"""
    checkpoint = _connect(temp, read_only=False)
    try:
        if int(checkpoint.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]) != 0:
            raise StoreFormatError("checkpoint 未完成——中止发布（设计 §3.1.2）")
    finally:
        checkpoint.close()


def _unlink_building(root: Path, temp_name: str) -> None:
    """清理同卷临时库及其 WAL 残件（发布前/收口各一次）。"""
    for stale in root.glob(f"{temp_name}*"):
        stale.unlink()


def _apply_version(conn: sqlite3.Connection, version: int, root_id: str | None) -> None:
    """单版本一步：BEGIN IMMEDIATE → 逐条语句 → 种子/账本 → user_version → 自检 → COMMIT。"""
    name, sha, statements = _load_sql(version)
    conn.execute("BEGIN IMMEDIATE")
    stepped = False
    try:
        for statement in statements:
            conn.execute(statement)
        if root_id is not None:  # 仅 001：根身份与计数器种子行（绑定参数）
            conn.execute(
                "INSERT INTO store_meta (id, format, root_id) VALUES (0, ?, ?)",
                (_STORE_FORMAT, root_id),
            )
            conn.execute("INSERT INTO event_clock (id, high) VALUES (0, 0)")
            conn.execute("INSERT INTO insert_clock (id, generation) VALUES (0, 0)")
        conn.execute(
            "INSERT INTO schema_version (version, name, sql_sha256, applied_at,"
            " min_reader, min_writer) VALUES (?, ?, ?, ?, ?, ?)",
            (version, name, sha, datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
             _MIN_READER, _MIN_WRITER),
        )
        conn.execute(f"PRAGMA user_version = {version}")
        _verify_health(conn)
        stepped = True
    finally:
        if not stepped:  # 步内失败出口：回滚后原异常传播（COMMIT 在 try 外，语义不变）
            conn.execute("ROLLBACK")
    conn.execute("COMMIT")


def _build_fresh(root: Path, target: int) -> str:
    """空根初始化协议（§3.1.2）：临时库逐版本建→checkpoint→不可覆盖发布→收口。"""
    root_id, temp_name = _read_or_claim_marker(root)
    temp = root / temp_name
    _unlink_building(root, temp_name)
    conn = _connect(temp, read_only=False)
    try:
        mode = conn.execute("PRAGMA journal_mode = WAL").fetchone()[0]
        if str(mode).lower() != "wal":
            raise StoreFormatError("journal_mode=WAL 核实失败——初始化中止（设计 §3.1.4）")
        for version, _ in _MIGRATIONS:
            if version <= target:
                _apply_version(conn, version, root_id if version == 1 else None)
    finally:
        conn.close()
    _checkpoint_building(temp)
    published = root / _DB_NAME
    try:
        os.link(temp, published)  # 同卷不可覆盖发布（目标已存在即失败）
    except OSError as exc:
        raise StoreFormatError(f"发布失败（不可覆盖语义）：{exc}") from exc
    _fsync_directory(root)
    verify = _connect(published, read_only=True)
    try:
        identity = verify.execute("SELECT root_id FROM store_meta").fetchone()
        if identity is None or _ledger_versions(verify)[-1][0] != target:
            raise StoreFormatError("已发布库账本/身份不符——隔离（设计 §3.1.2）")
        if str(identity[0]) != root_id:
            raise StoreFormatError("已发布库根身份与标记不符——隔离（设计 §3.1.2）")
    finally:
        verify.close()
    _unlink_building(root, temp_name)
    _tidy_sidecars(root)  # ro 核验连接会新建空侧车——清理（norms 就绪无残留）
    _fsync_directory(root)
    (root / _INIT_MARKER).unlink()
    _fsync_directory(root)
    return root_id


def _backup_and_upgrade(root: Path, current: int, target: int) -> Path:
    """升级前备份（Connection.backup 一致库）+ 隔离重开核旧态 + 逐版本升级。"""
    backup = root / f"backup-pre-upgrade-v{current}.db"
    if not backup.exists():
        source = sqlite3.connect(root / _DB_NAME)
        sink = sqlite3.connect(backup)
        try:
            source.backup(sink)
        finally:
            sink.close()
            source.close()
    _check_existing(backup)  # 新建或复用前均隔离重开核旧态（设计 §3.1.3）
    conn = _connect(root / _DB_NAME, read_only=False)
    try:
        for version, _ in _MIGRATIONS:
            if current < version <= target:
                _apply_version(conn, version, None)
        _fsync_directory(root)
    finally:
        conn.close()
    return backup


def _tidy_sidecars(root: Path) -> None:
    """合入 WAL 已提交帧后清理侧车（norms 就绪清单无残留；不做有损删除）。

    崩溃残留的 -wal 含已确认提交帧，只读核对不会合入；必须先经读写连接
    checkpoint 确认零未合入帧（busy=0），再清理文件。合入失败或 checkpoint
    未净＝保守拒启（StoreFormatError），保持旧边界不动。
    """
    if not any((root / f"{_DB_NAME}{suffix}").exists() for suffix in ("-wal", "-shm")):
        return
    conn = _connect(root / _DB_NAME, read_only=False)
    try:
        status = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    except sqlite3.DatabaseError as exc:
        raise StoreFormatError(f"WAL 合入失败——保守拒启：{exc}") from exc
    finally:
        conn.close()
    if status is None or status[0] != 0:
        detail = "未知" if status is None else f"busy={status[0]}"
        raise StoreFormatError(f"WAL checkpoint 未净（{detail}）——保守拒启")
    removed = False
    for suffix in ("-wal", "-shm"):
        sidecar = root / f"{_DB_NAME}{suffix}"
        if sidecar.exists():  # 净关闭通常已自删；此处兜底就绪清单不变量
            sidecar.unlink()
            removed = True
    if removed:
        _fsync_directory(root)


def migrate_store(root: Path, *, target: int | None = None) -> int:
    """就绪化运行根（空根初始化或受控升级；已就绪=无操作）→ 返回就绪版本。

    只取调用方（runtime）核验后的根；调用方持有根独占锁。target=None=升到
    随包清单最高版；target 低于当前版本=降级拒。
    """
    if not root.is_dir():
        raise StoreFormatError(f"运行根不存在或非目录：{root}")
    goal = _MIGRATIONS[-1][0] if target is None else target
    db_path = root / _DB_NAME
    marker = root / _INIT_MARKER
    if not db_path.exists():
        if any((root / "blobs").rglob("*")):
            raise StoreFormatError("已有 CAS 对象却 DB 缺失——拒启（设计 §3.1.2）")
        if not marker.exists():
            for entry in sorted(root.iterdir()):  # 无库无标记：只许空布局目录
                if entry.name in _LAYOUT_DIRS and any(entry.iterdir()):
                    raise StoreFormatError(f"布局目录 {entry.name} 非空且无库无标记")
                if entry.name not in _LAYOUT_DIRS and entry.name != _LOCK_NAME:
                    raise StoreFormatError(f"运行根含身份不明条目 {entry.name} 且无 DB")
        _build_fresh(root, goal)
        return goal
    if marker.exists():  # 崩溃收口：同一标记核实已发布身份一致才认账
        claimed_id, _ = _read_or_claim_marker(root)
        conn = _connect(db_path, read_only=True)
        try:
            identity = conn.execute("SELECT root_id FROM store_meta").fetchone()
        finally:
            conn.close()
        if identity is None or str(identity[0]) != claimed_id:
            raise StoreFormatError("初始化标记与已发布库身份矛盾——隔离（设计 §3.1.2）")
        marker.unlink()
        _fsync_directory(root)
    current = _check_existing(db_path)
    if current > goal:
        raise StoreFormatError(f"降级请求（当前 {current} > 目标 {goal}）——拒（设计 §3.1.2）")
    if current == goal:
        _tidy_sidecars(root)
        return current
    _backup_and_upgrade(root, current, goal)
    final = _check_existing(db_path)  # 升级后全清单复验（就绪面）
    _tidy_sidecars(root)
    return final
