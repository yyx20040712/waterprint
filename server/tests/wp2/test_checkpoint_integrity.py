"""municipal 检查点故障边界补充镜像（WP2-B4 W6 独审漏项）。

输入:  wp2_archive_support 的真实应用/备份、真实发布与投递、文件及生命周期屏障
输出:  时钟回退、ACK 停机取消、备份存储类型、整根读隔离、活动证据损坏、
       目录同步/父链接和不透明备份 ID 的常驻断言；不改产品状态捷径。
"""

# 期望唯一来源：docs/norms/municipal-events-archive.md「故障边界对照」。
# 真实屏障取自 w6/master/probe_races.py 与 probe_publish.py；C/D/W 仍由产品
# 路径产生。负例仅破坏隔离副本或明确构造活动根损坏，不用假 ACK/UPDATE C/D。

from __future__ import annotations

import asyncio
import errno
import fcntl
import json
import os
import sqlite3
import stat
import sys
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wp2_archive_support as archive
import wp2_case_layout_support as layout
import wp2_event_support as events
import wp2_stream_support as streams
from wp2_sql_observers import sql_ro

from waterprint_server.services.municipal_event_archive import ArchiveStore
from waterprint_server.services.municipal_runtime import (
    MunicipalRuntime,
    StorageUnavailable,
    StoreIntegrityError,
)

_TIMEOUT = 30.0


def _forward_clock(monkeypatch: pytest.MonkeyPatch) -> datetime:
    """本轮固定时刻=实际 UTC 前推 40 天；零参生产时钟接缝。"""
    fixed = datetime.now(UTC) + timedelta(days=40)
    monkeypatch.setattr(
        "waterprint_server.services.municipal_checkpoint._utc_now", lambda: fixed,
    )
    return fixed


def _publish_pair(client: Any, runtime: Any) -> str:
    """两个真实 #6 版本形成 D=W=2、可裁一条且保留一条的手排前提。"""
    project_id = layout.seed_project(client, label="故障边界")
    for _ in range(2):
        events.publish_design(client, project_id)
    db = runtime.store_root / "waterprint.db"
    events.wait_until(lambda: events.delivered_through(db) == 2)
    return project_id


def _new_project_refused(client: Any) -> None:
    response = client.post(
        "/api/v2/projects", content='{"label_zh":"隔离后拒绝"}'.encode(), headers=[
        layout.JSON, ("idempotency-key", str(uuid.uuid4())), layout.AUTH,
    ])
    assert (response.status_code, response.json()["code"]) == (503, "storage_unavailable")


def _assert_isolated(client: Any, runtime: Any) -> None:
    assert runtime.connections.isolated
    events.wait_until(lambda: events.pump_stopped(runtime))
    _new_project_refused(client)


async def _subscribe_live(runtime: Any, project_id: str) -> Any:
    principal = runtime.access.authenticate(events.W2_TOKEN)
    assert principal is not None
    subscription = await runtime.hub.register(principal, project_id=project_id)
    await runtime.hub.locate(subscription, cursor_seq=None)
    while await runtime.hub.replay_block(subscription):
        pass
    return subscription


async def _bad_backfill(client: Any, project_id: str) -> None:
    stream = streams.AsgiStream(client.app, project_id, "after_seq=0")
    await stream.start()
    try:
        await stream.wait_started()
        await streams.wait_stream_closed(stream)
        assert stream.done
    finally:
        await stream.cancel()


def _locked_externally(root: Path) -> bool:
    """独立文件描述符非阻塞抢锁；被持有返回 True，不依赖本进程状态字段。"""
    with (root / "ownership.lock").open("rb") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(handle, fcntl.LOCK_UN)
        return False


def _identity(path: Path) -> tuple[int, int]:
    info = path.stat()
    return info.st_dev, info.st_ino


