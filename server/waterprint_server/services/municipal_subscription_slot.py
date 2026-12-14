"""municipal 订阅连接槽（W3 拆件）：每连接状态机、有界队列与终止信号。

输入:  live_slots（每订阅待处理通知条数上界——StoragePolicy.event_live_slots，
       由 SubscriptionHub 构造时传入）
输出:  EventNotice（有界通知 seq/scope/digest——不存整份信封）、
       Subscription（每连接一份：状态/待处理队列/终止信号/未发送摘要对照/
       在途复读保护位）、订阅域异常族（SubscriptionTerminated/ProjectInvisible/
       CursorExpired/CursorInvalid/StreamSlotsUnavailable——W4/W5 映射 HTTP）
       （WP2-B4 设计 §4.2；ADR-036 决策 2/9；公开登记面 EventNotice/
       Subscription 经 municipal_subscriptions 再导出）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP2-B4 设计 §4.2 订阅行与保护和背压段——镜像测试 server/tests/
# wp2/test_event_dispatch.py 与后续 W4/W5 回放/限流件）
# 【队列】有界（live_slots）：满队＝明确断开（offer False 由 hub 处置）；
#   通知不存整份信封；未发送摘要对照受限容量＝live_slots（FIFO 驱逐），
#   重试批按「已核相同重复」不再入队、异摘要＝停流。
# 【终止信号】在队列外：terminate 置位并唤醒等待接收者——满队/停机/隔离
#   也能唤醒；幂等（首次终止生效）；已释放后 receive 即抛终止。
# 【保护位置】cursor_seq/watermark0/start_seq/protection_through/acl_epoch/
#   hold_deadline/inflight 由 SubscriptionHub 单写（仅服务事件循环线程）；
#   live 对排队＋在途复读最小号保护到该号减一（读数在 hub.protection）。
# 【线程】本槽对象只在服务事件循环线程修改（hub 单写者纪律）；无锁——
#   跨线程只读经 hub 的互斥段快照方法承载。W5 起终止信号事件供发送边界
#   受控任务与内部响应同窗等待（§5.2.5——队列外信号，满队列也能唤醒）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass

__all__ = ["EventNotice", "Subscription"]


class SubscriptionTerminated(Exception):  # noqa: N818  # 领域事件面（ConditionalSaveRejected 先例）
    """订阅终止（断开/撤销/代次变化/停机/存储异常——幂等注销后接收出口）。"""


class ProjectInvisible(Exception):  # noqa: N818  # 404 域态（未知与不可见同面）
    """定位面项目不可见（未知与不可见同面——W4/W5 映射 404）。"""


class CursorExpired(Exception):  # noqa: N818  # 409 域态（游标过期）
    """游标早于已归档前缀末号（oldest/watermark——W4/W5 映射 409）。"""

    def __init__(self, *, oldest_available_seq: int, watermark: int) -> None:
        super().__init__(
            f"游标早于最早保留（oldest={oldest_available_seq}, watermark={watermark}）"
        )
        self.oldest_available_seq = oldest_available_seq
        self.watermark = watermark


class CursorInvalid(Exception):  # noqa: N818  # 422 域态（游标非法）
    """游标越界（n>W₀——W4/W5 映射 422 event_cursor_invalid）。"""


class StreamSlotsUnavailable(Exception):  # noqa: N818  # 503 域态（读取资源不可用）
    """流读取名额耗尽（读取资源不可用——W4/W5 在 200 前按 503 处理）。"""


@dataclass(frozen=True)
class EventNotice:
    """有界分发通知（seq/scope/digest——不携带信封字节）。"""

    seq: int
    project_id: str
    envelope_sha256: str


class Subscription:
    """每连接一份订阅（状态/队列/终止信号/保护位置——仅 hub 在循环线程修改）。

    公开属性 cursor_seq/watermark0/start_seq/protection_through/acl_epoch/
    hold_deadline 由 SubscriptionHub 写入（单一写者纪律见模块规格）；队列与
    摘要对照经下方 hub 面方法访问，不暴露可变内部。
    """

    def __init__(self, *, principal_id: str, project_id: str, live_slots: int) -> None:
        self.principal_id = principal_id
        self.project_id = project_id
        self._live_slots = live_slots
        self._state = "staged"
        # W5 发送边界等待面（§5.2.5）：队列外终止事件——满队列/停机也能唤醒
        # 受控任务；同循环置位（hub 单写者纪律），跨线程只读等待经 hub 面。
        self.termination_signal = asyncio.Event()
        self._queue: deque[EventNotice] = deque()
        self._recent: dict[int, str] = {}  # 未发送摘要对照（受限容量＝live_slots）
        self._recent_order: deque[int] = deque()
        self._waiter: asyncio.Future[EventNotice] | None = None
        self._terminated: str | None = None
        self._faulted = False
        self.cursor_seq = 0
        self.watermark0 = 0
        self.start_seq = 0
        self.protection_through = 0
        self.acl_epoch = 0
        self.hold_deadline: float | None = None
        self.inflight: set[int] = set()  # 在途复读通知号（live 保护面）

    @property
    def state(self) -> str:
        """当前状态（staged/located/backfill/live/released）。"""
        return self._state

    @property
    def pending_count(self) -> int:
        """待处理通知数（有界队列现状——观察面）。"""
        return len(self._queue)

    def require_active(self) -> None:
        """确认订阅未释放；所有挂起恢复点先过此守卫再迁移或交付。"""
        if self._terminated is not None:
            raise SubscriptionTerminated(self._terminated)

    # ── hub 分发面（服务循环线程调用，不挂起）───────────────────────
    def advance(self, state: str) -> None:
        """状态迁移（登记/定位/补发/live 切换——已释放为终态，不可复活）。"""
        self.require_active()
        self._state = state

    def recent_digest(self, seq: int) -> str | None:
        """已核摘要对照（同号重复判定——已核相同重复不再入队）。"""
        return self._recent.get(seq)

    def offer(self, notice: EventNotice) -> bool:
        """入队（False=满队/已释放）；直交先置在途保护，再唤醒接收者。"""
        if self._terminated is not None or len(self._queue) >= self._live_slots:
            return False
        self._queue.append(notice)
        self._recent[notice.seq] = notice.envelope_sha256
        self._recent_order.append(notice.seq)
        while len(self._recent_order) > self._live_slots:
            self._recent.pop(self._recent_order.popleft(), None)
        waiter = self._waiter
        if waiter is not None and not waiter.done():
            direct = self._queue.popleft()
            self.inflight.add(direct.seq)  # receive 恢复前也由 live 保护覆盖直交通知
            waiter.set_result(direct)
        return True

    def snapshot_queue(self) -> tuple[EventNotice, ...]:
        """队列只读快照（补发交叉核验/保护计算）。"""
        return tuple(self._queue)

    def retain_beyond(self, watermark0: int) -> tuple[EventNotice, ...]:
        """消除 ≤W₀ 交叉项（已定位切换面）；返回被丢弃的交叉通知。"""
        dropped = tuple(notice for notice in self._queue if notice.seq <= watermark0)
        self._queue = deque(notice for notice in self._queue if notice.seq > watermark0)
        return dropped

    # ── 消费面（每连接一接收者）────────────────────────────────────
    async def receive(self) -> EventNotice:
        """等待下一条通知（终止信号在队列外——满队/停机也能唤醒）。"""
        self.require_active()
        if self._queue:
            notice = self._queue.popleft()
            self.inflight.add(notice.seq)
            return notice
        if self._waiter is not None:
            raise RuntimeError("订阅已有一个等待接收者（每连接一消费者）")
        waiter: asyncio.Future[EventNotice] = asyncio.get_running_loop().create_future()
        self._waiter = waiter
        try:
            notice = await waiter
        except asyncio.CancelledError:
            if self._waiter is waiter:
                self._waiter = None
            raise
        self._waiter = None
        self.require_active()  # offer 直交后若先释放，不得重加在途位或交付后续帧
        self.inflight.add(notice.seq)
        return notice

    def release_inflight(self, seq: int) -> None:
        """复读完成移出在途保护（live 保护面收缩——hub 复读出口调用）。"""
        self.inflight.discard(seq)

    def terminate(self, reason: str, *, fault: bool = False) -> bool:
        """幂等终止（True=首次；唤醒等待者、清队列与对照、置已释放）。"""
        if self._terminated is not None:
            return False
        self._terminated = reason
        self._faulted = fault
        self._state = "released"
        self.termination_signal.set()  # 队列外唤醒（发送边界受控任务——§5.2.5）
        waiter = self._waiter
        self._waiter = None
        self._queue.clear()
        self._recent.clear()
        self._recent_order.clear()
        self.inflight.clear()
        if waiter is not None and not waiter.done():
            waiter.set_exception(SubscriptionTerminated(reason))
        return True
