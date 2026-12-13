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
# 【线程】连接在创建线程内用完即关；不共享游标、不跨 await 持锁。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Final

from waterprint_server.services.municipal_runtime import StorageUnavailable

__all__ = ["StoreConnections", "UnitOfWork"]

_SYNCHRONOUS_FULL: Final[int] = 2  # PRAGMA synchronous 返回值（2=FULL；PRAGMA 值）
# 写边界忙等越限文面（busy_timeout 到点＝锁超时，可预期——非未预期事务错误）
_LOCK_MARKERS: Final[tuple[str, ...]] = ("database is locked", "database table is locked")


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

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection
        self._mode: str | None = None
        self._finished = True  # 未 begin 前视为已终结（close 幂等）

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
    """存储连接工厂：读/写 UoW 上下文与写受理名额预留（runtime 每 open 建一个）。"""

    def __init__(self, db_path: Path, *, admission_slots: int, wait_seconds: float) -> None:
        self._db_path = db_path
        self._wait_seconds = wait_seconds
        self._admission = _WriteAdmission(admission_slots)

    @property
    def admission(self) -> _WriteAdmission:
        """写受理名额（受理段消费面；W2 业务受理接线使用）。"""
        return self._admission

    def reserve_admission(self) -> _WriteAdmissionReserve:
        """新意图预留：受理读与回执快查之后、预备之前取得（§3.1.4 裁定）。

        构造即占名额（超时 StorageUnavailable）；调用方以 with/try 持有至
        write_uow（恰在 BEGIN IMMEDIATE 成功后释放）或异常出口释放。
        """
        return _WriteAdmissionReserve(self._admission, self._wait_seconds)

    def connect_read(self) -> sqlite3.Connection:
        """读连接（每请求/读阶段私有；快照由 BEGIN 后首个 SELECT 固定）。"""
        return _connect(self._db_path, verify_wal=False, wait_seconds=self._wait_seconds)

    def connect_write(self) -> sqlite3.Connection:
        """写连接（另核 journal_mode=WAL——单写面）。"""
        return _connect(self._db_path, verify_wal=True, wait_seconds=self._wait_seconds)

    @contextmanager
    def read_uow(self) -> Iterator[UnitOfWork]:
        """读 UoW 上下文：BEGIN → 用毕关闭（未 commit 的读事务回滚即弃）。"""
        uow = UnitOfWork(self.connect_read())
        try:
            uow.begin_read()
            yield uow
        finally:
            uow.close()

    @contextmanager
    def write_uow(self, reserve: _WriteAdmissionReserve | None = None) -> Iterator[UnitOfWork]:
        """写 UoW 上下文：持预留（或自取得）→连接→BEGIN IMMEDIATE→恰释放→写事务。"""
        uow: UnitOfWork | None = None
        permitted = False
        try:
            if reserve is None:  # 无预留路径（内部写）：进入时自取得
                reserve = self.reserve_admission()
            uow = UnitOfWork(self.connect_write())
            uow.begin_write()  # 取得写许可（单写许可≠名额）
            permitted = True
        finally:
            if not permitted:  # 连接建立失败/BEGIN 失败出口：关闭并恰释放一次
                if uow is not None:
                    uow.close()
                if reserve is not None:
                    reserve.release()
        assert reserve is not None  # 持预留或自取得（失败已在上出口抛出）
        reserve.release()  # BEGIN IMMEDIATE 成功＝取得写许可，名额即释放
        try:
            yield uow
        finally:
            uow.close()

    @contextmanager
    def maintenance_uow(self) -> Iterator[UnitOfWork]:
        """受限维护事务（W3 接缝——WP2-B4 设计 §6.4 准入状态机归 W6）。

        复用 write_uow 的事务实现（受理名额＋单写许可＋UnitOfWork），不载
        新命令拒绝判定；仅发件箱 ACK 与维护状态持久化消费（无客户端旁路
        参数——普通 write_uow 不获得本例外）。W6 在本入口取得写许可后复核
        内存封锁与同事务 write_hold/rotation_id。
        """
        with self.write_uow() as uow:
            yield uow
