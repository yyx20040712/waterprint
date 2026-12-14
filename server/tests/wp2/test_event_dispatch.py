"""municipal 单根投递实发（W3 四 nodeid）：提交可见性/发件箱分流/重试冲突/停机恢复。

输入:  wp2_event_support 真工厂（open_live＝投递器真实运行；open_paused＝受控
       暂停于首扫前）＋写面事件助手＋独立 SQL 观察；订阅经 runtime.hub 同循
       环 API 驱动（client.portal.call——#27/#28 HTTP 面归 W4/W5，本件不挂
       不预留半件）
输出:  断言——期望唯一登记处=docs/norms/municipal-events.md DISPATCH 生效段
       （手算对照一～五；独立 SELECT/独立 sha256）；红证注入面＝WP2-B4 设计
       §7.2 test_event_dispatch 行（提前发／先 ACK、跳过首个待发项、回滚后
       重号、无订阅误滞留、同号异内容／作用域、ACK 超时与监督任务退出）
"""

from __future__ import annotations

import asyncio
import hashlib
import sqlite3
import sys
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）

import pytest
import wp2_event_support as support
from fastapi.testclient import TestClient

from waterprint_server.municipal import create_app
from waterprint_server.services.municipal_runtime import MunicipalRuntime
from waterprint_server.services.municipal_subscriptions import (
    EventNotice,
    Subscription,
    SubscriptionTerminated,
)

_JSON = ("content-type", "application/json")


def _call[T](client: TestClient, step: Callable[..., Awaitable[T]], *args: object) -> T:
    """同循环驱动（portal.call——订阅状态机与投递器同一事件循环）。"""
    return client.portal.call(step, *args)


def _project(client: TestClient, label: str = "投递域") -> str:
    """#1 建项目（真实工厂；零事件——W 只由事件写面推进）。"""
    made = client.post("/api/v2/projects", content=f'{{"label_zh":"{label}"}}'.encode(),
                       headers=[_JSON, ("idempotency-key", str(uuid.uuid4())),
                                ("authorization", f"Bearer {support.W2_TOKEN}")])
    assert made.status_code == 200, made.text
    return str(made.json()["project"]["project_id"])


async def _subscribe_live(hub: object, runtime: object, project_id: str) -> Subscription:
    """登记→定位（无游标 a=W₀）→补发空块→live（§4.2 状态机真实迁移）。"""
    principal = runtime.access.authenticate(support.W2_TOKEN)  # type: ignore[attr-defined]
    assert principal is not None, "生产凭据解析失败（W2_TOKEN 应为主体系）"
    sub = await hub.register(principal, project_id=project_id)  # type: ignore[attr-defined]
    await hub.locate(sub, cursor_seq=None)  # type: ignore[attr-defined]
    while await hub.replay_block(sub):  # type: ignore[attr-defined]
        pass  # 补发块逐块取尽（无游标定位后补发区为空）
    return sub


async def _receive(sub: Subscription, timeout: float = 30.0) -> EventNotice:
    """有界等待通知（asyncio.wait_for——可判定超时，不猜时序）。"""
    return await asyncio.wait_for(sub.receive(), timeout)


async def _receive_n(sub: Subscription, count: int, timeout: float = 30.0) -> tuple[EventNotice, ...]:
    """按序收 count 条（各自保序视图；不足即超时红）。"""
    notices: list[EventNotice] = []
    for _ in range(count):
        notices.append(await asyncio.wait_for(sub.receive(), timeout))
    return tuple(notices)


# ══ 对照一/二：零订阅不滞留、登记早于提交、回滚重号 ══════════════════


