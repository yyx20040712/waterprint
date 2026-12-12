"""municipal 存储镜像测试：路径配置/迁移账本/同卷 CAS/真 WAL（W1 15 nodeid）。

输入:  waterprint_server.settings 与 municipal 工厂、services/municipal_*（存储
       件）、净化隔离 CWD/HOME/XDG/WATERPRINT_* 的 tmp 根、受控子进程（IPC
       屏障确认＋SIGKILL——测试树注入，无生产 failpoint、无随机 sleep）
输出:  断言结果——期望唯一登记处=docs/norms/municipal-storage.md SETTINGS 与
       SQL/CAS 生效段（独立 SELECT/独立文件读取/hashlib 对照，不调生产判定
       或产品常量反算）；W2+ 六 nodeid（业务实发）不在本件
"""

# ══════════════════════════════════════════════════════════════════
# 规格：norms SETTINGS 组（四路径 nodeid）＋ SQL/CAS 组（迁移/CAS/WAL）；
# 夹具仅本件私有（设计 §6.1：不加 conftest/helper 新件）。F1 屏障=子进程内
# patch os.write/os.fsync/os.link/sqlite3.connect 发「已到」信号后阻塞等
# SIGKILL；屏障未到达=失败（变异「去掉 fsync/link」的红证形态）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import contextlib
import hashlib
import os
import select
import shutil
import sqlite3
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from waterprint.contracts.event_envelope import EventAggregate, EventType
from waterprint.contracts.event_payloads_domain import DesignRevisionCreated

from waterprint_server.municipal import MunicipalAssemblyError, create_app
from waterprint_server.services.municipal_blob import BlobStore
from waterprint_server.services.municipal_events import EventWriter, committed_watermark
from waterprint_server.services.municipal_migration import StoreFormatError, migrate_store
from waterprint_server.services.municipal_runtime import StorageUnavailable, StoreIntegrityError
from waterprint_server.services.municipal_uow import StoreConnections
from waterprint_server.settings import Settings

_SERVER_ROOT = Path(__file__).resolve().parents[2]
_REPO_ROOT = _SERVER_ROOT.parent
_ASSUMPTIONS_SRC = _REPO_ROOT / "data" / "assumptions" / "municipal-storage.toml"
# norms SQL/CAS 手排账本值（原字节 SHA-256，外部 sha256sum 同值）。
_SHA001 = "274622ec8ffef8a3ba884d135e97dfad75ef62ab485cf0ace8dcc0d4ffef5ec2"
_SHA002 = "01a57a30a9564abd8b171fbe25d56d38f95be9fcd41ab1691211549999eb7c8a"
# 手排表闭集（恰 14；norms SQL/CAS）。
_KNOWN_TABLES = frozenset({
    "schema_version", "store_meta", "event_clock", "insert_clock", "actor_acl_epoch",
    "projects", "project_access", "aggregates", "versions", "blob_refs",
    "boundary_catalog", "receipts", "events", "outbox",
})
_PAYLOAD = b"f1-cas-payload-W1-barrier-bytes"

