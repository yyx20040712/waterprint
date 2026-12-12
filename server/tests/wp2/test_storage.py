"""municipal 存储镜像测试：迁移账本/同卷 CAS/真 WAL＋W2 业务锚（§5 五 S 定位）。

输入:  municipal 工厂、services/municipal_*、净化隔离 tmp 根
输出:  断言——期望唯一登记处=docs/norms/municipal-storage.md 生效段（独立
       SELECT/读取/对照，不调生产判定反算）；路径配置与故障注入两族按职责
       拆同目录 test_storage_paths.py / test_storage_cuts.py（nodeid 零变化）
"""

# ══════════════════════════════════════════════════════════════════
# 规格：norms SQL/CAS＋ID/WIRE 生效段。§5 S 定位五业务锚＋授权/故障矩阵
# （W2 六 nodeid）；夹具仅本件私有（§6.1：无 conftest/helper 新件；同根四
# 件 S 显式导入本件私有上下文——不 import 其他 test_* 函数）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import contextlib
import hashlib
import shutil
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from waterprint.contracts.event_envelope import EventAggregate, EventType
from waterprint.contracts.event_payloads_domain import DesignRevisionCreated

from waterprint_server.municipal import create_app
from waterprint_server.services.municipal_access import DeploymentCredentials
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
_SHA002 = "01a57a30a9564abd8b171fbe25d56d38f95be9fcd41ab1691211549999eb7c8a"# 手排表闭集（恰 14；norms SQL/CAS）。
_KNOWN_TABLES = frozenset({
    "schema_version", "store_meta", "event_clock", "insert_clock", "actor_acl_epoch",
    "projects", "project_access", "aggregates", "versions", "blob_refs",
    "boundary_catalog", "receipts", "events", "outbox",
})
# W2 业务锚（norms ID/WIRE；本件私有——同根件显式导入）。
W2_TOKEN = "w2-storage-wave-token-0123456789abcdef"
W2_STRANGER_ID = "11111111-2222-4333-8444-555555555555"  # 不可见显式 ID 样例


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


# ══ W2 业务锚（norms ID/WIRE 生效段；§5 S 定位五锚＋授权/故障矩阵）══
@contextlib.contextmanager
def _w2_open(tmp_path: Path, **overrides: object) -> Iterator[tuple[TestClient, object]]:
    """W2 业务锚上下文：显式私有 store/state＋api_token 的真实 lifespan app。"""
    settings = _settings(tmp_path, municipal_store_root=tmp_path / "store",
                         municipal_state_dir=tmp_path / "state", api_token=W2_TOKEN, **overrides)
    app = create_app(settings)
    with TestClient(app) as client:
        yield client, app.state.municipal_runtime


def _w2_post(client: TestClient, path: str, *, key: str, body: bytes, token: str = W2_TOKEN) -> object:
    """七键命令实发（声明 JSON 媒体＋必填幂等键；原始头形态由 I 件承载）。"""
    return client.post(path, content=body, headers=[
        ("content-type", "application/json"), ("idempotency-key", key),
        ("authorization", f"Bearer {token}"),
    ])


def _w2_create_project(client: TestClient, *, label: str = "地表水厂") -> str:
    """建项目（返回 server 端 project_id——业务锚前装置面）。"""
    made = _w2_post(client, "/api/v2/projects", key=str(uuid.uuid4()), body=f'{{"label_zh":"{label}"}}'.encode())
    assert made.status_code == 200, made.text
    return str(made.json()["project"]["project_id"])


