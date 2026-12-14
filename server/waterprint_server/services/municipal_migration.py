"""municipal 存储迁移：固定清单、账本核对、升级前备份与事务建库。

输入:  运行根 Path（waterprint.db 所在；空根或已有库）；随包静态 SQL
       （services/municipal_migrations/001_root.sql、002_versions.sql、
       003_event_checkpoint.sql）
输出:  migrate_store(root, target) -> int（就绪版本；已就绪=原版本无操作）；
       StoreFormatError（非 SQLite/未知表冒充/缺账/已应用字节摘要变动/
       未来版/非连续链/降级/身份不明非空根/已有 CAS 或归档缺库/表闭集
       不符——设计 §3.1.2/§3.2.1）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §3.1＋WP2-B4 设计 §3.2——镜像测试 server/tests/
# wp2/test_storage.py、test_storage_cuts.py 与 test_event_migration.py）
# 【固定清单】恰三阶段（1=001_root 身份/账本/根级基础表；2=002_versions 业
#   务表/外键/索引；3=003_event_checkpoint 检查点/热事件摘要/归档段索引），
#   静态读取并记原字节 SHA-256，启动按当前包字节复核；迁移号只从本清单
#   逐项枚举（一般代码不写顶版数字）。
# 【根状态机】空根→独占初始化中（init 标记 O_EXCL）→已知版本→升级中→
#   ready。空根在同卷临时库逐版本建完整新版（BEGIN IMMEDIATE→逐条语句/
#   种子→自检→账本+user_version 同事务→COMMIT；禁 executescript），
#   checkpoint(TRUNCATE) 后 os.link 不可覆盖发布、fsync 根、撤标记；崩溃
#   只按同一标记核实后完成或隔离。无 DB 而有 CAS、归档或未知现场不建新库。
# 【已有库】先只读全清单核对：该账本版本的表闭集（v2 不许混入 v3 半表）、
#   必要索引/外键（随包字节 SHA 锁定＋foreign_key_check）、根身份、迁移
#   SHA 与 user_version；未来/降级/缺表/错 SHA 一律拒启。v3 另做开根全量
#   核对（检查点单行、三边界关系、热区三表双向缺项/多项、ACK 前缀、逐条
#   交叉摘要、段链——EventRepository.verify_open_state）。
# 【升级】v1→v2、v2→v3 分步：每步先由备份器（municipal_upgrade_backup，
#   本件只注入 verify——两件互不 import）一致备份并核旧态，再对该步
#   BEGIN IMMEDIATE 逐条静态 SQL＋顶版数据步（v2 全局 1..W 逐条验信封后
#   一次性补摘要、种 C=0/tip=NULL/D=真实连续 ACK 末号——B3 正常为 0）；
#   同步 PRAGMA user_version 与健康核验，任一失败回滚本步，重开只见旧版
#   或完整新版。已有 v3 普通开根不重跑/不重种。
# 【账本】user_version 值=静态清单整数（PRAGMA 不收绑定参数），只随账本
#   同一事务写；顶版行 min_reader/min_writer=本次迁移号，旧两行原值不改。
# 【WAL】沿用独立修复：合入已提交帧（checkpoint(TRUNCATE)）确认零未合入
#   后才清侧车；忙或未净＝保守拒启，绝不手删菜单外非空侧车。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import os
import sqlite3
import stat
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from waterprint.contracts.canonical_json import hash_evidence_bytes

from waterprint_server.services.municipal_blob import _fsync_directory
from waterprint_server.services.municipal_event_archive import ArchiveStore
from waterprint_server.services.municipal_event_store import (
    EventRepository,
    _format_integer,
    seed_event_evidence,
)

# StoreFormatError 为再导出（真源在 runtime——迁移器/备份器共同异常面，__all__ 承载）；
# StoreIntegrityError 供 v3 开根核对转译。
from waterprint_server.services.municipal_runtime import StoreFormatError, StoreIntegrityError
from waterprint_server.services.municipal_upgrade_backup import backup_before_upgrade

__all__ = ["StoreFormatError", "migrate_store"]

_MIGRATION_DIR: Final[Path] = Path(__file__).resolve().parent / "municipal_migrations"
_MIGRATIONS: Final[tuple[tuple[int, str], ...]] = tuple(enumerate(
    ("001_root.sql", "002_versions.sql", "003_event_checkpoint.sql"), start=1,
))
_DB_NAME: Final[str] = "waterprint.db"
_STORE_FORMAT: Final[str] = "municipal-store/1"
_INIT_MARKER: Final[str] = "init-in-progress.json"
_LOCK_NAME: Final[str] = "ownership.lock"
_LAYOUT_DIRS: Final[tuple[str, ...]] = ("blobs", "staging", "tmp")
_ARCHIVE_DIR: Final[str] = "event-archive"  # §6.1 归档布局（缺 DB 即拒——§3.2.1）
_MIN_READER: Final[int] = 1  # 旧两行保持的历史账本值（顶版行=迁移号，见 _min_reader_writer）
_MIN_WRITER: Final[int] = 1
_SQLITE_HEADER: Final[bytes] = b"SQLite format 3\x00"
_ROOT_ID_HEX: Final[int] = len(uuid.UUID(int=0).hex)  # 根身份用 UUID.hex，不是带连字符的 L0 Id
# 按静态清单逐版本枚举的表闭集（未知表出现即拒；v2 混入 v3 表=半表拒）。
_V1_TABLES: Final[frozenset[str]] = frozenset(
    {"schema_version", "store_meta", "event_clock", "insert_clock", "actor_acl_epoch"}
)
_V2_TABLES: Final[frozenset[str]] = _V1_TABLES | frozenset(
    {
        "projects", "project_access", "aggregates", "versions", "blob_refs",
        "boundary_catalog", "receipts", "events", "outbox",
    }
)
_V3_TABLES: Final[frozenset[str]] = _V2_TABLES | frozenset(
    {"event_evidence", "event_segments", "event_checkpoint"}
)
_EXPECTED_TABLES: Final[dict[int, frozenset[str]]] = {
    version: tables
    for (version, _), tables in zip(_MIGRATIONS, (_V1_TABLES, _V2_TABLES, _V3_TABLES), strict=True)
}
_ALL_KNOWN_TABLES: Final[frozenset[str]] = _EXPECTED_TABLES[_MIGRATIONS[-1][0]]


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
        (_format_integer(row[0], "schema_version.version"), str(row[1]), str(row[2]))
        for row in conn.execute(
            "SELECT version, name, sql_sha256 FROM schema_version ORDER BY version"
        ).fetchall()
    ]


def _table_names(conn: sqlite3.Connection) -> set[str]:
    """命名表集合（sqlite_master；未知表冒充与逐版本闭集核对面）。"""
    return {
        str(row[0])
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }


def _verify_ledger_chain(conn: sqlite3.Connection) -> list[int]:
    """账本链核对（连续、不越随包清单、逐版原字节 SHA、user_version 同步）。"""
    ledger = _ledger_versions(conn)
    versions = [row[0] for row in ledger]
    if not versions or versions != list(range(1, len(versions) + 1)):
        raise StoreFormatError("迁移账本缺失或非连续链——不写（设计 §3.1.2）")
    if versions[-1] > _MIGRATIONS[-1][0]:
        raise StoreFormatError("未来版本（高于随包清单）——拒启不降级（设计 §3.1.2）")
    # 只将随包且与账本一致的静态 SQL 交给 SQLite，不执行现场库中的 DDL。
    # 按该版还原索引定义，既核列顺序也核部分索引的 WHERE 条件。
    index_sql = "SELECT name, sql FROM sqlite_master WHERE type='index' AND sql IS NOT NULL"
    with closing(sqlite3.connect(":memory:")) as reference:
        for version, name, sha in ledger:
            expected_name, expected_sha, statements = _load_sql(version)
            if name != expected_name or sha != expected_sha:
                raise StoreFormatError(f"已应用迁移 {version} 名称/字节摘要与随包不符——拒")
            for statement in statements:
                reference.execute(statement)
        required = set(reference.execute(index_sql))
    if not required.issubset(conn.execute(index_sql)):
        raise StoreFormatError("账本版本所需索引缺失或定义与随包迁移不符——拒")
    user_version = _format_integer(
        conn.execute("PRAGMA user_version").fetchone()[0], "user_version"
    )
    if user_version != versions[-1]:
        raise StoreFormatError(f"user_version 与账本 {versions[-1]} 不全等（设计 §3.1.3）")
    return versions


def _verify_version_state(conn: sqlite3.Connection, versions: list[int]) -> None:
    """按该账本版本核对根身份与表闭集（v2 混入 v3 半表即拒）；v3 另做开根全量核对。"""
    meta = conn.execute("SELECT id, format, root_id FROM store_meta").fetchall()
    if (
        len(meta) != 1
        or _format_integer(meta[0][0], "store_meta.id") != 0
        or str(meta[0][1]) != _STORE_FORMAT
    ):
        raise StoreFormatError("store_meta 格式标识缺失或不符——拒（设计 §3.1.2）")
    root_id = str(meta[0][2])
    if len(root_id) != _ROOT_ID_HEX or not set(root_id) <= set("0123456789abcdef"):
        raise StoreFormatError("store_meta 根身份非 UUIDv4 hex 形态——拒（设计 §3.1.2）")
    tables = _table_names(conn)
    expected_tables = _EXPECTED_TABLES[versions[-1]]
    if tables != expected_tables:
        missing = "、".join(sorted(expected_tables - tables)) or "—"
        extra = "、".join(sorted(tables - expected_tables)) or "—"
        raise StoreFormatError(
            f"账本版本 {versions[-1]} 表闭集不符（缺 {missing}；多/早于该版 {extra}）"
            "——拒（设计 §3.2.1）"
        )
    if versions[-1] == _MIGRATIONS[-1][0]:  # v3 开根全量核对（§3.1 核对面）
        try:
            EventRepository.verify_open_state(conn)
        except StoreIntegrityError as exc:
            raise StoreFormatError(f"v3 开根核对未通过——拒启（设计 §3.1）：{exc}") from exc


def _verify_open_connection(conn: sqlite3.Connection, *, require_latest: bool = False) -> int:
    """复用已有库 SQL 开根核验；备份验证器可要求顶版且不自行处理 WAL。"""
    unknown = sorted(_table_names(conn) - _ALL_KNOWN_TABLES)
    if unknown:
        raise StoreFormatError(f"未知表冒充存储根：{'、'.join(unknown)}")
    versions = _verify_ledger_chain(conn)
    _verify_version_state(conn, versions)
    if require_latest and versions[-1] != _MIGRATIONS[-1][0]:
        raise StoreFormatError(f"备份账本版本 {versions[-1]} 非当前格式——拒绝作为轮转证据")
    return versions[-1]


def _check_existing(db_path: Path) -> int:
    """已有库只读核对（§3.1.2/§3.2.1 全清单；通过返回当前账本版本）。"""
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
        version = _verify_open_connection(conn)
        if version == _MIGRATIONS[-1][0]:
            try:
                ArchiveStore(db_path.parent).verify_chain(conn)
            except StoreIntegrityError as exc:
                raise StoreFormatError(f"v3 已承诺段核验未通过——拒启（设计 §6.4）：{exc}") from exc
        return version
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
        handle = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, stat.S_IRUSR | stat.S_IWUSR)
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
        status = _format_integer(
            checkpoint.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0],
            "wal_checkpoint.busy",
        )
        if status != 0:
            raise StoreFormatError("checkpoint 未完成——中止发布（设计 §3.1.2）")
    finally:
        checkpoint.close()


def _unlink_building(root: Path, temp_name: str) -> None:
    """清理同卷临时库及其 WAL 残件（发布前/收口各一次）。"""
    for stale in root.glob(f"{temp_name}*"):
        stale.unlink()


def _min_reader_writer(version: int) -> tuple[int, int]:
    """账本最小读写版（§3.2.3：顶版行=本次迁移号；旧两行保持原值不改）。"""
    if version == _MIGRATIONS[-1][0]:
        return version, version
    return _MIN_READER, _MIN_WRITER


def _apply_version(conn: sqlite3.Connection, version: int, root_id: str | None) -> None:
    """单版本一步：BEGIN IMMEDIATE → 逐条语句 → 种子/数据步 → 账本 → 自检 → COMMIT。"""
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
        if version == _MIGRATIONS[-1][0]:  # 顶版数据步：v2 摘要补种＋检查点 ACK 末号（§3.2.3）
            seed_event_evidence(conn)
        reader, writer = _min_reader_writer(version)
        conn.execute(
            "INSERT INTO schema_version (version, name, sql_sha256, applied_at,"
            " min_reader, min_writer) VALUES (?, ?, ?, ?, ?, ?)",
            (version, name, sha, datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
             reader, writer),
        )
        conn.execute(f"PRAGMA user_version = {version}")
        _verify_health(conn)
        stepped = True
    finally:
        if not stepped:  # 步内失败出口：回滚后原异常传播（COMMIT 在 try 外，语义不变）
            conn.execute("ROLLBACK")
    conn.execute("COMMIT")


def _build_fresh(root: Path, target: int) -> str:
    """空根初始化协议（§3.1.2/§3.2.1）：临时库逐版本建→checkpoint→不可覆盖发布→收口。"""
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
                _apply_version(conn, version, root_id if version == _MIGRATIONS[0][0] else None)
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


def _backup_and_upgrade(root: Path, current: int, target: int) -> None:
    """分步升级（§3.2.2/§3.2.3）：每步先一致备份再迁移，逐步核对收敛。"""
    version = current
    while version < target:
        backup_before_upgrade(root, source_version=version, verify=_check_existing)
        conn = _connect(root / _DB_NAME, read_only=False)
        try:
            _apply_version(conn, version + 1, None)
            _fsync_directory(root)
        finally:
            conn.close()
        version = _check_existing(root / _DB_NAME)  # 逐步复核（=前一版+1；不符即拒）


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


def _reject_occupied_root(root: Path) -> None:
    """无库现场守卫（§3.1.2/§3.2.1）：CAS、归档或身份不明条目存在即拒建新库。"""
    if any((root / "blobs").rglob("*")):
        raise StoreFormatError("已有 CAS 对象却 DB 缺失——拒启（设计 §3.1.2）")
    if (root / _ARCHIVE_DIR).is_dir():
        raise StoreFormatError("已有归档现场却 DB 缺失——不建新库（设计 §3.2.1）")
    for entry in sorted(root.iterdir()):  # 无库无标记：只许空布局目录
        if entry.name in _LAYOUT_DIRS and any(entry.iterdir()):
            raise StoreFormatError(f"布局目录 {entry.name} 非空且无库无标记")
        if entry.name not in _LAYOUT_DIRS and entry.name != _LOCK_NAME:
            raise StoreFormatError(f"运行根含身份不明条目 {entry.name} 且无 DB")


def _recover_published_marker(root: Path, db_path: Path, marker: Path) -> None:
    """崩溃收口：同一标记核实已发布身份一致才认账，撤标记收口。"""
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
        if not marker.exists():
            _reject_occupied_root(root)
        _build_fresh(root, goal)
        return goal
    if marker.exists():  # 崩溃收口：同一标记核实已发布身份一致才认账
        _recover_published_marker(root, db_path, marker)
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
