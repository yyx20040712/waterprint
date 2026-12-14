"""W5 流面期望承载支撑（不收集 nodeid 的同目录支撑件）。

输入:  wp2_stream_support（直调流面/帧解析/reopen）、wp2_event_support（事件
       写面/SQL 观察/open_live）、wp2_case_layout_support（真实授权创建）、
       sqlite3（测试侧 trace 屏障挂点）
输出:  定位读事务 trace 屏障（对照九「先读 W」/快照恢复——一次性绑定定位连
       接，与投递器并发读面隔离）、H1 同构样本（marker 报告变体）、#27 流矩
       阵 HTTP 层助手（暂停根/活动根双列——对照八）、交错屏障面与快照恢复
       流面（test_event_replay 消费——期望承载；WP2-B4 设计 §5/7）
"""

# ══════════════════════════════════════════════════════════════════
# 规格：docs/norms/municipal-events-stream.md PROTOCOL-S/对照八/九（W5 生效
# 段）。期望值=独立 SELECT/独立 hashlib/独立帧解析（不调 server 产品判定、
# 不从产品常量导出）；屏障只在测试上下文按该测试自己的运行根设置，观察到
# 触发才放行，monkeypatch 于测试内撤销（不泄漏其他测试）。
# ══════════════════════════════════════════════════════════════════

import asyncio
import json
import sqlite3
import threading
import uuid
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import wp2_case_layout_support as layout
import wp2_event_support as support
import wp2_stream_support as streams
from test_storage import W2_TOKEN
from waterprint.contracts.event_envelope import (
    EventAggregate,
    EventType,
)
from waterprint.contracts.event_payloads_system import ReconciliationReport

from waterprint_server.municipal import create_app
from waterprint_server.routers.municipal_protocol import MunicipalHttpError
from waterprint_server.routers.municipal_queries import merge_event_cursor
from waterprint_server.services.municipal_subscription_slot import (
    CursorExpired,
    EventNotice,
    SubscriptionTerminated,
)

# ══ 定位读事务 trace 屏障（对照九——测试侧屏障，非生产 failpoint）══════

def arm_locate_barriers(
    monkeypatch: Any, actions: list[tuple[str, Callable[[], None]]]
) -> list[bool]:
    """经 monkeypatch 替换 sqlite3.connect 挂一次性语句屏障。

    actions=(SQL 片段, 回调)——首片段在其首个匹配语句处恰触发一次并把宿
    主连接绑定为定位连接；后续片段只在该连接的匹配语句处触发（与投递器/
    其他读并发面隔离——同文 SQL 不误触）。回调内新语句不重入；定位/补发
    后续读面被已触发守卫忽略。返回触发标记列表（调用方断言全真——屏障确
    在原线触发）。测试内 monkeypatch 撤销。
    """
    original_connect = sqlite3.connect
    fired = [False] * len(actions)
    running = False
    primed: list[sqlite3.Connection | None] = [None]  # 首屏障宿主＝定位连接

    def traced(*args: object, **kwargs: object) -> sqlite3.Connection:
        conn = original_connect(*args, **kwargs)  # type: ignore[arg-type]

        def barrier(sql: str) -> None:
            nonlocal running
            if running:
                return
            for index, (needle, action) in enumerate(actions):
                if fired[index] or needle not in sql:
                    continue
                if index > 0 and primed[0] is not conn:
                    continue  # 后续屏障只认定位连接（与投递器/其他读并发面隔离）
                if index == 0:
                    primed[0] = conn
                fired[index] = True
                running = True
                try:
                    action()
                finally:
                    running = False

        conn.set_trace_callback(barrier)
        return conn

    monkeypatch.setattr(sqlite3, "connect", traced)
    return fired


# ══ H1 同构样本与 #27 流矩阵 HTTP 层（test_event_replay 消费）══════════