def test_only_committed_prefix(tmp_path: Path) -> None:
    """未提交不可见＋全局连续前缀＋无订阅不滞留＋回滚后重号（norms 对照一/二）。"""
    with support.open_live(tmp_path) as (client, runtime):
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        pid = _project(client)
        # ① 零订阅不滞留（对照一）：提交两事件 → ACK 推进、行保留、W 不动
        assert support.append_design(runtime, pid) == 1
        assert support.append_design(runtime, pid) == 2
        support.wait_until(lambda: support.delivered_through(db) == 2,
                           message="零订阅 ACK 未推进（误滞留面）")
        rows = support.outbox_rows(db)
        assert [row[0] for row in rows] == [1, 2]
        assert all(support.is_delivered_at(row[1]) for row in rows)  # 确认痕迹＋UTC 文法
        assert len(support.event_rows(db)) == 2  # 确认事务不删行、零业务改写
        assert support.watermark(db) == 2  # 投递器不推进 W（单源纪律）
        # ② 登记早于提交（对照二）：无游标订阅 live 后提交 seq=3
        hub = support.hub_of(runtime)
        sub = _call(client, _subscribe_live, hub, runtime, pid)
        assert sub.state == "live"
        assert support.append_design(runtime, pid) == 3
        notice = _call(client, _receive, sub)
        assert (notice.seq, notice.project_id) == (3, pid)
        row = _call(client, hub.read_envelope, sub, notice)
        assert row.seq == 3 and row.envelope.payload.project_id == pid
        persisted = dict(support.event_rows(db))  # 独立 sha256 对拍（H1 末条）
        assert notice.envelope_sha256 == hashlib.sha256(persisted[3]).hexdigest()
        # ③ 回滚重号（对照二）：分配 seq=4 后回滚 → 重用恰一次
        assert support.append_design(runtime, pid, commit=False) == 4
        assert support.watermark(db) == 3  # 回滚未占号（未提交号可再用）
        assert support.append_design(runtime, pid) == 4  # 重用同号（异内容）
        again = _call(client, _receive, sub)
        assert again.seq == 4
        assert again.envelope_sha256 == hashlib.sha256(dict(support.event_rows(db))[4]).hexdigest()
        support.wait_until(lambda: support.delivered_through(db) == 4,
                           message="回滚重用号 ACK 未推进")
        assert [seq for seq, _ in support.event_rows(db)] == [1, 2, 3, 4]  # 提交序列无洞
        assert support.pump_failure(runtime) is None  # 全程无完整性故障


# ══ 对照三：H1 同构样本项目分流 ══════════════════════════════════════


def test_ack_after_fanout(tmp_path: Path) -> None:
    """跨项目分流＋按序入队＋系统作用域无目标＋逐条摘要对拍（norms 对照三）。"""
    with support.open_live(tmp_path) as (client, runtime):
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        pid_a = _project(client, "项目甲")
        pid_b = _project(client, "项目乙")
        hub = support.hub_of(runtime)
        sub_a = _call(client, _subscribe_live, hub, runtime, pid_a)
        sub_b = _call(client, _subscribe_live, hub, runtime, pid_b)
        # H1 同构全局序：1:A 2:B 3:A 4:@system 5:B 6:A（同事务多事件此处按序提交）
        assert support.append_design(runtime, pid_a) == 1
        assert support.append_design(runtime, pid_b) == 2
        assert support.append_design(runtime, pid_a) == 3
        assert support.append_system_report(runtime) == 4
        assert support.append_design(runtime, pid_b) == 5
        assert support.append_design(runtime, pid_a) == 6
        got_a = _call(client, _receive_n, sub_a, 3)
        got_b = _call(client, _receive_n, sub_b, 2)
        assert [n.seq for n in got_a] == [1, 3, 6]  # 项目过滤跳号＝正常视图（保序）
        assert [n.seq for n in got_b] == [2, 5]
        assert all(n.seq != 4 for n in (*got_a, *got_b))  # @system 无任何项目目标
        persisted = dict(support.event_rows(db))
        for notice in (*got_a, *got_b):
            assert notice.envelope_sha256 == hashlib.sha256(persisted[notice.seq]).hexdigest()
        for notice in got_a:  # 复读核作用域/摘要/权限（逐帧对拍持久行——H1 末条）
            row = _call(client, hub.read_envelope, sub_a, notice)
            assert row.seq == notice.seq and notice.project_id == sub_a.project_id
        for notice in got_b:
            row = _call(client, hub.read_envelope, sub_b, notice)
            assert row.seq == notice.seq and notice.project_id == sub_b.project_id
        support.wait_until(lambda: support.delivered_through(db) == 6,
                           message="分流后 ACK 未推进")
        rows = support.outbox_rows(db)
        assert [row[0] for row in rows] == [1, 2, 3, 4, 5, 6]
        stamps = [row[1] for row in rows]
        assert all(support.is_delivered_at(stamp) for stamp in stamps)  # 服务端 UTC 文法
        assert stamps == sorted(stamps)  # 同批确认时间非递减
        assert support.watermark(db) == 6 and len(support.event_rows(db)) == 6
        assert support.pump_failure(runtime) is None


