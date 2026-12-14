"""municipal 检查点与订阅登记的并发、取消和故障协调镜像。

输入:  独立真实备份、TestClient/投递器、生产检查点与异步订阅入口；文件、SQL
       事务和 asyncio 锁的明确屏障；tmp_path 中保留的隔离运行根
输出:  半段重试、最终 BEGIN/COMMIT 取消、并发登记与停机排空、提交歧义重开、
       读者延期、恢复证据绑定、欠确认等待、登记名额及故障分类断言。
"""

# 期望来源：docs/norms/municipal-events-archive.md「资格、读者和原命令」及
# 「故障边界对照」。不直改 C/D，不伪造备份证明，不代替 W7 子进程中断矩阵。

from __future__ import annotations

import asyncio
import errno
import json
import os
import shutil
import sqlite3
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wp2_case_layout_support as layout
import wp2_event_support as events
from wp2_sql_observers import sql_ro

from waterprint_server.municipal import create_app
from waterprint_server.services.municipal_runtime import StorageUnavailable, StoreIntegrityError
from waterprint_server.services.municipal_uow import UnitOfWork

_TIMEOUT = 30.0
_OLD = "2026-04-01T00:00:00.000000Z"


def _advance_clock(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    """从本轮真实 ACK 采样并固定一个超过 30 天的感知 UTC 时刻。"""
    with sql_ro(root / "waterprint.db") as conn:
        stamps = [str(row[0]) for row in conn.execute(
            "SELECT delivered_at FROM outbox WHERE delivered_at IS NOT NULL").fetchall()]
    assert stamps
    latest = max(datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S.%fZ").replace(
        tzinfo=UTC) for stamp in stamps)
    fixed = latest + timedelta(days=40)
    monkeypatch.setattr(
        "waterprint_server.services.municipal_checkpoint._utc_now", lambda: fixed)


def _seed(client: Any, runtime: Any, archive: Any, count: int = 3) -> str:
    """经真实 EventWriter/ACK 建立 D=W=count 的可归档前缀。"""
    pid = layout.seed_project(client, label="协调镜像")
    for seq in range(1, count + 1):
        assert archive.append_at(runtime, pid, _OLD) == seq
    db = runtime.store_root / "waterprint.db"
    events.wait_until(lambda: events.delivered_through(db) == count)
    return pid


async def _subscribe_live(runtime: Any, pid: str) -> Any:
    """同循环异步登记、定位并完成空补发。"""
    principal = runtime.access.authenticate(events.W2_TOKEN)
    assert principal is not None
    sub = await runtime.hub.register(principal, project_id=pid)
    await runtime.hub.locate(sub, cursor_seq=None)
    while await runtime.hub.replay_block(sub):
        pass
    return sub