def test_clock_rollback_after_seal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """封存后时钟回退 2 秒不得按原计划裁剪；重试须重新核保留期。"""
    with archive.open_archive(tmp_path) as (client, runtime):
        _publish_pair(client, runtime)
        db = runtime.store_root / "waterprint.db"
        with sql_ro(db) as conn:
            raw, ack = conn.execute(
                "SELECT envelope_bytes, delivered_at FROM events JOIN outbox USING(seq)"
                " WHERE seq = 1"
            ).fetchone()
        latest = max(
            datetime.fromisoformat(json.loads(raw)["occurred_at"]),
            datetime.fromisoformat(ack),
        )
        initial = latest + timedelta(days=30, seconds=1)
        backup = archive.make_backup(runtime.store_root, tmp_path / "clock-backup")
        original_seal = ArchiveStore.seal
        sealed: list[bool] = []

        def after_seal(*args: object, **kwargs: object) -> Any:
            result = original_seal(*args, **kwargs)  # type: ignore[arg-type]
            sealed.append(True)
            return result

        def now() -> datetime:
            return initial - timedelta(seconds=2) if sealed else initial

        monkeypatch.setattr(ArchiveStore, "seal", after_seal)
        monkeypatch.setattr(
            "waterprint_server.services.municipal_checkpoint._utc_now", now,
        )
        with pytest.raises(StorageUnavailable):
            client.portal.call(runtime.checkpoint.rotate, backup)
        assert sealed and archive.bounds(runtime.store_root)["C"] == 0
        assert len(events.event_rows(db)) == 2
        monkeypatch.setattr(
            "waterprint_server.services.municipal_checkpoint._utc_now", lambda: initial,
        )
        assert client.portal.call(runtime.checkpoint.recover, backup).archived_through == 1