_DRIVER = r'''
import hashlib, os, sqlite3, sys
from pathlib import Path
sys.path.insert(0, sys.argv[5])
scenario, barrier, root = sys.argv[1], sys.argv[2], Path(sys.argv[3])
payload = bytes.fromhex(sys.argv[4])
def reached():  # IPC「已到」信号＋阻塞等 SIGKILL（无随机 sleep）
    print("REACHED " + barrier, flush=True)
    sys.stdin.buffer.read(1)
from waterprint_server.services.municipal_migration import migrate_store
root.mkdir(parents=True, exist_ok=True)
if scenario == "cas":
    from waterprint_server.services.municipal_blob import BlobStore
    migrate_store(root)
    prefix = hashlib.sha256(payload).hexdigest()[:2]
    (root / "blobs" / "sha256" / prefix).mkdir(parents=True, exist_ok=True)
    (root / "staging").mkdir(exist_ok=True)
    real_write, real_fsync, real_link, calls = os.write, os.fsync, os.link, 0
    if barrier == "partial":
        def write(fd, data):
            real_write(fd, data[: len(data) // 2])
            reached()
        os.write = write
    else:
        cut_at = {"before-file-fsync": 1, "before-dir-fsync": 3, "after-dir-fsync": 3}.get(barrier)
        def fsync(fd):
            global calls
            calls += 1
            if cut_at == calls and barrier != "after-dir-fsync":
                reached()
            out = real_fsync(fd)
            if cut_at == calls and barrier == "after-dir-fsync":
                reached()
            return out
        os.fsync = fsync
        if barrier == "after-publish":
            def link(src, dst, **kwargs):
                real_link(src, dst, **kwargs)
                reached()
            os.link = link
    BlobStore(root).publish(payload)
    print("UNREACHED", flush=True)
else:
    migrate_store(root, target=1)
    needle = "CREATE TABLE project_access" if barrier == "ddl" else "PRAGMA user_version = 2"
    original_connect = sqlite3.connect
    def traced(*args, **kwargs):
        conn = original_connect(*args, **kwargs)
        conn.set_trace_callback(lambda sql: reached() if needle in sql else None)
        return conn
    sqlite3.connect = traced
    migrate_store(root)
    print("UNREACHED", flush=True)
'''


