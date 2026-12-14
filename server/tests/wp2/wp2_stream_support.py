"""W5 事件流测试支撑（不收集 nodeid 的同目录支撑件——#27/#28 实发与帧面）。

输入:  test_storage 同根夹具 token、wp2_event_support（open_live/open_paused/
       事件写面/SQL 观察）、wp2_case_layout_support（真实授权创建/发布）、
       仓内数据包与假设清单真源（隔离拷贝可缩窗）
输出:  #28/#27 回环实发助手（pull/stream——原 test_event_replay 私有件按职
       责迁入，W5 起两件共用）、SSE 帧独立解析助手（对照八——逐帧 id/event/
       data 与持久行对拍；frame_fields 直调/httpx 共面）、定位读事务 trace 屏
       障（对照九「先读 W」/快照恢复——测试侧屏障非生产 failpoint）、正式入
       口子进程机件（LiveEntry——真实 uvicorn，缩窗经隔离根假设清单显式改
       值）、进程内直调 ASGI 流读取面（AsgiStream——锁版 TestClient 传输非
       增量，长流以直调任务＋有界帧队列承载「连接打开即可取帧」）、H1 同构
       样本与 #27 流矩阵 HTTP 层助手（test_event_replay 消费）
"""

# ══════════════════════════════════════════════════════════════════
# 规格：docs/norms/municipal-events-stream.md PROTOCOL-S/对照八/九（W5 生效
# 段）。期望值=独立 SELECT/独立 hashlib/独立帧解析（不调 server 产品判定、
# 不从产品常量导出）；屏障只在测试上下文按该测试自己的运行根设置，观察到
# 触发才放行，monkeypatch 于测试内撤销（不泄漏其他测试）。
# ══════════════════════════════════════════════════════════════════

import asyncio
import contextlib
import json
import sqlite3
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import wp2_case_layout_support as layout
import wp2_event_support as support
from starlette.responses import StreamingResponse
from test_storage import W2_TOKEN
from waterprint.contracts.event_envelope import (
    EventAggregate,
    EventEnvelope,
    EventType,
)
from waterprint.contracts.event_payloads_system import ReconciliationReport

from waterprint_server.municipal import create_app

AUTH = ("authorization", f"Bearer {W2_TOKEN}")


# ══ #27 流 URL 与 SSE 帧独立解析（对照八——不依赖框架对象）════════════

def read_frame(response: Any) -> tuple[tuple[str, str], ...]:
    """阻塞读一帧（至空行终结）；data/event/id/retry 值剥一个前导空格。

    注释行整体记 comment；帧未完整即流关闭＝无帧面失败。
    """
    fields: list[tuple[str, str]] = []
    for line in response.iter_lines():
        if not line:
            if fields:
                return tuple(fields)
            continue
        name, colon, value = line.partition(":")
        if colon and name in ("data", "event", "id", "retry"):
            fields.append((name, value[1:] if value.startswith(" ") else value))
        else:
            fields.append(("comment", line))
    raise AssertionError("流在读到完整帧前关闭（无帧面）")


class FrameReader:
    """httpx 流面帧读取器（单次 iter_lines——逐帧推进；独立解析）。

    httpx 响应迭代器单次消费——逐帧多次 iter_lines 会 StreamConsumed；本读
    取器持有一个行迭代器，逐帧拉行（阻塞至该帧完整——真 TCP 增量面）。
    """

    def __init__(self, response: Any) -> None:
        self._lines = response.iter_lines()

    def read(self) -> tuple[tuple[str, str], ...]:
        """阻塞读一帧（至空行终结）；解析同 frame_fields。"""
        fields: list[tuple[str, str]] = []
        for line in self._lines:
            if not line:
                if fields:
                    return tuple(fields)
                continue
            name, colon, value = line.partition(":")
            if colon and name in ("data", "event", "id", "retry"):
                fields.append((name, value[1:] if value.startswith(" ") else value))
            else:
                fields.append(("comment", line))
        raise AssertionError("流在读到完整帧前关闭（无帧面）")

    def read_count(self, count: int) -> list[tuple[tuple[str, str], ...]]:
        """连续读 count 帧（保序）。"""
        return [self.read() for _ in range(count)]