def test_ack_shutdown_repeated_cancellation(  # noqa: PLR0915  # 探针同款停机屏障完整顺序
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ACK 在途停机被反复取消仍持根锁；线程结束后才释放并传播取消。"""
    async def scenario() -> None:
        runtime = MunicipalRuntime(events.settings_of(tmp_path))
        stop, ready = asyncio.Event(), asyncio.Event()
        arrived, go, exited = threading.Event(), threading.Event(), threading.Event()

        async def serve() -> None:
            async with runtime.lifespan(None):
                ready.set()
                await stop.wait()

        service = asyncio.create_task(serve())
        await asyncio.wait_for(ready.wait(), _TIMEOUT)
        original_ack = runtime.pump._ack_batch  # noqa: SLF001  # 探针同款真实 ACK 切点

        def blocked(batch: Any) -> Any:
            arrived.set()
            assert go.wait(_TIMEOUT), "ACK 屏障未及时放行"
            try:
                return original_ack(batch)
            finally:
                exited.set()

        monkeypatch.setattr(runtime.pump, "_ack_batch", blocked)
        try:
            await asyncio.to_thread(events.append_system_report, runtime)
            assert await asyncio.to_thread(arrived.wait, _TIMEOUT)
            assert _locked_externally(runtime.store_root)
            stop.set()
            await asyncio.wait_for(runtime.pump._stop.wait(), _TIMEOUT)  # noqa: SLF001
            for _ in range(3):
                service.cancel()
                await asyncio.sleep(0)
            for _ in range(4):
                await asyncio.sleep(0)
            assert _locked_externally(runtime.store_root)
            assert not exited.is_set()
        finally:
            go.set()
            stop.set()
            result = (await asyncio.wait_for(
                asyncio.gather(service, return_exceptions=True), _TIMEOUT,
            ))[0]
            assert await asyncio.to_thread(exited.wait, _TIMEOUT)
        assert isinstance(result, asyncio.CancelledError)
        assert not _locked_externally(runtime.store_root)
        assert events.delivered_through(runtime.store_root / "waterprint.db") == 1

    asyncio.run(scenario())


@pytest.mark.parametrize("mode", ["envelope-text", "clock-text"])
def test_backup_storage_types_hold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    """TEXT 信封和非整数时钟即使 SQLite 可写也不是覆盖证据；TypeError 不得漏出。"""
    with archive.open_archive(tmp_path) as (client, runtime):
        _publish_pair(client, runtime)
        backup = archive.make_backup(runtime.store_root, tmp_path / f"typed-{mode}")
        _forward_clock(monkeypatch)
        conn = sqlite3.connect(backup / "waterprint.db")
        try:
            if mode == "envelope-text":
                conn.execute(
                    "UPDATE events SET envelope_bytes = CAST(envelope_bytes AS TEXT) WHERE seq = 1"
                )
                assert conn.execute(
                    "SELECT typeof(envelope_bytes), length(envelope_bytes) FROM events WHERE seq = 1"
                ).fetchone()[0] == "text"
            else:
                conn.execute("UPDATE event_clock SET high = 'not-an-integer' WHERE id = 0")
                assert conn.execute(
                    "SELECT typeof(high) FROM event_clock WHERE id = 0"
                ).fetchone()[0] == "text"
            conn.commit()
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.close()
        archive.reseal_backup(backup)
        with pytest.raises(StorageUnavailable):
            client.portal.call(runtime.checkpoint.rotate, backup)
        state = archive.bounds(runtime.store_root)
        assert state["C"] == 0 and state["rotation_id"] is not None and state["write_hold"]
        assert len(events.event_rows(runtime.store_root / "waterprint.db")) == 2


@pytest.mark.parametrize("reader", ["sse", "pull"])
def test_scope_damage_isolates_all_readers(
    tmp_path: Path, reader: str,
) -> None:
    """D=W 后作用域矛盾经 #27 补发或 #28 分页发现时终止其他订阅并封根。"""
    with archive.open_archive(tmp_path) as (client, runtime):
        pid = layout.seed_project(client, label="作用域甲")
        other = layout.seed_project(client, label="作用域乙")
        events.publish_design(client, pid)
        db = runtime.store_root / "waterprint.db"
        events.wait_until(lambda: events.delivered_through(db) == 1)
        bystander = client.portal.call(_subscribe_live, runtime, other)
        events.tamper_event_scope(db, 1, other)
        if reader == "sse":
            client.portal.call(_bad_backfill, client, pid)
        else:
            page = events.pull_page(client, pid)
            assert (page.status_code, page.json()["code"]) == (500, "internal_error")
        assert bystander.state == "released" and bystander.termination_signal.is_set()
        assert runtime.hub.active_subscriptions() == 0
        _assert_isolated(client, runtime)


@pytest.mark.parametrize("mode", ["head", "receipt"])
def test_active_version_evidence_isolates_rotation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    """合法备份后活动头错配或目标原回执丢失，轮转不得推进且须整根隔离。"""
    with archive.open_archive(tmp_path) as (client, runtime):
        pid = layout.seed_project(client, label="活动证据")
        design_a, design_b = (layout.seed_design(client, project_id=pid) for _ in range(2))
        revision_ids: list[str] = []
        for design_id in (design_a, design_b):
            made = layout.post_version(
                client, f"/api/v2/process-designs/{design_id}/revisions",
                key=str(uuid.uuid4()), body=layout.MIN_BODY,
            )
            assert made.status_code == 200
            revision_ids.append(made.json()["design_revision"]["design_revision_id"])
        db = runtime.store_root / "waterprint.db"
        events.wait_until(lambda: events.delivered_through(db) == 2)
        backup = archive.make_backup(runtime.store_root, tmp_path / f"active-{mode}")
        _forward_clock(monkeypatch)
        conn = sqlite3.connect(db)
        try:
            if mode == "head":
                assert conn.execute(
                    "UPDATE aggregates SET head_version_id = ?"
                    " WHERE aggregate_id = ? AND head_revision = 1",
                    (revision_ids[1], design_a),
                ).rowcount == 1  # 同 revision，既有复合 FK 仍成立。
            else:
                request_id = conn.execute(
                    "SELECT winning_request_id FROM versions WHERE version_id = ?",
                    (revision_ids[0],),
                ).fetchone()[0]
                assert conn.execute(
                    "DELETE FROM receipts WHERE original_request_id = ?", (request_id,),
                ).rowcount == 1
            conn.commit()
        finally:
            conn.close()
        with pytest.raises(StoreIntegrityError):
            client.portal.call(runtime.checkpoint.rotate, backup)
        assert archive.bounds(runtime.store_root)["C"] == 0
        assert len(events.event_rows(db)) == 2
        _assert_isolated(client, runtime)


def test_archive_directory_fsync_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """event-archive 自身持续 EIO 时 mkdir 可成功但不得封根；复验也不能绕过。"""
    with archive.open_archive(tmp_path) as (client, runtime):
        _publish_pair(client, runtime)
        backup = archive.make_backup(runtime.store_root, tmp_path / "fsync-backup")
        _forward_clock(monkeypatch)
        target = runtime.store_root / "event-archive"
        target.mkdir()
        identity = _identity(target)
        original_fsync = os.fsync
        hits: list[int] = []

        def fail(fd: int) -> None:
            info = os.fstat(fd)
            if stat.S_ISDIR(info.st_mode) and (info.st_dev, info.st_ino) == identity:
                hits.append(fd)
                raise OSError(errno.EIO, os.strerror(errno.EIO))
            original_fsync(fd)

        monkeypatch.setattr(os, "fsync", fail)
        with pytest.raises(StorageUnavailable):
            client.portal.call(runtime.checkpoint.rotate, backup)
        assert hits and (target / "segments").is_dir()
        assert archive.bounds(runtime.store_root)["C"] == 0
        first_hits = len(hits)
        with pytest.raises(StorageUnavailable):
            client.portal.call(runtime.checkpoint.recover, backup)
        assert len(hits) > first_hits and archive.bounds(runtime.store_root)["C"] == 0
        monkeypatch.setattr(os, "fsync", original_fsync)
        assert client.portal.call(runtime.checkpoint.recover, backup).archived_through == 1


def test_parent_symlink_has_no_write_side_effect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """任一归档父级为链接即拒写，链接目标不得出现段或目录。"""
    with archive.open_archive(tmp_path) as (client, runtime):
        _publish_pair(client, runtime)
        backup = archive.make_backup(runtime.store_root, tmp_path / "link-backup")
        _forward_clock(monkeypatch)
        outside = tmp_path / "outside"
        (outside / "segments").mkdir(parents=True)
        (runtime.store_root / "event-archive").symlink_to(outside, target_is_directory=True)
        with pytest.raises(StoreIntegrityError):
            client.portal.call(runtime.checkpoint.rotate, backup)
        assert list((outside / "segments").iterdir()) == []
        assert archive.bounds(runtime.store_root)["C"] == 0


def test_opaque_backup_id_survives_bound_staging_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """daily:* 备份 ID 绑定后遇一次 staging fsync 故障，recover 同副本才放行。"""
    with archive.open_archive(tmp_path) as (client, runtime):
        _publish_pair(client, runtime)
        backup = archive.make_backup(runtime.store_root, tmp_path / "named-backup")
        manifest_path = backup / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["backup_id"] = "daily:2026-12-13"
        manifest_path.write_text(json.dumps(
            manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ), encoding="utf-8")
        archive.reseal_backup(backup)
        _forward_clock(monkeypatch)
        identity = _identity(runtime.store_root / "staging")
        original_fsync = os.fsync
        fired: list[bool] = []

        def fail_once(fd: int) -> None:
            info = os.fstat(fd)
            matches = stat.S_ISDIR(info.st_mode) and (info.st_dev, info.st_ino) == identity
            if matches and not fired:
                fired.append(True)
                raise OSError(errno.EIO, os.strerror(errno.EIO))
            original_fsync(fd)

        monkeypatch.setattr(os, "fsync", fail_once)
        with pytest.raises(StorageUnavailable):
            client.portal.call(runtime.checkpoint.rotate, backup)
        rotation = archive.bounds(runtime.store_root)["rotation_id"]
        assert fired and isinstance(rotation, str) and "|daily:2026-12-13:" in rotation
        monkeypatch.setattr(os, "fsync", original_fsync)
        assert client.portal.call(runtime.checkpoint.recover, backup).archived_through == 1
        with sql_ro(runtime.store_root / "waterprint.db") as conn:
            segment_id = conn.execute("SELECT tip_id FROM event_checkpoint").fetchone()[0]
        segment_manifest = json.loads((
            runtime.store_root / "event-archive" / "segments" / segment_id / "manifest.json"
        ).read_text(encoding="utf-8"))
        assert segment_manifest["backup_id"] == "daily:2026-12-13"


def _break_active_source(root: Path, mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """只动活动根，不碰已验证的副本；版本断号样本仍满足现有外键。"""
    db = root / "waterprint.db"
    with sql_ro(db) as conn:
        raw_event = conn.execute("SELECT envelope_bytes FROM events WHERE seq=1").fetchone()[0]
        version, digest = conn.execute(
            "SELECT version_id, blob_digest FROM versions WHERE winning_request_id = ?",
            (json.loads(raw_event)["payload"]["request_id"],),
        ).fetchone()
    blob = root / "blobs" / "sha256" / digest[:2] / digest
    if mode == "cas-bytes":
        raw = blob.read_bytes()
        blob.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        return
    if mode == "cas-read":
        original = Path.open

        def unreadable(path: Path, *args: Any, **kwargs: Any) -> Any:
            if path == blob:
                raise OSError(errno.EIO, "CAS read failed")
            return original(path, *args, **kwargs)

        monkeypatch.setattr(Path, "open", unreadable)
        return
    statements = {
        "empty-head": "UPDATE aggregates SET head_version_id=NULL, head_revision=NULL"
                      " WHERE head_version_id=?",
        "gap": "UPDATE versions SET revision=2 WHERE version_id=?",
        "source": "UPDATE versions SET winning_request_id='other' WHERE version_id=?",
        "length": "UPDATE versions SET byte_length=byte_length+1 WHERE version_id=?",
        "media": "UPDATE receipts SET response_bytes=CAST(response_bytes AS TEXT)"
                 " WHERE stored_result_ref=?",
        "reference": "UPDATE receipts SET stored_result_ref='other' WHERE stored_result_ref=?",
    }
    writer = sqlite3.connect(db)
    try:
        assert writer.execute(statements[mode], (version,)).rowcount == 1
        if mode == "gap":
            assert writer.execute(
                "UPDATE aggregates SET head_revision=2 WHERE head_version_id=?", (version,),
            ).rowcount == 1
        assert not writer.execute("PRAGMA foreign_key_check").fetchall()
        writer.commit()
    finally:
        writer.close()


@pytest.mark.parametrize("mode", [
    "empty-head", "gap", "source", "length", "media", "reference", "cas-bytes", "cas-read",
])
def test_verified_backup_cannot_mask_active_damage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    """副本仍然有效，活动证据已损坏；必须隔离而不是仅阻断本轮维护。"""
    from waterprint_server.services.municipal_event_backup import verify_backup_coverage

    with archive.open_archive(tmp_path) as (client, runtime):
        _publish_pair(client, runtime)
        root = runtime.store_root
        backup = archive.make_backup(root, tmp_path / "verified")
        assert verify_backup_coverage(root, backup, 2).delivered_through == 2
        _forward_clock(monkeypatch)
        before = archive.hot_snapshot(root)
        _break_active_source(root, mode, monkeypatch)
        with pytest.raises(StoreIntegrityError):
            client.portal.call(runtime.checkpoint.rotate, backup)
        _assert_isolated(client, runtime)
        state = archive.bounds(root)
        assert (state["C"], state["D"], state["W"]) == (0, 2, 2)
        assert archive.hot_snapshot(root) == before
