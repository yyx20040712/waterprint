"""municipal 归档故障的全根写准入、原回执与投递隔离实发镜像。

输入:  wp2_archive_support 的独立完整备份与真实 TestClient/投递器；既有三族
       实发机件、SQL 独立观察、SSE 帧解析；os.fsync/os.link 明确故障屏障
输出:  七类新命令在备份、ENOSPC、目录同步和发布故障后均持久拒写；旧回执、
       读面、#27/#28 与 ACK 例外保持原义；准备/BEGIN 两切点、重开复验及根
       隔离的持久效果。不直改 C/D，不伪造 verified 证明，不代替 W7 子进程切点。
"""

from __future__ import annotations

import asyncio
import errno
import os
import shutil
import stat
import sys
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录件自挂（既有 S 通道）

import wp2_case_layout_support as layout
import wp2_event_support as support
import wp2_stream_support as streams
from wp2_sql_observers import sql_ro

from waterprint_server.services.municipal_projects import ProjectRepository
from waterprint_server.services.municipal_runtime import StorageUnavailable
from waterprint_server.services.municipal_uow import UnitOfWork

_BARRIER_TIMEOUT = 30.0


def _post(client: TestClient, path: str, body: bytes, *, key: str | None = None) -> Any:
    """七类键命令的统一实发面（每次缺省使用新幂等键）。"""
    return client.post(path, content=body, headers=[
        layout.JSON, ("idempotency-key", key or str(uuid.uuid4())), layout.AUTH,
    ])


def _label(text: str) -> bytes:
    """中文标签经显式 UTF-8 编码进入真实 JSON 请求体。"""
    return f'{{"label_zh":"{text}"}}'.encode()


def _assert_refused(response: Any) -> None:
    """新命令的唯一容量拒绝面；不得虚构重试期限。"""
    assert (response.status_code, response.json()["code"]) == (
        503, "storage_unavailable"), response.text
    assert "retry-after" not in {name.lower() for name in response.headers}


def _business_ledger(db: Path) -> dict[str, int]:
    """独立 SQL 业务/回执/事件计数与 W（不从被测判定导出期望）。"""
    tables = (
        "projects", "aggregates", "versions", "receipts", "events",
        "event_evidence", "outbox", "event_segments",
    )
    with sql_ro(db) as conn:
        result = {
            table: int(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
            for table in tables
        }
        result["watermark"] = int(conn.execute(
            "SELECT high FROM event_clock WHERE id = 0").fetchone()[0])
        result["insert_clock"] = int(conn.execute(
            "SELECT generation FROM insert_clock WHERE id = 0").fetchone()[0])
    return result


def _checkpoint(db: Path) -> tuple[int, int, str | None, str | None]:
    """独立读取 C/D 与持久维护标记。"""
    with sql_ro(db) as conn:
        row = conn.execute(
            "SELECT archived_through, delivered_through, rotation_id, write_hold"
            " FROM event_checkpoint WHERE id = 0"
        ).fetchone()
    return int(row[0]), int(row[1]), row[2], row[3]


def _cas_files(root: Path) -> list[str]:
    """预备段不得越过拒写闸的独立文件集合观察。"""
    return sorted(
        path.relative_to(root).as_posix()
        for path in (root / "blobs").rglob("*") if path.is_file()
    )


def _wait_all_acked(db: Path) -> None:
    """明确等待真实 ACK 到达当前 W，再制作覆盖该前缀的备份。"""
    support.wait_until(
        lambda: support.watermark(db) > 0
        and support.delivered_through(db) == support.watermark(db),
        message="备份前真实投递确认未追平水位",
    )


def _beyond_hot_window(monkeypatch: pytest.MonkeyPatch, db: Path) -> None:
    """以本次已确认时刻为基线固定一个超窗 UTC 时刻（零参生产接缝）。"""
    stamps = [stamp for _seq, stamp in support.outbox_rows(db) if stamp is not None]
    assert stamps, "超窗采样前没有真实 ACK 时刻"
    confirmed = max(
        datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)
        for stamp in stamps
    )
    forward = confirmed + timedelta(days=40)

    def fixed_now() -> datetime:
        return forward

    monkeypatch.setattr(
        "waterprint_server.services.municipal_checkpoint._utc_now", fixed_now,
    )