def commit_h1_sample(
    runtime: object, pid_a: str, pid_b: str, *, marker_report: bool = False
) -> str | None:
    """H1 同构全局样本 (1:A, 2:B, 3:A, 4:@system, 5:B, 6:A)——对照九构造面。

    marker_report=True 时 4 号为含两项目标记的独立构造报告（scanned_counts
    双键——审计原始段逐字含标记）并返回 report_id；否则用缺省报告助手
    （返回 None）。
    """
    assert support.append_design(runtime, pid_a) == 1  # type: ignore[attr-defined]
    assert support.append_design(runtime, pid_b) == 2  # type: ignore[attr-defined]
    assert support.append_design(runtime, pid_a) == 3  # type: ignore[attr-defined]
    report_id: str | None = None
    if marker_report:
        report_id = str(uuid.uuid4())
        assert support.append_event(  # type: ignore[attr-defined]
            runtime, project_id="@system",
            event_type=EventType.RECONCILIATION_REPORT,
            aggregate=EventAggregate(type="ReconciliationReport", id=report_id),
            payload=ReconciliationReport(
                report_id=report_id, service_instance_id="w5-cross-check",
                restart_kind="graceful", scanned_counts={pid_a: 1, pid_b: 2},
                reclassified_runs=(), interrupted_ai_turns=(), orphan_actions=(),
                details_ref=None,
            ),
        ) == 4
    else:
        assert support.append_system_report(runtime) == 4  # type: ignore[attr-defined]
    assert support.append_design(runtime, pid_b) == 5  # type: ignore[attr-defined]
    assert support.append_design(runtime, pid_a) == 6  # type: ignore[attr-defined]
    return report_id


def stream_matrix_paused(tmp_path: Path, pid_a: str, pid_b: str) -> None:
    """#27 列 HTTP 面（直调无 lifespan＝投递器不启动——确定性无分发；对照八）。

    补发不筛 delivered_at（帧 [1,3]）；头/双游标合并各面；422 拒面 200 前
    裁定。期望真源＝对照八（运行清单矩阵 #27 列）。
    """
    app = streams.reopen_runtime(tmp_path, name="main")  # open_paused 同根名（移植面）
    try:
        async def scenario() -> None:
            db = app.state.municipal_runtime.store_root / "waterprint.db"
            rows = dict(support.event_rows(db))
            path = f"/api/v2/projects/{pid_a}/events"

            async def frames(
                query: str, extra: list[tuple[str, str]], count: int
            ) -> list[int]:
                stream = streams.AsgiStream(app, pid_a, query, headers=extra)
                await stream.start()
                await stream.wait_started()
                got = [streams.seq_of(item) for item in
                       [await stream.read() for _ in range(count)]]
                await stream.cancel()
                return got

            async def reject(
                query: str, extra: list[tuple[str, str]],
                code: str = "event_cursor_invalid",
            ) -> None:
                status, body = await streams.asgi_get(app, path, query, headers=extra)
                assert (status, json.loads(body)["code"]) == (422, code), (query, body)

            # 裸 query 0（无头）＝明示首次最早保留 a=C=0 → 帧 [1,3]（未分发已提交可见）。
            assert await frames("after_seq=0", [], 2) == [1, 3]
            # 头 0 单独＝普通零位点（C=0 → a=C=0 同帧面；C>0 时该面 409——判定层取证）。
            assert await frames("", [("Last-Event-ID", "0")], 2) == [1, 3]
            # 头 0＋query 0（等值双零）＝同上（等值＝普通续传判定）；头 1＋query 1 续传 [3]。
            assert await frames("after_seq=0", [("Last-Event-ID", "0")], 2) == [1, 3]
            assert await frames("after_seq=1", [("Last-Event-ID", "1")], 1) == [3]
            # 等值续传帧独立对拍 SQL（id/event/data 与持久行逐字全等——非仅序号）。
            stream = streams.AsgiStream(app, pid_a, "after_seq=1",
                                headers=[("Last-Event-ID", "1")])
            await stream.start()
            await stream.wait_started()
            streams.assert_event_frame(await stream.read(), seq=3, envelope_bytes=rows[3])
            await stream.cancel()
            # 数值不等（头 2＋query 3，比较在过期判定之前）/n>W₀/逗号拼头/文法乱码。
            await reject("after_seq=3", [("Last-Event-ID", "2")])
            await reject("after_seq=4", [])
            await reject("", [("Last-Event-ID", "2,3")])
            await reject("", [("Last-Event-ID", "abc")])
            await reject("after_seq=" + "9" * 400, [])
            # 重复重连头（大小写变体同值亦拒）→ 422 validation_failed（头歧义面）。
            await reject("", [("Last-Event-ID", "1"), ("last-event-id", "1")],
                         "validation_failed")
            # B 项目最大号（2）≠W（3）：B 携 after_seq=3 续传合法（空补发等 live
            # ——把项目最大号当 W 者对此误 422 即红——对照七同构面在流入口复验）。
            stream_b = streams.AsgiStream(app, pid_b, "after_seq=3")
            await stream_b.start()
            await stream_b.wait_started()
            await stream_b.cancel()

        asyncio.run(scenario())
    finally:
        app.state.municipal_runtime.close()