@pytest.mark.parametrize("capacity", [2, 1])
def test_full_queue_disconnects_only_slow_subscription(
    tmp_path: Path, capacity: int,
) -> None:
    """满队只断慢 A：B 收 3 并可续收 4，D 推进，A 可补读（分册满队对照）。"""
    data = tmp_path / f"policy-{capacity}" / "assumptions"
    data.mkdir(parents=True)
    support.shrunken_assumptions(
        data / "municipal-storage.toml", {"event_live_slots": capacity},
    )
    settings = support.settings_of(tmp_path, name=f"live-{capacity}")
    app = create_app(settings.model_copy(update={"data_dir": data.parent}))  # type: ignore[attr-defined]
    with TestClient(app) as client:
        runtime = app.state.municipal_runtime
        support.hold_gate(runtime, "scan")
        support.wait_gate_entered(runtime, "scan")
        pid_a, pid_b = _project(client, "慢甲"), _project(client, "快乙")
        hub = support.hub_of(runtime)
        slow = _call(client, _subscribe_live, hub, runtime, pid_a)
        other = _call(client, _subscribe_live, hub, runtime, pid_b)
        db = runtime.store_root / "waterprint.db"
        for project in (pid_a, pid_a, pid_b):
            support.append_design(runtime, project)
        support.release_gate(runtime, "scan")
        support.wait_until(
            lambda: support.pump_stopped(runtime) or support.delivered_through(db) == 3,
            message="满队批未完成分发与 ACK",
        )
        assert support.pump_failure(runtime) is None
        assert not support.pump_stopped(runtime) and support.delivered_through(db) == 3
        if capacity == 1:
            assert slow.state == "released" and slow.termination_signal.is_set()
            assert hub.active_subscriptions() == 1
            client.portal.call(hub.unregister, slow)  # 同循环重复注销，不多释放名额或影响 B
            assert hub.active_subscriptions() == 1
        else:
            assert slow.state == "live"
            assert [n.seq for n in _call(client, _receive_n, slow, 2)] == [1, 2]
        assert other.state == "live" and _call(client, _receive, other).seq == 3
        assert support.page_seqs(support.pull(client, pid_a)) == [1, 2]
        assert support.page_seqs(support.pull(client, pid_b)) == [3]
        assert support.append_design(runtime, pid_b) == 4
        assert _call(client, _receive, other).seq == 4
        support.wait_until(lambda: support.delivered_through(db) == 4)
        assert support.pump_failure(runtime) is None and not support.pump_stopped(runtime)


def test_same_seq_conflict_does_not_skip_later_subscription(tmp_path: Path) -> None:
    """同号异摘要仅终止当前订阅，稳定快照中的后续订阅仍受理该通知。"""
    with support.open_paused(tmp_path) as (client, runtime):
        pid = _project(client, "异摘要")
        hub = support.hub_of(runtime)
        first = _call(client, _subscribe_live, hub, runtime, pid)
        client.portal.call(hub.dispatch, (EventNotice(1, pid, "0" * 64),))
        later = _call(client, _subscribe_live, hub, runtime, pid)
        client.portal.call(hub.dispatch, (EventNotice(1, pid, "1" * 64),))
        assert first.state == "released" and later.state == "live"
        assert hub.active_subscriptions() == 1
        notice = _call(client, _receive, later)
        assert (notice.seq, notice.envelope_sha256) == (1, "1" * 64)


# ══ 对照四：暂停—恢复—异内容隔离—作用域—忙等重试（阶段助手）══════


def _phase_pause_pending(tmp_path: Path) -> tuple[Path, str, str]:
    """对照四行 1：暂停首扫中提交 1:A、2:B——原批待发不 ACK。"""
    pid_a = ""
    with support.open_paused(tmp_path) as (client, runtime):
        pid_a = _project(client, "恢复甲")
        pid_b = _project(client, "恢复乙")
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        assert support.append_design(runtime, pid_a) == 1
        assert support.append_design(runtime, pid_b) == 2
        assert support.outbox_rows(db) == [(1, None), (2, None)]  # delivered_at is None 断言面
        assert support.delivered_through(db) == 0
    return db, pid_a, pid_b