def _arm_fault(
    monkeypatch: pytest.MonkeyPatch, failure: str, *,
    entered: threading.Event | None = None, release: threading.Event | None = None,
) -> None:
    """在真实文件同步/发布调用注入一次错误；可选屏障不使用 sleep 猜时序。"""
    fired = threading.Event()
    original_fsync, original_link = os.fsync, os.link

    def trip() -> bool:
        if fired.is_set():
            return False
        fired.set()
        if entered is not None:
            entered.set()
        if release is not None:
            assert release.wait(_BARRIER_TIMEOUT), "故障屏障放行超时"
        return True

    def fsync(fd: int) -> None:
        directory = stat.S_ISDIR(os.fstat(fd).st_mode)
        selected = (failure == "enospc" and not directory) or (
            failure == "directory-fsync" and directory)
        if selected and trip():
            number = errno.ENOSPC if failure == "enospc" else errno.EIO
            raise OSError(number, os.strerror(number))
        original_fsync(fd)

    def link(*args: object, **kwargs: object) -> None:
        if failure == "publish" and trip():
            raise OSError(errno.EIO, os.strerror(errno.EIO))
        original_link(*args, **kwargs)  # type: ignore[arg-type]

    if failure in ("enospc", "directory-fsync"):
        monkeypatch.setattr(os, "fsync", fsync)
    elif failure == "publish":
        monkeypatch.setattr(os, "link", link)


def _induce_hold(
    client: TestClient, runtime: Any, backup: Path, failure: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """以真实坏备份或真实文件调用失败进入持久 write_hold。"""
    if failure == "backup":
        (backup / "COMPLETE").unlink()  # 完整副本缺完成标记，不改活动根 C/D
    else:
        _arm_fault(monkeypatch, failure)
    with pytest.raises(StorageUnavailable):
        client.portal.call(runtime.checkpoint.rotate, backup)
    checkpoint = _checkpoint(runtime.store_root / "waterprint.db")
    assert checkpoint[0] == 0 and checkpoint[2] is not None and checkpoint[3]


async def _stream_prefix(app: Any, pid: str, rows: dict[int, bytes], count: int) -> list[int]:
    """真实 #27 ASGI 流在连接打开时逐帧取前缀，并逐字对拍持久信封。"""
    stream = streams.AsgiStream(app, pid, "after_seq=0")
    await stream.start()
    try:
        await stream.wait_started()
        frames = [await streams.next_business_frame(stream) for _ in range(count)]
        for fields in frames:
            seq = streams.seq_of(fields)
            streams.assert_event_frame(fields, seq=seq, envelope_bytes=rows[seq])
        return [streams.seq_of(fields) for fields in frames]
    finally:
        await stream.cancel()


async def _subscribe_live(runtime: Any, pid: str) -> Any:
    """同循环完成真实登记、无游标定位与空补发，进入 live。"""
    principal = runtime.access.authenticate(support.W2_TOKEN)
    assert principal is not None
    hub = runtime.hub
    subscription = await hub.register(principal, project_id=pid)
    await hub.locate(subscription, cursor_seq=None)
    while await hub.replay_block(subscription):
        pass
    return subscription


async def _receive(subscription: Any) -> Any:
    """有界接收一个真实订阅通知。"""
    return await asyncio.wait_for(subscription.receive(), _BARRIER_TIMEOUT)


@pytest.mark.parametrize(
    "failure", ["backup", "enospc", "directory-fsync", "publish"],
    ids=["bad-backup", "enospc-file-fsync", "directory-fsync", "publish-link"],
)
def test_archive_failure_refuses_all_new_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str,
) -> None:
    """四类真实故障后，七类新命令及首发/后继/no-op/终局路径全部 503。"""
    from wp2_archive_support import make_backup, open_archive

    with open_archive(tmp_path, hot=1, days=30, segment=100) as (client, runtime):
        db = runtime.store_root / "waterprint.db"
        pid = layout.seed_project(client, label="准入命令")
        specs: dict[str, dict[str, Any]] = {}
        for kind in ("case", "design", "layout"):  # case 须在首份 catalog 上取本项目签名
            spec = layout.family_prep(client, kind)
            first = layout.post_version(
                client, str(spec["path"]), key=str(uuid.uuid4()), body=spec["bodies"][0])
            assert first.status_code == 200, first.text
            spec["token"] = first.headers["ETag"]
            spec["empty_path"] = spec["path_of"](spec["seeder"]())
            specs[kind] = spec
        _wait_all_acked(db)
        backup = make_backup(runtime.store_root, tmp_path / "outside-backup")
        _beyond_hot_window(monkeypatch, db)
        _induce_hold(client, runtime, backup, failure, monkeypatch)
        before = (_business_ledger(db), _checkpoint(db), _cas_files(runtime.store_root))

        creates = (
            ("/api/v2/projects", _label("拒新项目")),
            (f"/api/v2/projects/{pid}/process-designs", _label("拒新设计")),
            (f"/api/v2/projects/{pid}/cases", _label("拒新案例")),
            (f"/api/v2/projects/{pid}/site-layouts", b"{}"),
        )
        for path, body in creates:  # #1/#4/#9/#14
            _assert_refused(_post(client, path, body))
        for spec in specs.values():
            path, empty = str(spec["path"]), str(spec["empty_path"])
            bodies, token = spec["bodies"], str(spec["token"])
            attempts = (  # #6/#11/#15：首发、后继、no-op、新键终局回执路径
                (empty, bodies[0], None),
                (path, bodies[1], token),
                (path, bodies[0], token),
                (path, bodies[1], None),
            )
            for target, body, if_match in attempts:
                made = layout.post_version(
                    client, target, key=str(uuid.uuid4()), body=body, if_match=if_match)
                _assert_refused(made)
        assert (_business_ledger(db), _checkpoint(db), _cas_files(runtime.store_root)) == before


