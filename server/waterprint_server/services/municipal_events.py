"""municipal 事件写面：同事务 seq 分配、持久信封、核验信息与 outbox 行。

输入:  打开的写 UnitOfWork（同一实例；只接受写模式活动事务）、L0 事件
       payload 模型/聚合引用/发生时刻、项目 ID
输出:  EventWriter.append -> int（event_clock 单调分配的 seq）；
       committed_watermark(read_tx) -> int；回滚后号可再用、已提交号不复
       用（设计 §3.4；seq=event_clock 单行 UPDATE…RETURNING，不用
       AUTOINCREMENT/预领号/每项目 MAX/时间戳）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §3.4＋WP2-B4 设计 §3.1——镜像测试 server/tests/
# wp2/test_storage.py 与 test_event_migration.py）
# 【append】只接受打开的同一写 UoW；先按 L0 类型备载荷，在该事务
#   UPDATE event_clock SET high=high+1 WHERE id=0 RETURNING high → 以返回
#   值构造 EventEnvelope（模型校验失败即异常，不留半行）→ 信封 canonical
#   JSON 字节插 events(seq, project_id, envelope_bytes) → 同事务插
#   event_evidence(seq, envelope_sha256=L0 hash_evidence_bytes(原 canonical
#   字节), scope_key=写入作用域) → 插 outbox(seq, delivered_at=NULL)。
#   多事件保持调用顺序；首版 base ID=null 由 payload 承载（本批只发 L0
#   三个版本创建 payload——W3/W4 使用）；失败整体回滚，不分号、不合并
#   已分配 seq。
# 【水位】committed_watermark 只读已提交 event_clock.high；项目索引
#   (project_id,seq) 与待发部分索引在 002_versions.sql 建立。
# 【失败】任何一步异常由调用方 rollback——业务/计数器/事件/核验/outbox/
#   回执一并回滚，未提交号天然可再用；已提交号随 event_clock 持久不复用。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from typing import Final

from waterprint.contracts.canonical_json import canonicalize_json, hash_evidence_bytes
from waterprint.contracts.event_envelope import (
    EventAggregate,
    EventEnvelope,
    EventPayload,
    EventType,
)

from waterprint_server.services.municipal_runtime import StoreIntegrityError
from waterprint_server.services.municipal_uow import UnitOfWork

__all__ = ["EventWriter", "committed_watermark"]

# 信封契约版本（L0 events 文档 §3.1 信封行 schema_version="1.0.0"——非工程
# 数值、非产品容量常量）。
_ENVELOPE_SCHEMA_VERSION: Final[str] = "1.0.0"
_CLOCK_ROW_ID: Final[int] = 0  # 单行表固定主键（schema 代号）


class EventWriter:
    """事件写面（append 只接受打开的同一写 UoW；水位接口独立只读）。"""

    def append(  # noqa: PLR0913  # 设计 §3.4 冻结签名（tx/project_id/type/aggregate/payload/occurred_at）
        self,
        uow: UnitOfWork,
        *,
        project_id: str,
        event_type: EventType,
        aggregate: EventAggregate,
        payload: EventPayload,
        occurred_at: str,
    ) -> int:
        """分配 seq、持久信封与 outbox 行（调用方提交前不可见）。"""
        if not uow.is_active or uow.mode != "write":
            raise ValueError("EventWriter.append 只接受打开的同一写 UoW（设计 §3.4）")
        row = uow.execute(
            "UPDATE event_clock SET high = high + 1 WHERE id = ? RETURNING high",
            (_CLOCK_ROW_ID,),
        ).fetchone()
        if row is None:
            raise StoreIntegrityError("event_clock 种子行缺失——存储根异常（设计 §3.2）")
        seq = int(row[0])
        envelope = EventEnvelope(
            seq=seq,
            type=event_type,
            schema_version=_ENVELOPE_SCHEMA_VERSION,
            aggregate=aggregate,
            payload=payload,
            occurred_at=occurred_at,
        )
        envelope_bytes = canonicalize_json(envelope.model_dump(mode="json"))
        uow.execute(
            "INSERT INTO events (seq, project_id, envelope_bytes) VALUES (?, ?, ?)",
            (seq, project_id, envelope_bytes),
        )
        uow.execute(  # W2（设计 §3.1）：同事务核验行——原 canonical 字节 L0 摘要＋写入作用域
            "INSERT INTO event_evidence (seq, envelope_sha256, scope_key) VALUES (?, ?, ?)",
            (seq, hash_evidence_bytes(envelope_bytes), project_id),
        )
        uow.execute("INSERT INTO outbox (seq, delivered_at) VALUES (?, NULL)", (seq,))
        return seq


def committed_watermark(read_tx: UnitOfWork) -> int:
    """读快照内取已提交事件水位（只标已提交事件，不充当成员代次）。"""
    if not read_tx.is_active:
        raise ValueError("committed_watermark 只接受打开的读/写事务内调用")
    row = read_tx.execute(
        "SELECT high FROM event_clock WHERE id = ?", (_CLOCK_ROW_ID,)
    ).fetchone()
    if row is None:
        raise StoreIntegrityError("event_clock 种子行缺失——存储根异常（设计 §3.2）")
    return int(row[0])
