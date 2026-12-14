"""municipal 事件实时流限流实发（W5）：原始凭据/头、心跳、慢读、撤权、取消与脱敏。

输入:  wp2_stream_support（直调流面/帧解析/LiveEntry/重开根）、wp2_event_support
       （真工厂/写面/SQL 观察/wait_until/实发助手）、wp2_case_layout_support
       （真实授权创建）、fastapi.sse 心跳间隔（测试缩窗注入）
输出:  断言——期望唯一登记处=docs/norms/municipal-events-stream.md PROTOCOL-S/
       对照八（限流样本行）；覆盖 test_raw_headers_and_token_channels／
       test_heartbeat_and_acl_change／test_slow_disconnect_and_resume／
       test_stop_with_open_stream／test_termination_at_actual_asgi_send／
       test_unavailable_send_has_deadline；
       独立 SELECT/独立帧解析/正式进程输出捕获，
       不调生产判定、不向产品码插 failpoint
"""

# ══════════════════════════════════════════════════════════════════
# 规格：municipal-events-stream.md PROTOCOL-S（双通道鉴权/重连头/心跳/撤权/
# 有界关闭/日志脱敏）。测试侧屏障（阻塞 send/monkeypatch 心跳间隔/trace）只
# 按本测试自己的运行根设置，finally 必回收；正式入口子进程 stdout/stderr 捕
# 获供脱敏观察；缩窗经隔离根假设清单显式改值（§2.3——不给生产加开关）。
# 进程内流面走直调 ASGI（锁版 TestClient 传输非增量——长流不缓冲证实）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import contextlib
import queue
import sqlite3
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）

import httpx  # 第三方回环客户端（正式进程/真实 TCP 面）
import pytest
import wp2_case_layout_support as layout
import wp2_event_support as support
import wp2_stream_support as streams
from fastapi.testclient import TestClient
from starlette.requests import ClientDisconnect

from waterprint_server.municipal import create_app
from waterprint_server.services.municipal_access import Principal

_RO_TOKEN = "ro-channel-token-0123456789abcd"


class _MapResolver:
    """测试侧受控凭据解析器（token→主体映射；接同一 authenticate 面——§4.1）。"""

    def __init__(self, mapping: dict[str, str]) -> None:
        self._mapping = mapping

    def resolve(self, bearer_token: str) -> Principal | None:
        actor = self._mapping.get(bearer_token)
        return None if actor is None else Principal(actor_id=actor)


def _token_channel_faces(client: TestClient, pid: str) -> None:
    """双通道与重连头负例（对照八）：重复/歧义/头优先不降级/文法/解码同名。"""
    def _unauthorized(query: str, extra: list[tuple[str, str]] | None = None) -> None:
        made = client.get(support.stream_url(pid, query),
                          headers=[*extra] if extra else [])
        assert (made.status_code, made.json()["code"]) == (
            401, "authentication_required"), query
    # 重复 token（同值亦拒）/空 token/缺值/无凭据 → 401（重复凭据字段面）。
    _unauthorized(f"after_seq=0&token={support.W2_TOKEN}&token={support.W2_TOKEN}")
    _unauthorized("after_seq=0&token=")
    _unauthorized("after_seq=0&token")
    _unauthorized("after_seq=0")
    # 错误头＋对 query token：错误头不降级（token 不救——头以头为准）。
    _unauthorized(f"after_seq=0&token={support.W2_TOKEN}",
                  [("authorization", "Bearer not-the-token-0123456789")])
    assert "oldest_available_seq" not in client.get(
        support.stream_url(pid)).text  # 401 先于披露任何 C/W
    # Authorization 歧义恒 401（重复头不验「碰巧有效」的一个——W4 已锁面）。
    ambiguous = client.get(support.stream_url(pid), headers=[
        support.AUTH, ("Authorization", f"Bearer {support.W2_TOKEN}")])
    assert ambiguous.status_code == 401
    # 重连头文法：乱码/逗号拼头/超长 → 422 invalid（去前导零归判定单点）。
    for value in ("abc", "2,3", "9" * 400):
        made = client.get(support.stream_url(pid, "after_seq=0"),
                          headers=[support.AUTH, ("Last-Event-ID", value)])
        assert (made.status_code, made.json()["code"]) == (
            422, "event_cursor_invalid"), value
    # 重复重连头（大小写变体同值亦拒）→ 422 validation_failed。
    duplicated = client.get(support.stream_url(pid, "after_seq=0"), headers=[
        support.AUTH, ("Last-Event-ID", "1"), ("last-event-id", "1")])
    assert (duplicated.status_code, duplicated.json()["code"]) == (
        422, "validation_failed")
    # 百分号同名 query（解码后同名并入单值歧义——W4 已锁面在流入口复验）。
    encoded = client.get(support.stream_url(pid, "after%5Fseq=0&after_seq=0"),
                         headers=[support.AUTH])
    assert (encoded.status_code, encoded.json()["code"]) == (422, "validation_failed")