async def next_business_frame(
    stream: "AsgiStream", max_comments: int = 50
) -> tuple[tuple[str, str], ...]:
    """取下一业务帧（跳过注释——ping 不推进位点、可先于业务帧到达）。"""
    for _ in range(max_comments):
        fields = await stream.read()
        if fields[0][0] != "comment":
            return fields
    raise AssertionError("注释帧过多（业务帧未达）")


def seq_of(fields: tuple[tuple[str, str], ...]) -> int:
    """帧位点投影（id 字段整数值——独立解析面）。"""
    return int(dict(fields)["id"])


def assert_event_frame(
    fields: tuple[tuple[str, str], ...], *, seq: int, envelope_bytes: bytes
) -> None:
    """帧三字段逐项核对（字段各一次；id/event/data 与持久行逐字全等）。"""
    assert sorted(name for name, _value in fields) == ["data", "event", "id"], fields
    frame = dict(fields)
    stored = json.loads(envelope_bytes)
    assert frame["id"] == str(seq), (fields, seq)  # 位点 id 恰为 seq（不推进/不跳号）
    assert frame["event"] == stored["type"]
    assert frame["data"].encode("utf-8") == envelope_bytes  # canonical 不二次字符串化
    assert EventEnvelope.model_validate_json(frame["data"]).seq == seq


# ══ 进程内直调 ASGI 流面（锁版 TestClient 传输非增量——SSE 长流专用）══

def frame_fields(body: bytes) -> tuple[tuple[str, str], ...]:
    """SSE 帧字节→字段对（独立解析——直调面与 httpx 面共用）。"""
    assert body.endswith(b"\n\n"), body
    fields: list[tuple[str, str]] = []
    for raw in body[:-2].split(b"\n"):
        line = raw.decode("utf-8")
        name, colon, value = line.partition(":")
        if colon and name in ("data", "event", "id", "retry"):
            fields.append((name, value[1:] if value.startswith(" ") else value))
        else:
            fields.append(("comment", line))
    return tuple(fields)


class AsgiStream:
    """直调 ASGI 的 #27 流读取面（真实 app 全中间件链；测试侧判定屏障）。

    经 asyncio 任务调真实 app，send 逐消息推帧入队列；帧读取有界等待——
    流保持打开即可取帧（不以 EOF 缓冲证实时性）；cancel()＝客户端断开面
    （任务取消→预检 finally 注销）。调用方自备事件循环与已开根 app：无
    lifespan＝投递器不启动（确定性无分发面）；live 分发面经
    router.lifespan_context 在同循环承载（订阅原语与投递器同循环——不跨
    线程置位 Future）。
    """

    def __init__(
        self, app: Any, pid: str, query: str = "", *,
        headers: list[tuple[str, str]] | None = None, bearer: bool = True,
    ) -> None:
        path = f"/api/v2/projects/{pid}/events"
        self._app = app
        pairs = [(b"authorization", f"Bearer {W2_TOKEN}".encode())] if bearer else []
        pairs += [(name.lower().encode(), value.encode()) for name, value in headers or []]
        self._scope: dict[str, Any] = {
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
            "method": "GET", "scheme": "http", "root_path": "", "path": path,
            "raw_path": path.encode(), "query_string": query.encode(),
            "headers": pairs,
            "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 2), "http_version": "1.1",
        }
        self.status: int | None = None
        self.headers: list[tuple[bytes, bytes]] = []
        self._frames: asyncio.Queue[bytes] | None = None
        self._started: asyncio.Event | None = None
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._frames = asyncio.Queue()
        self._started = asyncio.Event()
        self._task = asyncio.ensure_future(self._run())

    async def _run(self) -> None:
        async def send(message: Any) -> None:
            if message["type"] == "http.response.start":
                self.status = int(message["status"])
                self.headers = list(message.get("headers") or [])
                assert self._started is not None
                self._started.set()
            elif message["type"] == "http.response.body":
                body = bytes(message.get("body") or b"")
                if body:  # 完整 body 消息＝一帧；终止空 body 由任务完成承载
                    assert self._frames is not None
                    await self._frames.put(body)

        async def receive() -> dict[str, str]:
            await asyncio.Event().wait()  # 直调面无断开监听消费（spec 2.4 分支）
            raise AssertionError("unreachable")

        await self._app(self._scope, receive, send)

    async def wait_started(self, timeout: float = 15.0) -> None:
        """等待响应开始（200 面成立——预检拒绝/异常即抛，不静默）。"""
        assert self._started is not None and self._task is not None
        await asyncio.wait_for(self._started.wait(), timeout)
        assert self.status == 200, (self.status, self.headers)

    async def read(self, timeout: float = 15.0) -> tuple[tuple[str, str], ...]:
        """有界取一帧（完整 body 消息＝一帧——逐字段解析）。"""
        assert self._frames is not None
        return frame_fields(await asyncio.wait_for(self._frames.get(), timeout))

    @property
    def done(self) -> bool:
        """流任务是否已收束（撤权/终止断开观察面）。"""
        return self._task is not None and self._task.done()

    async def cancel(self) -> None:
        """客户端断开面（任务取消→预检 finally 注销）。"""
        assert self._task is not None
        self._task.cancel()
        with contextlib.suppress(BaseException):
            await self._task


