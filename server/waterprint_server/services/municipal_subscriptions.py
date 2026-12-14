"""municipal 单循环订阅与有界通知（W3）：订阅状态机、队列与裁剪保护。

输入:  ProjectAccess（主体/可见等级/授权代次——每次读块与复读前重查）、
       StoreConnections（读快照）、EventRepository（热表核验面）、
       StoragePolicy（event_stream_slots/event_live_slots/event_batch_rows/
       event_replay_hold_seconds——§2.3 假设单源）
输出:  SubscriptionHub（登记/定位/补发块/复读信封/分发/幂等注销/裁剪保护
       读数/有界停机）；EventNotice/Subscription 与订阅域异常真源在
       municipal_subscription_slot（连接槽拆件），经本件再导出保持登记面
       （WP2-B4 设计 §4.2；ADR-036 决策 2/9）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP2-B4 设计 §4.2 全表——镜像测试 server/tests/wp2/
# test_event_dispatch.py 与后续 W4/W5 回放/限流件）
# 【状态机】未登记→暂存（登记＋开始缓冲，禁前缀越过热区）→已定位（全新
#   read_uow：ACL→代次→W₀→C；事务结束后先核暂存通知消除 ≤W₀ 交叉项，
#   再置保护=a）→补发（固定 W₀ 分块短快照读，每块重验根/ACL/代次/C 未越
#   保护/W 不退/信封摘要）→live（交叉通知先验确系持久事件再去重；切换
#   不换队列、不注销重订、事件循环上无挂起完成）→已释放（任意活动态幂
#   等注销；终止信号在队列外，满队也能唤醒）。
# 【分发】同循环不挂起：作用域过滤（@system 无项目目标）；≤W₀ 滞后分发
#   核验去重；已核相同重复不再入队；同号异摘要＝停流；满队＝明确断开
#   （均计 ACK 受理面）。
# 【线程】订阅状态仅服务事件循环线程修改；checkpoint_lock 串行化正式登记与
#   检查点临界提交（登记同步返回后由 locate 授权并同读 C/W）；threading.Lock
#   承载订阅集合与跨线程只读保护读数（W6 检查点候选试算）。批量 SQLite 在线程
#   内同步完成（连接/UoW 同线程创建用毕关闭）；to_thread 强引用跟踪，取消等待
#   不等于线程退出——aclose 等在途线程收敛。
# 【异常面】预期存储核验失败（StoreIntegrityError）转停流/停新批，不吞；
#   程序错误原样传播。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, TypeVar

from waterprint_server.services.municipal_access import Principal, ProjectAccess
from waterprint_server.services.municipal_event_policy import StoragePolicy
from waterprint_server.services.municipal_event_store import (
    EventRepository,
    EventRow,
    verify_event_row,
)
from waterprint_server.services.municipal_events import committed_watermark
from waterprint_server.services.municipal_runtime import StoreIntegrityError
from waterprint_server.services.municipal_subscription_slot import (
    CursorExpired,
    CursorInvalid,
    EventNotice,
    ProjectInvisible,
    StreamSlotsUnavailable,
    Subscription,
    SubscriptionTerminated,
)
from waterprint_server.services.municipal_uow import StoreConnections

__all__ = ["EventNotice", "Subscription", "SubscriptionHub"]

_STAGED: Final[str] = "staged"
_LOCATED: Final[str] = "located"
_BACKFILL: Final[str] = "backfill"
_LIVE: Final[str] = "live"

_T = TypeVar("_T")


@dataclass(frozen=True)
class _TrimProtection:
    """裁剪保护读数（blocked=暂存在场禁推进；through=可推进上限或 None）。"""

    blocked: bool
    through: int | None


@dataclass(frozen=True)
class _Located:
    """定位读数（一次读事务内的 ACL/代次/W₀/C）。"""

    invisible: bool
    epoch: int
    watermark: int
    archived_through: int


@dataclass(frozen=True)
class _Block:
    """补发块读数（rows 或停流原因——互斥返回）。"""

    rows: tuple[EventRow, ...]
    stale: str | None


@dataclass(frozen=True)
class _Notice:
    """复读结果（row 或停流原因——互斥返回）。"""

    row: EventRow | None
    stale: str | None


class SubscriptionHub:
    """单根订阅登记与分发（同循环分发不挂起；互斥段承载登记与裁剪共用）。

    线程模型：register/dispatch/terminate/protection 全在服务事件循环线程；
    asyncio checkpoint_lock 串行化正式登记与检查点临界提交，threading.RLock
    只保护订阅集合/名额及跨线程只读保护读数；无持锁等待慢客户端。
    """

    def __init__(
        self,
        *,
        access: ProjectAccess,
        connections: StoreConnections,
        repository: EventRepository,
        policy: StoragePolicy,
    ) -> None:
        self._access = access
        self._connections = connections
        self._repository = repository
        self._stream_slots = policy.event_stream_slots
        self._live_slots = policy.event_live_slots
        self._block_rows = policy.event_batch_rows
        self._replay_hold = policy.event_replay_hold_seconds
        self._block_bytes = policy.event_read_block_bytes  # 补发块软预算（§2.3）
        # 开流资源等待复用受信事件边界预算（无隐式无限排队）。
        self._register_wait_seconds = policy.event_send_timeout_seconds
        self._lock = threading.RLock()
        self.checkpoint_lock = asyncio.Lock()  # 正式登记／检查点临界提交共用；C/W 归 locate
        self._subs: dict[int, Subscription] = {}
        self._slots_free = self._stream_slots
        self._closed = False
        self._inflight: set[asyncio.Future[Any]] = set()  # to_thread 强引用（aclose 收敛面）

    # ── 线程执行面（强引用跟踪；取消等待≠线程退出）─────────────────
    async def _run_thread(self, fn: Callable[[], _T]) -> _T:
        """线程内同步完成 SQLite 读（连接同线程创建用毕关闭）。"""
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(None, fn)
        self._inflight.add(future)
        try:
            return await asyncio.shield(future)
        finally:
            if future.done():  # 取消路径保留引用——aclose/_drain 等线程收敛
                self._inflight.discard(future)

    async def _drain_threads(self) -> None:
        """等在途线程得到确定结果（异常定档监督面——不吞）。"""
        while self._inflight:
            done, _pending = await asyncio.wait(list(self._inflight))
            for future in done:
                self._inflight.discard(future)
                if not future.cancelled() and future.exception() is not None:
                    error = future.exception()
                    if error is not None:
                        raise error

    # ── 登记面（§4.2 表行 1：未登记→暂存）──────────────────────────
    def _reserve_registration(self) -> None:
        """等待锁之前先占名额，故 checkpoint_lock 的排队者也有硬上界。"""
        with self._lock:
            if self._closed:
                raise StreamSlotsUnavailable("运行根已停止接收新订阅（停机/隔离面）")
            if self._slots_free <= 0:
                raise StreamSlotsUnavailable("流读取名额耗尽（读取资源不可用）")
            self._slots_free -= 1

    def _release_unregistered(self) -> None:
        """尚未建立 Subscription 的取消/超时出口恰还一个预留名额。"""
        with self._lock:
            self._slots_free += 1

    async def register(self, principal: Principal, *, project_id: str) -> Subscription:
        """有界等锁后在锁内同步登记并返回；locate 随后在授权后同读 C/W。"""
        self._reserve_registration()
        registered = False
        try:
            try:
                async with asyncio.timeout(self._register_wait_seconds):
                    async with self.checkpoint_lock:
                        with self._lock:
                            if self._closed:
                                raise StreamSlotsUnavailable(
                                    "运行根已停止接收新订阅（停机/隔离面）"
                                )
                            subscription = Subscription(
                                principal_id=principal.actor_id, project_id=project_id,
                                live_slots=self._live_slots,
                            )
                            self._subs[id(subscription)] = subscription
                            registered = True
                            return subscription
            except TimeoutError as exc:
                raise StreamSlotsUnavailable("订阅登记等候超时（读取资源不可用）") from exc
        finally:
            if not registered:  # 取消/超时/停机均未正式登记，恰还预留名额
                self._release_unregistered()

    def unregister(self, subscription: Subscription) -> None:
        """幂等注销（任意活动态出口；释放名额与保护）。"""
        self._discard(subscription, reason="已注销")

    def active_subscriptions(self) -> int:
        """在册订阅数（释放观察面——W5 限流/注销锚；互斥段只读）。"""
        with self._lock:
            return len(self._subs)

    async def require_authorized(self, subscription: Subscription) -> None:
        """边界重核（§5.1——每次读块/交付帧前之外，闲置注释时也检查）。

        level/epoch 短读（线程内连接用毕关闭）；变更即幂等注销并抛终止
        （断开、不发已排队后续——发送边界据此收束）。
        """
        subscription.require_active()
        stale = await self._run_thread(lambda: self._acl_stale(subscription))
        subscription.require_active()  # 等待期间释放优先于读结果，不继续交付或状态迁移
        if stale is not None:
            self._discard(subscription, reason=stale)
            raise SubscriptionTerminated(stale)

    def _acl_stale(self, subscription: Subscription) -> str | None:
        """ACL/代次短读事务（连接同线程创建用毕关闭——变更原因或 None）。"""
        with self._connections.read_uow() as uow:
            if self._access.level(
                uow, subscription.principal_id, subscription.project_id
            ) == "invisible":
                return "撤权（项目不可见——边界重核）"
            if self._access.acl_epoch(
                uow, subscription.principal_id
            ) != subscription.acl_epoch:
                return "授权代次变化（边界重核）"
            uow.rollback()
            return None

    def _discard(self, subscription: Subscription, *, reason: str, fault: bool = False) -> None:
        """幂等注销（移出可分发集合→终止→回收保护→释放名额——恰一次）。"""
        with self._lock:
            registered = self._subs.pop(id(subscription), None) is not None
            subscription.terminate(reason, fault=fault)
            if registered:
                self._slots_free += 1

    # ── 分发面（投递器调用；ACK 受理判定在此完成）───────────────────
    def dispatch(self, notices: Sequence[EventNotice]) -> None:
        """按序分发：作用域过滤→W₀ 覆盖去重→重复核→入队/满队断开/异摘要停流。"""
        with self._lock:
            # 本批内满队、同号异摘要都可能注销当前订阅，不能迭代可变字典视图。
            for subscription in tuple(self._subs.values()):
                if subscription.state == "released":
                    continue
                for notice in notices:
                    if notice.project_id != subscription.project_id:
                        continue  # 非该项目不产生目标（@system 亦然）
                    if notice.seq <= subscription.watermark0:
                        continue  # ≤W₀ 已由快照/补发覆盖（滞后分发仍按 W₀ 核验去重）
                    known = subscription.recent_digest(notice.seq)
                    if known is not None:
                        if known == notice.envelope_sha256:
                            continue  # 已核相同的重复（受理，不重复入队）
                        self._discard(
                            subscription,
                            reason=f"同号异摘要 {notice.seq}（重试批与已核内容不符）",
                            fault=True,
                        )
                        break
                    if not subscription.offer(notice):
                        self._discard(subscription, reason="通知队列满（明确断开）")
                        break

    def isolate(self, reason: str) -> None:
        """整根隔离：停新订阅并终止全部旧订阅（不可在本代 hub 自动复原）。"""
        with self._lock:
            self._closed = True
            subscriptions = list(self._subs.values())
        for subscription in subscriptions:
            self._discard(subscription, reason=reason, fault=True)

    # ── 定位面（表行 2：暂存→已定位）───────────────────────────────
    async def locate(
        self, subscription: Subscription, *, cursor_seq: int | Literal["earliest"] | None,
    ) -> None:
        """全新 read_uow：ACL→代次→W₀→C；事务结束后核暂存并置保护=a。"""
        subscription.require_active()
        located = await self._run_thread(lambda: self._locate_once(subscription))
        subscription.require_active()
        if located.invisible:
            self._discard(subscription, reason="项目不可见（定位面）")
            raise ProjectInvisible(subscription.project_id)
        if cursor_seq == "earliest":
            start = located.archived_through  # 无头裸 query 全零＝首次，从最早保留 C 起
        elif cursor_seq is None:
            start = located.watermark  # 双缺＝仅实时，从本次 W₀ 起
        else:
            if cursor_seq > located.watermark:
                self._discard(subscription, reason="游标越界（定位面）")
                raise CursorInvalid(f"游标 {cursor_seq} 大于本次水位 {located.watermark}")
            if cursor_seq < located.archived_through:
                self._discard(subscription, reason="游标早于最早保留（定位面）")
                raise CursorExpired(
                    oldest_available_seq=located.archived_through + 1,
                    watermark=located.watermark,
                )
            start = cursor_seq  # 带头或非零 query＝普通续传（含头 0/等值双零）
        subscription.acl_epoch = located.epoch
        subscription.watermark0 = located.watermark
        subscription.start_seq = start
        subscription.cursor_seq = start
        subscription.protection_through = start  # 补发保护 a（§4.2）
        subscription.hold_deadline = (
            asyncio.get_running_loop().time() + self._replay_hold
        )
        subscription.retain_beyond(located.watermark)  # 事务结束后消除 ≤W₀ 交叉项
        subscription.advance(_LOCATED)

    def _locate_once(self, subscription: Subscription) -> _Located:
        """定位读事务（读连接/UoW 同线程创建用毕关闭；游标判定归事务外同次读数）。"""
        with self._connections.read_uow() as uow:
            level = self._access.level(
                uow, subscription.principal_id, subscription.project_id
            )
            if level == "invisible":
                return _Located(invisible=True, epoch=0, watermark=0, archived_through=0)
            epoch = self._access.acl_epoch(uow, subscription.principal_id)
            watermark = committed_watermark(uow)
            row = uow.execute(
                "SELECT archived_through FROM event_checkpoint WHERE id = 0"
            ).fetchone()
        return _Located(invisible=False, epoch=epoch, watermark=watermark,
                        archived_through=int(row[0]))

    # ── 补发面（表行 3/4：已定位→补发→live）────────────────────────
    async def replay_block(self, subscription: Subscription) -> tuple[EventRow, ...]:
        """补发块（固定 W₀ 短快照；空块＝补发完成并切 live）。"""
        if subscription.state not in (_LOCATED, _BACKFILL):
            if subscription.state == "released":
                raise SubscriptionTerminated("订阅已释放（补发面）")
            raise ValueError("replay_block 只接受已定位/补发态订阅")
        deadline = subscription.hold_deadline
        assert deadline is not None  # 已定位态必已置（定位面契约）
        if asyncio.get_running_loop().time() > deadline:
            self._discard(subscription, reason="补发保留超时（保护不无限钉住热区）")
            raise SubscriptionTerminated("补发保留超时")
        subscription.advance(_BACKFILL)
        outcome = await self._run_thread(lambda: self._read_block(subscription))
        subscription.require_active()  # 读返回不得复活等待期间已释放的订阅
        if outcome.stale is not None:
            self._discard(subscription, reason=outcome.stale, fault=True)
            raise SubscriptionTerminated(outcome.stale)
        if not outcome.rows:
            await self._complete_backfill(subscription)
            return ()
        subscription.cursor_seq = outcome.rows[-1].seq
        return outcome.rows

    def _read_block(self, subscription: Subscription) -> _Block:
        """补发块读事务（每块重验根/ACL/代次/C 未越保护/W 不退/信封摘要）。"""
        try:
            with self._connections.read_uow() as uow:
                if self._access.level(
                    uow, subscription.principal_id, subscription.project_id
                ) == "invisible":
                    return _Block(rows=(), stale="撤权（项目不可见——补发块）")
                if self._access.acl_epoch(uow, subscription.principal_id) != subscription.acl_epoch:
                    return _Block(rows=(), stale="授权代次变化（补发块）")
                row = uow.execute(
                    "SELECT archived_through FROM event_checkpoint WHERE id = 0"
                ).fetchone()
                if int(row[0]) > subscription.protection_through:
                    return _Block(rows=(), stale="归档前缀越过补发保护（补发块）")
                if committed_watermark(uow) < subscription.watermark0:
                    return _Block(rows=(), stale="水位回退（补发块）")
                seqs = [
                    int(item[0])
                    for item in uow.execute(
                        "SELECT seq FROM events WHERE project_id = ? AND seq > ? AND seq <= ?"
                        " ORDER BY seq LIMIT ?",
                        (subscription.project_id, subscription.cursor_seq,
                         subscription.watermark0, self._block_rows),
                    ).fetchall()
                ]
                # 软字节预算（§2.3 event_read_block_bytes）：块内累计超软预算即止；
                # 首行恒在（一条完整合法信封超预算仍单条发——不切断 JSON）。
                rows: list[EventRow] = []
                total = 0
                for seq in seqs:
                    row = verify_event_row(uow.connection, seq)
                    if rows and total + len(row.envelope_bytes) > self._block_bytes:
                        break  # 该行留待下一块（逐条核验不变）
                    rows.append(row)
                    total += len(row.envelope_bytes)
                uow.rollback()
                return _Block(rows=tuple(rows), stale=None)
        except StoreIntegrityError as exc:  # 应在保护范围内却不可再读＝停流报告
            return _Block(rows=(), stale=f"热表核验失败（补发块）：{exc}")

    async def _complete_backfill(self, subscription: Subscription) -> None:
        """补发→live：交叉通知先验确系持久事件再去重；切换不换队列。"""
        crosses = tuple(
            notice for notice in subscription.snapshot_queue()
            if notice.seq <= subscription.watermark0
        )
        if crosses:
            mismatch = await self._run_thread(lambda: self._verify_notices(crosses))
            subscription.require_active()  # 交叉核验等待期间释放后不得切回 live
            if mismatch is not None:
                self._discard(subscription, reason=mismatch, fault=True)
                raise SubscriptionTerminated(mismatch)
        subscription.retain_beyond(subscription.watermark0)  # seq≤W₀ 已由快照覆盖
        subscription.advance(_LIVE)
        subscription.hold_deadline = None  # 队列空且无在途重读即不阻止归档

    def _verify_notices(self, notices: tuple[EventNotice, ...]) -> str | None:
        """交叉核验（分发摘要 vs 持久行——同号异内容停流）。"""
        try:
            with self._connections.read_uow() as uow:
                for notice in notices:
                    row = verify_event_row(uow.connection, notice.seq)
                    if row.envelope_sha256 != notice.envelope_sha256:
                        return f"同号异内容 {notice.seq}（补发交叉核验不符）"
                uow.rollback()
                return None
        except StoreIntegrityError as exc:
            return f"热表核验失败（补发交叉）：{exc}"

    # ── live 复读面（表行 5：核作用域/摘要/权限再交发送边界）────────
    async def read_envelope(
        self, subscription: Subscription, notice: EventNotice
    ) -> EventRow:
        """精确复读（W4/W5 发送边界与 W3 消费面共用；不符＝停流报告）。"""
        if subscription.state == "released":
            raise SubscriptionTerminated("订阅已释放（复读面）")
        outcome = await self._run_thread(lambda: self._read_notice(subscription, notice))
        subscription.require_active()  # 复读返回不得越过终止状态发后续帧
        subscription.release_inflight(notice.seq)
        if outcome.stale is not None:
            self._discard(subscription, reason=outcome.stale, fault=True)
            raise SubscriptionTerminated(outcome.stale)
        assert outcome.row is not None  # stale 为空则行必在（读面契约）
        return outcome.row

    def _read_notice(self, subscription: Subscription, notice: EventNotice) -> _Notice:
        """复读读事务（权限/代次/作用域/摘要——每帧交付前重查）。"""
        try:
            with self._connections.read_uow() as uow:
                if self._access.level(
                    uow, subscription.principal_id, subscription.project_id
                ) == "invisible":
                    return _Notice(row=None, stale="撤权（项目不可见——复读）")
                if self._access.acl_epoch(uow, subscription.principal_id) != subscription.acl_epoch:
                    return _Notice(row=None, stale="授权代次变化（复读）")
                row = verify_event_row(uow.connection, notice.seq)
                if (
                    row.project_id != subscription.project_id
                    or row.envelope_sha256 != notice.envelope_sha256
                ):
                    return _Notice(
                        row=None, stale=f"同号异内容 {notice.seq}（复读与分发摘要不符）"
                    )
                uow.rollback()
                return _Notice(row=row, stale=None)
        except StoreIntegrityError as exc:
            return _Notice(row=None, stale=f"热表核验失败（复读）：{exc}")

    # ── 保护读数与停机面 ──────────────────────────────────────────
    def protection(self) -> _TrimProtection:
        """裁剪保护读数（暂存禁推进；补发保 a；live 保排队/在途最小号减一）。"""
        with self._lock:
            blocked = False
            caps: list[int] = []
            for subscription in self._subs.values():
                if subscription.state == _STAGED:
                    blocked = True  # 暂存期禁前缀越过当前热区（不推进）
                elif subscription.state in (_LOCATED, _BACKFILL):
                    caps.append(subscription.protection_through)
                elif subscription.state == _LIVE:
                    watched = [notice.seq for notice in subscription.snapshot_queue()]
                    watched.extend(subscription.inflight)
                    if watched:
                        caps.append(min(watched) - 1)  # 保护到该号减一
            return _TrimProtection(blocked=blocked, through=min(caps) if caps else None)

    async def aclose(self) -> None:
        """有界停机（§4.1.5）：停新订阅→终止全部→等在途读线程收敛。"""
        with self._lock:
            self._closed = True
            subscriptions = list(self._subs.values())
        for subscription in subscriptions:
            self._discard(subscription, reason="停机（终止信号）")
        await self._drain_threads()
