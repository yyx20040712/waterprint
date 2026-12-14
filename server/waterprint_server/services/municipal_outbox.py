"""municipal 单根有序投递器（W3）：待发扫描、有界通知分发与条件 ACK。

输入:  StoreConnections（读扫描事务/受限维护 ACK 事务——§6.4 窄入口）、
       SubscriptionHub（分发目标面）、StoragePolicy（event_batch_rows/
       event_idle_poll_seconds/event_shutdown_seconds——§2.3 假设单源）
输出:  OutboxPump——事件循环唯一任务：启动先扫描历史未发项，积压立即续
       批、空闲按策略间隔等待可中断的停止信号；读事务结束后才分发有界
       通知；确认事务复核当前 D、原批范围与逐条摘要后条件推进
       delivered_through 并显式提交（WP2-B4 设计 §4.1；ADR-036 决策 2/9）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP2-B4 设计 §4.1 全节——镜像测试 server/tests/wp2/
# test_event_dispatch.py）
# 【状态序】已提交待发→已读取未发→已分发未 ACK→已确认→已归档。一次只
#   处理最早一个连续批：读事务内取 D/W 与 `outbox WHERE delivered_at IS
#   NULL ORDER BY seq LIMIT ?`，核从 D+1 连续且不越 W，逐条 verify_event_
#   row（外列/摘要/严格 JSON/模型/canonical/作用域）；读事务结束后才分发
#   （只投 (seq,scope,digest) 有界通知，不常驻信封）。
# 【确认事务】经 StoreConnections.maintenance_uow（§6.4 窄维护入口——复用
#   write_uow 事务实现）复核当前 D、原批范围与待发状态；逐条重读信封、
#   实算摘要并核作用域，对照已分发的不可变通知，不能只比核验表中的摘要；
#   `UPDATE outbox SET delivered_at=? WHERE seq=? AND delivered_at IS NULL`
#   逐条恰一，并把 delivered_through 从旧 D 条件推进到批末，显式提交；
#   时间＝服务端 UTC；不删 outbox、不改 W。批中一条不符＝整批不 ACK。
# 【故障】发前中断重开从原 D+1 发；发后 ACK 前中断允许重发同字节（订阅
#   按已核摘要去重）。同号异内容/次序逆转/应有却缺/待发断裂/持久 D 越位
#   ＝停分发并隔离（failure 在档＋断开全部订阅＋任务收敛），不跳批、不
#   重执业务。扫描锁忙仍待扫描；确认锁忙仍是已分发未 ACK，只重试原批确认，
#   不重投、不从新扫描替换批次。重试见 D 已到批末则验原批确认痕迹和内容；
#   其余 sqlite3.Error（含扫描建连故障）＝存储异常不可判定连续性→隔离。
#   非停机退出先封写并断流，再结束任务；根原因即时可查，failure 为投递任务
#   结束后的终态。程序错误不吞，aclose 等在途线程完成并向上传播。
# 【停机】停止取新批→发终止信号（含屏障放行）→在途批只许完整 ACK 或留
#   待恢复→等待订阅注销（hub.aclose 先行）与 to_thread 线程收敛（强引用
#   跟踪；取消等待不等于线程退出）→再释放根锁（runtime.close）。
# 【屏障】hold/release/wait_entered 只服务测试上下文（§8.1：按运行根设
#   置、观察到已进入等待、finally 回收）；scan=每次扫描前，ack=分发后
#   确认前；不切换生产行为，stop 信号与放行都会解除等待。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import contextlib
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from typing import Any, Final, TypeVar

from waterprint_server.services.municipal_event_policy import StoragePolicy
from waterprint_server.services.municipal_event_store import _read_bounds, verify_event_row
from waterprint_server.services.municipal_runtime import (
    StorageUnavailable,
    StoreIntegrityError,
)
from waterprint_server.services.municipal_subscriptions import EventNotice, SubscriptionHub
from waterprint_server.services.municipal_uow import StoreConnections, UnitOfWork

__all__ = ["OutboxPump"]

_SCAN_CHECKPOINT: Final[str] = "scan"
_ACK_CHECKPOINT: Final[str] = "ack"

_T = TypeVar("_T")


def _utc_now() -> str:
    """服务端 UTC 确认时刻（对照一文法：微秒 ISO-8601 Z 尾）。"""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class _Isolation(Exception):  # noqa: N818  # 内部控制流信号（非程序错误类）
    """内部控制流：停分发并隔离（reason 进 failure 在档）。"""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class _Batch:
    """一个连续待发批（读事务内核验后的只读投影）。"""

    notices: tuple[EventNotice, ...]

    @property
    def start(self) -> int:
        return self.notices[0].seq

    @property
    def end(self) -> int:
        return self.notices[-1].seq


class _Gate:
    """测试上下文暂停屏障（§8.1：默认直通；置位可观察；stop/放行都解除）。"""

    def __init__(self) -> None:
        self._held: dict[str, bool] = {}
        self._entered: dict[str, threading.Event] = {}
        self._releases: dict[str, asyncio.Event] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: Callable[[], None] | None = None

    def bind(self, loop: asyncio.AbstractEventLoop, wake: Callable[[], None]) -> None:
        """绑定服务循环与唤醒回调（hold 后即刻唤醒投递器检查）。"""
        self._loop = loop
        self._wake = wake

    def hold(self, checkpoint: str) -> None:
        """线程安全置位（测试上下文——按该测试自己的运行根）。"""
        self._held[checkpoint] = True
        self._entered.setdefault(checkpoint, threading.Event()).clear()
        self._releases.setdefault(checkpoint, asyncio.Event()).clear()
        self._wake_loop()

    def release(self, checkpoint: str) -> None:
        """线程安全放行（幂等；等待中的 wait_entered 一并解除）。"""
        self._held[checkpoint] = False
        entered = self._entered.get(checkpoint)
        if entered is not None:
            entered.set()
        event = self._releases.get(checkpoint)
        if event is not None:
            loop = self._loop
            if loop is not None and loop.is_running():
                with contextlib.suppress(RuntimeError):
                    loop.call_soon_threadsafe(event.set)
        self._wake_loop()

    def release_all(self) -> None:
        """停机放行（§4.1.5：终止信号解除一切屏障等待）。"""
        for checkpoint in list(self._held):
            self.release(checkpoint)

    def wait_entered(self, checkpoint: str, timeout: float) -> None:
        """观察到已进入等待（§8.1 可观察性；超时 TimeoutError）。"""
        entered = self._entered.setdefault(checkpoint, threading.Event())
        if not entered.wait(timeout):
            raise TimeoutError(f"投递器未进入屏障 {checkpoint}（时限 {timeout}s）")

    async def wait_if_held(self, checkpoint: str, *, stop: asyncio.Event) -> None:
        """置位则进入等待（登记 entered→等放行/停机）；未置位零开销直通。"""
        if not self._held.get(checkpoint):
            return
        self._entered.setdefault(checkpoint, threading.Event()).set()
        event = self._releases.setdefault(checkpoint, asyncio.Event())
        while self._held.get(checkpoint) and not stop.is_set():
            waiter = asyncio.ensure_future(event.wait())
            stopper = asyncio.ensure_future(stop.wait())
            _done, pending = await asyncio.wait(
                {waiter, stopper}, return_when=asyncio.FIRST_COMPLETED
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            event.clear()  # 循环线程内清位——此后线程侧 release 经 call_soon 再置

    def _wake_loop(self) -> None:
        wake = self._wake
        loop = self._loop
        if wake is not None and loop is not None and loop.is_running():
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(wake)


class OutboxPump:
    """单根单投递器（构造零副作用；start 起唯一任务，aclose 有界收敛）。"""

    def __init__(
        self, *, connections: StoreConnections, hub: SubscriptionHub, policy: StoragePolicy
    ) -> None:
        self._connections = connections
        self._hub = hub
        self._batch_rows = policy.event_batch_rows
        self._idle_seconds = policy.event_idle_poll_seconds
        self._shutdown_seconds = policy.event_shutdown_seconds
        self._gate = _Gate()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._stop = asyncio.Event()
        self._ready = asyncio.Event()
        self._failure: BaseException | None = None
        self._ack_failures = 0
        self._inflight: set[asyncio.Future[Any]] = set()  # to_thread 强引用（aclose 收敛面）

    # ── 观察面（生命周期监督/测试上下文）────────────────────────────
    @property
    def failure(self) -> BaseException | None:
        """任务终态故障；收敛中的封写与原因由 StoreConnections 立即提供。"""
        return self._failure if self.stopped else None

    @property
    def stopped(self) -> bool:
        """投递任务是否已收敛退出（含隔离停机）。"""
        task = self._task
        return task is None or task.done()

    @property
    def ack_failures(self) -> int:
        """确认边界忙等越限窄捕获计数（预期存储异常观察面——§4.1.4）。"""
        return self._ack_failures

    # ── 屏障面（测试上下文；§8.1）──────────────────────────────────
    def hold(self, checkpoint: str) -> None:
        """暂停屏障置位（scan=扫描前／ack=分发后确认前）。"""
        self._gate.hold(checkpoint)

    def release(self, checkpoint: str) -> None:
        """暂停屏障放行（幂等；finally 回收出口）。"""
        self._gate.release(checkpoint)

    def wait_entered(self, checkpoint: str, timeout: float) -> None:
        """观察到投递器已进入该屏障等待（不以 sleep 猜时序）。"""
        self._gate.wait_entered(checkpoint, timeout)

    # ── 生命周期（lifespan 唯一驱动）───────────────────────────────
    async def start(self) -> None:
        """事件循环内启动唯一任务并完成启动握手（幂等）。"""
        if self._task is not None:
            return
        loop = asyncio.get_running_loop()
        self._loop = loop
        self._wake = asyncio.Event()
        self._stop = asyncio.Event()
        self._ready = asyncio.Event()
        self._gate.bind(loop, self._wake_loop)
        self._connections.bind_delivery(loop, self._root_isolated)
        if self._connections.isolated:
            self._root_isolated(self._connections.isolation_reason or "运行根已隔离")
            self._ready.set()
            return
        self._task = loop.create_task(self._run(), name="municipal-outbox-pump")
        await self._ready.wait()  # 启动握手：任务已进入主循环（首扫先于空闲等待）

    async def aclose(self) -> None:
        """有界停机：停取新批→终止信号→在途批完整 ACK 或留待恢复→收敛。"""
        task = self._task
        loop = self._loop
        if task is None:
            if loop is not None:
                self._connections.unbind_delivery(loop, self._root_isolated)
            self._loop = None
            return
        self._stop.set()
        self._gate.release_all()
        self._wake_loop()
        try:
            await asyncio.wait_for(asyncio.shield(task), self._shutdown_seconds)
        except TimeoutError:
            task.cancel()  # 超时取消后同样走清理（在途线程由收敛面等待）
            with contextlib.suppress(asyncio.CancelledError):
                await task
        finally:
            self._task = None
            self._loop = None
            if loop is not None:
                self._connections.unbind_delivery(loop, self._root_isolated)
            await self._drain_threads()  # 任务异常或被取消时也要等线程退出再释放根锁

    async def _drain_threads(self) -> None:
        """等在途 to_thread 事务得到确定结果（异常定档监督面——不吞）。"""
        while self._inflight:
            done, _pending = await asyncio.wait(list(self._inflight))
            for future in done:
                self._inflight.discard(future)
                if not future.cancelled() and future.exception() is not None:
                    error = future.exception()
                    if error is not None:
                        raise error

    async def _run_thread(self, fn: Callable[[], _T]) -> _T:
        """线程内同步完成批量 SQLite（连接同线程创建用毕关闭）。"""
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(None, fn)
        self._inflight.add(future)
        try:
            return await asyncio.shield(future)
        finally:
            if future.done():  # 取消路径保留引用——aclose 收敛面等待
                self._inflight.discard(future)

    def _wake_loop(self) -> None:
        loop = self._loop
        if loop is not None and loop.is_running():
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(self._wake.set)

    # ── 主循环（唯一任务；§4.1.1/§4.1.2）───────────────────────────
    async def _run(self) -> None:
        self._ready.set()  # 启动握手：已入主循环（首个动作＝扫描历史未发项）
        try:
            await self._deliver()
        finally:
            if not self._stop.is_set():
                self._isolate("投递任务意外退出，无法继续确认事件")

    async def _deliver(self) -> None:
        batch: _Batch | None = None
        while not self._stop.is_set():
            await self._gate.wait_if_held(_SCAN_CHECKPOINT, stop=self._stop)
            if self._stop.is_set():
                return
            try:
                if batch is None:
                    pending = await self._run_thread(self._read_batch)
                    if pending is None:
                        await self._wait_idle()
                        continue
                    with self._connections.delivery_guard():
                        self._hub.dispatch(pending.notices)  # 读事务已结束；分发与隔离线性化
                    batch = pending
                    await self._gate.wait_if_held(_ACK_CHECKPOINT, stop=self._stop)
                # 已分发的批即使收到停机信号也尝试整批确认。若锁忙且停机，
                # 未确认的批仍在热表，下次启动从原 D+1 恢复。
                await self._run_thread(partial(self._ack_batch, batch))
                batch = None
            except StorageUnavailable:
                if batch is not None:
                    self._ack_failures += 1
                await self._wait_idle()
            except (_Isolation, StoreIntegrityError) as fault:
                self._isolate(str(fault))
                return

    async def _wait_idle(self) -> None:
        """可中断空闲等待（停止信号/屏障唤醒/策略间隔——非 busy spin）。"""
        self._wake.clear()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._wake.wait(), self._idle_seconds)

    def _root_isolated(self, reason: str) -> None:
        """服务循环内的隔离落地：失败在档、停泵、解除屏障并终止全部订阅。"""
        if self._failure is None:
            self._failure = StoreIntegrityError(reason)
        self._stop.set()
        self._gate.release_all()
        self._hub.isolate(reason)
        self._wake_loop()

    def _isolate(self, reason: str) -> None:
        """投递完整性故障反向封根；根回调与本循环落地均幂等。"""
        self._connections.isolate(reason)
        self._root_isolated(reason)

    # ── 读事务（已读取未发；线程内）────────────────────────────────
    def _read_batch(self) -> _Batch | None:
        """最早一个连续待发批（核从 D+1 连续且不越 W；逐条全量核验）。"""
        try:
            conn = self._connections.connect_read()
        except (sqlite3.Error, StorageUnavailable) as exc:
            raise _Isolation(f"待发扫描建连失败：{type(exc).__name__}") from exc
        uow = UnitOfWork(conn)
        try:
            self._connections.raise_if_isolated()
            uow.begin_read()
            delivered = int(uow.execute(
                "SELECT delivered_through FROM event_checkpoint WHERE id = 0"
            ).fetchone()[0])
            watermark = int(uow.execute(
                "SELECT high FROM event_clock WHERE id = 0"
            ).fetchone()[0])
            if delivered > watermark:
                raise _Isolation(f"持久 D={delivered} 越过水位 W={watermark}——完整性故障")
            pending = [
                int(row[0])
                for row in uow.execute(
                    "SELECT seq FROM outbox WHERE delivered_at IS NULL ORDER BY seq LIMIT ?",
                    (self._batch_rows,),
                ).fetchall()
            ]
            if not pending:
                if watermark != delivered:  # 健康态无待发 ⟺ D==W（§4.1.2 应有却缺）
                    raise _Isolation(
                        f"待发空缺：W={watermark} > D={delivered} 而无待发行"
                        "——应有却缺（完整性故障）"
                    )
                uow.rollback()
                return None  # 无待发（空闲——D==W 正常态）
            if pending[0] != delivered + 1:
                raise _Isolation(
                    f"待发首号 {pending[0]} ≠ D+1={delivered + 1}——应有却缺（完整性故障）"
                )
            for offset, seq in enumerate(pending):
                if seq != pending[0] + offset:
                    raise _Isolation(f"待发序断裂于 {seq}——完整性故障（不跳批）")
            if pending[-1] > watermark:
                raise _Isolation(
                    f"待发末号 {pending[-1]} 越过水位 {watermark}——完整性故障"
                )
            notices: list[EventNotice] = []
            for seq in pending:
                row = verify_event_row(conn, seq)
                notices.append(EventNotice(
                    seq=row.seq, project_id=row.project_id,
                    envelope_sha256=row.envelope_sha256,
                ))
            uow.rollback()
            return _Batch(notices=tuple(notices))
        except StoreIntegrityError as exc:
            raise _Isolation(str(exc)) from exc
        except sqlite3.Error as exc:  # 存储异常不可判定连续性→隔离（不重试乱写）
            raise _Isolation(
                f"待发扫描存储异常（不可判定连续性）：{type(exc).__name__}"
            ) from exc
        finally:
            uow.close()

    # ── 确认事务（已分发未 ACK→已确认；§6.4 窄维护入口）────────────
    def _ack_batch(self, batch: _Batch) -> str:
        """复核当前 D、原批范围与逐条摘要后条件 ACK（一条不符整批不 ACK）。"""
        try:
            with self._connections.maintenance_uow() as tx:
                bounds = _read_bounds(tx.connection)
                current = bounds.delivered_through
                if current not in (batch.start - 1, batch.end) or batch.end > bounds.watermark:
                    raise _Isolation(
                        f"D={current}、W={bounds.watermark} 与原批 {batch.start}-{batch.end} 不符"
                    )
                stamp = _utc_now()
                for notice in batch.notices:
                    seq = notice.seq
                    row = verify_event_row(tx.connection, seq)
                    if (row.project_id, row.envelope_sha256) != (
                        notice.project_id, notice.envelope_sha256,
                    ):
                        raise _Isolation(f"事件 {seq} 复核摘要或作用域与原批不符——停分发并隔离")
                    if current == batch.end:
                        continue  # 已确认的批也必须逐条验同，不能改写确认时间。
                    cursor = tx.execute(
                        "UPDATE outbox SET delivered_at = ?"
                        " WHERE seq = ? AND delivered_at IS NULL",
                        (stamp, seq),
                    )
                    if cursor.rowcount != 1:
                        raise _Isolation(
                            f"事件 {seq} 待发状态不符（提前已 ACK/已归档）——完整性故障"
                        )
                if current == batch.end:
                    acked = tx.execute(
                        "SELECT count(*) FROM outbox WHERE seq BETWEEN ? AND ?"
                        " AND delivered_at IS NOT NULL",
                        (batch.start, batch.end),
                    ).fetchone()[0]
                    if acked != len(batch.notices):
                        raise _Isolation("持久 D 已达批末而确认痕迹不全——完整性故障")
                    return "already"
                cursor = tx.execute(
                    "UPDATE event_checkpoint SET delivered_through = ?"
                    " WHERE id = 0 AND delivered_through = ?",
                    (batch.end, current),
                )
                if cursor.rowcount != 1:
                    raise _Isolation("检查点条件推进失守（D 被并发改写）——完整性故障")
                tx.commit()
                return "acked"
        except StoreIntegrityError as exc:
            raise _Isolation(str(exc)) from exc  # 根隔离不得误入锁忙重试
        except sqlite3.Error as exc:
            raise _Isolation(
                f"确认事务存储异常（提交结果不可判定）：{type(exc).__name__}"
            ) from exc