def _phase_recover_and_dispatch(tmp_path: Path, db: Path, pid_a: str) -> None:
    """对照四行 2：同根重开——恢复从原 D+1（首个待发项不跳过）。

    重连消费者携游标 0：补发块恰收项目 A 的 [1]（跳批者 D 滞 0 即红）；
    投递器随后分发/确认同一批（delivered_through==2，含他项目 2 号）。
    """
    with support.open_paused(tmp_path) as (client, runtime):
        hub = support.hub_of(runtime)

        async def _reconnect_zero(hub: object, runtime: object, pid: str) -> tuple[int, ...]:
            principal = runtime.access.authenticate(support.W2_TOKEN)  # type: ignore[attr-defined]
            assert principal is not None
            sub = await hub.register(principal, project_id=pid)  # type: ignore[attr-defined]
            await hub.locate(sub, cursor_seq=0)  # type: ignore[attr-defined]
            seqs: list[int] = []
            while True:
                block = await hub.replay_block(sub)  # type: ignore[attr-defined]
                if not block:
                    break
                seqs.extend(row.seq for row in block)
            return tuple(seqs)

        recovered = _call(client, _reconnect_zero, hub, runtime, pid_a)
        assert recovered == (1,)  # 项目 A 恢复面恰从 D+1（首个待发项不跳过）
        support.release_gate(runtime, "scan")
        support.wait_until(lambda: support.delivered_through(db) == 2,
                           message="恢复后 ACK 未推进")


def _phase_same_seq_content_isolation(tmp_path: Path, db: Path, pid_a: str) -> None:
    """对照四行 3：ACK 前窗同号异内容 → 复核不齐＝停分发并隔离。"""
    with support.open_live(tmp_path) as (client, runtime):
        hub = support.hub_of(runtime)
        sub = _call(client, _subscribe_live, hub, runtime, pid_a)
        support.hold_gate(runtime, "ack")
        assert support.append_design(runtime, pid_a) == 3
        notice = _call(client, _receive, sub)
        assert notice.seq == 3  # 已入队＝已分发未 ACK
        support.wait_gate_entered(runtime, "ack")
        assert support.delivered_through(db) == 2  # 尚未确认
        support.tamper_event_content(db, 3)  # 合法异体＋独立重算摘要（同号异内容）
        support.release_gate(runtime, "ack")
        with pytest.raises(SubscriptionTerminated):  # 复读持久行异内容→停流（隔离面亦终止）
            _call(client, hub.read_envelope, sub, notice)
        support.wait_until(lambda: support.pump_failure(runtime) is not None,
                           message="摘要不符未触发隔离（监督任务面）")
        assert support.pump_stopped(runtime)  # 投递任务收敛退出（监督可观察）
        assert support.delivered_through(db) == 2  # 异内容批不 ACK（不跳批）
        rows = support.outbox_rows(db)
        assert [row[0] for row in rows] == [1, 2, 3]
        assert rows[0][1] is not None and rows[1][1] is not None and rows[2][1] is None
        assert len(support.event_rows(db)) == 3  # 零第二业务效果（不自修复写）


def _phase_scope_tamper_isolation(tmp_path: Path) -> None:
    """对照四行 4：首扫前作用域篡改 → 首扫核验即隔离（独立根）。"""
    with support.open_live(tmp_path, name="scope") as (client, runtime):
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        pid = _project(client, "作用域")
        support.hold_gate(runtime, "scan")
        assert support.append_design(runtime, pid) == 1
        support.wait_gate_entered(runtime, "scan")
        support.tamper_event_scope(db, 1, "99999999-9999-4999-8999-999999999999")
        support.release_gate(runtime, "scan")
        support.wait_until(lambda: support.pump_failure(runtime) is not None,
                           message="作用域矛盾未触发隔离")
        assert "作用域" in str(support.pump_failure(runtime))
        assert support.pump_stopped(runtime)
        assert support.delivered_through(db) == 0  # 零通知零 ACK
        assert support.outbox_rows(db) == [(1, None)]