def test_read_and_replay_under_hold(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: PLR0915  # 同根实发顺序链
    """hold 下读/#27/#28/原成功与错误回执可用；异体、无权与 ACK 各守原义。"""
    from wp2_archive_support import make_backup, open_archive

    with open_archive(tmp_path, hot=1, days=30, segment=100) as (client, runtime):
        db = runtime.store_root / "waterprint.db"
        pid = layout.seed_project(client, label="hold 读面")
        design_id = layout.seed_design(client, project_id=pid)
        path = f"/api/v2/process-designs/{design_id}/revisions"
        success_key = str(uuid.uuid4())
        first = layout.post_version(client, path, key=success_key, body=layout.MIN_BODY)
        assert first.status_code == 200
        support.wait_until(lambda: support.delivered_through(db) == 1)
        error_key = str(uuid.uuid4())
        terminal = layout.post_version(client, path, key=error_key, body=layout.ONE_BODY)
        assert (terminal.status_code, terminal.json()["code"]) == (422, "save_base_required")
        backup = make_backup(runtime.store_root, tmp_path / "outside-backup")

        support.hold_gate(runtime, "ack")
        second = layout.post_version(
            client, path, key=str(uuid.uuid4()), body=layout.ONE_BODY,
            if_match=first.headers["ETag"])
        assert second.status_code == 200, second.text
        support.wait_gate_entered(runtime, "ack")
        assert (support.watermark(db), support.delivered_through(db)) == (2, 1)
        _beyond_hot_window(monkeypatch, db)
        _induce_hold(client, runtime, backup, "directory-fsync", monkeypatch)

        replay = layout.post_version(client, path, key=success_key, body=layout.MIN_BODY)
        assert (replay.status_code, replay.content) == (200, first.content)
        assert replay.headers["ETag"] == first.headers["ETag"]
        assert replay.headers["Idempotency-Replayed"] == "true"
        error_replay = layout.post_version(client, path, key=error_key, body=layout.ONE_BODY)
        assert (error_replay.status_code, error_replay.content) == (422, terminal.content)
        assert error_replay.headers["Idempotency-Replayed"] == "true"
        changed = layout.post_version(client, path, key=success_key, body=layout.ONE_BODY)
        assert (changed.status_code, changed.json()["code"]) == (409, "idempotency_conflict")
        unauthorized = client.post(path, content=layout.MIN_BODY, headers=[
            layout.JSON, ("idempotency-key", success_key),
            ("authorization", "Bearer not-the-token-0123456789"),
        ])
        assert (unauthorized.status_code, unauthorized.json()["code"]) == (
            401, "authentication_required")
        assert unauthorized.content != first.content
        assert client.get(f"/api/v2/projects/{pid}", headers=[layout.AUTH]).status_code == 200
        page = support.pull_page(client, pid)
        assert (page.status_code, support.page_seqs(page), page.json()["snapshot_seq"]) == (
            200, [1, 2], 2)
        rows = dict(support.event_rows(db))
        assert client.portal.call(_stream_prefix, client.app, pid, rows, 2) == [1, 2]

        support.release_gate(runtime, "ack")  # 窄维护 ACK 不受新命令 hold 误封
        support.wait_until(lambda: support.delivered_through(db) == 2)
        assert support.outbox_rows(db)[1][1] is not None
        assert support.pump_failure(runtime) is None
        _assert_refused(_post(client, "/api/v2/projects", _label("仍拒新写")))
        assert _checkpoint(db)[:2] == (0, 2)


@pytest.mark.parametrize("cut", ["before-begin", "after-begin"])
def test_preparation_crosses_hold(  # noqa: PLR0915  # 两切点共享同一并发屏障编排
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cut: str,
) -> None:
    """预备后 BEGIN 前关门必须拒；BEGIN 后复核已通过者允许原子提交。"""
    from wp2_archive_support import make_backup, open_archive

    with open_archive(tmp_path, hot=1, days=30, segment=100) as (client, runtime):
        db = runtime.store_root / "waterprint.db"
        pid = layout.seed_project(client, label="并发切点")
        for expected in (1, 2, 3):
            assert support.append_design(runtime, pid) == expected
        _wait_all_acked(db)
        backup = make_backup(runtime.store_root, tmp_path / "outside-backup")
        _beyond_hot_window(monkeypatch, db)
        fault_entered, fault_release = threading.Event(), threading.Event()
        request_entered, request_release = threading.Event(), threading.Event()
        hold_persist_started = threading.Event()
        _arm_fault(
            monkeypatch, "directory-fsync", entered=fault_entered, release=fault_release)
        rotation = client.portal.start_task_soon(runtime.checkpoint.rotate, backup)
        responses: list[Any] = []
        worker: threading.Thread | None = None
        try:
            assert fault_entered.wait(_BARRIER_TIMEOUT), "轮转未到目录同步屏障"
            if cut == "before-begin":
                design_id = layout.seed_design(client, project_id=pid)
                path = f"/api/v2/process-designs/{design_id}/revisions"
                key = str(uuid.uuid4())
                original_publish = runtime.blobs.publish

                def preparing(data: bytes) -> Any:
                    request_entered.set()
                    assert request_release.wait(_BARRIER_TIMEOUT), "CAS 预备屏障超时"
                    return original_publish(data)

                monkeypatch.setattr(runtime.blobs, "publish", preparing)
                original_acquire = runtime.connections.admission.acquire

                def hold_acquire(wait_seconds: float) -> None:
                    if fault_release.is_set():
                        hold_persist_started.set()  # 内存封根后，持久化等候同一名额
                    original_acquire(wait_seconds)

                monkeypatch.setattr(runtime.connections.admission, "acquire", hold_acquire)

                def publish() -> None:
                    local = TestClient(client.app)
                    responses.append(layout.post_version(
                        local, path, key=key, body=layout.MIN_BODY))

                worker = threading.Thread(target=publish)
            else:
                original_create = ProjectRepository.create_project

                def after_admission(*args: object, **kwargs: object) -> Any:
                    request_entered.set()  # perform 已执行，必在 BEGIN 后准入复核之后
                    assert request_release.wait(_BARRIER_TIMEOUT), "BEGIN 后屏障超时"
                    return original_create(*args, **kwargs)  # type: ignore[arg-type]

                monkeypatch.setattr(ProjectRepository, "create_project", after_admission)
                original_begin_write = UnitOfWork.begin_write

                def hold_begin_write(uow: UnitOfWork) -> None:
                    if fault_release.is_set():
                        hold_persist_started.set()  # 内存封根后，持久化等待 BEGIN 写许可
                    original_begin_write(uow)

                monkeypatch.setattr(UnitOfWork, "begin_write", hold_begin_write)

                def create() -> None:
                    local = TestClient(client.app)
                    responses.append(_post(
                        local, "/api/v2/projects", _label("已过 BEGIN")))

                worker = threading.Thread(target=create)
            before = _business_ledger(db)
            worker.start()
            assert request_entered.wait(_BARRIER_TIMEOUT), "请求未到指定准入切点"
            fault_release.set()
            if cut == "before-begin":
                assert hold_persist_started.wait(_BARRIER_TIMEOUT), "封根未先于持久化名额等待"
                request_release.set()
                worker.join(_BARRIER_TIMEOUT)
                with pytest.raises(StorageUnavailable):
                    rotation.result(timeout=_BARRIER_TIMEOUT)
                _assert_refused(responses[0])
                assert _business_ledger(db) == before
                client.portal.call(runtime.checkpoint.recover, backup)
                retry = layout.post_version(client, path, key=key, body=layout.MIN_BODY)
                assert retry.status_code == 200, retry.text  # 拒绝恰释名额且未占原键
            else:
                assert hold_persist_started.wait(_BARRIER_TIMEOUT), "封根后未等待持久化写许可"
                request_release.set()  # 内存封写已生效；已过复核者仍可完成原子提交
                worker.join(_BARRIER_TIMEOUT)
                with pytest.raises(StorageUnavailable):
                    rotation.result(timeout=_BARRIER_TIMEOUT)
                assert responses[0].status_code == 200, responses[0].text
                after = _business_ledger(db)
                assert after["projects"] == before["projects"] + 1
                assert after["receipts"] == before["receipts"] + 1
                _assert_refused(_post(client, "/api/v2/projects", _label("后继拒绝")))
                assert _business_ledger(db) == after
        finally:
            fault_release.set()
            request_release.set()
            if worker is not None:
                worker.join(_BARRIER_TIMEOUT)
            if not rotation.done():
                rotation.cancel()
            assert worker is None or not worker.is_alive(), "实发请求未收敛"


def test_hold_reopen_and_clear(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """未决轮转重开仍拒写；坏备份复验不放行，真实成功复验才清标记。"""
    from wp2_archive_support import make_backup, open_archive

    backup = tmp_path / "outside-backup"
    with open_archive(tmp_path, hot=1, days=30, segment=100) as (client, runtime):
        db = runtime.store_root / "waterprint.db"
        pid = layout.seed_project(client, label="重开复验")
        for expected in (1, 2, 3):
            assert support.append_design(runtime, pid) == expected
        _wait_all_acked(db)
        make_backup(runtime.store_root, backup)
        _beyond_hot_window(monkeypatch, db)
        with monkeypatch.context() as file_fault:
            _induce_hold(client, runtime, backup, "directory-fsync", file_fault)
        pending = _checkpoint(db)
        assert pending[:2] == (0, 3)
    # context 只撤文件故障；重开与复验继续使用同次 ACK 采样固定的超窗时钟。

    with open_archive(tmp_path, hot=1, days=30, segment=100) as (client, runtime):
        db = runtime.store_root / "waterprint.db"
        assert _checkpoint(db) == pending
        _assert_refused(_post(client, "/api/v2/projects", _label("未决仍拒")))
        assert client.get(f"/api/v2/projects/{pid}", headers=[layout.AUTH]).status_code == 200
        bad = tmp_path / "bad-recovery"
        shutil.copytree(backup, bad)
        (bad / "COMPLETE").unlink()
        with pytest.raises(StorageUnavailable):
            client.portal.call(runtime.checkpoint.recover, bad)
        assert _checkpoint(db)[0] == 0 and _checkpoint(db)[2] is not None
        _assert_refused(_post(client, "/api/v2/projects", _label("复验失败仍拒")))

        result = client.portal.call(runtime.checkpoint.recover, backup)
        assert result.archived_through == 2
        assert _checkpoint(db) == (2, 3, None, None)
        assert [seq for seq, _body in support.event_rows(db)] == [3]
        assert support.watermark(db) == 3
        made = _post(client, "/api/v2/projects", _label("复验成功放行"))
        assert made.status_code == 200, made.text


def test_isolation_stops_ack_and_subscriptions(tmp_path: Path) -> None:
    """根隔离唤醒停泵并终止订阅；已到 ACK 切点的批次也不得提交。"""
    from wp2_archive_support import open_archive

    with open_archive(tmp_path, hot=1, days=30, segment=100) as (client, runtime):
        db = runtime.store_root / "waterprint.db"
        pid = layout.seed_project(client, label="根隔离")
        subscription = client.portal.call(_subscribe_live, runtime, pid)
        support.hold_gate(runtime, "ack")
        assert support.append_design(runtime, pid) == 1
        notice = client.portal.call(_receive, subscription)
        assert notice.seq == 1
        support.wait_gate_entered(runtime, "ack")
        assert support.delivered_through(db) == 0

        runtime.connections.isolate("W6 已承诺内容不可信")
        support.release_gate(runtime, "ack")
        support.wait_until(lambda: support.pump_stopped(runtime))
        assert (support.watermark(db), support.delivered_through(db)) == (1, 0)
        assert support.outbox_rows(db) == [(1, None)]
        assert subscription.state == "released"
        assert subscription.termination_signal.is_set()
        assert runtime.hub.active_subscriptions() == 0
