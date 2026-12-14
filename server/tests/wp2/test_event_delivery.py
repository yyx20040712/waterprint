"""municipal 事件交付的进程内边界：投递监督、拉取线程及缓冲后撤权。

输入:  独立运行根、真实 FastAPI 生命周期和 ASGI send、受控扫描故障与权限变更
输出:  核对退出后的写入/订阅、SQL 执行线程和逐帧可见性；不替代 F5 进程强停
"""

# 期望见 docs/norms/municipal-events-delivery.md。仅在本测试的运行根上替换
# 读连接入口，或在首次 ASGI 交付处提交代次变更，不使用产品开关或计时猜测。

from __future__ import annotations

import asyncio
import sqlite3
import sys
import threading
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wp2_case_layout_support as layout
import wp2_event_support as events
import wp2_stream_support as streams

from waterprint_server.services.municipal_subscription_slot import StreamSlotsUnavailable


async def _subscribe(runtime: Any, pid: str) -> Any:
    principal = runtime.access.authenticate(events.W2_TOKEN)
    assert principal is not None
    sub = await runtime.hub.register(principal, project_id=pid)
    await runtime.hub.locate(sub, cursor_seq=None)
    assert await runtime.hub.replay_block(sub) == ()
    return sub


def _after_pump_exit(client: Any, runtime: Any, error: Exception) -> tuple[Any, ...]:
    project = layout.seed_project(client)
    design = layout.seed_design(client, project_id=project)
    sub = client.portal.call(_subscribe, runtime, project)
    db = runtime.store_root / "waterprint.db"

    def fail_open() -> None:
        raise error

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runtime.connections, "connect_read", fail_open)
        events.release_gate(runtime, "scan")
        events.wait_until(lambda: events.pump_stopped(runtime))
    try:
        client.portal.call(_subscribe, runtime, project)
    except StreamSlotsUnavailable:
        blocked = True
    else:
        blocked = False
    result = layout.post_version(
        client, f"/api/v2/process-designs/{design}/revisions",
        key=str(uuid.uuid4()), body=layout.MIN_BODY,
    )
    return (
        runtime.connections.isolated, events.pump_failure(runtime) is not None,
        sub.state, blocked, runtime.hub.active_subscriptions(), result.status_code,
        events.watermark(db), events.delivered_through(db), events.outbox_rows(db),
    )


@pytest.mark.parametrize("kind", ["database", "unexpected"])
def test_pump_exit_isolates_before_shutdown(tmp_path: Path, kind: str) -> None:
    """一次建连故障即封根；即使连接恢复，未重开也不得写。程序错误另向上传播。"""
    error = (sqlite3.OperationalError("unable to open database file") if kind == "database"
             else RuntimeError("unexpected scan failure"))
    observed = None
    propagated = None
    try:
        with events.open_paused(tmp_path, package=True) as (client, runtime):
            observed = _after_pump_exit(client, runtime, error)
    except (sqlite3.OperationalError, RuntimeError) as exc:
        propagated = exc
    assert observed == (True, True, "released", True, 0, 503, 0, 0, [])
    assert propagated is (error if kind == "unexpected" else None)
    with events.open_live(tmp_path) as (_client, reopened):
        assert not events.pump_stopped(reopened)


@pytest.mark.parametrize("missing_first", [True, False], ids=["missing-first", "missing-last"])
def test_ambiguous_query_authentication(tmp_path: Path, missing_first: bool) -> None:
    """同名缺值字段也计入次数。W=0 时用越界位点判别误放行，不等待长流结束。"""
    with events.open_live(tmp_path) as (client, _runtime):
        project = layout.seed_project(client)
        fields = ["tok%65n", f"token={events.W2_TOKEN}"]
        query = "after_seq=1&" + "&".join(fields if missing_first else reversed(fields))
        response = client.get(events.stream_url(project, query))
        assert response.status_code == 401
        assert response.json()["code"] == "authentication_required"
        assert events.W2_TOKEN not in response.text


def test_pull_snapshot_off_event_loop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """投递器暂停，仅追踪该 HTTP 页所开的读连接，含权限、位点与事件查询。"""
    with events.open_paused(tmp_path) as (client, runtime):
        project = layout.seed_project(client)
        assert events.append_design(runtime, project) == 1
        service_loop = client.portal.call(threading.get_ident)
        connections = getattr(runtime, "connections")
        original = connections.connect_read
        opened: list[int] = []
        queries: list[tuple[int, str]] = []

        def traced() -> sqlite3.Connection:
            conn = original()
            opened.append(threading.get_ident())
            conn.set_trace_callback(lambda sql: queries.append((threading.get_ident(), sql)))
            return conn

        monkeypatch.setattr(connections, "connect_read", traced)
        page = events.pull_page(client, project)
        assert page.status_code == 200 and page.json()["snapshot_seq"] == 1
        assert events.page_seqs(page) == [1]
        assert len(opened) == 1 and opened[0] != service_loop
        assert {thread for thread, _ in queries} == set(opened)
        statements = [sql.upper() for _, sql in queries]
        assert statements.count("BEGIN") == 1
        for table in ("PROJECTS", "EVENT_CLOCK", "EVENT_CHECKPOINT", "EVENTS"):
            assert any(f"FROM {table} " in sql for sql in statements), table


async def _buffered_frames(app: Any, db: Path, project: str) -> list[int]:
    scope = streams.AsgiStream(app, project, "after_seq=0")._scope  # noqa: SLF001
    scope["state"] = {}
    statuses: list[int] = []
    frames: list[int] = []
    ended = False

    async def send(message: dict[str, Any]) -> None:
        nonlocal ended
        if message["type"] == "http.response.start":
            statuses.append(message["status"])
            return
        body = message.get("body", b"")
        if not body or body.startswith(b":"):
            ended = not message.get("more_body", False)
            return
        frames.append(streams.seq_of(streams.frame_fields(body)))
        assert frames == [1], "权限代次已变，仍交付了缓冲业务帧"
        sub = scope["state"]["sse_session"].subscription
        await streams.await_condition(lambda: sub.state == "live")
        assert sub.acl_epoch == 0
        with closing(sqlite3.connect(db)) as writer:
            writer.execute("INSERT INTO actor_acl_epoch VALUES (?, 1)", (sub.principal_id,))
            writer.commit()

    await asyncio.wait_for(streams.collect_asgi_messages(app, scope, send), timeout=20)
    assert statuses == [200] and ended
    assert scope["state"]["sse_session"].subscription.state == "released"
    return frames


def test_buffered_frame_rechecks_authorization(tmp_path: Path) -> None:
    """两条真实发布在同一补发块，首条交付期间改变代次，第二条不得出网。"""
    with events.open_live(tmp_path, package=True) as (client, runtime):
        project = layout.seed_project(client)
        for _ in range(2):
            events.publish_design(client, project)
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        events.wait_until(lambda: events.delivered_through(db) == 2)
        assert client.portal.call(_buffered_frames, client.app, db, project) == [1]
        assert events.hub_of(runtime).active_subscriptions() == 0  # type: ignore[attr-defined]
        assert events.page_seqs(events.pull_page(client, project)) == [1, 2]