def _purge_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """norms SETTINGS 隔离面：CWD/XDG/WATERPRINT_* 归零（私 tmp）。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    for name in ("MUNICIPAL_STORE_ROOT", "MUNICIPAL_STATE_DIR", "DATA_DIR"):
        monkeypatch.delenv(f"WATERPRINT_{name}", raising=False)


def _settings(tmp_path: Path, **overrides: object) -> Settings:
    """隔离面 Settings（数据面替身＝仓内唯一真源假设文件拷贝；旧三基点指 tmp）。"""
    assumptions = tmp_path / "pkg" / "assumptions"
    assumptions.mkdir(parents=True, exist_ok=True)
    shutil.copy(_ASSUMPTIONS_SRC, assumptions / "municipal-storage.toml")
    base: dict[str, object] = {
        "data_dir": tmp_path / "pkg",
        "projects_dir": tmp_path / "projects",
        "exports_dir": tmp_path / "exports",
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)


@contextlib.contextmanager
def _open_app(settings: Settings) -> Iterator[object]:
    """真实 lifespan（TestClient 上下文；yield runtime——W1 观测面）。"""
    app = create_app(settings)
    with TestClient(app):
        yield app.state.municipal_runtime


@contextlib.contextmanager
def _sql(db: Path) -> Iterator[sqlite3.Connection]:
    """独立只读连接（期望面不经生产代码——norms SQL/CAS）。"""
    conn = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    try:
        yield conn
    finally:
        conn.close()



def _ledger(db: Path) -> tuple[list[tuple[int, str, str]], int]:
    """账本行＋user_version（独立 SELECT；norms 手排对照面）。"""
    with _sql(db) as conn:
        rows = [(int(r[0]), str(r[1]), str(r[2])) for r in conn.execute("SELECT version, name, sql_sha256 FROM schema_version ORDER BY version")]
        return rows, int(conn.execute("PRAGMA user_version").fetchone()[0])


def _run_cut(tmp_path: Path, scenario: str, barrier: str, root: Path, payload: bytes) -> None:
    """受控子进程断点：IPC 确认到达屏障后 SIGKILL（外部确认，不靠 sleep）。"""
    script = tmp_path / f"cut-driver-{scenario}-{barrier}.py"
    script.write_text(_DRIVER, encoding="utf-8")
    argv = [sys.executable, "-I", str(script), scenario, barrier, str(root), payload.hex(), str(_SERVER_ROOT)]
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 60.0
    while True:
        readable, _, _ = select.select([proc.stdout], [], [], 1.0)
        if readable and proc.stdout.readline().startswith("REACHED"):
            break
        if proc.poll() is not None:
            err = proc.stderr.read()
            proc.kill()
            pytest.fail(f"子进程早退（{scenario}/{barrier}）：{err[-2000:]}")
        if time.monotonic() > deadline:  # 屏障未到达=协议顺序被破坏（变异红证形态）
            proc.kill()
            proc.wait(timeout=30)
            pytest.fail(f"屏障未到达（{scenario}/{barrier}）")
    proc.kill()
    proc.wait(timeout=30)


def _append(connections: StoreConnections, project_id: str, revision: int, *, commit: bool) -> int:
    """单事件写事务（WAL 载体；payload/聚合=固定文法样例，commit=False=回滚面）。"""
    payload = DesignRevisionCreated(
        project_id=project_id, process_design_id=project_id, design_revision_id=project_id,
        revision=revision, base_revision_id=None, process_hash="0" * 64,
        actor_id="w1-storage-test", request_id=project_id,
    )
    aggregate = EventAggregate(type="DesignRevision", id=project_id)
    with connections.write_uow() as uow:
        seq = EventWriter().append(
            uow, project_id=project_id, event_type=EventType.DESIGN_REVISION_CREATED,
            aggregate=aggregate, payload=payload, occurred_at="2026-12-12T00:00:00.000000Z",
        )
        uow.commit() if commit else uow.rollback()
    return seq


# ══ SETTINGS 组（norms 手排；W1 实装）══════════════════════════════


@pytest.mark.parametrize("xdg_mode", ["absolute", "unset", "empty", "relative"])
def test_municipal_paths_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, xdg_mode: str) -> None:
    """缺省：store=构造时 CWD 下 waterprint-data；state 走 XDG（空/未设/相对→HOME）。"""
    _purge_env(tmp_path, monkeypatch)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    xdg = tmp_path / "xdg"
    values = {"absolute": str(xdg), "unset": None, "empty": "", "relative": "relative/xdg"}
    value = values[xdg_mode]
    if value is None:
        monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    else:
        monkeypatch.setenv("XDG_STATE_HOME", value)
    settings = Settings(_env_file=None)
    assert settings.municipal_store_root == Path.cwd() / "waterprint-data"  # 构造时 CWD
    if xdg_mode == "absolute":
        assert settings.municipal_state_dir == xdg / "waterprint" / "municipal"
    else:
        assert settings.municipal_state_dir == home / ".local" / "state" / "waterprint" / "municipal"
    assert not (tmp_path / "waterprint-data").exists()  # 构造零磁盘副作用


def test_municipal_paths_overrides(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """覆盖优先级（显式>env>.env>缺省）；工厂重验绑定（切 CWD/env 后只认重验值）。"""
    _purge_env(tmp_path, monkeypatch)
    monkeypatch.setenv("WATERPRINT_MUNICIPAL_STORE_ROOT", str(tmp_path / "from-env"))
    monkeypatch.setenv("WATERPRINT_MUNICIPAL_STATE_DIR", str(tmp_path / "state-env"))
    (tmp_path / ".env").write_text(
        f"WATERPRINT_MUNICIPAL_STORE_ROOT={tmp_path / 'from-dotenv'}\n", encoding="utf-8"
    )
    state = tmp_path / "状 态 dir"
    explicit = Settings(municipal_store_root=str(tmp_path / "storeA"), municipal_state_dir=str(state))
    assert explicit.municipal_store_root == tmp_path / "storeA" and explicit.municipal_state_dir == state
    assert Settings(_env_file=None).municipal_store_root == tmp_path / "from-env"  # env 面
    monkeypatch.delenv("WATERPRINT_MUNICIPAL_STORE_ROOT")
    monkeypatch.delenv("WATERPRINT_MUNICIPAL_STATE_DIR")
    assert Settings().municipal_store_root == tmp_path / "from-dotenv"  # .env 面（>缺省）
    (tmp_path / ".env").unlink()
    relative = explicit.model_copy(update={"municipal_store_root": "rel-store"})  # 合法相对值
    moved = tmp_path / "moved"
    moved.mkdir()
    monkeypatch.chdir(moved)
    monkeypatch.setenv("WATERPRINT_MUNICIPAL_STORE_ROOT", str(tmp_path / "other-env"))
    with _open_app(relative) as runtime:
        assert runtime.store_root == moved / "rel-store"  # 只认重验值（丢弃返回值必红）
        assert (moved / "rel-store" / "waterprint.db").is_file()  # 实际 DB 在重验根
        assert runtime.state_dir == state
    monkeypatch.chdir(tmp_path)


def test_municipal_paths_reject_unsafe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """词法/模型/装配三层拒绝面（norms SETTINGS）；链接根在开根时拒且不写目标。"""
    _purge_env(tmp_path, monkeypatch)
    ok = str(tmp_path / "ok-root")
    for bad in ("", "   ", "a\0b", "a/../b", "..", ".", "/"):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, municipal_store_root=bad)
        with pytest.raises(ValidationError):
            Settings(_env_file=None, municipal_store_root=ok, municipal_state_dir=bad)
    with pytest.raises(ValidationError, match="绝对路径"):
        Settings(_env_file=None, municipal_store_root=ok, municipal_state_dir="rel/state")
    for state in (tmp_path / "base", tmp_path / "base" / "in"):
        with pytest.raises(ValidationError, match="彼此包含"):
            Settings(_env_file=None, municipal_store_root=tmp_path / "base", municipal_state_dir=state)
    legacy = _settings(tmp_path)
    for kwargs in (
        {"municipal_store_root": legacy.data_dir},  # 与 data_dir 重叠
        {"municipal_state_dir": legacy.projects_dir / "x"},  # 落入 projects_dir
        {"municipal_store_root": tmp_path, "municipal_state_dir": tmp_path.with_name(tmp_path.name + "-sib")},  # 含 exports_dir 之亲
    ):
        with pytest.raises(MunicipalAssemblyError, match="重叠"):
            create_app(_settings(tmp_path, **kwargs))
    forged = Settings.model_construct(municipal_store_root=Path("bad/../root"))
    with pytest.raises(MunicipalAssemblyError, match="重验"):
        create_app(forged)  # model_construct 绕构造仍在工厂被拒（零 bind/目录）
    settings = _settings(tmp_path, municipal_store_root=tmp_path / "link-root", municipal_state_dir=tmp_path / "st")
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "link-root").symlink_to(outside)
    with pytest.raises(StorageUnavailable, match="符号链接"), _open_app(settings):
        pass
    assert not any(outside.iterdir())  # 链接目标零写入
    (tmp_path / "link-root").unlink()
    (tmp_path / "link-root").write_text("plain", encoding="utf-8")
    with pytest.raises(StorageUnavailable, match="非目录"), _open_app(settings):
        pass


def test_municipal_paths_reflection_no_io(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """反射零磁盘副作用：mkdir/SQLite open/bind 观察点不被触发（主证）。"""
    _purge_env(tmp_path, monkeypatch)
    settings = _settings(tmp_path, municipal_store_root=tmp_path / "reflect-store", municipal_state_dir=tmp_path / "reflect-state")
    def _boom(where: str) -> None:
        raise AssertionError(f"反射期出现 {where}")

    monkeypatch.setattr(os, "mkdir", lambda *a, **k: _boom("os.mkdir"))
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: _boom("sqlite3.connect"))
    monkeypatch.setattr("socket.socket.bind", lambda self, address: _boom("socket.bind"))
    app = create_app(settings)
    app.openapi()
    assert not (tmp_path / "reflect-store").exists() and not (tmp_path / "reflect-state").exists()


# ══ SQL/CAS 组（norms 手排）═════════════════════════════════════════


def test_migrate_reopen_and_restore_prior(tmp_path: Path) -> None:
    """空根建完整新版/重复启动零漂/升级备份隔离重开核旧态且可还原。"""
    root = tmp_path / "store"
    root.mkdir()
    migrate_store(root)
    db = root / "waterprint.db"
    rows, uv = _ledger(db)
    assert [r[0] for r in rows] == [1, 2] and uv == 2
    assert rows[0][1:] == ("001_root.sql", _SHA001) and rows[1][1:] == ("002_versions.sql", _SHA002)
    assert not list(root.glob("*-wal")) and not list(root.glob("*-shm")) and not (root / "init-in-progress.json").exists()
    with _sql(db) as conn:
        assert {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")} == _KNOWN_TABLES
        meta = conn.execute("SELECT id, format, root_id FROM store_meta").fetchall()
        assert len(meta) == 1 and meta[0][0] == 0 and meta[0][1] == "municipal-store/1"
        assert len(meta[0][2]) == 32 and set(meta[0][2]) <= set("0123456789abcdef")  # 根 ID hex 形态
        assert conn.execute("SELECT high FROM event_clock").fetchall() == [(0,)]
        assert conn.execute("SELECT generation FROM insert_clock").fetchall() == [(0,)]
    before = db.read_bytes()
    assert migrate_store(root) == 2  # 重复启动不改账本
    assert db.read_bytes() == before and _ledger(db) == (rows, uv)
    root2 = tmp_path / "store2"
    root2.mkdir()
    migrate_store(root2, target=1)
    old_rows, old_uv = _ledger(root2 / "waterprint.db")
    migrate_store(root2)  # 升级 1→2（升级前备份）
    backup = root2 / "backup-pre-upgrade-v1.db"
    assert backup.is_file() and _ledger(backup) == (old_rows, old_uv)  # 隔离重开=旧态
    (root2 / "waterprint.db").write_bytes(backup.read_bytes())  # 旧根还原
    assert _ledger(root2 / "waterprint.db") == (old_rows, old_uv)
    assert migrate_store(root2) == 2  # 还原面仍可受控升级


def test_reject_unknown_corrupt_or_future(tmp_path: Path) -> None:
    """非 SQLite/空文件/未知表/摘要变动/未来版/断链/user_version 不符/缺库有 CAS/坏库。"""
    garbage = tmp_path / "g"
    garbage.mkdir()
    (garbage / "waterprint.db").write_bytes(b"not sqlite at all")
    empty = tmp_path / "e"
    empty.mkdir()
    (empty / "waterprint.db").write_bytes(b"")
    insert_future = (
        f"INSERT INTO schema_version VALUES (3, '003_x.sql', '{'f' * 64}',"
        " '2026-12-12T00:00:00.000000Z', 1, 1)"
    )
    rogue = _tamper_root(tmp_path, "u", ["CREATE TABLE rogue_fake (x TEXT)"], 2)
    future = _tamper_root(tmp_path, "fut", [insert_future], 3)
    gap = _tamper_root(tmp_path, "gap", ["UPDATE schema_version SET version = 3 WHERE version = 2"], 3)
    drift = _tamper_root(tmp_path, "drift", [f"UPDATE schema_version SET sql_sha256 = '{'0' * 64}' WHERE version = 1"], 2)
    mismatch = _tamper_root(tmp_path, "uv", [], 1)
    corrupted = _ready_root(tmp_path, "corrupt")
    _corrupt_middle(corrupted / "waterprint.db")
    cas_only = tmp_path / "c"
    (cas_only / "blobs" / "sha256" / "ab").mkdir(parents=True)
    (cas_only / "blobs" / "sha256" / "ab" / ("a" * 64)).write_bytes(b"orphan")
    for root, match in (
        (garbage, "SQLite"), (empty, "空"), (rogue, "未知表"), (future, "未来版本"),
        (gap, "连续"), (drift, "摘要"), (mismatch, "user_version"), (corrupted, ""),
    ):
        with pytest.raises(StoreFormatError, match=match):
            migrate_store(root)
    with pytest.raises(StoreFormatError, match="CAS"):
        migrate_store(cas_only)  # 已有 CAS 对象却 DB 缺失

def _ready_root(tmp_path: Path, name: str) -> Path:
    """就地就绪化一个存储根（负例构建面）。"""
    root = tmp_path / name
    root.mkdir()
    migrate_store(root)
    return root


def _tamper_root(tmp_path: Path, name: str, statements: list[str], user_version: int) -> Path:
    """就绪后直接改库（独立连接）构造负例现场（norms 拒启清单）。"""
    root = _ready_root(tmp_path, name)
    conn = sqlite3.connect(root / "waterprint.db")
    for statement in statements:
        conn.execute(statement)
    conn.execute(f"PRAGMA user_version = {user_version}")
    conn.commit()
    conn.close()
    return root


def _corrupt_middle(db: Path) -> None:
    """保文件头、截断中段（物理损坏载体；norms「坏库拒启」——页链断裂）。"""
    raw = db.read_bytes()
    db.write_bytes(raw[: len(raw) * 3 // 4])



@pytest.mark.parametrize("barrier", ["ddl", "version-marker"])
def test_f1_migration_cut(tmp_path: Path, barrier: str) -> None:
    """升级中断：重开只见完整旧版或完整新版（无半升）；备份旧态可核可还原。"""
    root = tmp_path / "store"
    _run_cut(tmp_path, "migration", barrier, root, b"")
    rows, uv = _ledger(root / "waterprint.db")
    assert [r[0] for r in rows] == [1] and uv == 1  # 完整旧版（回滚面）
    with _sql(root / "waterprint.db") as conn:
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='projects'").fetchall()
    backup = root / "backup-pre-upgrade-v1.db"
    assert backup.is_file() and _ledger(backup) == (rows, uv)  # 备份=旧根可还原
    assert migrate_store(root) == 2 and _ledger(root / "waterprint.db")[0][-1][0] == 2  # 收敛完整新版


@pytest.mark.parametrize(
    "barrier", ["partial", "before-file-fsync", "after-publish", "before-dir-fsync", "after-dir-fsync"]
)
def test_f1_cas_cut(tmp_path: Path, barrier: str) -> None:
    """CAS 发布断点：staging/final 逐差＋SQL 引用恒零（norms SQL/CAS 手排表）。"""
    root = tmp_path / "store"
    _run_cut(tmp_path, "cas", barrier, root, _PAYLOAD)
    digest = hashlib.sha256(_PAYLOAD).hexdigest()
    bucket = root / "blobs" / "sha256" / digest[:2] / digest
    staging = list((root / "staging").iterdir())
    if barrier == "partial":
        assert len(staging) == 1 and staging[0].read_bytes() == _PAYLOAD[: len(_PAYLOAD) // 2]
        assert not bucket.exists()
    elif barrier == "before-file-fsync":
        assert len(staging) == 1 and staging[0].read_bytes() == _PAYLOAD and not bucket.exists()
    elif barrier == "after-publish":
        assert len(staging) == 1 and bucket.read_bytes() == _PAYLOAD
        assert staging[0].stat().st_ino == bucket.stat().st_ino  # link 同 inode
    else:
        assert staging == [] and bucket.read_bytes() == _PAYLOAD  # staging 已 unlink，final 持久
    with _sql(root / "waterprint.db") as conn:  # SQL 引用差：断点面恒零
        assert conn.execute("SELECT count(*) FROM blob_refs WHERE digest = ?", (digest,)).fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM versions").fetchone()[0] == 0


def test_cas_dedup_collision_and_missing(tmp_path: Path) -> None:
    """去重=重开比长度+真实摘要仅复用；既有坏字节不覆盖并隔离；缺件拒开。"""
    root = tmp_path / "store"
    root.mkdir()
    store = BlobStore(root)
    handle = store.publish(_PAYLOAD)
    assert store.publish(_PAYLOAD) == handle  # 去重同一 handle
    bucket = root / "blobs" / "sha256" / handle.digest[:2]
    assert [item.name for item in bucket.iterdir()] == [handle.digest]  # 单文件
    victim = root / "blobs" / "sha256" / "bb" / ("b" * 64)
    victim.parent.mkdir(parents=True)
    victim.write_bytes(b"tampered-not-digest")
    fresh = BlobStore(root)
    collision = b"collision-payload"
    collision_digest = hashlib.sha256(collision).hexdigest()
    colliding = root / "blobs" / "sha256" / collision_digest[:2] / collision_digest
    colliding.parent.mkdir(parents=True)
    colliding.write_bytes(b"preexisting-wrong-bytes")
    with pytest.raises(StoreIntegrityError, match="摘要不符"):
        fresh.publish(collision)  # 既有对象换坏字节：不覆盖并隔离根
    assert colliding.read_bytes() == b"preexisting-wrong-bytes"  # 坏字节原样保留
    assert fresh.sealed and victim.read_bytes() == b"tampered-not-digest"
    with pytest.raises(StoreIntegrityError, match="摘要不符"):
        fresh.publish(b"anything")  # 已隔离：封新写
    with pytest.raises(StoreIntegrityError, match="缺失"):
        BlobStore(root).open("0" * 64)  # 合法形态但缺件（独立实例；缺件即隔离）
    assert BlobStore(root).open(handle.digest).digest == handle.digest  # 一致对象仍可验证打开
    assert bucket.joinpath(handle.digest).read_bytes() == _PAYLOAD  # 独立读取：内容未动


def test_wal_two_connections_rollback_no_seq(tmp_path: Path) -> None:
    """真 WAL：旧读快照固定水位；旧读升级写=BUSY_SNAPSHOT；回滚 seq 无洞。"""
    root = (tmp_path / "store").mkdir() or (tmp_path / "store")
    migrate_store(root)
    connections = StoreConnections(root / "waterprint.db", admission_slots=1, wait_seconds=2)
    project_a = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
    project_b = "11111111-2222-4333-8444-555555555555"
    reader = connections.connect_read()
    reader.execute("BEGIN")
    assert reader.execute("SELECT high FROM event_clock WHERE id = 0").fetchone()[0] == 0
    assert _append(connections, project_a, 1, commit=True) == 1  # 提交面（另一连接）
    assert reader.execute("SELECT high FROM event_clock WHERE id = 0").fetchone()[0] == 0  # 快照固定
    with pytest.raises(sqlite3.OperationalError) as busy:  # 旧读升级写=BUSY_SNAPSHOT（不伪装竞争）
        reader.execute("BEGIN IMMEDIATE")
    assert busy.value.sqlite_errorcode == sqlite3.SQLITE_BUSY_SNAPSHOT
    reader.execute("ROLLBACK")
    reader.close()
    assert _append(connections, project_b, 1, commit=False) == 2  # 回滚面：分配不占号
    assert _append(connections, project_b, 1, commit=True) == 2  # 回滚后号可再用（无洞）
    assert _append(connections, project_a, 2, commit=True) == 3  # 跨项目交错仍单调；已提交号不复用
    with connections.read_uow() as read_tx:
        assert committed_watermark(read_tx) == 3  # 只读水位=已提交事件数
    with _sql(root / "waterprint.db") as conn:
        assert [r[0] for r in conn.execute("SELECT seq FROM events ORDER BY seq")] == [1, 2, 3]
        assert conn.execute("SELECT count(*) FROM outbox").fetchone()[0] == 3
        assert conn.execute("SELECT count(*) FROM outbox WHERE delivered_at IS NULL").fetchone()[0] == 3
        assert conn.execute("SELECT high FROM event_clock WHERE id = 0").fetchone()[0] == 3