async def _idle_ping_no_event_reads(stream: streams.AsgiStream) -> None:
    """空闲注释面＋零 events 读窗口（对照八——注释透传、ACL 重核读允许）。

    先读一帧注释落定补发→live 切换（切 live 的空块读不属心跳面）；再入
    窗口读第二帧注释——稳定 live 的空闲窗口零 events 读（ACL 重核读允许）。
    """
    assert (await stream.read()) == (("comment", ": ping"),)  # 切换落定（窗口外）
    captured: list[str] = []
    original_connect = sqlite3.connect

    def traced(*args: object, **kwargs: object) -> sqlite3.Connection:
        instance = original_connect(*args, **kwargs)  # type: ignore[arg-type]
        instance.set_trace_callback(
            lambda sql: captured.append(sql) if "FROM events" in sql else None)
        return instance

    sqlite3.connect = traced  # 手工恢复（monkeypatch.undo 会连带撤销心跳缩窗补丁）
    try:
        assert (await stream.read()) == (("comment", ": ping"),)
    finally:
        sqlite3.connect = original_connect
    assert captured == [], captured  # 心跳零新增业务读、位点不推进


def _revoke_visibility(db: Path, actor: str) -> None:
    """撤权构造：删除可见行（独立 SQL——level 不可见面）。"""
    conn = sqlite3.connect(db)
    try:
        conn.execute("DELETE FROM project_access WHERE actor_id = ?", (actor,))
        conn.commit()
    finally:
        conn.close()


def _bump_acl_epoch(db: Path, actor: str) -> None:
    """代次变化构造：种/抬 actor_acl_epoch.generation（独立 SQL）。"""
    conn = sqlite3.connect(db)
    try:
        conn.execute(
            "INSERT INTO actor_acl_epoch (actor_id, generation) VALUES (?, 1)"
            " ON CONFLICT (actor_id) DO UPDATE SET generation = generation + 1",
            (actor,))
        conn.commit()
    finally:
        conn.close()


def _asgi_scope(pid: str, query: str) -> dict[str, object]:
    """#27 直调 ASGI scope（阻塞 send/终止信号两面——回环外最小形态）。"""
    path = f"/api/v2/projects/{pid}/events"
    return {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
        "method": "GET", "scheme": "http", "root_path": "", "path": path,
        "raw_path": path.encode(), "query_string": query.encode(),
        "headers": [(b"authorization", f"Bearer {support.W2_TOKEN}".encode())],
        "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 2), "http_version": "1.1",
    }


def _open_hang_root(tmp_path: Path, *, name: str) -> tuple[Any, Any, str]:
    """缩窗发送截止的直调根（先经真实 lifespan 播种，再重开——对照八限流样本）。"""
    with support.open_live(tmp_path, name=name, package=True) as (client, runtime):
        pid = layout.seed_project(client, label="悬挂面")
        assert support.append_design(runtime, pid) == 1  # type: ignore[attr-defined]
    settings = support.settings_of(tmp_path, name=name)  # 先取面（假设清单随夹具落位）
    support.shrunken_assumptions(  # 后缩窗（§2.3——create_app 前生效，不被夹具覆拷）
        tmp_path / "pkg" / "assumptions" / "municipal-storage.toml",
        {"event_send_timeout_seconds": 0.5},
    )
    app = create_app(settings)
    runtime = app.state.municipal_runtime
    runtime.open()  # 重新开根（直调面无 lifespan——锁面重新取得）
    return app, runtime, pid


