"""municipal 归档检查点常驻行为镜像（WP2-B4 W6）。

输入:  wp2_archive_support 独立备份与缩窗真工厂、真实 EventWriter/OutboxPump、
       wp2_case_layout_support 真实命令、wp2_stream_* 真实 #27/#28 入口
输出:  H2 连续前缀与默认边界、备份资格、双段封存链、回滚与读者保护、
       原回执及真实归档后的 H3/快照恢复断言；另含 ACK 错位开根拒绝。
"""

# 期望唯一来源：docs/norms/municipal-events.md ARCHIVE/H2/H3 与
# docs/norms/municipal-events-archive.md。C/D/W 只能经产品路径推进；故障样本
# 仅破坏独立副本或明确构造开根负例，不用 verified=True、假 ACK 或 UPDATE C/D。

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest
import wp2_archive_support as archive
import wp2_case_layout_support as layout
import wp2_event_support as events
import wp2_stream_faces as faces
import wp2_stream_support as streams
from waterprint.contracts.canonical_json import canonicalize_json
from wp2_sql_observers import sql_ro

from waterprint_server.services.municipal_migration import StoreFormatError, migrate_store
from waterprint_server.services.municipal_runtime import StorageUnavailable, StoreIntegrityError
from waterprint_server.services.municipal_uow import UnitOfWork

_DATA = Path(__file__).resolve().parents[3] / "data"
_OLD = "2026-04-01T00:00:00.000000Z"
_OLD_ACK = "2026-04-02T00:00:00.000000Z"
_NOW = datetime(2026, 6, 30, tzinfo=UTC)
_CUTOFF = "2026-05-31T00:00:00.000000Z"


def _advance_clock(monkeypatch: pytest.MonkeyPatch, value: datetime = _NOW) -> None:
    """只替换检查点服务端时钟；调用者不能向 rotate 传生产时刻。"""
    import waterprint_server.services.municipal_checkpoint as checkpoint

    monkeypatch.setattr(checkpoint, "_utc_now", lambda: value)


def _ack_clock(monkeypatch: pytest.MonkeyPatch, stamps: list[str]) -> None:
    """逐条真实 ACK 使用受控服务端时刻；open_archive 强制每批一条。"""
    import waterprint_server.services.municipal_outbox as outbox

    values = iter(stamps)
    monkeypatch.setattr(outbox, "_utc_now", lambda: next(values))


def _delivered(root: Path, through: int) -> None:
    events.wait_until(lambda: archive.bounds(root)["D"] == through,
                      message=f"真实投递未确认到 {through}")


def _rotate(client: Any, runtime: Any, backup: Path | None) -> Any:
    return client.portal.call(runtime.checkpoint.rotate, backup)


def _assert_expired(response: Any, *, archived: int, watermark: int) -> None:
    _assert_expired_payload(response.status_code, response.json(),
                            archived=archived, watermark=watermark)


def _assert_expired_payload(
    status: int, payload: dict[str, Any], *, archived: int, watermark: int,
) -> None:
    assert (status, payload["code"], payload["retryable"]) == (
        409, "event_cursor_expired", False)
    assert payload["details"] == {
        "oldest_available_seq": archived + 1, "watermark": watermark,
        "resync_required": True,
    }