def test_partial_segment_retry_preserves_health(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """首次 link 留空半段；同副本 recover 仅持 hold，源、订阅和 ACK 仍健康。"""
    import wp2_archive_support as archive

    with archive.open_archive(tmp_path, hot=1) as (client, runtime):
        root = runtime.store_root
        db = root / "waterprint.db"
        pid = layout.seed_project(client, label="半段重试")
        assert archive.append_at(runtime, pid, _OLD) == 1
        events.wait_until(lambda: events.delivered_through(db) == 1)
        backup = archive.make_backup(root, tmp_path / "partial-backup")
        sub = client.portal.call(_subscribe_live, runtime, pid)
        original_link = os.link
        events.hold_gate(runtime, "ack")
        try:
            assert archive.append_at(runtime, pid, _OLD) == 2
            events.wait_gate_entered(runtime, "ack")
            _advance_clock(monkeypatch, root)

            def first_link_fails(*args: object, **kwargs: object) -> None:
                raise OSError(errno.EIO, "first archive link")

            monkeypatch.setattr(os, "link", first_link_fails)
            with pytest.raises(StorageUnavailable):
                client.portal.call(runtime.checkpoint.rotate, backup)
            monkeypatch.setattr(os, "link", original_link)
            partial = list((root / "event-archive" / "segments").iterdir())
            assert len(partial) == 1 and list(partial[0].iterdir()) == []
            identity = (partial[0].name, partial[0].stat().st_ino)
            with pytest.raises(StorageUnavailable):
                client.portal.call(runtime.checkpoint.recover, backup)
            state = archive.bounds(root)
            assert (state["C"], state["D"]) == (0, 1) and state["write_hold"]
            assert not runtime.connections.isolated and sub.state == "live"
            assert not events.pump_stopped(runtime)
        finally:
            monkeypatch.setattr(os, "link", original_link)
            events.release_gate(runtime, "ack")
        events.wait_until(lambda: events.delivered_through(db) == 2)
        assert events.page_seqs(events.pull(client, pid)) == [1, 2]
        assert (partial[0].name, partial[0].stat().st_ino) == identity
        assert list(partial[0].iterdir()) == [] and not events.pump_stopped(runtime)


@pytest.mark.parametrize("cut", ["begin", "commit", "returned"])
def test_final_cut_cancellation_registration_and_drain(  # noqa: PLR0915  # 探针切点完整常驻
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cut: str,
) -> None:
    """最终 BEGIN 前、COMMIT 中/后重复取消仍定局；登记与 aclose 等实际线程。"""
    import wp2_archive_support as archive

    with archive.open_archive(tmp_path, hot=1) as (client, runtime):
        root = runtime.store_root
        pid = _seed(client, runtime, archive)
        backup = archive.make_backup(root, tmp_path / f"cut-{cut}")
        _advance_clock(monkeypatch, root)
        principal = runtime.access.authenticate(events.W2_TOKEN)
        assert principal is not None
        arrived, proceed = threading.Event(), threading.Event()
        original_begin, original_commit = UnitOfWork.begin_write, UnitOfWork.commit

        def barrier() -> None:
            arrived.set()
            assert proceed.wait(_TIMEOUT), "最终事务屏障超时"

        def final_begin(tx: UnitOfWork) -> None:
            sealed = any((root / "event-archive" / "segments").glob("*/SEALED"))
            if cut == "begin" and sealed and not arrived.is_set():
                barrier()
            original_begin(tx)

        def final_commit(tx: UnitOfWork) -> None:
            current = tx.execute(
                "SELECT archived_through FROM event_checkpoint").fetchone()[0]
            if current == 2 and not arrived.is_set():
                if cut == "commit":
                    barrier()
                original_commit(tx)
                if cut == "returned":
                    barrier()
                return
            original_commit(tx)

        async def scenario() -> None:
            operation = asyncio.create_task(runtime.checkpoint.rotate(backup))
            registration: asyncio.Task[Any] | None = None
            drain: asyncio.Task[None] | None = None
            try:
                assert await asyncio.to_thread(arrived.wait, _TIMEOUT)
                registration = asyncio.create_task(runtime.hub.register(
                    principal, project_id=pid))
                for _ in range(2):
                    operation.cancel()
                    await asyncio.sleep(0)
                drain = asyncio.create_task(runtime.checkpoint.aclose())
                for _ in range(4):
                    await asyncio.sleep(0)
                assert not operation.done() and not registration.done()
                assert not drain.done() and runtime.hub.active_subscriptions() == 0
                expected = (2, 1) if cut == "returned" else (0, 3)
                state = archive.bounds(root)
                assert (state["C"], len(events.event_rows(root / "waterprint.db"))) == expected
            finally:
                proceed.set()
            with pytest.raises(asyncio.CancelledError):
                await operation
            assert drain is not None and registration is not None
            await drain
            sub = await registration
            try:
                await runtime.hub.locate(sub, cursor_seq="earliest")
                assert sub.start_seq == 2
            finally:
                runtime.hub.unregister(sub)

        monkeypatch.setattr(UnitOfWork, "begin_write", final_begin)
        monkeypatch.setattr(UnitOfWork, "commit", final_commit)
        client.portal.call(scenario)
        state = archive.bounds(root)
        assert (state["C"], state["D"], state["W"]) == (2, 3, 3)
        assert state["rotation_id"] is None and state["write_hold"] is None
        assert runtime.hub.active_subscriptions() == 0


@pytest.mark.parametrize("mode", ["ambiguous", "unmarked"])
def test_commit_failure_and_reopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    """COMMIT 未知隔离且重开认新 C；登记失败无 SQL 标记时当前根仍须隔离。"""
    import wp2_archive_support as archive

    with archive.open_archive(tmp_path, hot=1) as (client, runtime):
        root = runtime.store_root
        _seed(client, runtime, archive)
        backup = archive.make_backup(root, tmp_path / f"commit-{mode}")
        _advance_clock(monkeypatch, root)
        original_commit = UnitOfWork.commit
        fired: list[bool] = []

        def fail_commit(tx: UnitOfWork) -> None:
            archived = tx.execute(
                "SELECT archived_through FROM event_checkpoint").fetchone()[0]
            selected = archived == 2 if mode == "ambiguous" else not fired
            if selected and not fired:
                fired.append(True)
                if mode == "ambiguous":
                    original_commit(tx)  # 已提交后返回异常，调用方不得猜回滚。
                    raise sqlite3.OperationalError("commit result unavailable")
                raise StorageUnavailable("registration commit refused")
            original_commit(tx)

        monkeypatch.setattr(UnitOfWork, "commit", fail_commit)
        with pytest.raises(StoreIntegrityError):
            client.portal.call(runtime.checkpoint.rotate, backup)
        assert fired and runtime.connections.isolated
        state = archive.bounds(root)
        if mode == "ambiguous":
            assert (state["C"], state["D"], state["W"]) == (2, 3, 3)
        else:
            assert (state["C"], state["rotation_id"], state["write_hold"]) == (0, None, None)
        with pytest.raises(StorageUnavailable):
            runtime.connections.reserve_admission()
        monkeypatch.setattr(UnitOfWork, "commit", original_commit)
    expected = (2, [3]) if mode == "ambiguous" else (0, [1, 2, 3])
    for _reopen in range(2):
        with archive.open_archive(tmp_path, hot=1) as (_client, reopened):
            assert archive.bounds(reopened.store_root)["C"] == expected[0]
            assert [seq for seq, _ in events.event_rows(
                reopened.store_root / "waterprint.db")] == expected[1]


def test_reader_defer_and_recovery_guards(  # noqa: PLR0915  # 同根读者/证据顺序链
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """封存后新读者令健康轮转延期；恢复仍核读者和原备份，释放后才完成。"""
    import wp2_archive_support as archive

    from waterprint_server.services.municipal_event_archive import ArchiveStore

    with archive.open_archive(tmp_path, hot=1) as (client, runtime):
        root = runtime.store_root
        pid = _seed(client, runtime, archive)
        backup = archive.make_backup(root, tmp_path / "reader-backup")
        _advance_clock(monkeypatch, root)
        principal = runtime.access.authenticate(events.W2_TOKEN)
        assert principal is not None
        sealed, allow_return = threading.Event(), threading.Event()
        original_seal = ArchiveStore.seal

        def seal_barrier(*args: object, **kwargs: object) -> Any:
            result = original_seal(*args, **kwargs)  # type: ignore[arg-type]
            sealed.set()
            assert allow_return.wait(_TIMEOUT), "封存返回屏障超时"
            return result

        async def defer_face() -> None:
            operation = asyncio.create_task(runtime.checkpoint.rotate(backup))
            try:
                assert await asyncio.to_thread(sealed.wait, _TIMEOUT)
                reader = await runtime.hub.register(principal, project_id=pid)
                try:
                    allow_return.set()
                    assert (await operation).archived_through == 0
                    state = archive.bounds(root)
                    assert state["C"] == 0 and state["write_hold"] is None
                    assert state["rotation_id"] is None and reader.state == "staged"
                finally:
                    runtime.hub.unregister(reader)
            finally:
                allow_return.set()
                if not operation.done():
                    operation.cancel()
            assert (await runtime.checkpoint.rotate(backup)).archived_through == 2

        monkeypatch.setattr(ArchiveStore, "seal", seal_barrier)
        client.portal.call(defer_face)
        monkeypatch.setattr(ArchiveStore, "seal", original_seal)
        for seq in (4, 5, 6):
            assert archive.append_at(runtime, pid, _OLD) == seq
        events.wait_until(lambda: events.delivered_through(root / "waterprint.db") == 6)
        second = archive.make_backup(root, tmp_path / "recovery-backup")
        original_commit = UnitOfWork.commit
        fired: list[bool] = []

        def fail_final(tx: UnitOfWork) -> None:
            archived = tx.execute(
                "SELECT archived_through FROM event_checkpoint").fetchone()[0]
            if archived > 2 and not fired:
                fired.append(True)
                raise StorageUnavailable("final boundary not committed")
            original_commit(tx)

        monkeypatch.setattr(UnitOfWork, "commit", fail_final)
        with pytest.raises(StorageUnavailable):
            client.portal.call(runtime.checkpoint.rotate, second)
        monkeypatch.setattr(UnitOfWork, "commit", original_commit)
        assert fired and archive.bounds(root)["C"] == 2

        replacement = tmp_path / "replacement-backup"
        shutil.copytree(second, replacement)
        manifest_path = replacement / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["backup_id"] = "replaced-backup-identity"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        archive.reseal_backup(replacement)
        with pytest.raises(StorageUnavailable):
            client.portal.call(runtime.checkpoint.recover, replacement)
        assert archive.bounds(root)["C"] == 2 and archive.bounds(root)["write_hold"]

        async def protected_recovery() -> None:
            reader = await runtime.hub.register(principal, project_id=pid)
            try:
                await runtime.hub.locate(reader, cursor_seq=2)  # 定位后未补发，保护 a=2。
                with pytest.raises(StorageUnavailable):
                    await runtime.checkpoint.recover(second)
                assert archive.bounds(root)["C"] == 2
                assert archive.bounds(root)["write_hold"] and reader.state == "located"
            finally:
                runtime.hub.unregister(reader)
            assert (await runtime.checkpoint.recover(second)).archived_through == 5

        client.portal.call(protected_recovery)
        assert archive.bounds(root)["write_hold"] is None


def test_unconfirmed_backup_waits_and_rotate_respects_hold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """欠确认副本正常等待；故障 hold 后普通 rotate 不越闸，recover 才可推进。"""
    import wp2_archive_support as archive

    with archive.open_archive(tmp_path, hot=1) as (client, runtime):
        root = runtime.store_root
        db = root / "waterprint.db"
        pid = layout.seed_project(client, label="欠确认等待")
        events.hold_gate(runtime, "ack")
        assert archive.append_at(runtime, pid, _OLD) == 1
        events.wait_gate_entered(runtime, "ack")
        stale = archive.make_backup(root, tmp_path / "unconfirmed-backup")
        events.release_gate(runtime, "ack")
        events.wait_until(lambda: events.delivered_through(db) == 1)
        events.hold_gate(runtime, "scan")
        events.wait_gate_entered(runtime, "scan")
        try:
            assert archive.append_at(runtime, pid, _OLD) == 2
            _advance_clock(monkeypatch, root)
            assert client.portal.call(runtime.checkpoint.rotate, stale).archived_through == 0
            state = archive.bounds(root)
            assert state["C"] == 0 and state["rotation_id"] is None
            assert state["write_hold"] is None
            fresh = archive.make_backup(root, tmp_path / "confirmed-backup")
            broken = tmp_path / "unconfirmed-broken"
            shutil.copytree(fresh, broken)
            (broken / "COMPLETE").unlink()
            with pytest.raises(StorageUnavailable):
                client.portal.call(runtime.checkpoint.rotate, broken)
            with pytest.raises(StorageUnavailable):
                client.portal.call(runtime.checkpoint.rotate, fresh)
            assert archive.bounds(root)["C"] == 0
            assert client.portal.call(runtime.checkpoint.recover, fresh).archived_through == 1
        finally:
            events.release_gate(runtime, "scan")


def test_registration_lock_cancel_and_timeout_release_slot(tmp_path: Path) -> None:
    """单流名额下，登记等锁取消与超时都不泄漏，其后真实登记仍成功。"""
    from waterprint_server.services.municipal_subscription_slot import StreamSlotsUnavailable

    assumptions = tmp_path / "slot-data" / "assumptions"
    assumptions.mkdir(parents=True)
    events.shrunken_assumptions(assumptions / "municipal-storage.toml", {
        "event_stream_slots": 1, "event_send_timeout_seconds": 0.05,
    })
    settings = events.settings_of(tmp_path, name="slots").model_copy(
        update={"data_dir": assumptions.parent})
    with TestClient(create_app(settings)) as client:  # type: ignore[arg-type]
        runtime = client.app.state.municipal_runtime
        pid = layout.seed_project(client, label="登记名额")
        principal = runtime.access.authenticate(events.W2_TOKEN)
        assert principal is not None

        async def face() -> None:
            hub = runtime.hub
            await hub.checkpoint_lock.acquire()
            waiting = asyncio.create_task(hub.register(principal, project_id=pid))
            await asyncio.sleep(0)
            assert not waiting.done()
            waiting.cancel()
            outcome = (await asyncio.gather(waiting, return_exceptions=True))[0]
            assert isinstance(outcome, asyncio.CancelledError)
            hub.checkpoint_lock.release()
            sub = await hub.register(principal, project_id=pid)
            hub.unregister(sub)

            await hub.checkpoint_lock.acquire()
            try:
                with pytest.raises(StreamSlotsUnavailable):
                    await hub.register(principal, project_id=pid)
            finally:
                hub.checkpoint_lock.release()
            sub = await hub.register(principal, project_id=pid)
            hub.unregister(sub)
            assert hub.active_subscriptions() == 0

        client.portal.call(face)


def test_source_damage_during_seal_isolates_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """封存供行时真实源作用域损坏须隔离并停 ACK，与新段半件故障严格分流。"""
    import wp2_archive_support as archive

    from waterprint_server.services.municipal_event_archive import ArchiveStore

    with archive.open_archive(tmp_path, hot=1) as (client, runtime):
        root = runtime.store_root
        db = root / "waterprint.db"
        pid = _seed(client, runtime, archive)
        backup = archive.make_backup(root, tmp_path / "source-backup")
        sub = client.portal.call(_subscribe_live, runtime, pid)
        events.hold_gate(runtime, "ack")
        assert archive.append_at(runtime, pid, _OLD) == 4
        events.wait_gate_entered(runtime, "ack")
        _advance_clock(monkeypatch, root)
        original_seal = ArchiveStore.seal

        def damage_source(*args: object, **kwargs: object) -> Any:
            events.tamper_event_scope(db, 1, str(pid) + "-bad")
            return original_seal(*args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(ArchiveStore, "seal", damage_source)
        try:
            with pytest.raises(StoreIntegrityError):
                client.portal.call(runtime.checkpoint.rotate, backup)
        finally:
            events.release_gate(runtime, "ack")
        events.wait_until(lambda: events.pump_stopped(runtime))
        assert runtime.connections.isolated and sub.state == "released"
        assert (archive.bounds(root)["C"], events.delivered_through(db)) == (0, 3)
        assert events.outbox_rows(db)[-1] == (4, None)