def _phase_ack_busy_retry(tmp_path: Path) -> None:
    """对照四行 5：ACK 忙等越限→窄捕获保留原批重试（独立根）。"""
    with support.open_live(tmp_path, name="busy") as (client, runtime):
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        hub = support.hub_of(runtime)
        pid_busy = _project(client, "忙等域")
        sub = _call(client, _subscribe_live, hub, runtime, pid_busy)
        support.hold_gate(runtime, "ack")
        assert support.append_design(runtime, pid_busy) == 1
        notice = _call(client, _receive, sub)
        support.wait_gate_entered(runtime, "ack")
        blocker = sqlite3.connect(db)
        try:
            blocker.execute("BEGIN IMMEDIATE")  # 外部写锁：ACK BEGIN IMMEDIATE 忙等越限
            support.release_gate(runtime, "ack")
            support.wait_until(lambda: support.pump_of(runtime).ack_failures >= 1,  # type: ignore[attr-defined]
                               message="忙等越限未被窄捕获在档")
        finally:
            blocker.execute("ROLLBACK")
            blocker.close()
        support.wait_until(lambda: support.delivered_through(db) == 1,
                           message="忙等解除后原批重试未推进")
        assert support.pump_failure(runtime) is None  # 预期存储异常不隔离
        assert notice.seq == 1 and sub.pending_count == 0  # 去重恰一次（不重复入队）


def _replace_after_busy(runtime: MunicipalRuntime, db: Path) -> None:
    """让首次确认遇到真实外部写锁，重试前用不同的合法信封替换第二行。"""
    pump = runtime.pump
    assert pump is not None
    support.hold_gate(runtime, "scan")
    writer = sqlite3.connect(db)
    try:
        writer.execute("BEGIN IMMEDIATE")
        support.release_gate(runtime, "ack")
        support.wait_until(lambda: pump.ack_failures > 0)
    finally:
        writer.close()
    support.wait_gate_entered(runtime, "scan")
    support.tamper_event_content(db, 2)
    support.release_gate(runtime, "scan")


@pytest.mark.parametrize("fault", ["body", "scope", "busy-replaced"])
def test_ack_rechecks_original_batch(tmp_path: Path, fault: str) -> None:
    """对照四：已分发批的末项损坏，首项也不确认；锁忙不得遗失原批身份。"""
    with support.open_paused(tmp_path) as (client, runtime):
        assert isinstance(runtime, MunicipalRuntime) and runtime.pump is not None
        db = runtime.store_root / "waterprint.db"
        project, other = _project(client), _project(client, "旁路项目")
        sub = _call(client, _subscribe_live, support.hub_of(runtime), runtime, project)
        support.hold_gate(runtime, "ack")
        assert support.append_design(runtime, project) == 1
        assert support.append_design(runtime, project) == 2
        support.release_gate(runtime, "scan")
        support.wait_gate_entered(runtime, "ack")
        assert [n.seq for n in _call(client, _receive_n, sub, 2)] == [1, 2]
        assert support.outbox_rows(db) == [(1, None), (2, None)]
        if fault == "busy-replaced":
            _replace_after_busy(runtime, db)
        else:
            if fault == "scope":
                support.tamper_event_scope(db, 2, other)
            else:
                writer = sqlite3.connect(db)
                try:
                    assert writer.execute(
                        "UPDATE events SET envelope_bytes = ? WHERE seq = 2", (b"{}",),
                    ).rowcount == 1
                    writer.commit()
                finally:
                    writer.close()
            support.release_gate(runtime, "ack")
        support.wait_until(lambda: support.pump_stopped(runtime) or support.delivered_through(db) > 0)
        assert support.delivered_through(db) == 0 and support.watermark(db) == 2
        assert support.outbox_rows(db) == [(1, None), (2, None)]
        assert runtime.connections is not None and runtime.connections.isolated
        assert support.pump_failure(runtime) is not None and sub.termination_signal.is_set()


def _phase_missing_pending_isolation(tmp_path: Path) -> None:
    """对照四行 6：应有却缺——直连 SQL 抬钟＋零事件（test_storage :245 同构式）。

    健康态无待发 ⟺ D==W；空 pending 而 W>D＝完整性故障 → 停分发并隔离、
    D 不动（人工不完整 DB 不流经生产连续性核验——§8.1）。
    """
    with support.open_live(tmp_path, name="missing") as (client, runtime):
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        _project(client, "应有却缺")  # 零事件建项（W=0 起点）
        writer = sqlite3.connect(db)
        try:
            writer.execute("UPDATE event_clock SET high = high + 10 WHERE id = 0")
            writer.commit()
        finally:
            writer.close()
        support.wait_until(lambda: support.pump_failure(runtime) is not None,
                           message="应有却缺未触发隔离（空待发而 W>D）")
        assert "应有却缺" in str(support.pump_failure(runtime))
        assert support.pump_stopped(runtime)  # 投递任务收敛退出（监督可观察）
        assert support.delivered_through(db) == 0  # D 不动（不跳批不伪 ACK）
        assert support.outbox_rows(db) == []  # 零 outbox 行（零第二业务效果）