def stream_matrix_live(tmp_path: Path) -> None:
    """#27 列活动根面（真实 lifespan 同循环投递器——对照八）。

    无游标＝仅 live（已提交一概不发、新提交后首帧恰新号）；n=W₀＝补发空等
    live。期望真源＝对照八。
    """
    with support.open_live(tmp_path, name="stream-live", package=True) as (client, runtime):
        pid = layout.seed_project(client, label="流矩阵")
        for seq in (1, 2, 3):
            assert support.append_design(runtime, pid) == seq  # type: ignore[attr-defined]
    app = create_app(support.settings_of(tmp_path, name="stream-live"))

    async def scenario() -> None:
        async with app.router.lifespan_context(app):  # 真实 lifespan（同循环投递器）
            runtime = app.state.municipal_runtime
            db = runtime.store_root / "waterprint.db"
            # 无游标＝仅 live：已提交一概不发（≤W₀）；新提交后首帧恰新号（等 live）。
            stream = streams.AsgiStream(app, pid)
            await stream.start()
            await stream.wait_started()
            fresh = support.append_design(runtime, pid)  # type: ignore[attr-defined]
            grown = dict(support.event_rows(db))  # type: ignore[attr-defined]
            streams.assert_event_frame(await stream.read(), seq=fresh, envelope_bytes=grown[fresh])
            await stream.cancel()
            # n=W₀（当时水位）＝补发空等 live：新提交后首帧恰新号（不是 404/422）。
            resumed = streams.AsgiStream(app, pid, f"after_seq={support.watermark(db)}")
            await resumed.start()
            await resumed.wait_started()
            fresh = support.append_design(runtime, pid)  # type: ignore[attr-defined]
            grown = dict(support.event_rows(db))  # type: ignore[attr-defined]
            streams.assert_event_frame(await resumed.read(), seq=fresh, envelope_bytes=grown[fresh])
            await resumed.cancel()
            assert support.watermark(db) == 5  # type: ignore[attr-defined]

    asyncio.run(scenario())


# ══ W5 交错/恢复流面（对照九——test_event_replay 消费的期望承载助手）════


