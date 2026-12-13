"""municipal 事件回放读路径（W4）：授权读页、游标判定与快照页（#28 生效面）。

输入:  ProjectAccess（主体/可见等级——每事务重查，先于披露任何 C/W）、
       StoreConnections（读快照）、municipal_subscription_slot 订阅域异常单源
       （CursorExpired/CursorInvalid/ProjectInvisible 跨包复用不另造）
输出:  ReplayService（cursor_start 游标判定／pull_page 单读事务授权读页）；
       ReplayStart（判定投影）；三域异常再导出登记面
       （WP2-B4 设计 §4–5/§5.1–5.2.1；ADR-036 决策 7/8）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP2-B4 设计 §5.1 输入表/§5.2.1 #28——镜像测试 server/tests/wp2/
# test_event_replay.py；期望真源=norms PROTOCOL 手算对照六/七＋HAND H3 #28 列）
# 【判定】缺省（None）或裸 "0" → a=C（首次/最早保留——同分支承载缺省≡裸 0）；
#   n>W₀ → CursorInvalid（422）；n<C → CursorExpired(oldest=C+1, watermark=W₀)
#   （409）；n=C → a=C（读 (C,W₀]）；C<n≤W₀ → a=n；n=W₀ → 空页。去前导零后
#   先按长度／字典序比可接受水位再转整数——超长数不触发 Python/SQLite 溢出。
# 【读页】单读事务（连接同线程创建、BEGIN 后首个 SELECT 固定快照、用毕关闭——
#   read_uow 语义）：授权→C/W 读→判定→`project_id=? AND seq>? AND seq<=?
#   ORDER BY seq LIMIT ?` 直查 events（不筛 delivered_at——未分发已提交也
#   可见）；逐条 verify_event_row（外列/摘要/严格 JSON/模型/canonical/作用域
#   交叉）；行数上界=公开 limit（声明面单源——内部块预算不截短对外记录）；
#   返 EventEnvelopePage(snapshot_seq=W₀, items)——每页从本页读事务取 W。
# 【投影】授权先于读数（invisible → ProjectInvisible——不泄露 C/W）；完整性
#   故障 StoreIntegrityError 原样传播（读库层封锁——不走请求体 422 面）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from waterprint.contracts.event_envelope import EventEnvelopePage

from waterprint_server.services.municipal_access import Principal, ProjectAccess
from waterprint_server.services.municipal_event_store import (
    EventRow,
    verify_event_row,
)
from waterprint_server.services.municipal_events import committed_watermark
from waterprint_server.services.municipal_runtime import StoreIntegrityError
from waterprint_server.services.municipal_subscription_slot import (
    CursorExpired,
    CursorInvalid,
    ProjectInvisible,
)
from waterprint_server.services.municipal_uow import StoreConnections, UnitOfWork

__all__ = [
    "CursorExpired",
    "CursorInvalid",
    "ProjectInvisible",
    "ReplayService",
    "ReplayStart",
]

_CHECKPOINT_ROW_ID = 0  # 检查点单行固定主键（schema 代号——§3.1）


@dataclass(frozen=True)
class ReplayStart:
    """游标判定投影（a=本页起点上界——读 (a, W₀]；W₀=判定事务水位）。"""

    after_seq: int
    watermark: int


class ReplayService:
    """事件回放读路径（#28 授权读页与游标判定；构造零副作用）。

    与 W3 订阅槽同域异常单源：CursorExpired/CursorInvalid/ProjectInvisible
    由 municipal_subscription_slot 真源承载，本件再导出保持登记面。
    """

    def __init__(self, *, access: ProjectAccess, connections: StoreConnections) -> None:
        self._access = access
        self._connections = connections

    @staticmethod
    def cursor_start(token: str | None, *, watermark: int, archived_through: int) -> ReplayStart:
        """游标判定（H3 #28 列——纯判定无 IO；#27 预检 W5 复用同面）。

        token=None（缺省）与去前导零后的 "0"（裸零，含 "00" 等全零串）同分支
        返回 a=C（首次/最早保留）；其余按去前导零后的长度／字典序与可接受
        水位比较（n>W₀ 即 CursorInvalid），比较通过才转整数（防超长数溢出）；
        n<C 抛 CursorExpired（details 边界在档）。
        """
        if token is None:
            return ReplayStart(after_seq=archived_through, watermark=watermark)
        normalized = token.lstrip("0") or "0"
        if normalized == "0":
            return ReplayStart(after_seq=archived_through, watermark=watermark)
        bound = str(watermark)
        if len(normalized) > len(bound) or (
            len(normalized) == len(bound) and normalized > bound
        ):
            raise CursorInvalid(f"游标 {token} 大于本次水位 {watermark}")
        cursor = int(normalized)  # 长度/字典序比较通过——必不越水位（防溢出）
        if cursor < archived_through:
            raise CursorExpired(
                oldest_available_seq=archived_through + 1, watermark=watermark
            )
        return ReplayStart(after_seq=cursor, watermark=watermark)

    def pull_page(
        self, *, principal: Principal, project_id: str, after_seq: str | None, limit: int
    ) -> EventEnvelopePage:
        """单读事务授权读页（§5.2.1：授权→C/W 读取→游标判定→范围读→页）。"""
        conn = self._connections.connect_read()
        uow = UnitOfWork(conn)
        try:
            uow.begin_read()
            if self._access.level(uow, principal.actor_id, project_id) == "invisible":
                raise ProjectInvisible(project_id)  # 未知与不可见同面（先于任何读数）
            watermark = committed_watermark(uow)
            row = uow.execute(
                "SELECT archived_through FROM event_checkpoint WHERE id = ?",
                (_CHECKPOINT_ROW_ID,),
            ).fetchone()
            if row is None:
                raise StoreIntegrityError("event_checkpoint 种子行缺失——存储完整性故障")
            start = self.cursor_start(
                after_seq, watermark=watermark, archived_through=int(row[0])
            )
            rows = self._read_range(
                conn, project_id=project_id, after_seq=start.after_seq,
                through=start.watermark, limit=limit,
            )
            uow.rollback()
            return EventEnvelopePage(
                snapshot_seq=start.watermark,
                items=tuple(item.envelope for item in rows),
            )
        finally:
            uow.close()

    def _read_range(
        self,
        conn: sqlite3.Connection,
        *,
        project_id: str,
        after_seq: int,
        through: int,
        limit: int,
    ) -> tuple[EventRow, ...]:
        """项目范围读（§5.2.1 精确 SQL——直查 events、不筛 delivered_at）。"""
        seqs = [
            int(item[0])
            for item in conn.execute(
                "SELECT seq FROM events WHERE project_id = ? AND seq > ? AND seq <= ?"
                " ORDER BY seq LIMIT ?",
                (project_id, after_seq, through, limit),
            ).fetchall()
        ]
        return tuple(verify_event_row(conn, seq) for seq in seqs)