def test_create_project(tmp_path: Path) -> None:
    """#1 实发：200 ProjectDetail＋真 SQL 行/所有者授权/global 回执，零事件。"""
    with _w2_open(tmp_path) as (client, runtime):
        key = str(uuid.uuid4())
        response = _w2_post(client, "/api/v2/projects", key=key, body='{"label_zh":"地表水厂"}'.encode())
        assert response.status_code == 200, response.text
        assert "idempotency-replayed" not in {name.lower() for name in response.headers}
        payload = response.json()
        assert payload["snapshot_seq"] == 0  # 空壳零事件——不增水位
        project = payload["project"]
        assert project["schema_version"] == "1.0.0"
        assert project["label_zh"] == "地表水厂"
        assert uuid.UUID(project["project_id"]).version == 4
        assert project["created_at"] == project["updated_at"]
        for field in ("design_ids", "case_ids", "layout_ids", "run_ids", "ai_session_ids", "artifact_ids"):
            assert project[field] == []
        index = payload["project_snapshot_index"]
        assert index["snapshot_seq"] == payload["snapshot_seq"]
        assert index["process_designs"] == [] and index["cases"] == [] and index["site_layouts"] == []
        with _sql(runtime.store_root / "waterprint.db") as conn:
            assert conn.execute("SELECT owner_id, label_zh FROM projects").fetchall() == [(runtime.root_id, "地表水厂")]
            assert conn.execute("SELECT can_write FROM project_access WHERE actor_id = ?", (runtime.root_id,)).fetchall() == [(1,)]
            assert conn.execute("SELECT generation FROM insert_clock WHERE id = 0").fetchone()[0] == 1
            assert conn.execute("SELECT project_scope, original_status FROM receipts").fetchall() == [("global", 200)]
            assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == 0
            assert conn.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0


