"""municipal v3 持久基础镜像：空根/旧版升级、备份身份、切点、退出证据、策略拒启。

输入:  services/municipal_migration／municipal_upgrade_backup／municipal_event_store／
       municipal_event_policy、真实工厂与 EventWriter、净化隔离 tmp 根、自有可回收
       子进程（SQL trace 屏障确认＋SIGKILL——同根惯例显式导入 test_storage 与
       wp2_schema_support/wp2_sql_observers 支撑件；装置全在 tmp_path 用后即清，
       不加 conftest、不重复收集、不 import 其他 test_* 函数）
输出:  断言——期望唯一登记处=docs/norms/municipal-events.md UPGRADE 生效段（手算
       对照）与 docs/norms/municipal-storage.md SQL/SETTINGS 生效段（独立 SELECT/
       hashlib 对照，不调生产判定或产品常量反算）：test_default_and_prior_formats
      （缺省 v3 表/索引闭集、v1/v2 原态可隔离核验、重复开根不漂、未来版拒绝、
       EventWriter 同事务核验行）、test_upgrade_backup_identity（真实未发信封/
       回执/CAS 经 v3 逐字同源；错根/同根过期/半件/链接备份拒升且现场保留）、
       test_event_upgrade_cuts（v3 账本前后子进程切点、旧 WAL 提交保留、重开不
       重种）、test_event_policy_fail_closed（假设键缺失/未知/重复/bool 冒整数/
       非有限/非正/类型/单位/字段集不符拒启；零监听且失败开根释放锁）
"""

# ══════════════════════════════════════════════════════════════════
# 规格：norms municipal-events.md UPGRADE 生效段（WP2-B4 设计 §3.1–§3.2；
# ADR-036 决策 6）＋ municipal-storage.md SQL/SETTINGS。红绿纪律：跳过 v2
# 摘要补种、复用异根备份、复用同根过期备份、缺表/坏链、v3 账本中断后重开、
# 假设键越界各取得至少一次命中指定缺陷的红；实现后同输入转绿。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import fcntl
import hashlib
import os
import signal
import sqlite3
import subprocess
import sys
from pathlib import Path as _Path