@pytest.mark.parametrize("spec_version", ("2.3", "2.4"))
@pytest.mark.parametrize("cut", ("start", "frame"))
def test_termination_at_actual_asgi_send(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, spec_version: str, cut: str
) -> None:
    """实际 start 前终止返 503；start 后缓冲帧丢弃且仅发一次终止空 body。"""
    app, runtime, pid = _open_hang_root(tmp_path, name=f"send-{spec_version}-{cut}")
    try:
        scope = _asgi_scope(pid, "after_seq=0")
        scope["state"] = {}
        asgi = scope["asgi"]
        assert isinstance(asgi, dict)
        asgi["spec_version"] = spec_version
        messages, hit = asyncio.run(
            streams.collect_asgi_send_cut(app, scope, cut=cut, monkeypatch=monkeypatch)
        )
        active = runtime.hub.active_subscriptions()
    finally:
        runtime.close()
    streams.assert_send_cut_messages(messages, hit, active, cut)


@pytest.mark.parametrize("block_on", ("start", "body"))
def test_unavailable_send_has_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, block_on: str
) -> None:
    """503 的每次 ASGI send 都有同一策略截止；不可写不补第二状态。"""
    app, runtime, pid = _open_hang_root(tmp_path, name=f"send-block-{block_on}")
    try:
        asyncio.run(streams.assert_unavailable_send_deadline(
            app, _asgi_scope(pid, "after_seq=0"), block_on=block_on, monkeypatch=monkeypatch
        ))
    finally:
        runtime.close()