def test_create_process_design(tmp_path: Path) -> None:
    """#4 实发：项目内稳定设计身份、空版本清单/null 头＋项目作用域回执。"""
    with _w2_open(tmp_path) as (client, runtime):
        project_id = _w2_create_project(client)
        response = _w2_post(
            client, f"/api/v2/projects/{project_id}/process-designs",
            key=str(uuid.uuid4()), body='{"label_zh":"初沉池"}'.encode(),
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["snapshot_seq"] == 0
        design = payload["process_design"]
        assert design["schema_version"] == "1.0.0"
        assert design["project_id"] == project_id and design["label_zh"] == "初沉池"
        assert design["design_revision_ids"] == [] and design["head_revision"] is None
        with _sql(runtime.store_root / "waterprint.db") as conn:
            assert conn.execute("SELECT kind, head_version_id, head_revision, label_zh FROM aggregates").fetchall() == [
                ("ProcessDesign", None, None, "初沉池")
            ]
            assert conn.execute("SELECT project_scope FROM receipts WHERE operation_id = 'createProcessDesign'").fetchall() == [(project_id,)]
            assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == 0


def test_create_case(tmp_path: Path) -> None:
    """#9 实发：同项目可复用稳定案例身份（初始无版本）＋项目作用域回执。"""
    with _w2_open(tmp_path) as (client, runtime):
        project_id = _w2_create_project(client)
        response = _w2_post(
            client, f"/api/v2/projects/{project_id}/cases",
            key=str(uuid.uuid4()), body='{"label_zh":"出水案例"}'.encode(),
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        case = payload["case"]
        assert case["schema_version"] == "1.0.0"
        assert case["project_id"] == project_id and case["label_zh"] == "出水案例"
        assert case["case_version_ids"] == [] and case["head_revision"] is None
        with _sql(runtime.store_root / "waterprint.db") as conn:
            assert conn.execute("SELECT kind, head_version_id, head_revision FROM aggregates").fetchall() == [
                ("Case", None, None)
            ]
            assert conn.execute("SELECT project_scope FROM receipts WHERE operation_id = 'createCase'").fetchall() == [(project_id,)]


def test_create_site_layout(tmp_path: Path) -> None:
    """#14 实发：严格 {} 建独立父身份（head:null；不建空版本、无标签属性）。"""
    with _w2_open(tmp_path) as (client, runtime):
        project_id = _w2_create_project(client)
        response = _w2_post(
            client, f"/api/v2/projects/{project_id}/site-layouts",
            key=str(uuid.uuid4()), body=b"{}",
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert set(payload) == {"snapshot_seq", "site_layout_id", "project_id", "head"}
        assert payload["head"] is None and payload["project_id"] == project_id
        assert uuid.UUID(payload["site_layout_id"]).version == 4
        with _sql(runtime.store_root / "waterprint.db") as conn:
            assert conn.execute("SELECT kind, label_zh, head_version_id, head_revision FROM aggregates").fetchall() == [
                ("SiteLayout", "", None, None)
            ]
            assert conn.execute("SELECT count(*) FROM versions").fetchone()[0] == 0


def test_get_project_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """#3 同一读快照：子索引与水位之间提交的后继只在随后新读可见（trace 屏障）。"""
    with _w2_open(tmp_path) as (client, runtime):
        project_id = _w2_create_project(client)
        design_id = _w2_post(
            client, f"/api/v2/projects/{project_id}/process-designs",
            key=str(uuid.uuid4()), body='{"label_zh":"初沉池"}'.encode(),
        ).json()["process_design"]["design_id"]
        late_id = "99999999-9999-4999-8999-999999999999"
        barrier = threading.Event()
        done = threading.Event()
        captured: dict[str, object] = {}
        original_connect = sqlite3.connect

        def traced(*args: object, **kwargs: object) -> sqlite3.Connection:
            conn = original_connect(*args, **kwargs)  # type: ignore[arg-type]
            conn.set_trace_callback(
                lambda sql: barrier.set() if "FROM aggregates" in sql and "ORDER BY aggregate_id" in sql else None
            )
            return conn

        writer = original_connect(runtime.store_root / "waterprint.db")
        writer.execute("PRAGMA foreign_keys = ON")
        writer.execute("BEGIN IMMEDIATE")  # 未提交后继（另一连接独立写入面）
        writer.execute("UPDATE event_clock SET high = high + 10 WHERE id = 0")
        writer.execute(
            "INSERT INTO aggregates (aggregate_id, project_id, kind, label_zh, created_at,"
            " updated_at, born_ord, head_version_id, head_revision)"
            " VALUES (?, ?, 'ProcessDesign', '迟到设计', '2026-12-12T00:00:00.000000Z', '2026-12-12T00:00:00.000000Z', 10, NULL, NULL)",
            (late_id, project_id))

        def issue() -> None:
            # 无 lifespan 二次进入（runtime 已开）；独立 portal 线程实发 #3。
            reader = TestClient(client.app)
            captured["response"] = reader.get(
                f"/api/v2/projects/{project_id}", headers={"Authorization": f"Bearer {W2_TOKEN}"}
            )
            done.set()

        monkeypatch.setattr(sqlite3, "connect", traced)
        worker = threading.Thread(target=issue)
        worker.start()
        assert barrier.wait(timeout=30.0), "屏障未到达（读子索引 SELECT 未发生——快照纪律被破坏）"
        writer.execute("COMMIT")  # 子索引读之后、水位读之前提交后继
        worker.join(timeout=30.0)
        monkeypatch.undo()
        writer.close()
        payload = captured["response"].json()  # type: ignore[union-attr]
        assert payload["snapshot_seq"] == 0  # 同一快照：后继提交前水位与子索引
        assert payload["project_snapshot_index"]["snapshot_seq"] == 0
        assert payload["project"]["design_ids"] == [design_id]
        assert [item["process_design_id"] for item in payload["project_snapshot_index"]["process_designs"]] == [design_id]
        fresh = client.get(f"/api/v2/projects/{project_id}", headers={"Authorization": f"Bearer {W2_TOKEN}"}).json()
        assert fresh["snapshot_seq"] == 10  # 新读才见后继（顶/嵌水位一致）
        assert fresh["project"]["design_ids"] == sorted([design_id, late_id])


def test_auth_visibility_and_storage_failure(tmp_path: Path) -> None:
    """401/400 歧义/404 不可见/403 只读/503 存储不可用；safe envelope；D−I 不改判。"""
    with _w2_open(tmp_path) as (client, runtime):
        project_id = _w2_create_project(client)
        auth = {"Authorization": f"Bearer {W2_TOKEN}"}
        # 缺凭据 → 401 authentication_required
        missing = client.get("/api/v2/projects")
        assert missing.status_code == 401
        assert missing.json()["code"] == "authentication_required" and missing.json()["retryable"] is False
        # 错凭据 → 401
        wrong = client.get("/api/v2/projects", headers={"Authorization": "Bearer not-the-token"})
        assert wrong.status_code == 401
        # 歧义凭据（POST 同值两行 Authorization）→ 401 authentication_required（恒拒）
        ambiguous = client.post(
            "/api/v2/projects",
            content=b'{"label_zh":"x"}',
            headers=[
                ("content-type", "application/json"),
                ("idempotency-key", str(uuid.uuid4())),
                ("authorization", f"Bearer {W2_TOKEN}"),
                ("Authorization", f"Bearer {W2_TOKEN}"),
            ],
        )
        assert ambiguous.status_code == 401 and ambiguous.json()["code"] == "authentication_required"
        # 不可见显式 ID → 404 resource_not_found（不泄露存在性）
        invisible = client.get(f"/api/v2/projects/{W2_STRANGER_ID}", headers=auth)
        assert invisible.status_code == 404 and invisible.json()["code"] == "resource_not_found"
        # 只读主体 → 403（受控解析器接同一权限服务——§4.1）
        runtime.access.credentials = DeploymentCredentials(
            api_token="readonly-token-0123456789", principal_id="readonly-principal"
        )
        readonly = sqlite3.connect(runtime.store_root / "waterprint.db")
        readonly.execute("INSERT INTO project_access VALUES ('readonly-principal', ?, 0)", (project_id,))
        readonly.commit()
        readonly.close()
        denied = client.post(
            f"/api/v2/projects/{project_id}/cases",
            content=b'{"label_zh":"c"}',
            headers=[
                ("content-type", "application/json"),
                ("idempotency-key", str(uuid.uuid4())),
                ("authorization", "Bearer readonly-token-0123456789"),
            ],
        )
        assert denied.status_code == 403 and denied.json()["code"] == "permission_denied"
        runtime.access.credentials = DeploymentCredentials(api_token=W2_TOKEN, principal_id=runtime.root_id)
        # 存储不可用 → 503（库拷贝转非 WAL——写许可核实面拒绝）
        plain = tmp_path / "plain.db"
        shutil.copy(runtime.store_root / "waterprint.db", plain)
        converter = sqlite3.connect(plain)
        converter.execute("PRAGMA journal_mode = DELETE")
        assert converter.execute("SELECT count(*) FROM receipts").fetchone()[0] == 1  # schema 完整
        converter.close()
        runtime.connections = StoreConnections(plain, admission_slots=1, wait_seconds=2)
        unavailable = _w2_post(client, "/api/v2/projects", key=str(uuid.uuid4()), body=b'{"label_zh":"y"}')
        assert unavailable.status_code == 503
        envelope = unavailable.json()
        assert envelope["code"] == "storage_unavailable"
        assert W2_TOKEN not in unavailable.text and str(tmp_path) not in unavailable.text  # safe envelope
        # 未挂路由不被全局改判（D−I 仍 404——非 501/信封改写）
        unmounted = client.get(f"/api/v2/design-revisions/{W2_STRANGER_ID}", headers=auth)
        assert unmounted.status_code == 404


# ══ SQL/CAS 组（norms 手排；路径/故障两族拆同目录件）════════════════


def test_migrate_reopen_and_restore_prior(tmp_path: Path) -> None:
    """空根建完整新版/重复启动零漂/升级备份可核旧态且可还原。"""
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
    """非 SQLite/空文件/未知表/摘要变动/未来版/断链/uv 不符/缺库有 CAS/坏库。"""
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


def test_cas_dedup_collision_and_missing(tmp_path: Path) -> None:
    """去重=重开比长度+摘要仅复用；既有坏字节不覆盖并隔离；缺件拒开。"""
    payload = b"f1-cas-payload-W1-barrier-bytes"
    root = tmp_path / "store"
    root.mkdir()
    store = BlobStore(root)
    handle = store.publish(payload)
    assert store.publish(payload) == handle  # 去重同一 handle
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
    assert bucket.joinpath(handle.digest).read_bytes() == payload  # 独立读取：内容未动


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