sys.path.insert(0, str(_Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）

import pytest
from fastapi.testclient import TestClient
from test_storage import _append, _settings
from waterprint.contracts.canonical_json import canonicalize_json
from waterprint.contracts.event_envelope import EventAggregate, EventEnvelope, EventType
from waterprint.contracts.event_payloads_domain import DesignRevisionCreated
from wp2_schema_support import (
    V3_EXPLICIT_INDEXES,
    V3_TABLES,
    _ledger,
    migration_sql_sha256,
    run_v3_cut,
)
from wp2_sql_observers import sql_ro

from waterprint_server.municipal import create_app
from waterprint_server.services.municipal_blob import BlobStore
from waterprint_server.services.municipal_event_policy import load_storage_policy
from waterprint_server.services.municipal_event_store import EventRepository, verify_event_row
from waterprint_server.services.municipal_migration import StoreFormatError, migrate_store
from waterprint_server.services.municipal_runtime import StorageUnavailable
from waterprint_server.services.municipal_uow import StoreConnections

_SERVER_ROOT = _Path(__file__).resolve().parents[2]
_REPO_ROOT = _SERVER_ROOT.parent
_PID = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
_AGG = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
_VER = "11111111-2222-4333-8444-555555555555"
_TOKEN = '"' + "c" * 32 + '"'
_OCCUR = "2026-12-13T00:00:00.000000Z"
_CAS_SAMPLE = b'{"v2-cas-sample":true}'
def _envelope_bytes(seq: int) -> bytes:
    """手排样本信封 canonical 字节（norms UPGRADE 手算对照一的同源构造）。"""
    payload = DesignRevisionCreated(
        project_id=_PID, process_design_id=_AGG, design_revision_id=_VER, revision=seq,
        base_revision_id=None, process_hash="0" * 64, actor_id="hand-vector-subject",
        request_id=f"hand-vector-request-{seq}",
    )
    envelope = EventEnvelope(
        seq=seq, type=EventType.DESIGN_REVISION_CREATED, schema_version="1.0.0",
        aggregate=EventAggregate(type="DesignRevision", id=_AGG), payload=payload, occurred_at=_OCCUR,
    )
    return canonicalize_json(envelope.model_dump(mode="json"))


def _seed_v2_workload(root: _Path) -> str:
    """v2 原态真实数据：未发信封事件＋项目/头/版本/CAS 引用/回执（直接 SQL）；返回 CAS 摘要。"""
    blob = _envelope_bytes(1)
    handle = BlobStore(root).publish(_CAS_SAMPLE)
    conn = sqlite3.connect(root / "waterprint.db")
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("UPDATE event_clock SET high = 1 WHERE id = 0")
    conn.execute("INSERT INTO projects VALUES (?, 'root-owner', 'v2样本', ?, ?, 1)", (_PID, _OCCUR, _OCCUR))
    conn.execute("INSERT INTO blob_refs VALUES (?, ?)", (handle.digest, len(_CAS_SAMPLE)))
    versions_sql = ("INSERT INTO versions (version_id, project_id, kind, aggregate_id, revision, prior_id,"
                    " blob_digest, byte_length, edit_digest, domain_hash, token, actor_id, created_at,"
                    " winning_request_id, boundary_signature, source_design_version_id, geometry_fingerprint)"
                    " VALUES (?, ?, 'ProcessDesign', ?, 1, NULL, ?, ?, ?, ?, ?, 'hand-vector-subject', ?,"
                    " 'hand-vector-request-1', NULL, NULL, NULL)")
    conn.execute(versions_sql, (_VER, _PID, _AGG, handle.digest, len(_CAS_SAMPLE), "0" * 64, "1" * 64, _TOKEN, _OCCUR))
    conn.execute("INSERT INTO aggregates VALUES (?, ?, 'ProcessDesign', '样本设计', ?, ?, 1, ?, 1)", (_AGG, _PID, _OCCUR, _OCCUR, _VER))
    receipts_sql = ("INSERT INTO receipts VALUES ('hand-vector-subject', 'publishDesignRevision', 'global',"
                    " 'hand-vector-key', 'hand-fingerprint', 'hand-vector-request-1', 200, ?,"
                    " 'application/json', ?, ?, ?)")
    conn.execute(receipts_sql, (_VER, b'{"snapshot_seq":1}', '{"ETag": ' + _TOKEN + "}", "r" * 32))
    conn.execute("INSERT INTO events (seq, project_id, envelope_bytes) VALUES (1, ?, ?)", (_PID, blob))
    conn.execute("INSERT INTO outbox (seq, delivered_at) VALUES (1, NULL)")
    conn.execute("COMMIT")
    conn.close()
    return handle.digest


def _assert_default_v3(tmp_path: _Path) -> tuple[_Path, list, int]:
    """缺省建库=v3：账本（独立 hashlib）、表/索引闭集、种子检查点、重开不漂。"""
    root = tmp_path / "store"
    root.mkdir()
    assert migrate_store(root) == 3  # 缺省路径升到随包清单最高版（§3.2.1）
    db = root / "waterprint.db"
    rows, uv = _ledger(db)
    assert [r[0] for r in rows] == [1, 2, 3] and uv == 3
    assert rows[2][1:] == ("003_event_checkpoint.sql", migration_sql_sha256("003_event_checkpoint.sql"))  # 独立 hashlib 对照
    with sql_ro(db) as conn:
        assert {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")} == set(V3_TABLES)
        assert {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL")} == set(V3_EXPLICIT_INDEXES)
        uniques = [r[1] for r in conn.execute("PRAGMA index_list(event_segments)") if r[2]]
        assert len(uniques) == 4  # pk＋first_seq＋last_seq＋复合 (last_seq,segment_id)
        composite = [n for n in uniques if [c[2] for c in conn.execute(f"PRAGMA index_info({n})")] == ["last_seq", "segment_id"]]
        assert len(composite) == 1  # 检查点复合外键唯一目标在位
        assert conn.execute("SELECT archived_through, delivered_through, tip_id, rotation_id, write_hold FROM event_checkpoint").fetchall() == [(0, 0, None, None, None)]
        assert conn.execute("SELECT count(*) FROM event_evidence").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM event_segments").fetchone()[0] == 0
    raw = db.read_bytes()
    assert migrate_store(root) == 3  # 已有 v3 普通开根不重跑/不重种
    assert db.read_bytes() == raw and _ledger(db) == (rows, uv)
    return db, rows, uv


def _assert_writer_and_repository(db: _Path) -> None:
    """EventWriter 同事务核验行（§3.1）与仓储读面：摘要独立 hashlib、作用域=写入域。"""
    connections = StoreConnections(db, admission_slots=1, wait_seconds=2)
    assert _append(connections, _PID, 1, commit=True) == 1
    assert _append(connections, _PID, 1, commit=False) == 2  # 回滚面：分配不占号、不留半行
    assert _append(connections, _PID, 1, commit=True) == 2  # 回滚后号可再用（提交序列无洞）
    with sql_ro(db) as conn:
        evidence = conn.execute("SELECT seq, envelope_sha256, scope_key FROM event_evidence ORDER BY seq").fetchall()
        blobs = dict(conn.execute("SELECT seq, envelope_bytes FROM events").fetchall())
        clock = conn.execute("SELECT high FROM event_clock WHERE id = 0").fetchone()[0]
    assert clock == 2 and [r[0] for r in evidence] == [1, 2]
    assert all(r[2] == _PID for r in evidence)  # scope_key=写入作用域
    assert all(r[1] == hashlib.sha256(blobs[r[0]]).hexdigest() for r in evidence)  # 独立 hashlib
    repository = EventRepository(connections)
    assert (repository.bounds().archived_through, repository.bounds().delivered_through, repository.bounds().watermark) == (0, 0, 2)
    page = repository.project_range(_PID, after_seq=0, through=2, limit=10)
    assert [row.seq for row in page] == [1, 2] and all(row.envelope.seq == row.seq for row in page)


def _assert_prior_formats(tmp_path: _Path, rows: list, db: _Path) -> None:
    """旧格式钉版可隔离核验；分步升级逐版备份可核；未来版/坏链拒启（§3.2.2）。"""
    root2 = tmp_path / "store2"
    root2.mkdir()
    assert migrate_store(root2, target=1) == 1
    with sql_ro(root2 / "waterprint.db") as conn:
        assert {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")} == {"schema_version", "store_meta", "event_clock", "insert_clock", "actor_acl_epoch"}
    assert migrate_store(root2, target=2) == 2
    assert (root2 / "backup-pre-upgrade-v1.db").is_file() and _ledger(root2 / "backup-pre-upgrade-v1.db")[0][-1][0] == 1  # 隔离重开=旧态
    assert migrate_store(root2) == 3
    assert (root2 / "backup-pre-upgrade-v2.db").is_file() and _ledger(root2 / "backup-pre-upgrade-v2.db") == ([*rows[:2]], 2)
    # 未来版（真实 v3 的下一版）拒绝；断链/错 SHA/错 user_version/缺表独立成因归 test_storage
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO schema_version VALUES (4, '004_future.sql', ?, '2026-12-13T00:00:00.000000Z', 4, 4)", ("f" * 64,))
    conn.execute("PRAGMA user_version = 4")
    conn.commit()
    conn.close()
    with pytest.raises(StoreFormatError, match="未来版本"):
        migrate_store(db.parents[0])
    # 坏链拒启（独立成因——段链不连续；§3.1 开根核对）
    broken = tmp_path / "broken"
    broken.mkdir()
    assert migrate_store(broken) == 3
    conn = sqlite3.connect(broken / "waterprint.db")
    conn.execute("PRAGMA foreign_keys = ON")
    segment_sql = ("INSERT INTO event_segments (segment_id, first_seq, last_seq, count, format_version,"
                   " previous_id, ordered_sha256, data_sha256, backup_id, backup_manifest_sha256)"
                   " VALUES (?, ?, ?, ?, 'municipal-event-archive/1', ?, ?, ?, 'bk', ?)")
    conn.execute(segment_sql, ("a" * 64, 1, 1, 1, None, "b" * 64, "c" * 64, "d" * 64))
    conn.execute(segment_sql, ("e" * 64, 3, 3, 1, "a" * 64, "f" * 64, "0" * 64, "d" * 64))  # 2 号断口
    conn.execute("UPDATE event_clock SET high = 3 WHERE id = 0")
    conn.execute("UPDATE event_checkpoint SET delivered_through = 3, archived_through = 3, tip_id = ?", ("e" * 64,))
    conn.commit()
    conn.close()
    with pytest.raises(StoreFormatError, match="段链"):
        migrate_store(broken)


def test_default_and_prior_formats(tmp_path: _Path) -> None:
    """缺省建库=v3（表/索引闭集＋种子检查点）；v1/v2 钉版可核；未来版拒；重开不漂。"""
    db, rows, _uv = _assert_default_v3(tmp_path)
    _assert_writer_and_repository(db)
    _assert_prior_formats(tmp_path, rows, db)


def _assert_v3_identity(root: _Path, backup_target: _Path) -> None:
    """v2 真实未发信封/回执/CAS 经 v3 逐字同源（独立 SELECT/hashlib）＋备份=v2 原态。"""
    envelope = _envelope_bytes(1)
    envelope_digest = hashlib.sha256(envelope).hexdigest()
    assert migrate_store(root) == 3 and backup_target.is_file()
    with sql_ro(root / "waterprint.db") as conn:  # v3 侧逐字同源（独立 SELECT/hashlib）
        assert conn.execute("SELECT envelope_sha256, scope_key FROM event_evidence").fetchall() == [(envelope_digest, _PID)]
        assert conn.execute("SELECT envelope_bytes FROM events WHERE seq = 1").fetchone()[0] == envelope
        assert conn.execute("SELECT response_bytes FROM receipts").fetchone()[0] == b'{"snapshot_seq":1}'
        assert conn.execute("SELECT archived_through, delivered_through, tip_id FROM event_checkpoint").fetchall() == [(0, 0, None)]  # C=0、tip=NULL、D=真实连续 ACK 末号=0（未发不伪发）
    with sql_ro(root / "waterprint.db") as conn:
        row = verify_event_row(conn, 1)
    assert row.envelope.payload.design_revision_id == _VER and row.scope_key == _PID
    page = EventRepository(StoreConnections(root / "waterprint.db", admission_slots=1, wait_seconds=2)).project_range(_PID, after_seq=0, through=1, limit=10)
    assert page[0].envelope_bytes == envelope
    with sql_ro(backup_target) as conn:  # 备份=v2 原态（隔离重开独立核）
        assert conn.execute("SELECT envelope_bytes FROM events WHERE seq = 1").fetchone()[0] == envelope
        assert conn.execute("SELECT high FROM event_clock WHERE id = 0").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='event_evidence'").fetchone()[0] == 0


def _assert_wrong_root_and_stale(tmp_path: _Path) -> None:
    """错根/同根但旧备份拒升且现场保留（设计 §3.2.2 负例前两例）。"""
    # 错根：他根合法 v2 库占同名备份路径 → 拒升且现场保留
    other = tmp_path / "other"
    other.mkdir()
    assert migrate_store(other, target=2) == 2
    foreign = (other / "waterprint.db").read_bytes()
    victim = tmp_path / "victim"
    victim.mkdir()
    assert migrate_store(victim, target=2) == 2
    placed = victim / "backup-pre-upgrade-v2.db"
    placed.write_bytes(foreign)
    with pytest.raises(StoreFormatError, match="不一致"):
        migrate_store(victim)  # 首个差异列即拒（错根/漂移同路——现场保留由下行证）
    assert placed.read_bytes() == foreign and _ledger(victim / "waterprint.db")[0][-1][0] == 2  # 现场保留
    # 同根但旧：备份先取（无第 2 号的旧态）、源库再进一号 → 内容对拍拒升且现场保留
    stale = tmp_path / "stale"
    stale.mkdir()
    assert migrate_store(stale, target=2) == 2
    stale_backup = stale / "backup-pre-upgrade-v2.db"
    stale_backup.write_bytes((stale / "waterprint.db").read_bytes())
    stale_snapshot = stale_backup.read_bytes()
    conn = sqlite3.connect(stale / "waterprint.db")
    conn.execute("UPDATE event_clock SET high = 2 WHERE id = 0")
    conn.execute("INSERT INTO events (seq, project_id, envelope_bytes) VALUES (2, 'x', ?)", (b"second",))
    conn.execute("INSERT INTO outbox (seq, delivered_at) VALUES (2, NULL)")
    conn.commit()
    conn.close()
    with pytest.raises(StoreFormatError, match="不一致"):  # event_clock 水位落后＝同根但旧（首个差异列即拒）
        migrate_store(stale)
    assert stale_backup.read_bytes() == stale_snapshot  # 拒升不改现场
    rows, uv = _ledger(stale / "waterprint.db")
    assert [r[0] for r in rows] == [1, 2] and uv == 2  # 根库仍完整 v2 原样


def _assert_half_and_linked(tmp_path: _Path) -> None:
    """半件（非 SQLite）与符号链接占位拒升；链接目标与坏字节原样保留。"""
    half = tmp_path / "half"
    half.mkdir()
    assert migrate_store(half, target=2) == 2
    half_backup = half / "backup-pre-upgrade-v2.db"
    half_backup.write_bytes(b"not sqlite at all")
    with pytest.raises(StoreFormatError, match="非 SQLite"):
        migrate_store(half)
    assert half_backup.read_bytes() == b"not sqlite at all"
    linked = tmp_path / "linked"
    linked.mkdir()
    assert migrate_store(linked, target=2) == 2
    outside = tmp_path / "outside.db"
    outside.write_bytes(b"target-bytes")
    linked_backup = linked / "backup-pre-upgrade-v2.db"
    linked_backup.symlink_to(outside)
    with pytest.raises(StoreFormatError, match="符号链接"):
        migrate_store(linked)
    assert linked_backup.is_symlink() and outside.read_bytes() == b"target-bytes"  # 链接目标未触


def test_upgrade_backup_identity(tmp_path: _Path) -> None:
    """v2 真实未发信封/回执/CAS 经 v3 逐字同源＋备份身份；错根/过期/半件/链接拒升。"""
    root = tmp_path / "store"
    root.mkdir()
    assert migrate_store(root, target=2) == 2
    cas_digest = _seed_v2_workload(root)
    backup_target = root / "backup-pre-upgrade-v2.db"
    _assert_v3_identity(root, backup_target)
    assert (root / "blobs" / "sha256" / cas_digest[:2] / cas_digest).read_bytes() == _CAS_SAMPLE  # 原 CAS 只增不改
    _assert_wrong_root_and_stale(tmp_path)
    _assert_half_and_linked(tmp_path)


@pytest.mark.parametrize("link", ["object", "bucket"])
def test_upgrade_rejects_linked_cas(tmp_path: _Path, link: str) -> None:
    """UPGRADE：即使外部文件摘要相同，链接也不构成可还原的本根 CAS 引用。"""
    root = tmp_path / "store"
    root.mkdir()
    assert migrate_store(root, target=2) == 2
    digest = _seed_v2_workload(root)
    blob = root / "blobs" / "sha256" / digest[:2] / digest
    source = blob if link == "object" else blob.parent
    external = source.rename(tmp_path / "external")
    source.symlink_to(external, target_is_directory=link == "bucket")
    with pytest.raises(StoreFormatError, match="CAS"):
        migrate_store(root)
    assert _ledger(root / "waterprint.db")[1] == 2
    assert source.is_symlink() and blob.read_bytes() == _CAS_SAMPLE


@pytest.mark.parametrize("fault", [
    "high", "low", "missing-clock", "same-inode", "missing-index", "wrong-order", "no-filter",
])
def test_rejected_upgrade_keeps_v2(tmp_path: _Path, fault: str) -> None:
    """UPGRADE：拒升必须发生在提交 v3 之前；同名索引不代表列顺序和谓词相同。"""
    root = tmp_path / "store"
    root.mkdir()
    assert migrate_store(root, target=2) == 2
    _seed_v2_workload(root)
    db = root / "waterprint.db"
    backup = root / "backup-pre-upgrade-v2.db"
    if fault == "same-inode":
        os.link(db, backup)
    else:
        conn = sqlite3.connect(db)
        try:
            if fault == "missing-clock":
                conn.execute("DELETE FROM event_clock")
            elif fault in ("high", "low"):
                conn.execute("UPDATE event_clock SET high=?", (2 if fault == "high" else 0,))
            elif fault == "no-filter":
                conn.execute("DROP INDEX outbox_pending_seq")
                conn.execute("CREATE INDEX outbox_pending_seq ON outbox(seq)")
            else:
                conn.execute("DROP INDEX events_project_seq")
                if fault == "wrong-order":
                    conn.execute("CREATE INDEX events_project_seq ON events(seq, project_id)")
            conn.commit()
        finally:
            conn.close()
    with pytest.raises(StoreFormatError):
        migrate_store(root)
    with sql_ro(db) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (2,)
        assert conn.execute("SELECT version FROM schema_version ORDER BY version").fetchall() == [
            (1,), (2,),
        ]
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='event_checkpoint'").fetchall()
    if fault == "same-inode":
        assert backup.samefile(db)
    if backup.exists():
        assert _ledger(backup)[1] == 2


def test_event_upgrade_cuts(tmp_path: _Path) -> None:
    """v3 账本前后中断（自有子进程切点）：旧 WAL 提交保留；重开不重跑/不重种。"""
    before = tmp_path / "before"
    run_v3_cut(tmp_path, "before-ledger", before)
    rows, uv = _ledger(before / "waterprint.db")  # 回滚面：重开只见完整旧版
    assert [r[0] for r in rows] == [1, 2] and uv == 2
    with sql_ro(before / "waterprint.db") as conn:  # 旧 WAL 已提交帧保留（缺陷形态=丢帧）
        assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='event_evidence'").fetchone()[0] == 0
    assert (before / "backup-pre-upgrade-v2.db").is_file()  # 中断前已备份（复用核对面）
    assert migrate_store(before) == 3  # 收敛完整 v3：备份复用＋真实事件补摘要
    rows3, uv3 = _ledger(before / "waterprint.db")
    assert [r[0] for r in rows3] == [1, 2, 3] and uv3 == 3
    with sql_ro(before / "waterprint.db") as conn:
        assert conn.execute("SELECT seq, scope_key FROM event_evidence").fetchall() == [(1, "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee")]
        assert conn.execute("SELECT archived_through, delivered_through, tip_id FROM event_checkpoint").fetchall() == [(0, 0, None)]
    after = tmp_path / "after"
    run_v3_cut(tmp_path, "after-ledger", after)
    # 首次 migrate_store 本身能补做升级，不能用它证明切断前已经提交。
    with sql_ro(after / "waterprint.db") as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (3,)
        committed = conn.execute("SELECT version, applied_at FROM schema_version ORDER BY version").fetchall()
        assert [row[0] for row in committed] == [1, 2, 3]
        raw = conn.execute("SELECT envelope_bytes FROM events WHERE seq=1").fetchone()[0]
        digest = hashlib.sha256(raw).hexdigest()
        assert conn.execute("SELECT seq, envelope_sha256 FROM event_evidence").fetchall() == [(1, digest)]
    assert migrate_store(after) == 3
    with sql_ro(after / "waterprint.db") as conn:
        ledger = conn.execute("SELECT version, applied_at FROM schema_version ORDER BY version").fetchall()
        evidence = conn.execute("SELECT seq, envelope_sha256 FROM event_evidence").fetchall()
    assert len(evidence) == 1
    assert ledger == committed and evidence == [(1, digest)]
    assert migrate_store(after) == 3  # 已有 v3 普通开根：不重跑/不重种（账本与摘要不漂）
    with sql_ro(after / "waterprint.db") as conn:
        assert conn.execute("SELECT version, applied_at FROM schema_version ORDER BY version").fetchall() == ledger
        assert conn.execute("SELECT seq, envelope_sha256 FROM event_evidence").fetchall() == evidence


@pytest.mark.parametrize("driver", [
    "import os; os._exit(0)",
    "import os; print('COMMITTED after-ledger', flush=True); os._exit(1)",
])
def test_upgrade_cut_requires_commit_and_clean_exit(
    tmp_path: _Path, monkeypatch: pytest.MonkeyPatch, driver: str,
) -> None:
    """UPGRADE 对照二：仅有成功退出或仅有提交信号均不是已到达的切点。"""
    import wp2_schema_support

    monkeypatch.setattr(wp2_schema_support, "_V3_CUT_DRIVER", driver)
    with pytest.raises(AssertionError, match="提交后切点证据不符"):
        run_v3_cut(tmp_path, "after-ledger", tmp_path / "after")


def test_upgrade_cut_reaps_hung_child(tmp_path: _Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """缩短等待期限，真实子进程不退出时也必须明确报错、收回进程。"""
    import wp2_schema_support

    observed: list[subprocess.Popen[bytes]] = []
    communicate = subprocess.Popen.communicate

    def short_wait(child: subprocess.Popen[bytes], *, timeout: float) -> tuple[bytes, bytes]:
        observed.append(child)
        return communicate(child, timeout=0)

    monkeypatch.setattr(wp2_schema_support, "_V3_CUT_DRIVER", "import signal; signal.pause()")
    monkeypatch.setattr(subprocess.Popen, "communicate", short_wait)
    with pytest.raises(AssertionError, match="迁移切点等待超时"):
        run_v3_cut(tmp_path, "after-ledger", tmp_path / "after")
    assert len(observed) == 1 and observed[0].returncode == -signal.SIGKILL


def test_event_policy_fail_closed(tmp_path: _Path) -> None:
    """假设四向核对：合法值全等；缺失/未知/重复/bool/非有限/非正/类型/单位逐项拒。"""
    assumptions_dir = tmp_path / "pkg" / "assumptions"
    assumptions_dir.mkdir(parents=True)
    text = (_REPO_ROOT / "data" / "assumptions" / "municipal-storage.toml").read_text(encoding="utf-8")
    target = assumptions_dir / "municipal-storage.toml"
    target.write_text(text, encoding="utf-8")
    policy = load_storage_policy(tmp_path / "pkg")
    # 运行假设对照 docs/norms/municipal-events-delivery.md（不从产品常量导出）
    assert (policy.write_admission_slots, policy.write_wait_seconds) == (1, 2.0)
    assert (policy.event_hot_days, policy.event_hot_seq) == (30, 50000)
    assert (policy.event_batch_rows, policy.event_idle_poll_seconds) == (128, 0.25)
    assert (policy.event_stream_slots, policy.event_live_slots) == (32, 256)
    assert (policy.event_send_timeout_seconds, policy.event_replay_hold_seconds, policy.event_shutdown_seconds) == (10.0, 120.0, 30.0)
    assert (policy.event_segment_rows, policy.event_read_block_bytes) == (1024, 2097152)
    blocks = text.split("[[assumption]]")
    hot_block = next(block for block in blocks if '\nkey = "event_hot_seq"' in block)
    hot_entry = "[[assumption]]" + hot_block  # 连同分隔行整体移除（余块保持合法 TOML）
    cases: tuple[tuple[str, str, str], ...] = (
        ("缺键", text.replace(hot_entry, "", 1), "缺键"),
        ("未知键", text + '\n[[assumption]]\nkey = "event_rogue"\ndefault = 1\nunit = "条"\nsource = "探针"\nnote = "n"\ntuning_impact = "t"\n', "未知"),
        ("同名重复", text + "[[assumption]]" + hot_block.replace('key = "event_hot_seq"', 'key = "event_hot_days"'), "重复"),
        ("bool 冒整数", text.replace('key = "event_batch_rows"\ndefault = 128', 'key = "event_batch_rows"\ndefault = true'), "类型不符"),
        ("非有限", text.replace('key = "event_idle_poll_seconds"\ndefault = 0.25', 'key = "event_idle_poll_seconds"\ndefault = nan'), "非有限"),
        ("非正", text.replace('key = "event_send_timeout_seconds"\ndefault = 10', 'key = "event_send_timeout_seconds"\ndefault = 0'), "非正"),
        ("类型不符", text.replace('key = "event_hot_seq"\ndefault = 50000', 'key = "event_hot_seq"\ndefault = 50000.5'), "须整数"),
        ("单位不符", text.replace('key = "event_hot_days"\ndefault = 30\nunit = "天"', 'key = "event_hot_days"\ndefault = 30\nunit = "秒"'), "单位不符"),
        ("缺字段", text.replace('key = "event_segment_rows"', 'key = "event_segment_rows"\nrogue_field = "x"'), "字段集须恰六字段"),
    )
    for _label, mutated, needle in cases:
        target.write_text(mutated, encoding="utf-8")
        with pytest.raises(StorageUnavailable, match=needle) as rejected:
            load_storage_policy(tmp_path / "pkg")
        assert str(tmp_path / "pkg") in str(rejected.value)  # 文案含路径（脱敏面：不回显正文）
    # 运行面：拒启零监听（lifespan 拒开即不服务）且失败开根释放根锁
    settings = _settings(tmp_path, municipal_store_root=tmp_path / "store", municipal_state_dir=tmp_path / "state")
    target.write_text(text.replace(hot_entry, "", 1), encoding="utf-8")  # 覆盖 _settings 拷入的真源副本
    app = create_app(settings)
    with pytest.raises(StorageUnavailable, match="缺键"), TestClient(app):
        pass  # lifespan 开根拒绝——无套接字监听面（进程内 TestClient 不 bind）
    lock = os.open(tmp_path / "store" / "ownership.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # 不阻塞=失败开根已释放锁（§3.2.3；关闭即释放）
    finally:
        os.close(lock)
    target.unlink()
    with pytest.raises(StorageUnavailable, match="不可读"):
        load_storage_policy(tmp_path / "pkg")