def watermark_barrier_face(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """「先读 W」跨事务水位错位面（对照九——测试侧 trace 屏障，非生产 failpoint）。

    登记后、定位读事务首 SELECT 前并发提交 2:A；携 after_seq=0 重连 → 帧
    [1,2] 在投递器放行前即达（补发按新 W₀ 覆盖——先读 W 者丢 2 即红）。
    """
    with support.open_live(tmp_path, name="barrier", package=True) as (client, runtime):
        pid = layout.seed_project(client, label="水位错位")
        assert support.append_design(runtime, pid) == 1  # type: ignore[attr-defined]
    app = create_app(support.settings_of(tmp_path, name="barrier"))

    async def face() -> None:
        barrier_runtime = app.state.municipal_runtime
        db_path = barrier_runtime.store_root / "waterprint.db"
        barrier_runtime.open()  # 无 lifespan＝投递器不启动（确定性无分发面）
        try:
            fired = arm_locate_barriers(monkeypatch, [
                ("SELECT owner_id FROM projects",
                 lambda: support.append_design(barrier_runtime, pid)),  # type: ignore[attr-defined]
            ])
            stream = streams.AsgiStream(app, pid, "after_seq=0")
            await stream.start()
            await stream.wait_started()
            frames = [await stream.read() for _ in range(2)]  # 补发即达（无投递器）
            await stream.cancel()
            assert all(fired), "屏障未触发（定位读面未走原线）"
            envelopes = dict(support.event_rows(db_path))  # 屏障提交后的独立 SELECT
            for fields, seq in zip(frames, (1, 2), strict=True):
                streams.assert_event_frame(fields, seq=seq, envelope_bytes=envelopes[seq])
        finally:
            barrier_runtime.close()

    asyncio.run(face())




async def resync_stream_face(
    app: Any, db: Path, rows: dict[int, bytes], pid_a: str,
    fired: list[bool],
) -> None:
    """恢复流面（对照九）：屏障交错 10:B/11:A → 帧 [9,11] 恰一次；重连重复必同内容。"""
    stream = streams.AsgiStream(app, pid_a, "after_seq=8")
    await stream.start()
    await stream.wait_started()
    first = await streams.next_business_frame(stream)  # 补发 (8,10]→帧 9（屏障已提交 10:B）
    second = await streams.next_business_frame(stream)  # 11 走 live（W₀=10 后提交——投递器分发）
    # 恰一次面：其后连读三帧全为注释（无 9/10/11 重复——ping 不推进位点）。
    tail = [(await stream.read())[0][0] for _ in range(3)]
    await stream.cancel()
    assert all(fired), "屏障未触发（定位读面未走原线）"
    envelopes = dict(support.event_rows(db))  # 交错提交后的独立 SELECT（9/11 皆在档）
    streams.assert_event_frame(first, seq=9, envelope_bytes=envelopes[9])
    streams.assert_event_frame(second, seq=11, envelope_bytes=envelopes[11])  # type: ignore[attr-defined]
    assert tail == ["comment", "comment", "comment"], tail
    # 重连（断线前已读未应用末帧不跳过）：after_seq=8 → [9,11] 逐字节重复必同内容。
    resumed = streams.AsgiStream(app, pid_a, "after_seq=8")
    await resumed.start()
    await resumed.wait_started()
    again = [await streams.next_business_frame(resumed) for _ in range(2)]
    await resumed.cancel()
    streams.assert_event_frame(again[0], seq=9, envelope_bytes=envelopes[9])
    streams.assert_event_frame(again[1], seq=11, envelope_bytes=envelopes[11])  # type: ignore[attr-defined]


def h3_three_state_face(tmp_path: Path, monkeypatch: Any) -> None:
    """H3 三态定位纯判定：同次读数 C=3/W=8，不改库、不发 C>0 HTTP。"""
    with support.open_paused(tmp_path, name="h3", package=True) as (client, runtime):
        pid = layout.seed_project(client, label="三态游标")
        hub = support.hub_of(runtime)
        principal = runtime.access.authenticate(W2_TOKEN)  # type: ignore[attr-defined]
        assert principal is not None
        calls: list[int] = []

        async def scenario() -> None:
            async def immediate(fn: Callable[[], Any]) -> Any:
                return fn()

            def located(_subscription: Any) -> Any:
                calls.append(1)
                return SimpleNamespace(
                    invisible=False, epoch=1, watermark=8, archived_through=3,
                )

            monkeypatch.setattr(hub, "_run_thread", immediate)
            monkeypatch.setattr(hub, "_locate_once", located)

            async def start(query: str | None, header: str | None) -> int:
                sub = await hub.register(principal, project_id=pid)
                try:
                    cursor = merge_event_cursor(query, header, "h3-pure")
                    await hub.locate(sub, cursor_seq=cursor)
                    return sub.start_seq
                finally:
                    hub.unregister(sub)

            assert await start(None, None) == 8  # 双缺＝仅 live
            assert await start("00", None) == 3  # 裸 query 全零＝最早保留
            assert await start("0007", None) == 7
            assert await start("08", "8") == 8
            with pytest.raises(CursorExpired):
                await start(None, "0")
            with pytest.raises(CursorExpired):
                await start("00", "0")
            with pytest.raises(MunicipalHttpError):
                await start("2", "3")  # 双值不等先于过期判定

        client.portal.call(scenario)
        assert len(calls) == 6  # 每次定位只调用一次同次 C/W 读数面


def _block_read(
    monkeypatch: Any, hub: Any, name: str, seen: list[Any] | None = None,
) -> tuple[threading.Event, threading.Event]:
    """在线程读面设可判定屏障；返回 entered/release，不依赖 sleep 猜时序。"""
    original = getattr(hub, name)
    entered, release = threading.Event(), threading.Event()

    def blocked(*args: Any) -> Any:
        if seen is not None:
            seen.append(args[0])
        entered.set()
        assert release.wait(30.0), "读屏障未及时放行"
        return original(*args)

    monkeypatch.setattr(hub, name, blocked)
    return entered, release


def _assert_released(hub: Any, sub: Any) -> None:
    assert sub.state == "released" and sub.termination_signal.is_set()
    assert hub.active_subscriptions() == 0
    hub.unregister(sub)
    assert hub.active_subscriptions() == 0  # 名额与终止幂等，恰释放一次


def terminated_locate_face(tmp_path: Path, monkeypatch: Any) -> None:
    """定位等待期间注销：读返回不得把已释放订阅迁回 located。"""
    with support.open_paused(tmp_path, name="locate-cut", package=True) as (client, runtime):
        pid = layout.seed_project(client, label="定位终止")
        hub = support.hub_of(runtime)
        principal = runtime.access.authenticate(W2_TOKEN)  # type: ignore[attr-defined]
        assert principal is not None
        entered, release = _block_read(monkeypatch, hub, "_locate_once")

        async def scenario() -> None:
            sub = await hub.register(principal, project_id=pid)
            task = asyncio.create_task(hub.locate(sub, cursor_seq=None))
            try:
                assert await asyncio.to_thread(entered.wait, 10.0)
                hub.unregister(sub)
                release.set()
                with pytest.raises(SubscriptionTerminated):
                    await asyncio.wait_for(task, 10.0)
                _assert_released(hub, sub)
            finally:
                release.set()
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

        client.portal.call(scenario)


async def _assert_direct_handoff_release(hub: Any, principal: Any, project_id: str) -> None:
    """offer 直交等待者至 receive 恢复窗：保护连续，释放后不得交付。"""
    direct = await hub.register(principal, project_id=project_id)
    await hub.locate(direct, cursor_seq=0)
    while await hub.replay_block(direct):
        pass
    direct_task = asyncio.create_task(direct.receive())
    try:
        await asyncio.sleep(0)  # 让唯一接收者进入空队列等待
        assert not direct_task.done()
        notice = EventNotice(1, project_id, "2" * 64)
        hub.dispatch((notice,))
        assert not direct_task.done()  # 当前协程未让出＝receive 尚未恢复
        assert direct.pending_count == 0 and direct.inflight == {1}
        assert hub.protection().through == 0  # 直交窗口仍保护到 seq-1
        hub.unregister(direct)
        with pytest.raises(SubscriptionTerminated):
            await asyncio.wait_for(direct_task, 10.0)
        _assert_released(hub, direct)
        assert not direct.inflight
    finally:
        hub.unregister(direct)
        if not direct_task.done():
            direct_task.cancel()
            await asyncio.gather(direct_task, return_exceptions=True)


def terminated_replay_face(tmp_path: Path, monkeypatch: Any) -> None:
    """补发等待期间注销：空块返回不得把已释放订阅迁回 live。"""
    with support.open_paused(tmp_path, name="replay-cut", package=True) as (client, runtime):
        pid = layout.seed_project(client, label="补发终止")
        hub = support.hub_of(runtime)
        principal = runtime.access.authenticate(W2_TOKEN)  # type: ignore[attr-defined]
        assert principal is not None
        entered, release = _block_read(monkeypatch, hub, "_read_block")

        async def scenario() -> None:
            sub = await hub.register(principal, project_id=pid)
            await hub.locate(sub, cursor_seq=0)
            task = asyncio.create_task(hub.replay_block(sub))
            try:
                assert await asyncio.to_thread(entered.wait, 10.0)
                hub.unregister(sub)
                release.set()
                with pytest.raises(SubscriptionTerminated):
                    await asyncio.wait_for(task, 10.0)
                _assert_released(hub, sub)

                # offer 直交等待者后、receive 恢复前：通知先占在途保护；此窗释放
                # 不得让 receive 再交付或重加已清空的 inflight（同循环无跨线程置位）。
                await _assert_direct_handoff_release(hub, principal, pid)
            finally:
                release.set()
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

        client.portal.call(scenario)


def terminated_preflight_face(tmp_path: Path, monkeypatch: Any) -> None:
    """预检定位等待期间终止：200 前返回已声明 503，不进入无限流。"""
    with support.open_paused(tmp_path, name="preflight-cut", package=True) as (client, _runtime):
        pid = layout.seed_project(client, label="预检终止")
    app = create_app(support.settings_of(tmp_path, name="preflight-cut"))
    runtime = app.state.municipal_runtime
    runtime.open()
    seen: list[Any] = []
    entered, release = _block_read(monkeypatch, runtime.hub, "_locate_once", seen)
    try:
        async def scenario() -> None:
            task = asyncio.create_task(streams.asgi_get(app, f"/api/v2/projects/{pid}/events"))
            try:
                assert await asyncio.to_thread(entered.wait, 10.0)
                runtime.hub.unregister(seen[0])
                release.set()
                status, body = await asyncio.wait_for(task, 10.0)
                assert (status, json.loads(body)["code"]) == (503, "storage_unavailable")
                _assert_released(runtime.hub, seen[0])
            finally:
                release.set()
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

        asyncio.run(scenario())
    finally:
        runtime.close()