async def wait_stream_closed(stream: AsgiStream, timeout: float = 10.0) -> None:
    """有界等流收束（服务端断开面——撤权/终止后不再有帧）。"""
    deadline = time.monotonic() + timeout
    while not stream.done:
        if time.monotonic() > deadline:
            raise AssertionError("流未在时限内收束（撤权/终止断开面失效）")
        await asyncio.sleep(0.01)


async def await_condition(
    predicate: Callable[[], bool], timeout: float = 15.0,
    message: str = "条件未在时限内成立",
) -> None:
    """异步谓词等待（同循环组件面——阻塞式轮询会饿死同循环投递器）。"""
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError(f"{message}（时限 {timeout}s）")
        await asyncio.sleep(0.02)


async def collect_asgi_messages(
    app: Any, scope: dict[str, object], sender: Any | None = None
) -> list[dict[str, Any]]:
    """真实 ASGI 全消息记录（无竞争 receive 监听器——发送边界 2.3/2.4 共用）。"""
    messages: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        messages.append(message.copy())

    async def receive() -> dict[str, str]:
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    await app(scope, receive, send if sender is None else sender)
    return messages


async def collect_asgi_send_cut(
    app: Any, scope: dict[str, object], *, cut: str, monkeypatch: Any,
    sender: Any | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """在框架实际交给发送边界前同循环注销，记录线消息及命中时订阅状态。"""
    hit: list[str] = []
    original = StreamingResponse.stream_response

    async def stream(response: Any, send: Any) -> None:
        async def edge(message: Any) -> None:
            is_start = message["type"] == "http.response.start"
            is_business = message.get("body", b"").startswith(b"data:")
            if not hit and (is_start if cut == "start" else is_business):
                state = scope["state"]
                assert isinstance(state, dict)
                session = state["sse_session"]
                hit.append(session.subscription.state)
                session.hub.unregister(session.subscription)
            await send(message)

        await original(response, edge)

    monkeypatch.setattr(StreamingResponse, "stream_response", stream)
    messages = await asyncio.wait_for(collect_asgi_messages(app, scope, sender), 5.0)
    return messages, hit


def assert_send_cut_messages(
    messages: list[dict[str, Any]], hit: list[str], active: int, cut: str
) -> None:
    """核对实际 start 前 503、start 后丢帧及恰一次终止空 body。"""
    starts = [message["status"] for message in messages if "status" in message]
    bodies = [
        message.get("body", b"")
        for message in messages if message["type"] == "http.response.body"
    ]
    ends = sum(
        message["type"] == "http.response.body" and not message.get("more_body", False)
        for message in messages
    )
    assert len(hit) == 1  # 注销确在框架把目标消息交给发送边界前发生
    assert active == 0 and ends == 1
    if cut == "start":
        assert starts == [503]  # 不得提前补 200
        start = next(message for message in messages if "status" in message)
        assert dict(start["headers"])[b"content-type"].startswith(b"application/json")
        payload = json.loads(b"".join(bodies))
        assert set(payload) == {"code", "message", "request_id", "details", "retryable"}
        assert (payload["code"], payload["retryable"]) == ("storage_unavailable", False)
    else:
        assert starts == [200]  # 已提交状态不改写
        assert bodies == [b""]  # 缓冲业务帧不得越过终止边界；终止空 body 恰一次


async def assert_unavailable_send_deadline(
    app: Any, scope: dict[str, object], *, block_on: str, monkeypatch: Any
) -> None:
    """阻塞 503 的 start/body 实发：逐次截止、发送取消传播且无第二状态。"""
    scope["state"] = {}
    asgi = scope["asgi"]
    assert isinstance(asgi, dict)
    asgi["spec_version"] = "2.4"
    messages: list[dict[str, Any]] = []
    entered, cancelled, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def blocking_send(message: dict[str, Any]) -> None:
        messages.append(message.copy())
        is_start = message["type"] == "http.response.start" and message["status"] == 503
        is_body = message["type"] == "http.response.body" and any(
            item.get("status") == 503 for item in messages
        )
        if is_start if block_on == "start" else is_body:
            entered.set()
            try:
                await release.wait()
            except asyncio.CancelledError:
                cancelled.set()
                raise

    started = time.monotonic()
    try:
        await collect_asgi_send_cut(
            app, scope, cut="start", monkeypatch=monkeypatch, sender=blocking_send
        )
    except* TimeoutError:
        pass  # 内层逐次截止或外层五秒看守均到此；下方 elapsed 区分二者
    finally:
        release.set()
    assert entered.is_set() and cancelled.is_set()  # 阻塞 send 收到取消并原样传播
    assert time.monotonic() - started < 2.0  # 策略 0.5 秒截止，非外层五秒看守救场
    starts = [message["status"] for message in messages if "status" in message]
    assert starts == [503]  # 不可写只结束本响应，不补第二个状态


async def asgi_get(
    app: Any, path: str, query: str = "", *,
    headers: list[tuple[str, str]] | None = None, bearer: bool = True,
) -> tuple[int, bytes]:
    """直调 GET（完整响应收集——错误/详情/401 面）。"""
    pairs = [(b"authorization", f"Bearer {W2_TOKEN}".encode())] if bearer else []
    pairs += [(name.lower().encode(), value.encode()) for name, value in headers or []]
    scope: dict[str, Any] = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
        "method": "GET", "scheme": "http", "root_path": "", "path": path,
        "raw_path": (path + (f"?{query}" if query else "")).encode(),
        "query_string": query.encode(),
        "headers": pairs,
        "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 2), "http_version": "1.1",
    }
    status = 0
    chunks: list[bytes] = []

    async def send(message: Any) -> None:
        nonlocal status
        if message["type"] == "http.response.start":
            status = int(message["status"])
        elif message["type"] == "http.response.body":
            chunks.append(bytes(message.get("body") or b""))

    async def receive() -> dict[str, str]:
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    await app(scope, receive, send)
    return status, b"".join(chunks)


