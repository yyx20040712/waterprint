"""municipal 存储连接与事务单元：WAL 读快照、单写许可与唯一提交出口。

输入:  waterprint.db 路径；运行假设（write_admission_slots/write_wait_seconds，
       由 runtime 从 data/assumptions/municipal-storage.toml 读取后传入）
输出:  StoreConnections（连接工厂：PRAGMA 全核实 + 读/写 UoW 上下文）；
       UnitOfWork（读/写事务，唯一 commit/rollback 出口）；写受理名额生命
       周期＝受理→取得写许可即释放（2026-12-12 主控裁定——设计 §3.1.4）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §3.1.4——镜像测试 server/tests/wp2/test_storage.py）
# 【连接】isolation_level=None 显式 SQL 手控（不倚版本默认）；每连接
#   foreign_keys=ON、synchronous=FULL 并读取返回值核实；写连接另核
#   journal_mode=WAL（初始化已设，读到非 WAL 即拒）。busy 等候=连接
#   timeout（秒，来自运行假设）；锁超时按已声明 storage_unavailable 面。
# 【读快照】读连接每请求/读阶段私有：BEGIN 后首个 SELECT 固定快照；旧读
#   事务升级写（同一连接 BEGIN IMMEDIATE）在快照过期时得 SQLITE_BUSY_
#   SNAPSHOT——不把旧读事务升级为写，重新开写事务（探针实录语义）。
# 【写事务】仅实际写段取得单写许可：BEGIN IMMEDIATE 后重读/判/写/提交；
#   提交成功才把结果交调用方；回滚/提交失败不投递。唯一提交/回滚出口=
#   UnitOfWork.commit/rollback/close（close 对未终结事务静默回滚）。
# 【名额】_WriteAdmission 有界计数（初值=write_admission_slots）：受理占
#   名额，BEGIN IMMEDIATE 成功即释放——名额只串行化预备段；超时不增排队
#   者直接拒（无可用配置不取隐式宽松值，runtime 已拒）。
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


def _connect(db_path: Path, *, verify_wal: bool, wait_seconds: float) -> sqlite3.Connection:
    """建连接并核实 PRAGMA（foreign_keys=ON / synchronous=FULL / 可选 WAL）。"""
    conn = sqlite3.connect(db_path, isolation_level=None, timeout=wait_seconds)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        if int(conn.execute("PRAGMA foreign_keys").fetchone()[0]) != 1:
            raise StorageUnavailable("PRAGMA foreign_keys=ON 核实失败（设计 §3.1.4）")
        conn.execute("PRAGMA synchronous = FULL")
        if int(conn.execute("PRAGMA synchronous").fetchone()[0]) != _SYNCHRONOUS_FULL:
            raise StorageUnavailable("PRAGMA synchronous=FULL 核实失败（设计 §3.1.4）")
        if verify_wal and str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower() != "wal":
            raise StorageUnavailable("journal_mode=WAL 核实失败（设计 §3.1.4）")
    except BaseException:
        conn.close()
        raise
    return conn


class _WriteAdmission:
    """写受理名额（有界，初值=运行假设 write_admission_slots）。

    名额生命周期＝受理 acquire → 取得写许可（BEGIN IMMEDIATE 成功）后
    release_on_write_permit；只串行化预备段，不串行整个请求（后到者仍可
    在先者提交前受理并读到零头；竞争仲裁完全落在写事务内——ADR-041）。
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
        self._connection.execute("BEGIN IMMEDIATE")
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
        self._connection.execute("COMMIT")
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
    """存储连接工厂：读/写 UoW 上下文与写受理名额（runtime 每 open 建一个）。"""

    def __init__(self, db_path: Path, *, admission_slots: int, wait_seconds: float) -> None:
        self._db_path = db_path
        self._wait_seconds = wait_seconds
        self._admission = _WriteAdmission(admission_slots)

    @property
    def admission(self) -> _WriteAdmission:
        """写受理名额（受理段消费面；W2 业务受理接线使用）。"""
        return self._admission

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
    def write_uow(self) -> Iterator[UnitOfWork]:
        """写 UoW 上下文：受理名额→BEGIN IMMEDIATE→名额即释放→写事务。"""
        self._admission.acquire(self._wait_seconds)
        uow = UnitOfWork(self.connect_write())
        try:
            uow.begin_write()  # 取得写许可（单写许可≠名额——名额此处即释放）
            self._admission.release_on_write_permit()
        except BaseException:
            uow.close()
            raise
        try:
            yield uow
        finally:
            uow.close()