def test_pending_restart_and_conflict(tmp_path: Path) -> None:
    """原批待发不 ACK；恢复从原 D+1；同号异内容/作用域停分发；忙等重试。"""
    db, pid_a, _pid_b = _phase_pause_pending(tmp_path)
    _phase_recover_and_dispatch(tmp_path, db, pid_a)
    _phase_same_seq_content_isolation(tmp_path, db, pid_a)
    _phase_scope_tamper_isolation(tmp_path)
    _phase_ack_busy_retry(tmp_path)
    _phase_missing_pending_isolation(tmp_path)


# ══ 对照五：停机与恢复（场景助手）════════════════════════════════════


def _scenario_dispatched_batch_ack(tmp_path: Path, db: Path) -> str:
    """对照五行 1：已分发批＋停机 → 完整 ACK 后退出；返回项目 ID。"""
    pid = ""
    with support.open_live(tmp_path) as (client, runtime):
        pid = _project(client, "停机域")
        sub = _call(client, _subscribe_live, support.hub_of(runtime), runtime, pid)
        support.hold_gate(runtime, "ack")
        assert support.append_design(runtime, pid) == 1
        notice = _call(client, _receive, sub)
        assert notice.seq == 1  # 已分发未 ACK
        support.wait_gate_entered(runtime, "ack")
        assert support.delivered_through(db) == 0
    # with 退出＝lifespan 停机（停新订阅→终止信号→在途批只许完整 ACK）
    assert support.delivered_through(db) == 1  # 已分发批完整 ACK
    assert support.outbox_rows(db)[0][1] is not None
    return pid


def _scenario_undispatched_hold(tmp_path: Path, db: Path, pid: str) -> None:
    """对照五行 2：未分发批＋停机 → 不取新批＝留待恢复。"""
    with support.open_paused(tmp_path) as (_client, runtime):
        assert support.append_design(runtime, pid) == 2
        rows = support.outbox_rows(db)
        assert [row[0] for row in rows] == [1, 2]
        assert rows[0][1] is not None and rows[1][1] is None
        assert support.delivered_through(db) == 1
    assert support.delivered_through(db) == 1  # 停机未取新批
    assert support.outbox_rows(db)[1][1] is None


def _scenario_resume_from_d(tmp_path: Path, db: Path, pid: str) -> None:
    """对照五行 3：重开恢复——游标 1（＝停机前 D）重连恰经补发块收 [2]。"""
    with support.open_paused(tmp_path) as (client, runtime):

        async def _resume_from_d(hub: object, runtime: object, pid: str) -> int:
            principal = runtime.access.authenticate(support.W2_TOKEN)  # type: ignore[attr-defined]
            assert principal is not None
            sub = await hub.register(principal, project_id=pid)  # type: ignore[attr-defined]
            await hub.locate(sub, cursor_seq=1)  # type: ignore[attr-defined]
            seqs: list[int] = []
            while True:
                block = await hub.replay_block(sub)  # type: ignore[attr-defined]
                if not block:
                    break
                seqs.extend(row.seq for row in block)
            assert sub.state == "live"
            return seqs[0]

        recovered = _call(client, _resume_from_d, support.hub_of(runtime), runtime, pid)
        assert recovered == 2  # 恰从停机前 D+1 恢复（不重发 1、不跳 2）
        support.release_gate(runtime, "scan")
        support.wait_until(lambda: support.delivered_through(db) == 2,
                           message="恢复批 ACK 未推进")


def test_dispatch_shutdown(tmp_path: Path) -> None:
    """停机停新订阅/终止/在途批完整 ACK 或留待恢复；重开从原 D+1；根锁可再取得。"""
    db = tmp_path / "main-store" / "waterprint.db"
    pid = _scenario_dispatched_batch_ack(tmp_path, db)
    _scenario_undispatched_hold(tmp_path, db, pid)
    _scenario_resume_from_d(tmp_path, db, pid)
    # 根锁可再取得（对照五行 4）：独立 runtime 探针 open/close（flock 无残留）
    probe = MunicipalRuntime(support.settings_of(tmp_path))  # type: ignore[arg-type]
    probe.open()
    assert probe.root_id  # 重开成功＝锁已释放且可再独占
    probe.close()
    assert probe.root_id is None