async def _assert_acl_rejected(hub: Any, sub: Any, phase: str, notice: Any) -> None:
    """定位失败不暴露项目；已定位的连接只能终止，不再交付数据。"""
    from waterprint_server.services.municipal_subscription_slot import (
        ProjectInvisible,
        SubscriptionTerminated,
    )

    try:
        if phase == "staged":
            await hub.locate(sub, cursor_seq=0)
        elif phase == "backfill":
            await hub.replay_block(sub)
        else:
            await hub.read_envelope(sub, notice)
    except ProjectInvisible:
        assert phase == "staged"
    except SubscriptionTerminated:
        assert phase != "staged"
    else:
        raise AssertionError(f"{phase} 权限变化后仍允许定位或交付")
    if phase == "backfill":
        assert sub.cursor_seq == 0
    assert sub.termination_signal.is_set() and sub.state == "released"
    assert hub.active_subscriptions() == 0
    assert not hub.protection().blocked and hub.protection().through is None


def check_acl_boundary(
    tmp_path: Path, phase: str, mutate: Callable[[Path, str], None],
) -> None:
    """对照八：在真实订阅的定位、补发和通知复读前提交权限变化。"""
    from waterprint_server.services.municipal_access import Principal

    async def exercise(hub: Any, runtime: Any, project_id: str, db: Path) -> None:
        reader = Principal(actor_id=str(uuid.uuid4()))
        with contextlib.closing(sqlite3.connect(db)) as writer:
            writer.execute("INSERT INTO project_access VALUES (?, ?, 0)",
                           (reader.actor_id, project_id))
            writer.commit()
        sub = await hub.register(reader, project_id=project_id)
        notice = None
        try:
            if phase == "backfill":
                await hub.locate(sub, cursor_seq=0)
                assert sub.watermark0 == 1 and sub.cursor_seq == 0
            elif phase == "live":
                await hub.locate(sub, cursor_seq=None)
                assert await hub.replay_block(sub) == ()
                assert await asyncio.to_thread(support.append_design, runtime, project_id) == 2
                notice = await asyncio.wait_for(sub.receive(), timeout=10.0)
                assert notice.seq == 2 and hub.protection().through == 1
            mutate(db, reader.actor_id)
            await _assert_acl_rejected(hub, sub, phase, notice)
        finally:
            hub.unregister(sub)

    with support.open_live(tmp_path) as (client, runtime):
        project = layout.seed_project(client)
        assert support.append_design(runtime, project) == 1
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        client.portal.call(exercise, support.hub_of(runtime), runtime, project, db)
        expected = [1, 2] if phase == "live" else [1]
        assert support.page_seqs(support.pull_page(client, project)) == expected


