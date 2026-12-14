"""municipal 事件仓储（W2）：已提交信封核验、热表范围读、迁移补摘要与边界核对。

输入:  读连接或迁移事务内连接（静态函数只接受调用方连接——迁移期不反向
       装配 runtime、不 import 消费层）；StoreConnections（EventRepository
       只读快照面）；L0 canonical_json 与 EventEnvelope
输出:  verify_event_row(conn, seq) -> EventRow（外列/摘要/严格 JSON/模型/
       重新 canonical 字节全等/作用域交叉核；任一不符 StoreIntegrityError
       封锁）；seed_event_evidence(conn) -> int（v2 全局 1..W 逐条验后一次
       性补 event_evidence 并种检查点 D=真实连续 ACK 末号——迁移专用）；
       EventRepository（bounds/project_range/verify_open_state）与
       EventRow/EventBounds（冻结投影）。WP2-B4 设计 §3.1/§3.2.3
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP2-B4 设计 §3.1——镜像测试 server/tests/wp2/test_event_migration.py）
# 【边界】C=archived_through、D=delivered_through、W=event_clock.high（已提
#   交水位，只读时钟单行——绝不从热表重建）；0 ≤ C ≤ D ≤ W；热表三方
#  （events/outbox/event_evidence）键集恰为 (C,W]，(C,D] 已确认、(D,W]
#   待发。rotation_id/write_hold 只是维护尝试与准入阻断标记。
# 【核验】读时逐条：外列 seq/scope 交叉、L0 hash_evidence_bytes 摘要、严格
#   JSON（parse_json_strict）、EventEnvelope.model_validate_json、重新
#   canonical 字节全等、载荷 project_id 与作用域一致（无项目字段载荷只许
#   '@system' 内部作用域）。同 seq 异内容＝完整性故障；解码/校验失败转
#   StoreIntegrityError 封锁——不走请求体 CanonicalizationError 的 422，
#   不把存储错误归因于客户端。对账读不用 INNER JOIN 掩盖缺项。
# 【迁移数据步】seed_event_evidence 在迁移事务内执行：v2 应是全局 1..W，
#   断号/半表/ACK 非连续前缀＝拒升（StoreFormatError）；逐条验信封后
#   一次性 INSERT 摘要，并把检查点种为 C=0、tip=NULL、D=ACK 连续末号
#  （B3 正常为 0——不伪发）。
# 【开根核对】verify_open_state：检查点单行、三边界关系、热区三表双向缺项
#  ／多项（count+min+max 闭式核——整数主键下与连续等价）、ACK 前缀、逐条
#   交叉摘要、段链回溯（tip 至首段；首段 first_seq=1、previous_id 空）。
#   供迁移器就绪面对已发布 v3 库调用；不装配 runtime。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Final

from pydantic import ValidationError
from waterprint.contracts.canonical_json import (
    CanonicalizationError,
    canonicalize_json,
    hash_evidence_bytes,
    parse_json_strict,
)
from waterprint.contracts.event_envelope import EventEnvelope

from waterprint_server.services.municipal_runtime import StoreFormatError, StoreIntegrityError
from waterprint_server.services.municipal_uow import StoreConnections

__all__ = ["EventBounds", "EventRepository", "EventRow", "seed_event_evidence", "verify_event_row"]

_CLOCK_ROW_ID: Final[int] = 0  # 单行表固定主键（schema 代号）
_INTERNAL_SCOPE: Final[str] = "@system"  # 非项目载荷唯一允许作用域（§3.1）


@dataclass(frozen=True)
class EventRow:
    """一条已提交事件的核验投影（信封模型与原 canonical 字节并存）。"""

    seq: int
    project_id: str
    envelope: EventEnvelope
    envelope_bytes: bytes
    envelope_sha256: str
    scope_key: str


@dataclass(frozen=True)
class EventBounds:
    """三边界读数（C/D/W 与维护标记；关系核验见 _read_bounds）。"""

    archived_through: int
    delivered_through: int
    watermark: int
    tip_id: str | None
    rotation_id: str | None
    write_hold: str | None


def _stored_integer(value: object, label: str) -> int:
    """SQLite INTEGER 物理值；拒 TEXT/REAL/bool，绝不 int 强转。"""
    if type(value) is not int:
        raise StoreIntegrityError(f"{label} 物理类型不是 INTEGER——存储完整性故障")
    return value


def _format_integer(value: object, label: str) -> int:
    """迁移账本/旧库序号的同类严格核型，但拒升统一走 StoreFormatError。"""
    if type(value) is not int:
        raise StoreFormatError(f"{label} 物理类型不是 INTEGER——拒升/拒启")
    return value


def _stored_text(value: object, label: str) -> str:
    if type(value) is not str:
        raise StoreIntegrityError(f"{label} 物理类型不是 TEXT——存储完整性故障")
    return value


def _verify_envelope(envelope_bytes: bytes, *, seq: int, project_id: str) -> EventEnvelope:
    """信封共享核（严格解码/模型校验/重新 canonical 字节全等/作用域交叉）。"""
    try:
        parse_json_strict(envelope_bytes)
        envelope = EventEnvelope.model_validate_json(envelope_bytes)
    except (CanonicalizationError, ValidationError, ValueError) as exc:
        raise StoreIntegrityError(
            f"已提交信封 {seq} 严格解码/模型校验失败——封锁（设计 §3.1）：{type(exc).__name__}"
        ) from exc
    if envelope.seq != seq:
        raise StoreIntegrityError(f"信封 seq {envelope.seq} 与行 {seq} 不符——完整性故障")
    if canonicalize_json(envelope.model_dump(mode="json")) != envelope_bytes:
        raise StoreIntegrityError(f"已提交信封 {seq} 非 canonical 字节——完整性故障（设计 §3.1）")
    payload_project = getattr(envelope.payload, "project_id", None)
    if payload_project is None:
        if project_id != _INTERNAL_SCOPE:
            raise StoreIntegrityError(f"信封 {seq} 载荷无项目字段而作用域非 {_INTERNAL_SCOPE}——拒")
    elif payload_project != project_id:
        raise StoreIntegrityError(f"信封 {seq} 载荷 project_id 与作用域不一致——拒")
    return envelope


def _assemble_row(
    *, seq: int, project_id: str, envelope_bytes: bytes, digest: str, scope_key: str
) -> EventRow:
    """行核验组装（严格物理类型→摘要→信封→投影；外列交叉与共享核收口）。"""
    seq = _stored_integer(seq, f"事件 {seq} seq")
    project_id = _stored_text(project_id, f"事件 {seq} project_id")
    digest = _stored_text(digest, f"事件 {seq} envelope_sha256")
    scope_key = _stored_text(scope_key, f"事件 {seq} scope_key")
    if type(envelope_bytes) is not bytes:
        raise StoreIntegrityError(f"事件 {seq} envelope_bytes 物理类型不是 BLOB——完整性故障")
    if scope_key != project_id:
        raise StoreIntegrityError(f"事件 {seq} 核验作用域与热表 project_id 不一致——完整性故障")
    if hash_evidence_bytes(envelope_bytes) != digest:
        raise StoreIntegrityError(f"事件 {seq} 摘要与原字节不符（同 seq 异内容）——完整性故障")
    envelope = _verify_envelope(envelope_bytes, seq=seq, project_id=project_id)
    return EventRow(
        seq=seq, project_id=project_id, envelope=envelope,
        envelope_bytes=envelope_bytes, envelope_sha256=digest, scope_key=scope_key,
    )


def verify_event_row(conn: sqlite3.Connection, seq: int) -> EventRow:
    """单条已提交事件全量核验（热表行＋核验行；缺项即封锁）。"""
    row = conn.execute(
        "SELECT project_id, envelope_bytes FROM events WHERE seq = ?", (seq,)
    ).fetchone()
    if row is None:
        raise StoreIntegrityError(f"事件 {seq} 在热表缺行——存储完整性故障（设计 §3.1）")
    evidence = conn.execute(
        "SELECT envelope_sha256, scope_key FROM event_evidence WHERE seq = ?", (seq,)
    ).fetchone()
    if evidence is None:
        raise StoreIntegrityError(f"事件 {seq} 缺核验行——存储完整性故障（设计 §3.1）")
    return _assemble_row(
        seq=seq, project_id=row[0], envelope_bytes=row[1],
        digest=evidence[0], scope_key=evidence[1],
    )


def _verify_v2_watermark(conn: sqlite3.Connection, event_count: int) -> int:
    """在迁移事务内核对原时钟，不能用实存行数重建已提交水位。"""
    clock = conn.execute(
        "SELECT high FROM event_clock WHERE id = ?", (_CLOCK_ROW_ID,),
    ).fetchone()
    if clock is None:
        raise StoreFormatError("v2 event_clock 缺少水位行——拒升")
    watermark = _format_integer(clock[0], "v2 event_clock.high")
    if event_count != watermark:
        raise StoreFormatError("v2 事件条数与已提交水位不符——拒升")
    return watermark


def seed_event_evidence(conn: sqlite3.Connection) -> int:
    """v2→v3 数据步（同一迁移事务内）：逐条验后一次性补摘要并种检查点。

    v2 不变量核对（任一不符＝拒升，整步回滚——设计 §3.2.3）：events 恰为
    全局连续 1..W；每事件恰一 outbox 行；既有 ACK（delivered_at 非空）只
    允许连续前缀；无 v3 段索引混入。返回补摘要行数（=W）。
    """
    if _format_integer(
        conn.execute("SELECT count(*) FROM event_segments").fetchone()[0], "v2 event_segments.count"
    ) != 0:
        raise StoreFormatError("v2 混入 v3 段索引——拒升（设计 §3.2.3）")
    if _format_integer(
        conn.execute("SELECT count(*) FROM event_evidence").fetchone()[0], "v2 event_evidence.count"
    ) != 0:
        raise StoreFormatError("核验表已非空（非升级原态）——拒升（设计 §3.2.3）")
    rows = conn.execute(
        "SELECT seq, project_id, envelope_bytes FROM events ORDER BY seq"
    ).fetchall()
    watermark = _verify_v2_watermark(conn, len(rows))
    for offset, row in enumerate(rows, start=1):
        if _format_integer(row[0], "v2 events.seq") != offset:
            raise StoreFormatError(
                f"v2 事件号非全局连续 1..{watermark}（{row[0]} 处断裂）——拒升"
            )
    outbox_rows = conn.execute("SELECT seq, delivered_at FROM outbox ORDER BY seq").fetchall()
    if [_format_integer(item[0], "v2 outbox.seq") for item in outbox_rows] != list(
        range(1, watermark + 1)
    ):
        raise StoreFormatError("v2 事件与 outbox 非一一对应——拒升（设计 §3.2.3）")
    ack_tail = 0
    seen_pending = False
    for row_seq, delivered_at in outbox_rows:
        if delivered_at is None:
            seen_pending = True
        elif seen_pending:
            raise StoreFormatError("既有 ACK 非连续前缀——拒升（设计 §3.2.3）")
        else:
            ack_tail = _format_integer(row_seq, "v2 outbox.seq")
    prepared: list[tuple[int, str, str]] = []
    for row in rows:
        seq = _format_integer(row[0], "v2 events.seq")
        project_id = row[1]
        blob = row[2]
        if type(project_id) is not str or type(blob) is not bytes:
            raise StoreFormatError(f"v2 事件 {seq} project_id/envelope_bytes 物理类型不符——拒升")
        _verify_envelope(blob, seq=seq, project_id=project_id)
        prepared.append((seq, hash_evidence_bytes(blob), project_id))
    if prepared:
        conn.executemany(
            "INSERT INTO event_evidence (seq, envelope_sha256, scope_key) VALUES (?, ?, ?)",
            prepared,
        )
    conn.execute(
        "UPDATE event_checkpoint SET delivered_through = ? WHERE id = ?",
        (ack_tail, _CLOCK_ROW_ID),
    )
    return watermark


def _read_bounds(conn: sqlite3.Connection) -> EventBounds:
    """检查点单行＋时钟水位（0≤C≤D≤W 关系核验；对账读不经 INNER JOIN）。"""
    checkpoint = conn.execute(
        "SELECT archived_through, delivered_through, tip_id, rotation_id, write_hold"
        " FROM event_checkpoint WHERE id = ?",
        (_CLOCK_ROW_ID,),
    ).fetchall()
    if len(checkpoint) != 1:
        raise StoreIntegrityError("event_checkpoint 单行守卫失守——存储完整性故障（设计 §3.1）")
    clock = conn.execute(
        "SELECT high FROM event_clock WHERE id = ?", (_CLOCK_ROW_ID,)
    ).fetchall()
    if len(clock) != 1:
        raise StoreIntegrityError("event_clock 种子行缺失——存储完整性故障（设计 §3.1）")
    raw_archived, raw_delivered, tip, rotation, hold = checkpoint[0]
    archived = _stored_integer(raw_archived, "event_checkpoint.archived_through")
    delivered = _stored_integer(raw_delivered, "event_checkpoint.delivered_through")
    watermark = _stored_integer(clock[0][0], "event_clock.high")
    if not (0 <= archived <= delivered <= watermark):
        raise StoreIntegrityError(f"三边界关系破坏（C={archived} D={delivered} W={watermark}）")
    return EventBounds(
        archived_through=archived, delivered_through=delivered, watermark=watermark,
        tip_id=None if tip is None else _stored_text(tip, "tip_id"),
        rotation_id=None if rotation is None else _stored_text(rotation, "rotation_id"),
        write_hold=None if hold is None else _stored_text(hold, "write_hold"),
    )


def _verify_hot_keyset(conn: sqlite3.Connection, bounds: EventBounds) -> None:
    """热区三表键集恰为 (C,W]（双向缺项/多项闭式核——整数主键下与连续等价）。"""
    expected = bounds.watermark - bounds.archived_through
    if expected == 0:
        for table in ("events", "outbox", "event_evidence"):
            count = _stored_integer(
                conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0], f"{table}.count"
            )
            if count != 0:
                raise StoreIntegrityError(f"热区应空而 {table} 有 {count} 行——完整性故障")
        return
    for table in ("events", "outbox", "event_evidence"):
        row = conn.execute(f"SELECT count(*), min(seq), max(seq) FROM {table}").fetchone()
        count = _stored_integer(row[0], f"{table}.count")
        low = _stored_integer(row[1], f"{table}.min(seq)")
        high = _stored_integer(row[2], f"{table}.max(seq)")
        if count != expected or low != bounds.archived_through + 1 or high != bounds.watermark:
            raise StoreIntegrityError(
                f"{table} 热区键集非恰 (C,W]（count={count} min={low} max={high}）——完整性故障"
            )


def _verify_segment_chain(conn: sqlite3.Connection, bounds: EventBounds) -> None:
    """段链回溯（tip 至首段；区间数量与首末、链式连续——§3.1 开根核对）。"""
    count = _stored_integer(
        conn.execute("SELECT count(*) FROM event_segments").fetchone()[0], "event_segments.count"
    )
    if bounds.archived_through == 0:
        if count != 0:
            raise StoreIntegrityError("C=0 而段索引非空——完整性故障（设计 §3.1）")
        return
    if bounds.tip_id is None:
        raise StoreIntegrityError("C>0 而 tip_id 缺失——完整性故障（设计 §3.1）")
    if count <= 0:
        raise StoreIntegrityError("C>0 而段索引为空——完整性故障（设计 §3.1）")
    current: str | None = bounds.tip_id
    expected_last = bounds.archived_through
    visited = 0
    while current is not None:
        row = conn.execute(
            "SELECT segment_id, first_seq, last_seq, previous_id FROM event_segments"
            " WHERE segment_id = ?",
            (current,),
        ).fetchone()
        if row is None:
            raise StoreIntegrityError(f"段链断裂：tip 链上 {current} 缺行——完整性故障")
        raw_id, raw_first, raw_last, previous_id = row
        segment_id = _stored_text(raw_id, "event_segments.segment_id")
        first_seq = _stored_integer(raw_first, f"段 {segment_id}.first_seq")
        last_seq = _stored_integer(raw_last, f"段 {segment_id}.last_seq")
        if last_seq != expected_last:
            raise StoreIntegrityError(
                f"段链不连续：{segment_id} 末号 {last_seq} ≠ 期望 {expected_last}——完整性故障"
            )
        expected_last = first_seq - 1
        visited += 1
        current = None if previous_id is None else _stored_text(previous_id, "previous_id")
    if expected_last != 0:
        raise StoreIntegrityError("段链未覆盖至 1 号——完整性故障（设计 §3.1）")
    if visited != count:
        raise StoreIntegrityError("段索引存在链外行——完整性故障（设计 §3.1）")


class EventRepository:
    """热表范围读与边界读（只读短快照——每调用一连接，不持长读事务）。"""

    def __init__(self, connections: StoreConnections) -> None:
        self._connections = connections

    def bounds(self) -> EventBounds:
        """读三边界并核关系（开根全量核对另见 verify_open_state）。"""
        conn = self._connections.connect_read()
        try:
            conn.execute("BEGIN")
            result = _read_bounds(conn)
            conn.execute("ROLLBACK")
            return result
        finally:
            conn.close()

    def project_range(
        self, project_id: str, *, after_seq: int, through: int, limit: int
    ) -> tuple[EventRow, ...]:
        """授权项目范围读（显式 ORDER BY seq、行数上界；逐条核验）。"""
        conn = self._connections.connect_read()
        try:
            conn.execute("BEGIN")
            seqs = [
                _stored_integer(row[0], "events.seq")
                for row in conn.execute(
                    "SELECT seq FROM events WHERE project_id = ? AND seq > ? AND seq <= ?"
                    " ORDER BY seq LIMIT ?",
                    (project_id, after_seq, through, limit),
                ).fetchall()
            ]
            rows: list[EventRow] = []
            for seq in seqs:
                event = conn.execute(
                    "SELECT project_id, envelope_bytes FROM events WHERE seq = ?", (seq,)
                ).fetchone()
                evidence = conn.execute(
                    "SELECT envelope_sha256, scope_key FROM event_evidence WHERE seq = ?",
                    (seq,),
                ).fetchone()
                if event is None or evidence is None:  # 同快照仍缺项＝表间不一致
                    raise StoreIntegrityError(f"事件 {seq} 热表/核验行缺项——完整性故障")
                rows.append(_assemble_row(
                    seq=seq, project_id=event[0], envelope_bytes=event[1],
                    digest=evidence[0], scope_key=evidence[1],
                ))
            conn.execute("ROLLBACK")
            return tuple(rows)
        finally:
            conn.close()

    @staticmethod
    def verify_open_state(conn: sqlite3.Connection) -> EventBounds:
        """v3 开根全量核对（迁移器就绪面调用；任一不符即完整性故障）。"""
        bounds = _read_bounds(conn)
        _verify_hot_keyset(conn, bounds)
        pending = _stored_integer(
            conn.execute("SELECT count(*) FROM outbox WHERE delivered_at IS NULL").fetchone()[0],
            "outbox.pending_count",
        )
        if pending != bounds.watermark - bounds.delivered_through:
            raise StoreIntegrityError("outbox 待发数与 (D,W] 不符——完整性故障（设计 §3.1）")
        misplaced = conn.execute(
            "SELECT seq FROM outbox WHERE (seq <= ? AND delivered_at IS NULL)"
            " OR (seq > ? AND delivered_at IS NOT NULL) ORDER BY seq LIMIT 1",
            (bounds.delivered_through, bounds.delivered_through),
        ).fetchone()
        if misplaced is not None:
            raise StoreIntegrityError(
                f"outbox ACK 在事件 {_stored_integer(misplaced[0], 'outbox.seq')} 处偏离精确 (C,D]"
                "——完整性故障"
            )
        for (seq,) in conn.execute("SELECT seq FROM events ORDER BY seq"):
            verify_event_row(conn, _stored_integer(seq, "events.seq"))
        _verify_segment_chain(conn, bounds)
        return bounds