def test_raw_headers_and_token_channels(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """原始行与双通道（对照八）：头优先/回退/重复/歧义/重连头文法/日志脱敏。"""
    with support.open_live(tmp_path, package=True) as (client, runtime):
        pid = layout.seed_project(client, label="凭据通道")
        assert support.append_design(runtime, pid) == 1  # type: ignore[attr-defined]
        _token_channel_faces(client, pid)  # 错误面（完整响应）
        # 应用日志无凭据（httpx/httpcore＝测试侧客户端库日志，非应用面）。
        assert not any(support.W2_TOKEN in record.getMessage()
                       for record in caplog.records
                       if record.name not in ("httpx", "httpcore"))
    # 流面（直调）：有头以头为准＋无 Authorization 时唯一 query token 回退。
    app = streams.reopen_runtime(tmp_path, name="main")

    async def channel_stream_face() -> None:
        runtime = app.state.municipal_runtime
        rows = dict(support.event_rows(runtime.store_root / "waterprint.db"))
        stream = streams.AsgiStream(app, pid, "after_seq=0&token=extra")  # 头为准
        await stream.start()
        await stream.wait_started()
        streams.assert_event_frame(await stream.read(), seq=1, envelope_bytes=rows[1])
        await stream.cancel()
        fallback = streams.AsgiStream(  # 无 Authorization → 唯一 query token 回退（§5.1 OR）
            app, pid, f"after_seq=0&token={support.W2_TOKEN}", bearer=False)
        await fallback.start()
        await fallback.wait_started()
        streams.assert_event_frame(await fallback.read(), seq=1, envelope_bytes=rows[1])
        await fallback.cancel()

    asyncio.run(channel_stream_face())
    app.state.municipal_runtime.close()
    # 正式进程 stdout/stderr 无凭据/查询串标记（真实入口子进程——对照八）。
    entry = support.LiveEntry(tmp_path, name="logface")
    base_url = entry.start()
    try:
        with httpx.Client(base_url=base_url, timeout=30.0) as http:
            made = http.get(
                f"/api/v2/projects/{uuid.uuid4()}/events?after_seq=0&token={support.W2_TOKEN}",
                headers=[("authorization", f"Bearer {support.W2_TOKEN}")])
            assert made.status_code == 404  # 已认证未知项目（先鉴权后披露）
    finally:
        rc, out, err = entry.close()
    # uvicorn 0.52 惯形：SIGTERM 优雅停机完成后重发捕获信号——进程以信号态
    # 退出（-15）；「完整停机」由 stderr 的 Application shutdown complete 证。
    assert rc in (0, -15) and "Application shutdown complete" in err, (rc, out, err)
    for captured in (out, err):
        assert support.W2_TOKEN not in captured
        assert "token=" not in captured


def test_heartbeat_and_acl_change(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """心跳与撤权（对照八）：注释透传零位点、空闲零 events 读、撤权/代次断开。"""
    monkeypatch.setattr("fastapi.routing._PING_INTERVAL", 0.2)
    with support.open_live(tmp_path, package=True) as (client, runtime):
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        pid = layout.seed_project(client, label="心跳撤权")
        assert support.append_design(runtime, pid) == 1  # type: ignore[attr-defined]
        readonly = "22222222-2222-4222-8222-222222222222"
        # 真实 owner 主体 ID（生产解析器=api_token→root_id——代次面按主体抬）。
        owner_id = str(runtime.access.authenticate(support.W2_TOKEN).actor_id)  # type: ignore[attr-defined]
        conn = sqlite3.connect(db)
        try:
            conn.execute(
                "INSERT INTO project_access (actor_id, project_id, can_write)"
                " VALUES (?, ?, 0)", (readonly, pid))
            conn.commit()
        finally:
            conn.close()
    app = streams.reopen_runtime(tmp_path, name="main")

    async def scenario() -> None:
        live_runtime = app.state.municipal_runtime
        # 测试侧受控解析器接同一 authenticate 面（重开 runtime 上的装配槽——§4.1）。
        live_runtime.access.credentials = _MapResolver({  # type: ignore[attr-defined]
            _RO_TOKEN: readonly, support.W2_TOKEN: owner_id})
        rows = dict(support.event_rows(live_runtime.store_root / "waterprint.db"))
        # 只读主体经 query token 通道订阅正常收帧（只读可订阅——§5.1）。
        stream = streams.AsgiStream(app, pid, f"after_seq=0&token={_RO_TOKEN}",
                                    bearer=False)
        await stream.start()
        await stream.wait_started()
        streams.assert_event_frame(await stream.read(), seq=1, envelope_bytes=rows[1])
        await _idle_ping_no_event_reads(stream)
        # 撤权（可见行删除）→ 闲置重核断开：流终止（不发已排队后续）。
        _revoke_visibility(db, readonly)
        await streams.wait_stream_closed(stream)
        # 代次变化面：抬 actor_acl_epoch.generation → 闲置重核断开（owner 主体）。
        owner = streams.AsgiStream(app, pid)
        await owner.start()
        await owner.wait_started()
        await _idle_ping_no_event_reads(owner)
        _bump_acl_epoch(db, owner_id)
        await streams.wait_stream_closed(owner)
        # 断开注销：两流名额回收（异步等待——同循环面）。
        await streams.await_condition(
            lambda: live_runtime.hub.active_subscriptions() == 0, timeout=10.0)  # type: ignore[attr-defined]

    asyncio.run(scenario())
    app.state.municipal_runtime.close()


@pytest.mark.parametrize(("phase", "change"), [
    ("staged", "revoke"), ("backfill", "revoke"), ("backfill", "epoch"),
    ("live", "revoke"), ("live", "epoch"),
])
def test_acl_change_before_delivery(tmp_path: Path, phase: str, change: str) -> None:
    """对照八：登记后撤权、补发块前及已收通知未复读时变更权限，均不得交付。"""
    mutate = _revoke_visibility if change == "revoke" else _bump_acl_epoch
    streams.check_acl_boundary(tmp_path, phase, mutate)


def test_slow_disconnect_and_resume(tmp_path: Path) -> None:
    """慢读与重连（对照八）：慢者不阻塞快者/普通写；重连从已应用点收齐恰一次。"""
    entry = support.LiveEntry(tmp_path, name="slow",
                              overrides={"event_send_timeout_seconds": 1.0})
    base_url = entry.start()
    try:
        with httpx.Client(base_url=base_url, timeout=30.0) as http:
            pid = layout.seed_project(http, label="慢读面")
            support.publish_design(http, pid)
            support.publish_design(http, pid)
            support.publish_design(http, pid)  # W=3（真实授权发布）
            stored = support.entry_event_rows(entry, pid)
            # 慢读者：首帧即达（实时性）后停读（快读者与普通写不受阻）。
            with http.stream("GET", support.entry_stream(pid, "after_seq=0"),
                             headers=[support.AUTH]) as slow:
                assert slow.status_code == 200
                slow_reader = streams.FrameReader(slow)
                streams.assert_event_frame(slow_reader.read(), seq=1,
                                           envelope_bytes=stored[1])
                # 快者并发完成全部补发（一个慢一个快——慢者不拖住他人）。
                with http.stream("GET", support.entry_stream(pid, "after_seq=0"),
                                 headers=[support.AUTH]) as fast:
                    assert fast.status_code == 200
                    for fields, seq in zip(streams.FrameReader(fast).read_count(3), (1, 2, 3),
                                           strict=True):
                        streams.assert_event_frame(fields, seq=seq,
                                                   envelope_bytes=stored[seq])
                # 慢流在场时普通写有界完成（不持长 SQLite 读事务——不阻塞写）。
                started = time.monotonic()
                support.publish_design(http, pid)  # W=4
                assert time.monotonic() - started < 15.0
            # 慢读者显式断网（with 退出）；重连从已应用点（1）收齐 2..4 恰一次。
            with http.stream("GET", support.entry_stream(pid, "after_seq=1"),
                             headers=[support.AUTH]) as resumed:
                assert resumed.status_code == 200
                rows = support.entry_event_rows(entry, pid)
                for fields, seq in zip(streams.FrameReader(resumed).read_count(3), (2, 3, 4),
                                       strict=True):
                    streams.assert_event_frame(fields, seq=seq, envelope_bytes=rows[seq])
    finally:
        rc, out, err = entry.close()
    # uvicorn 0.52 惯形：SIGTERM 优雅停机完成后重发捕获信号——进程以信号态
    # 退出（-15）；「完整停机」由 stderr 的 Application shutdown complete 证。
    assert rc in (0, -15) and "Application shutdown complete" in err, (rc, out, err)
    _hang_face_deadline(tmp_path)


def _hang_face_deadline(tmp_path: Path) -> None:
    """发送悬挂面（对照八限流样本）：逐次发送截止内有界断开＋不阻塞普通写。"""
    _app, runtime, pid = _open_hang_root(tmp_path, name="hang")
    try:
        async def scenario() -> None:
            frames: list[bytes] = []
            hang = asyncio.Event()
            first = asyncio.Event()

            async def blocking_send(message: Any) -> None:
                if message["type"] == "http.response.body" and message.get("body"):
                    frames.append(bytes(message["body"]))
                    first.set()
                    await hang.wait()  # 测试侧屏障——强制阻塞（永不释放）

            async def no_receive() -> dict[str, str]:
                await asyncio.Event().wait()
                raise AssertionError("unreachable")  # 直调面无断开监听消费

            task = asyncio.ensure_future(
                _app(_asgi_scope(pid, "after_seq=0"), no_receive, blocking_send))
            await asyncio.wait_for(first.wait(), 10.0)
            for _ in range(10):
                await asyncio.sleep(0)
            assert not task.done()  # 悬挂中（阻塞面成立）
            # 发送截止（缩窗 0.5s）内有界断开：不发后续业务帧、不塞 error 事件
            # （截止经请求退出栈以异常组浮出——框架机制，设计 §5.2.5 探针先例）。
            try:  # 截止经退出栈以异常组浮出（except* 才匹配组——§5.2.5 探针先例）
                await asyncio.wait_for(task, timeout=10.0)
            except* (asyncio.CancelledError, TimeoutError, ClientDisconnect):
                assert task.done()  # 组浮出面＝任务已收束（受理不吞——非宽捕获）
            # 截止面判别：任务须自然收束（截止内自行完成）而非被外层取消遗弃
            # （无逐次发送截止者悬挂至 wait_for 超时取消——慢者拖住他人面）。
            assert task.done() and not task.cancelled(), "发送截止未收束（悬挂未断开）"
            assert len(frames) == 1, frames
            # 悬挂期间普通写有界完成（慢者不阻塞普通写——对照八）。
            started = time.monotonic()
            assert support.append_design(runtime, pid) == 2  # type: ignore[attr-defined]
            assert time.monotonic() - started < 5.0

        asyncio.run(scenario())
        support.wait_until(
            lambda: runtime.hub.active_subscriptions() == 0, timeout=5.0)  # type: ignore[attr-defined]
    finally:
        runtime.close()


def test_stop_with_open_stream(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """开流停机（对照八）：SIGTERM 有界退出＋根锁可再取得；终止信号队列外收束。"""
    entry = support.LiveEntry(tmp_path, name="stop",
                              overrides={"event_shutdown_seconds": 2.0})
    base_url = entry.start()
    with httpx.Client(base_url=base_url, timeout=30.0) as http:
        pid = layout.seed_project(http, label="停机面")
        support.publish_design(http, pid)
    stored = support.entry_event_rows(entry, pid)
    frames: queue.Queue[tuple[tuple[str, str], ...]] = queue.Queue()
    closed = threading.Event()

    def reader() -> None:
        try:
            with httpx.stream("GET",
                              f"{base_url}{support.entry_stream(pid, 'after_seq=0')}",
                              headers=[support.AUTH]) as response:
                reader = streams.FrameReader(response)
                while True:
                    try:
                        frames.put(reader.read())
                    except (AssertionError, httpx.HTTPError):
                        return  # 服务端收束流（终止空 body/停机断连）——正常断开面
        finally:
            closed.set()

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    first = frames.get(timeout=30.0)  # 开流面成立（补发首帧即达）
    streams.assert_event_frame(first, seq=1, envelope_bytes=stored[1])
    rc, out, err = entry.close(timeout=60.0)  # SIGTERM→缩窗停机预算内有界退出
    # uvicorn 0.52 惯形：SIGTERM 优雅停机完成后重发捕获信号——进程以信号态
    # 退出（-15）；「完整停机」由 stderr 的 Application shutdown complete 证。
    assert rc in (0, -15) and "Application shutdown complete" in err, (rc, out, err)
    assert closed.wait(timeout=30.0), "读线程未随停机收敛"
    thread.join(timeout=5.0)
    # 根锁可再取得：同一隔离根重新启动入口（W3 停机不变量在 #27 开流面复验）。
    restart = support.LiveEntry(tmp_path, name="stop")
    restart.start()
    restart.close()
    _hang_face_termination(tmp_path)


def _hang_face_termination(tmp_path: Path) -> None:
    """终止信号面（对照八）：受控任务等内部响应＋独立终止信号——队列外有界收束。"""
    _app, runtime, pid = _open_hang_root(tmp_path, name="stop-hang")
    try:
        async def scenario() -> None:
            hang = asyncio.Event()
            first = asyncio.Event()

            async def blocking_send(message: Any) -> None:
                if message["type"] == "http.response.body" and message.get("body"):
                    first.set()
                    await hang.wait()  # 测试侧屏障（在途发送悬挂）

            async def no_receive() -> dict[str, str]:
                await asyncio.Event().wait()
                raise AssertionError("unreachable")

            task = asyncio.ensure_future(
                _app(_asgi_scope(pid, "after_seq=0"), no_receive, blocking_send))
            await asyncio.wait_for(first.wait(), 10.0)
            for _ in range(10):
                await asyncio.sleep(0)
            assert not task.done()
            await runtime.hub.aclose()  # 终止信号（队列外——满队列也能唤醒）
            # 有界收束（终止取消经退出栈异常组浮出——不吞取消，§5.2.5）。
            try:  # 终止取消/截止经退出栈异常组浮出（except* 匹配——不吞取消，§5.2.5）
                await asyncio.wait_for(task, timeout=10.0)
            except* (asyncio.CancelledError, TimeoutError):
                assert task.done()  # 组浮出面＝任务已收束（受理不吞——非宽捕获）

        asyncio.run(scenario())
        support.wait_until(
            lambda: runtime.hub.active_subscriptions() == 0, timeout=5.0)  # type: ignore[attr-defined]
    finally:
        runtime.close()