def test_union_and_contiguous_prefix(  # noqa: PLR0915  # H2 手排矩阵与真实样本同一镜像
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """H2 并集、临界、乱序和首个不合格即停；默认五万边界走纯判定。"""
    from waterprint_server.services.municipal_checkpoint import _upper_bound
    from waterprint_server.services.municipal_event_policy import load_storage_policy
    from waterprint_server.services.municipal_event_store import EventBounds

    policy = load_storage_policy(_DATA)

    def bounds(watermark: int, delivered: int) -> EventBounds:
        return EventBounds(watermark=watermark, delivered_through=delivered,
                           archived_through=0, tip_id=None, rotation_id=None, write_hold=None)

    assert _upper_bound(bounds(50_000, 50_000), policy, 50_000, None) == 0
    assert _upper_bound(bounds(50_001, 50_001), policy, 50_001, None) == 1
    assert _upper_bound(bounds(2, 2), policy, 2, None) == 0
    isolated = replace(policy, event_hot_seq=3, event_segment_rows=100)
    sample = EventBounds(0, 7, 8, None, None, None)
    assert _upper_bound(sample, isolated, 6, None) == 5
    assert _upper_bound(sample, isolated, 6, 3) == 3
    assert _upper_bound(sample, isolated, 2, None) == 2

    with archive.open_archive(tmp_path, hot=3, segment=100) as (client, runtime):
        root = runtime.store_root
        pid = layout.seed_project(client, label="H2")
        _ack_clock(monkeypatch, [_OLD_ACK, _OLD_ACK, _OLD_ACK, _CUTOFF,
                                 _OLD_ACK, _OLD_ACK, _OLD_ACK])
        _advance_clock(monkeypatch)
        occurred = [_OLD, _OLD, _OLD, _CUTOFF, _OLD, _OLD]
        for seq, stamp in enumerate(occurred, start=1):
            assert archive.append_at(runtime, pid, stamp) == seq
            _delivered(root, seq)
        backup = archive.make_backup(root, tmp_path / "backup-h2")
        assert archive.bounds(root) == {"C": 0, "D": 6, "W": 6, "tip_id": None,
                                        "rotation_id": None, "write_hold": None}
        assert archive.append_at(runtime, pid, _OLD) == 7
        _delivered(root, 7)
        events.hold_gate(runtime, "scan")
        events.wait_gate_entered(runtime, "scan")
        assert archive.append_at(runtime, pid, _OLD) == 8
        originals = dict(events.event_rows(root / "waterprint.db"))
        result = _rotate(client, runtime, backup)
        assert result.archived_through == 3
        current = archive.bounds(root)
        assert (current["C"], current["D"], current["W"]) == (3, 7, 8)
        hot = archive.hot_snapshot(root)
        assert [[row[0] for row in hot[table]] for table in
                ("events", "event_evidence", "outbox")] == [[4, 5, 6, 7, 8]] * 3
        with sql_ro(root / "waterprint.db") as conn:
            segment = conn.execute(
                "SELECT segment_id, first_seq, last_seq, previous_id,"
                " data_sha256, ordered_sha256 FROM event_segments"
            ).fetchone()
        archive.assert_segment(root, segment, originals, dict.fromkeys((1, 2, 3), _OLD_ACK))

    with archive.open_archive(tmp_path, name="pending", hot=1) as (client, runtime):
        root = runtime.store_root
        pid = layout.seed_project(client, label="连续前缀")
        _ack_clock(monkeypatch, [_OLD_ACK, _OLD_ACK])
        assert archive.append_at(runtime, pid, _OLD) == 1
        _delivered(root, 1)
        backup = archive.make_backup(root, tmp_path / "backup-pending")
        events.hold_gate(runtime, "scan")
        events.wait_gate_entered(runtime, "scan")
        assert archive.append_at(runtime, pid, _OLD) == 2
        assert _rotate(client, runtime, backup).archived_through == 1
        assert archive.bounds(root)["C"] == 1
        assert [row[0] for row in archive.hot_snapshot(root)["events"]] == [2]


def test_backup_coverage(  # noqa: PLR0915  # 每种坏副本必须在独立健康根完整取证
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """缺备份等待；坏副本各自在健康根拒绝；Db 边界与作用域损坏不越过。"""
    _advance_clock(monkeypatch)
    modes = ("missing", "missing-marker", "wrong-marker", "wrong-receipt", "wrong-db")
    for mode in modes:
        _ack_clock(monkeypatch, [_OLD_ACK] * 3)
        with archive.open_archive(tmp_path, name=f"backup-{mode}", hot=1) as (client, runtime):
            root = runtime.store_root
            pid = layout.seed_project(client, label=f"备份-{mode}")
            for seq in (1, 2, 3):
                assert archive.append_at(runtime, pid, _OLD) == seq
                _delivered(root, seq)
            valid = archive.make_backup(root, tmp_path / f"valid-{mode}")
            if mode == "missing":
                assert _rotate(client, runtime, None).archived_through == 0
                candidate = tmp_path / "missing-backup"
            else:
                candidate = tmp_path / f"broken-{mode}"
                shutil.copytree(valid, candidate)
                if mode == "missing-marker":
                    (candidate / "COMPLETE").unlink()
                elif mode == "wrong-marker":
                    (candidate / "COMPLETE").write_bytes(canonicalize_json({
                        "backup_id": str(uuid.uuid4()), "manifest_sha256": "0" * 64,
                    }))
                else:
                    conn = sqlite3.connect(candidate / "waterprint.db")
                    try:
                        if mode == "wrong-receipt":
                            cursor = conn.execute("UPDATE receipts SET response_bytes = ?",
                                                  (b'{"changed":true}',))
                            assert cursor.rowcount >= 1
                        else:
                            conn.execute("UPDATE events SET envelope_bytes = ? WHERE seq = 2",
                                         (b"{}",))
                        conn.commit()
                        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    finally:
                        conn.close()
                    archive.reseal_backup(candidate)
            with pytest.raises(StorageUnavailable):
                _rotate(client, runtime, candidate)
            assert archive.bounds(root)["C"] == 0

    _ack_clock(monkeypatch, [_OLD_ACK] * 3)
    with archive.open_archive(tmp_path, name="backup-boundary", hot=1) as (client, runtime):
        root = runtime.store_root
        pid = layout.seed_project(client, label="备份边界")
        assert archive.append_at(runtime, pid, _OLD) == 1
        _delivered(root, 1)
        stale = archive.make_backup(root, tmp_path / "backup-stale")
        for seq in (2, 3):
            assert archive.append_at(runtime, pid, _OLD) == seq
            _delivered(root, seq)
        outdated = archive.make_backup(root, tmp_path / "backup-outdated")
        assert _rotate(client, runtime, stale).archived_through == 1
        with pytest.raises(StorageUnavailable):
            _rotate(client, runtime, outdated)  # C=0 副本不能覆盖已推进的 C=1。
        assert archive.bounds(root)["C"] == 1

    _ack_clock(monkeypatch, [_OLD_ACK] * 2)
    with archive.open_archive(tmp_path, name="backup-scope", hot=1) as (client, runtime):
        root = runtime.store_root
        pid = layout.seed_project(client, label="作用域损坏")
        for seq in (1, 2):
            assert archive.append_at(runtime, pid, _OLD) == seq
            _delivered(root, seq)
        valid = archive.make_backup(root, tmp_path / "backup-scope-valid")
        events.tamper_event_scope(root / "waterprint.db", 1, str(uuid.uuid4()))
        with pytest.raises(StoreIntegrityError):
            _rotate(client, runtime, valid)
        assert archive.bounds(root)["C"] == 0


def test_sealed_chain_roundtrip(  # noqa: PLR0915  # 双段逐字节对照与篡改矩阵不拆分
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """真实两段链逐字节回读；改字节、半行、错序、未封存和开根均拒绝。"""
    _ack_clock(monkeypatch, [_OLD_ACK] * 4)
    _advance_clock(monkeypatch)
    originals: dict[int, bytes] = {}
    with archive.open_archive(tmp_path, hot=1, segment=2) as (client, runtime):
        root = runtime.store_root
        pid = layout.seed_project(client, label="双段链")
        for seq in (1, 2):
            assert archive.append_at(runtime, pid, _OLD) == seq
            _delivered(root, seq)
            originals.update(events.event_rows(root / "waterprint.db"))
        events.hold_gate(runtime, "scan")
        events.wait_gate_entered(runtime, "scan")
        assert archive.append_at(runtime, pid, _OLD) == 3  # 预留热区尾部：W=3,D=2。
        originals.update(events.event_rows(root / "waterprint.db"))
        first_backup = archive.make_backup(root, tmp_path / "backup-one")
        assert _rotate(client, runtime, first_backup).archived_through == 2
        events.release_gate(runtime, "scan")
        assert archive.append_at(runtime, pid, _OLD) == 4
        _delivered(root, 4)
        originals.update(events.event_rows(root / "waterprint.db"))
        events.hold_gate(runtime, "scan")
        events.wait_gate_entered(runtime, "scan")
        assert archive.append_at(runtime, pid, _OLD) == 5  # 第二段同样保留一条热事件。
        second_backup = archive.make_backup(root, tmp_path / "backup-two")
        assert _rotate(client, runtime, second_backup).archived_through == 4
        with sql_ro(root / "waterprint.db") as conn:
            rows = conn.execute(
                "SELECT segment_id, first_seq, last_seq, previous_id,"
                " data_sha256, ordered_sha256 FROM event_segments ORDER BY first_seq"
            ).fetchall()
        assert len(rows) == 2 and rows[0][3] is None and rows[1][3] == rows[0][0]
        from waterprint_server.services.municipal_event_archive import ArchiveStore

        store = ArchiveStore(root)
        with sql_ro(root / "waterprint.db") as conn:
            store.verify_chain(conn)
        for row in rows:
            archive.assert_segment(root, row, originals, dict.fromkeys(originals, _OLD_ACK))

        second = root / "event-archive" / "segments" / rows[1][0]
        mutations = [
            ("events.ndjson", lambda raw: raw[:-2] + bytes([raw[-2] ^ 1]) + raw[-1:]),
            ("events.ndjson", lambda raw: raw + b'{"seq":'),
            ("index.ndjson", lambda raw: b"\n".join(
                [*reversed(raw.rstrip(b"\n").split(b"\n")), b""])),
            ("manifest.json", lambda raw: raw.replace(
                f'"previous_id":"{rows[0][0]}"'.encode(), b'"previous_id":null')),
        ]
        for name, mutate in mutations:
            path = second / name
            raw = path.read_bytes()
            try:
                changed = mutate(raw)
                assert changed != raw, f"故障样本未实际改变 {name}"
                path.write_bytes(changed)
                with sql_ro(root / "waterprint.db") as conn, pytest.raises(StoreIntegrityError):
                    store.verify_chain(conn)
            finally:
                path.write_bytes(raw)
        sealed = second / "SEALED"
        raw_seal = sealed.read_bytes()
        try:
            sealed.unlink()
            with sql_ro(root / "waterprint.db") as conn, pytest.raises(StoreIntegrityError):
                store.verify_chain(conn)
            with pytest.raises(StoreFormatError):
                migrate_store(root)
        finally:
            sealed.write_bytes(raw_seal)


def test_rollback_and_reader_pin(  # noqa: PLR0915  # 回滚、恢复与读者状态按持久次序串联
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """边界提交前故障整笔回滚；recover 重试完成，读者释放后合格前缀放行。"""
    _ack_clock(monkeypatch, [_OLD_ACK] * 6)
    _advance_clock(monkeypatch)
    with archive.open_archive(tmp_path, hot=1, segment=100) as (client, runtime):
        root = runtime.store_root
        pid = layout.seed_project(client, label="回滚与读者")
        for seq in (1, 2):
            assert archive.append_at(runtime, pid, _OLD) == seq
            _delivered(root, seq)
        events.hold_gate(runtime, "scan")
        events.wait_gate_entered(runtime, "scan")
        assert archive.append_at(runtime, pid, _OLD) == 3  # W=3,D=2，C=2 仍留一热号。
        backup = archive.make_backup(root, tmp_path / "backup-rollback")
        before = archive.hot_snapshot(root)
        original_commit = UnitOfWork.commit
        fired: list[bool] = []

        def fail_boundary(uow: UnitOfWork) -> None:
            archived = uow.execute(
                "SELECT archived_through FROM event_checkpoint WHERE id = 0").fetchone()[0]
            if archived > 0 and not fired:
                fired.append(True)
                raise StorageUnavailable("测试注入：边界 COMMIT 前失败")
            original_commit(uow)

        monkeypatch.setattr(UnitOfWork, "commit", fail_boundary)
        with pytest.raises(StorageUnavailable):
            _rotate(client, runtime, backup)
        monkeypatch.setattr(UnitOfWork, "commit", original_commit)
        assert fired and archive.bounds(root)["C"] == 0
        assert archive.hot_snapshot(root) == before
        with sql_ro(root / "waterprint.db") as conn:
            assert conn.execute("SELECT count(*) FROM event_segments").fetchone()[0] == 0
        recovered = client.portal.call(runtime.checkpoint.recover, backup)
        assert recovered.archived_through == 2
        assert archive.bounds(root)["write_hold"] is None
        events.release_gate(runtime, "scan")  # 后继真实 ACK 前必须放行投递器。

        assert archive.append_at(runtime, pid, _OLD) == 4
        _delivered(root, 4)
        assert archive.append_at(runtime, pid, _OLD) == 5  # 为 C=4 预留热号。
        pinned_backup = archive.make_backup(root, tmp_path / "backup-pinned")
        principal = runtime.access.authenticate(events.AUTH[1].removeprefix("Bearer "))
        assert principal is not None

        async def reader_face() -> None:
            sub = await runtime.hub.register(principal, project_id=pid)
            try:
                await runtime.hub.locate(sub, cursor_seq=2)
                assert runtime.hub.protection().through == 2
                assert (await runtime.checkpoint.rotate(pinned_backup)).archived_through == 2
                assert archive.bounds(root)["C"] == 2
            finally:
                runtime.hub.unregister(sub)

        client.portal.call(reader_face)
        assert _rotate(client, runtime, pinned_backup).archived_through == 4
        assert archive.append_at(runtime, pid, _OLD) == 6
        _delivered(root, 6)
        staged_backup = archive.make_backup(root, tmp_path / "backup-staged")

        async def staged_face() -> None:
            sub = await runtime.hub.register(principal, project_id=pid)
            try:
                assert (await runtime.checkpoint.rotate(staged_backup)).archived_through == 4
            finally:
                runtime.hub.unregister(sub)

        client.portal.call(staged_face)
        assert _rotate(client, runtime, staged_backup).archived_through == 5

        async def after_commit() -> None:
            latest = await runtime.hub.register(principal, project_id=pid)
            try:
                await runtime.hub.locate(latest, cursor_seq=5)
                assert latest.start_seq == 5
            finally:
                runtime.hub.unregister(latest)

        client.portal.call(after_commit)


def test_original_receipts_survive(  # noqa: PLR0915  # 原回执与真实 H3 恢复共享同一归档根
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """真实归档保留成功/终局错误原回执，并以真实 C/W 验 H3 与快照恢复。"""
    monkeypatch.setattr("fastapi.routing._PING_INTERVAL", 0.2)
    _advance_clock(monkeypatch, datetime.now(UTC) + timedelta(days=31))
    with archive.open_archive(tmp_path, hot=3, segment=3) as (client, runtime):
        root = runtime.store_root
        db = root / "waterprint.db"
        pid_a = layout.seed_project(client, label="原回执甲")
        pid_b = layout.seed_project(client, label="原回执乙")
        design_id = layout.seed_design(client, project_id=pid_a)
        path = f"/api/v2/process-designs/{design_id}/revisions"
        success_key = str(uuid.uuid4())
        success = layout.post_version(client, path, key=success_key, body=layout.MIN_BODY)
        assert success.status_code == 200
        error_key = str(uuid.uuid4())
        terminal = layout.post_version(client, path, key=error_key, body=layout.MIN_BODY)
        assert (terminal.status_code, terminal.json()["code"]) == (422, "save_base_required")
        project_order = (pid_b, pid_a, pid_a, pid_b, pid_a, pid_b, pid_a)
        for seq, pid in enumerate(project_order, start=2):
            assert archive.append_at(runtime, pid, _OLD) == seq
            _delivered(root, seq)
        backup = archive.make_backup(root, tmp_path / "backup-receipts")
        receipts_before = archive.receipt_bytes(root)
        assert _rotate(client, runtime, backup).archived_through == 3
        assert archive.receipt_bytes(root) == receipts_before

        replay = layout.post_version(client, path, key=success_key, body=layout.MIN_BODY)
        assert (replay.status_code, replay.content) == (success.status_code, success.content)
        assert replay.headers["ETag"] == success.headers["ETag"]
        assert replay.headers["Idempotency-Replayed"] == "true"
        error_replay = layout.post_version(client, path, key=error_key, body=layout.MIN_BODY)
        assert (error_replay.status_code, error_replay.content) == (
            terminal.status_code, terminal.content)
        assert error_replay.headers["Idempotency-Replayed"] == "true"
        conflict = layout.post_version(client, path, key=success_key, body=layout.ONE_BODY)
        assert (conflict.status_code, conflict.json()["code"]) == (409, "idempotency_conflict")

        _assert_expired(events.pull_page(client, pid_a, after_seq="2"), archived=3, watermark=8)
        first = events.pull_page(client, pid_a, after_seq="0")
        assert (first.status_code, events.page_seqs(first), first.json()["snapshot_seq"]) == (
            200, [4, 6, 8], 8)
        assert events.pull_page(client, pid_a).json() == first.json()
        assert events.pull_page(client, pid_a, after_seq="3").json() == first.json()
        assert events.page_seqs(events.pull_page(client, pid_a, after_seq="8")) == []
        assert events.pull_page(client, pid_a, after_seq="9").status_code == 422

        async def stream_expired() -> None:
            for query, header in (("after_seq=2", None), ("", "0"), ("after_seq=0", "0")):
                headers = [] if header is None else [("Last-Event-ID", header)]
                status, body = await streams.asgi_get(
                    client.app, f"/api/v2/projects/{pid_a}/events", query, headers=headers)
                _assert_expired_payload(status, json.loads(body), archived=3, watermark=8)

        client.portal.call(stream_expired)
        snapshot = client.get(f"/api/v2/projects/{pid_a}", headers=[events.AUTH])
        assert snapshot.json()["snapshot_seq"] == 8
        assert archive.append_at(runtime, pid_a, _OLD) == 9
        rows = dict(events.event_rows(db))

        async def resync() -> None:
            fired = faces.arm_locate_barriers(monkeypatch, [
                ("SELECT owner_id FROM projects",
                 lambda: archive.append_at(runtime, pid_b, _OLD)),
                ("SELECT high FROM event_clock",
                 lambda: archive.append_at(runtime, pid_a, _OLD)),
            ])
            await faces.resync_stream_face(client.app, db, rows, pid_a, fired)

        client.portal.call(resync)
        assert archive.bounds(root)["W"] == 11


def test_backup_copy_evidence(tmp_path: Path) -> None:
    """同长 CAS、头 ID 与关联版本删除在可靠重签后仍须拒绝。"""
    archive.assert_copy_evidence(tmp_path)


def test_ack_hole_rejected_on_open(tmp_path: Path) -> None:
    """D=1 但仅 2 号已确认的 ACK 错位不得开根，也不得被计数巧合掩盖。"""
    with archive.open_archive(tmp_path, hot=1) as (client, runtime):
        root = runtime.store_root
        pid = layout.seed_project(client, label="ACK 错位")
        assert archive.append_at(runtime, pid, _OLD) == 1
        _delivered(root, 1)
        events.hold_gate(runtime, "scan")
        events.wait_gate_entered(runtime, "scan")
        assert archive.append_at(runtime, pid, _OLD) == 2
    conn = sqlite3.connect(root / "waterprint.db")
    try:
        conn.execute("UPDATE outbox SET delivered_at = (SELECT delivered_at FROM outbox"
                     " WHERE seq = 1) WHERE seq = 2")
        conn.execute("UPDATE outbox SET delivered_at = NULL WHERE seq = 1")
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(StoreFormatError):
        migrate_store(root)
    with sql_ro(root / "waterprint.db") as conn:
        assert conn.execute("SELECT seq, delivered_at IS NULL FROM outbox ORDER BY seq"
                            ).fetchall() == [(1, 1), (2, 0)]