def check_pull_loopback(tmp_path: Path) -> None:
    """#28 在正式服务子进程实发，逐页核对独立读取的原信封和全局水位。"""
    import httpx

    entry = support.LiveEntry(tmp_path, name="pull-anchor")
    base_url = entry.start()
    try:
        with httpx.Client(base_url=base_url, timeout=30.0) as http:
            project = layout.seed_project(http, label="拉取锚")
            for _ in range(2):
                support.publish_design(http, project)
            rows = support.entry_event_rows(entry, project)
            assert sorted(rows) == [1, 2]
            for after, seq in ((0, 1), (1, 2)):
                page = support.pull_page(http, project, after_seq=str(after), limit="1")
                assert page.status_code == 200
                assert page.headers["content-type"] == "application/json"
                assert page.json() == {"snapshot_seq": 2, "items": [json.loads(rows[seq])]}
            last = support.pull_page(http, project, after_seq="2")
            assert last.status_code == 200 and last.json() == {"snapshot_seq": 2, "items": []}
    finally:
        rc, _out, err = entry.close()
    assert rc in (0, -15) and "Application shutdown complete" in err


def reopen_runtime(tmp_path: Path, *, name: str) -> Any:
    """同根重开（真实 create_app＋runtime.open——直调面无 lifespan：投递器
    不启动＝确定性无分发面；用毕由调用方 close）。"""
    app = create_app(support.settings_of(tmp_path, name=name))
    app.state.municipal_runtime.open()
    return app
