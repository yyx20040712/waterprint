"""municipal 存储连接与事务单元：WAL 读快照、单写许可与唯一提交出口。

输入:  waterprint.db 路径；运行假设（write_admission_slots/write_wait_seconds，
       由 runtime 从 data/assumptions/municipal-storage.toml 读取后传入）
输出:  StoreConnections（连接工厂：PRAGMA 全核实 + 读/写 UoW 上下文 +
       reserve_admission 预留面）；UnitOfWork（读/写事务，唯一 commit/
       rollback 出口）；写受理名额生命周期＝新意图在预备段前经显式预留占有，
       取得写许可（BEGIN IMMEDIATE 成功）即恰释放一次（2026-12-12 主控裁定
       ＋2026-12-13 整改裁定——设计 §3.1.4）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §3.1.4——镜像测试 server/tests/wp2/test_storage.py
# 与 test_admission_lifecycle.py）
# 【连接】isolation_level=None 显式 SQL 手控（不倚版本默认）；每连接
#   foreign_keys=ON、synchronous=FULL 并读取返回值核实；写连接另核
#   journal_mode=WAL（初始化已设，读到非 WAL 即拒）。busy 等候=连接
#   timeout（秒，来自运行假设）；锁超时按已声明 storage_unavailable 面。
#   连接建立失败出口（PRAGMA 核实失败）经 finally＋verified 标志关闭——
#   不用宽捕获（已批准宽异常登记面无本件条目）。
# 【读快照】读连接每请求/读阶段私有：BEGIN 后首个 SELECT 固定快照；旧读
#   事务升级写（同一连接 BEGIN IMMEDIATE）在快照过期时得 SQLITE_BUSY_
#   SNAPSHOT——不把旧读事务升级为写，重新开写事务（探针实录语义）。
# 【写事务】仅实际写段取得单写许可：BEGIN IMMEDIATE 后重读/判/写/提交；
#   提交成功才把结果交调用方；回滚/提交失败不投递。唯一提交/回滚出口=
#   UnitOfWork.commit/rollback/close（close 对未终结事务静默回滚）。
#   【边界错误面】BEGIN IMMEDIATE/COMMIT 的忙等越限（busy_timeout 到点＝
#   可预期锁超时）文面窄化转 StorageUnavailable（503 storage_unavailable——
#   设计 §3.1「锁超时/盘不可用按已声明的 503」）；其余 sqlite3.Error 原样
#   传播（500 transaction_failed 未预期面）。
# 【名额】_WriteAdmission 有界计数（初值=write_admission_slots）；生命周期
#   ＝已知回执快查先于占名额→新意图经 reserve_admission() 在预备段
#   （canonical/哈希/CAS 发布）之前占有名额→取得写许可（BEGIN IMMEDIATE
#   成功）即释放→写事务本身不占名额；全部出口（连接建立失败、BEGIN 失败、
#   预备段异常、正常取得）经 _WriteAdmissionReserve.release 恰释放一次
#   （已释放守卫＝重复调用无操作）。无预留路径（write_uow 不传预留的内部
#   写）沿用进入时自取得，不破坏单写语义；超时不增排队者直接拒（无可用
#   配置不取隐式宽松值，runtime 已拒）。
# 【W6 准入状态】正常→本进程健康轮转→正常／拒新写→受控复验→正常；
#   任一态发现已承诺内容不可信→隔离（不可自动复原）。持久 rotation_id 仅在
#   内存尝试号与同事务 SQL 同号且 write_hold 为空时允许业务写；SQL 无 rotation/
#   hold 时允许健康登记前后的内存切换窗。重开没有活动持有者，任一未决标记都
#   初始化为拒新写。reserve_admission 在名额前后复核
#   内存态；普通 write_uow 在 BEGIN IMMEDIATE 后再核内存态与 SQL 标记。维护
#   事务共用同一私有写原语，仅绕过 write_hold/rotation 拒绝，不绕过隔离。
# 【线程】连接在创建线程内用完即关；不共享游标、不跨 await 持线程锁。根
#   状态锁同时串行化 isolate 与 COMMIT：隔离先取得锁则提交拒绝，提交先取得
#   锁则提交完成后才隔离；投递线程以 StoreIntegrityError 与锁忙 503 分流。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import contextlib
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from enum import Enum
from pathlib import Path
from typing import Final

from waterprint_server.services.municipal_runtime import StorageUnavailable, StoreIntegrityError

__all__ = ["StoreConnections", "UnitOfWork"]

_SYNCHRONOUS_FULL: Final[int] = 2  # PRAGMA synchronous 返回值（2=FULL；PRAGMA 值）
# 写边界忙等越限文面（busy_timeout 到点＝锁超时，可预期——非未预期事务错误）
_LOCK_MARKERS: Final[tuple[str, ...]] = ("database is locked", "database table is locked")


class _AdmissionState(Enum):
    """根级写准入稳定态；受控复验是 write_hold 上的维护操作，不另放行业务。"""

    NORMAL = "normal"
    ROTATING = "rotating"
    WRITE_HOLD = "write_hold"
    ISOLATED = "isolated"


def _busy_as_unavailable(exc: sqlite3.OperationalError) -> Exception:
    """写边界（BEGIN IMMEDIATE/COMMIT）忙等越限→已声明 503 面（设计 §3.1.4）。

    仅文面命中 busy/locked 的 OperationalError 转 StorageUnavailable；其余
    sqlite3.Error 原样返回（500 transaction_failed 未预期面——install_error_
    handlers 承接，分支守卫＝test_admission_lifecycle::test_non_busy_sqlite_
    error_maps_500）。
    """
    message = str(exc).lower()
    if any(marker in message for marker in _LOCK_MARKERS):
        return StorageUnavailable("SQLite 锁忙等越限（storage_unavailable；设计 §3.1.4）")
    return exc


def _connect(db_path: Path, *, verify_wal: bool, wait_seconds: float) -> sqlite3.Connection:
    """建连接并核实 PRAGMA（foreign_keys=ON / synchronous=FULL / 可选 WAL）。"""
    conn = sqlite3.connect(db_path, isolation_level=None, timeout=wait_seconds)
    verified = False
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        if int(conn.execute("PRAGMA foreign_keys").fetchone()[0]) != 1:
            raise StorageUnavailable("PRAGMA foreign_keys=ON 核实失败（设计 §3.1.4）")
        conn.execute("PRAGMA synchronous = FULL")
        if int(conn.execute("PRAGMA synchronous").fetchone()[0]) != _SYNCHRONOUS_FULL:
            raise StorageUnavailable("PRAGMA synchronous=FULL 核实失败（设计 §3.1.4）")
        if verify_wal and str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower() != "wal":
            raise StorageUnavailable("journal_mode=WAL 核实失败（设计 §3.1.4）")
        verified = True
        return conn
    finally:
        if not verified:  # 核实失败/中断出口：关闭后原异常传播（清理不改判）
            conn.close()


class _WriteAdmission:
    """写受理名额（有界，初值=运行假设 write_admission_slots）。

    只串行化预备段：新意图在预备段前占有，BEGIN IMMEDIATE 成功即释放——
    不串行整个请求（后到者仍可在先者提交前受理并读到零头；竞争仲裁完全落
    在写事务内——ADR-041）。
    """

    def __init__(self, slots: int) -> None:
        self._semaphore = threading.BoundedSemaphore(slots)

    def acquire(self, wait_seconds: float) -> None:
        """受理占名额（超时不增排队者：直接 StorageUnavailable）。"""
        if not self._semaphore.acquire(timeout=wait_seconds):
            raise StorageUnavailable("写受理名额等候超时（storage_unavailable；设计 §3.1.4）")

    def release_on_write_permit(self) -> None:
        """取得写许可（BEGIN IMMEDIATE 成功）即释放——名额只串行化预备段。"""
        self._semaphore.release()


class _WriteAdmissionReserve:
    """新意图写受理预留（显式凭据；release 恰释放一次——重复调用无操作）。

    生命周期持有者＝调用方：受理读与回执快查之后、预备之前经
    StoreConnections.reserve_admission() 取得；write_uow 在持预留并恰在
    BEGIN IMMEDIATE 成功后释放；预备段（canonical/哈希/CAS）异常出口由
    调用方 with 块出口释放。构造即 acquire（超时 StorageUnavailable——
    构造失败＝未占名额，无释放义务）。
    """

    def __init__(self, admission: _WriteAdmission, wait_seconds: float) -> None:
        self._admission = admission
        self._released = False
        admission.acquire(wait_seconds)

    def release(self) -> None:
        """恰释放一次（首次释放名额；其后调用为无操作——出口守卫）。"""
        if self._released:
            return
        self._released = True
        self._admission.release_on_write_permit()

    def __enter__(self) -> _WriteAdmissionReserve:
        return self

    def __exit__(self, *exc: object) -> None:
        """with 出口释放（幂等——write_uow 已在取得写许可后释放时为无操作）。"""
        self.release()  # 异常照常传播（不吞错——None 返回＝不抑制）


class UnitOfWork:
    """单连接事务单元（读快照/写事务同一形态；唯一提交/回滚出口）。"""

    def __init__(
        self,
        connection: sqlite3.Connection,
        *,
        commit_lock: threading.Lock | None = None,
        before_commit: Callable[[], None] | None = None,
    ) -> None:
        self._connection = connection
        self._commit_lock = commit_lock
        self._before_commit = before_commit
        self._mode: str | None = None
        self._finished = True  # 未 begin 前视为已终结（close 幂等）

    @property
    def connection(self) -> sqlite3.Connection:
        """本事务私有连接（只交同线程持久行核验器；不跨请求/线程共享）。"""
        return self._connection

    @property
    def mode(self) -> str | None:
        """当前事务模式（None=未开事务；read/write）。"""
        return self._mode

    @property
    def is_active(self) -> bool:
        """事务是否打开且未终结。"""
        return self._mode is not None and not self._finished

    def begin_read(self) -> None:
        """BEGIN（首个 SELECT 固定快照；同一连接先终结旧事务）。"""
        if self.is_active:
            raise ValueError("UnitOfWork 已在事务中——先 commit/rollback 再开新事务")
        self._connection.execute("BEGIN")
        self._mode, self._finished = "read", False

    def begin_write(self) -> None:
        """BEGIN IMMEDIATE（取得单写许可；重读/判/写/提交在该事务内）。"""
        if self.is_active:
            raise ValueError("UnitOfWork 已在事务中——先 commit/rollback 再开新事务")
        try:
            self._connection.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:  # 写边界：忙等越限入已声明 503 面
            raise _busy_as_unavailable(exc) from exc
        self._mode, self._finished = "write", False

    def execute(self, sql: str, parameters: tuple[object, ...] = ()) -> sqlite3.Cursor:
        """事务内执行绑定参数 SQL（表名/过滤=静态闭集，不开外部拼接面）。"""
        if not self.is_active:
            raise ValueError("UnitOfWork 无打开事务——execute 只在事务内可用")
        return self._connection.execute(sql, parameters)

    def commit(self) -> None:
        """唯一提交出口（提交成功才把结果交调用方）。"""
        if not self.is_active:
            raise ValueError("UnitOfWork 无可提交的打开事务")
        try:
            if self._commit_lock is None:
                self._connection.execute("COMMIT")
            else:
                # isolate 与本段共用根状态锁；不在事件循环跨 await 持此锁。
                with self._commit_lock:
                    if self._before_commit is not None:
                        self._before_commit()
                    self._connection.execute("COMMIT")
        except sqlite3.OperationalError as exc:  # 提交边界：忙等越限入已声明 503 面
            raise _busy_as_unavailable(exc) from exc
        self._finished = True

    def rollback(self) -> None:
        """唯一回滚出口（失败/拒绝路径显式调用；计数器/事件/回执一并回滚）。"""
        if not self.is_active:
            raise ValueError("UnitOfWork 无可回滚的打开事务")
        self._connection.execute("ROLLBACK")
        self._finished = True

    def close(self) -> None:
        """关闭连接（未终结事务静默回滚；连接在创建线程内用完即关）。"""
        if self.is_active:
            self._connection.execute("ROLLBACK")
            self._finished = True
        self._connection.close()


class StoreConnections:
    """存储连接工厂：根级准入、读/写 UoW 与受限维护事务（runtime 每 open 建一个）。"""

    def __init__(self, db_path: Path, *, admission_slots: int, wait_seconds: float) -> None:
        self._db_path = db_path
        self._wait_seconds = wait_seconds
        self._admission = _WriteAdmission(admission_slots)
        self._state_lock = threading.Lock()
        self._active_rotation: str | None = None
        self._write_hold = False
        self._isolation_reason: str | None = None
        self._delivery_loop: asyncio.AbstractEventLoop | None = None
        self._delivery_callback: Callable[[str], None] | None = None

    @property
    def admission(self) -> _WriteAdmission:
        """写受理名额（受理段消费面；W2 业务受理接线使用）。"""
        return self._admission

    @property
    def isolated(self) -> bool:
        """整根隔离是否已生效（只进不出；重开须另做完整性证明）。"""
        with self._state_lock:
            return self._isolation_reason is not None

    @property
    def isolation_reason(self) -> str | None:
        """首个隔离原因（投递监督在档；后续原因不覆盖原始证据）。"""
        with self._state_lock:
            return self._isolation_reason

    def _state_locked(self) -> _AdmissionState:
        if self._isolation_reason is not None:
            return _AdmissionState.ISOLATED
        if self._write_hold:
            return _AdmissionState.WRITE_HOLD
        if self._active_rotation is not None:
            return _AdmissionState.ROTATING
        return _AdmissionState.NORMAL

    def _raise_if_isolated_locked(self, *, maintenance: bool) -> None:
        reason = self._isolation_reason
        if reason is None:
            return
        if maintenance:
            raise StoreIntegrityError(f"运行根已隔离，维护/ACK 关闭：{reason}")
        raise StorageUnavailable("运行根已隔离，拒绝新写（storage_unavailable）")

    def _check_business_memory(self) -> None:
        with self._state_lock:
            self._raise_if_isolated_locked(maintenance=False)
            if self._state_locked() is _AdmissionState.WRITE_HOLD:
                raise StorageUnavailable("运行根处于拒新写状态（storage_unavailable；W6）")

    def _check_maintenance_memory(self) -> None:
        with self._state_lock:
            self._raise_if_isolated_locked(maintenance=True)

    def set_active_rotation(self, rotation_id: str | None) -> None:
        """只设置本进程活动尝试号；SQL 仍由业务写事务逐笔复核。"""
        with self._state_lock:
            if self._isolation_reason is None:
                self._active_rotation = rotation_id

    def set_write_hold(self, held: bool) -> None:
        """只设置内存拒新写；隔离后清标记也不能复原根。"""
        with self._state_lock:
            if self._isolation_reason is None:
                self._write_hold = held

    def isolate(self, reason: str) -> None:
        """线程安全封根，并经服务循环唤醒投递器终止 pump 与 hub。"""
        with self._state_lock:
            if self._isolation_reason is None:
                self._isolation_reason = reason
            loop = self._delivery_loop
            callback = self._delivery_callback
        if loop is not None and callback is not None and loop.is_running():
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(callback, reason)

    def bind_delivery(
        self, loop: asyncio.AbstractEventLoop, callback: Callable[[str], None]
    ) -> None:
        """投递器 start 绑定隔离唤醒面；已隔离时绑定后立即补送通知。"""
        with self._state_lock:
            self._delivery_loop = loop
            self._delivery_callback = callback
            reason = self._isolation_reason
        if reason is not None:
            loop.call_soon_threadsafe(callback, reason)

    def unbind_delivery(
        self, loop: asyncio.AbstractEventLoop, callback: Callable[[str], None]
    ) -> None:
        """投递器收敛后解绑本代循环，避免 close/reopen 触达旧组件。"""
        with self._state_lock:
            if self._delivery_loop is loop and self._delivery_callback == callback:
                self._delivery_loop = None
                self._delivery_callback = None

    def raise_if_isolated(self) -> None:
        """投递扫描入口的完整性门（与锁忙 StorageUnavailable 明确分流）。"""
        self._check_maintenance_memory()

    @contextmanager
    def delivery_guard(self) -> Iterator[None]:
        """分发与 isolate 的短线性化段；只包同循环无 await 的有界通知入队。"""
        with self._state_lock:
            self._raise_if_isolated_locked(maintenance=True)
            yield

    def initialize_admission(self) -> None:
        """开根读取未决标记；没有本进程活动持有者时一律保守拒新写。"""
        with self.read_uow() as uow:
            row = uow.execute(
                "SELECT rotation_id, write_hold FROM event_checkpoint WHERE id = 0"
            ).fetchone()
        if row is None:
            raise StoreIntegrityError("event_checkpoint 单行缺失——无法初始化写准入")
        with self._state_lock:
            if self._isolation_reason is None:
                self._active_rotation = None
                self._write_hold = row[0] is not None or row[1] is not None

    def reserve_admission(self) -> _WriteAdmissionReserve:
        """新意图预留：名额前后均核内存闸；后检拒绝恰释放一次。"""
        self._check_business_memory()
        reserve = _WriteAdmissionReserve(self._admission, self._wait_seconds)
        try:
            self._check_business_memory()
        except StorageUnavailable:
            reserve.release()
            raise
        return reserve

    def _reserve_maintenance(self) -> _WriteAdmissionReserve:
        """内部维护预留：write_hold 不阻 ACK/维护，隔离在名额前后都关闭。"""
        self._check_maintenance_memory()
        reserve = _WriteAdmissionReserve(self._admission, self._wait_seconds)
        try:
            self._check_maintenance_memory()
        except StoreIntegrityError:
            reserve.release()
            raise
        return reserve

    def connect_read(self) -> sqlite3.Connection:
        """读连接（每请求/读阶段私有；快照由 BEGIN 后首个 SELECT 固定）。"""
        return _connect(self._db_path, verify_wal=False, wait_seconds=self._wait_seconds)

    def connect_write(self) -> sqlite3.Connection:
        """写连接（另核 journal_mode=WAL——单写面）。"""
        return _connect(self._db_path, verify_wal=True, wait_seconds=self._wait_seconds)

    @contextmanager
    def read_uow(self) -> Iterator[UnitOfWork]:
        """读 UoW：完整性故障先隔离整根，再交调用方翻译；领域拒绝不隔离。"""
        uow = UnitOfWork(self.connect_read())
        try:
            uow.begin_read()
            try:
                yield uow
            except StoreIntegrityError as exc:
                self.isolate(f"读事务发现已承诺内容不可信：{exc}")
                raise
        finally:
            uow.close()

    def _before_commit(self, *, maintenance: bool) -> None:
        """COMMIT 临界段入口（调用方已持 _state_lock，不得再次取锁）。"""
        self._raise_if_isolated_locked(maintenance=maintenance)

    def _verify_business_tx(self, uow: UnitOfWork) -> None:
        """BEGIN 后复核内存与 SQL；持久未决须同号，SQL 清洁时允许健康切换窗。"""
        with self._state_lock:
            self._raise_if_isolated_locked(maintenance=False)
            if self._state_locked() is _AdmissionState.WRITE_HOLD:
                raise StorageUnavailable("写许可后复核见拒新写（storage_unavailable；W6）")
            active_rotation = self._active_rotation
        row = uow.execute(
            "SELECT rotation_id, write_hold FROM event_checkpoint WHERE id = 0"
        ).fetchone()
        if row is None:
            raise StoreIntegrityError("event_checkpoint 单行缺失——拒绝业务写")
        persisted_rotation, persisted_hold = row
        if persisted_hold is not None or (
            persisted_rotation is not None and persisted_rotation != active_rotation
        ):
            # SQL 无 rotation/hold 是健康登记前后合法切换窗；持久未决仍必须同号。
            raise StorageUnavailable("写许可后复核见未决/异号轮转（storage_unavailable；W6）")

    @contextmanager
    def _write_uow(
        self, *, reserve: _WriteAdmissionReserve | None, maintenance: bool
    ) -> Iterator[UnitOfWork]:
        """唯一私有写原语：名额→连接→BEGIN→恰释放→准入/隔离复核→事务。"""
        uow: UnitOfWork | None = None
        permitted = False
        try:
            if reserve is None:
                reserve = (
                    self._reserve_maintenance() if maintenance else self.reserve_admission()
                )
            uow = UnitOfWork(
                self.connect_write(),
                commit_lock=self._state_lock,
                before_commit=lambda: self._before_commit(maintenance=maintenance),
            )
            uow.begin_write()
            permitted = True
        finally:
            if not permitted:
                if uow is not None:
                    uow.close()
                if reserve is not None:
                    reserve.release()
        assert reserve is not None
        reserve.release()
        try:
            if maintenance:
                self._check_maintenance_memory()
            else:
                self._verify_business_tx(uow)
            yield uow
        finally:
            uow.close()

    @contextmanager
    def write_uow(self, reserve: _WriteAdmissionReserve | None = None) -> Iterator[UnitOfWork]:
        """普通业务写：无预留终局路径同样经过 BEGIN 后双标记复核。"""
        with self._write_uow(reserve=reserve, maintenance=False) as uow:
            yield uow

    @contextmanager
    def maintenance_uow(self) -> Iterator[UnitOfWork]:
        """outbox/checkpoint 专用维护写：共用私有原语，只豁免拒新写，不豁免隔离。"""
        with self._write_uow(reserve=None, maintenance=True) as uow:
            yield uow
