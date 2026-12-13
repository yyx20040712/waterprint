"""W3 事件投递测试支撑（不收集 nodeid 的同目录支撑件）。

输入:  test_storage 同根私有上下文（_settings——只取夹具，不 import 其他
       test_* 函数、不加 conftest）、仓内数据包真源（隔离拷贝可换字节）
输出:  真工厂（open_live＝投递器真实运行；open_paused＝受控暂停投递器——
       暂停屏障只在测试上下文、按该测试自己的运行根设置，观察到已进入等
       待、finally 回收——WP2-B4 设计 §8.1）、独立回环与写面事件助手
       （append_event 显式提交/回滚＝回滚重号面）、独立 SQL 观察助手
       （事件域边界/outbox/events 行）、破坏助手（同号异内容＋独立重算
       摘要/作用域篡改）、有界条件等待（wait_until——谓词驱动非猜时序）
"""

# ══════════════════════════════════════════════════════════════════
# 规格：docs/norms/municipal-events.md DISPATCH 生效段（手算对照一～五）。
# 期望值=独立 SELECT/独立 hashlib/独立 sha256（不调 server 产品判定、不从
# 产品常量导出——UUID/时间戳只检文法与关系）；暂停屏障经
# runtime.pump.hold/release/wait_entered（§8.1：观察到已进入等待才放行
# 测试体，finally 必回收，故障/取消不泄漏到其他测试）。
# ══════════════════════════════════════════════════════════════════

import contextlib
import hashlib
import re
import shutil
import sqlite3
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

from fastapi.testclient import TestClient
from test_storage import W2_TOKEN, _settings  # 同根夹具（非 test_* 函数）
from waterprint.contracts.canonical_json import canonicalize_json
from waterprint.contracts.event_envelope import (
    EventAggregate,
    EventEnvelope,
    EventPayload,
    EventType,
)
from waterprint.contracts.event_payloads_domain import DesignRevisionCreated
from waterprint.contracts.event_payloads_system import ReconciliationReport
from wp2_sql_observers import sql_ro

from waterprint_server.municipal import create_app
from waterprint_server.services.municipal_events import EventWriter

_PKG_SRC = Path(__file__).resolve().parents[3] / "data" / "municipal"
_OCCURRED_AT = "2026-12-13T00:00:00.000000Z"  # 固定手排时刻（对照一/二/三）
_DELIVERED_AT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$")
_HOLD_TIMEOUT_S = 30.0


def settings_of(tmp_path: Path, *, name: str = "main", token: str = W2_TOKEN) -> object:
    """隔离面 Settings（数据面替身＝仓内真源假设文件拷贝；根/状态私有）。"""
    return _settings(tmp_path, municipal_store_root=tmp_path / f"{name}-store",
                     municipal_state_dir=tmp_path / f"{name}-state", api_token=token)


def _copy_package(tmp_path: Path) -> None:
    """隔离数据包（真源拷贝——open_isolated 同款；设计族发布所需）。"""
    package = tmp_path / "pkg" / "municipal"
    package.mkdir(parents=True, exist_ok=True)
    for item in _PKG_SRC.iterdir():
        shutil.copy2(item, package / item.name)


def _open_app(tmp_path: Path, *, name: str, token: str) -> object:
    return create_app(settings_of(tmp_path, name=name, token=token))  # type: ignore[arg-type]


@contextlib.contextmanager
def open_live(
    tmp_path: Path, *, name: str = "main", token: str = W2_TOKEN, package: bool = False
) -> Iterator[tuple[TestClient, object]]:
    """真实 lifespan app（投递器真实运行——无暂停；独立回环真发面）。"""
    if package:
        _copy_package(tmp_path)
    app = _open_app(tmp_path, name=name, token=token)
    with TestClient(app) as client:
        yield client, app.state.municipal_runtime


@contextlib.contextmanager
def open_paused(
    tmp_path: Path, *, name: str = "main", token: str = W2_TOKEN, package: bool = False
) -> Iterator[tuple[TestClient, object]]:
    """真实 lifespan app＋受控暂停投递器（§8.1：hold→观察到已进入等待→
    yield→回收）。

    回收路径＝with 退出的 lifespan 停机段：pump.aclose 先发终止信号并
    release_all 放行屏障（停机信号与放行同窗——投递器醒来只见停机，
    不取新批，无「放行后、停机前」的扫描窗口）；屏障对象随本根投递器
    实例消亡，故障/取消不泄漏到其他测试。测试体内显式放行走 release_gate。
    """
    if package:
        _copy_package(tmp_path)
    app = _open_app(tmp_path, name=name, token=token)
    with TestClient(app) as client:
        runtime = app.state.municipal_runtime
        pump = pump_of(runtime)
        pump.hold("scan")
        wait_gate_entered(runtime, "scan")
        yield client, runtime


# ── 投递器/订阅器取用（波前红相位显式点名缺席面）────────────────────
def pump_of(runtime: object) -> object:
    pump = getattr(runtime, "pump", None)
    assert pump is not None, "W3 投递器未装配（波前态）——runtime.pump 缺席（设计 §4.1 接缝）"
    return pump


def hub_of(runtime: object) -> object:
    hub = getattr(runtime, "hub", None)
    assert hub is not None, "W3 订阅器未装配（波前态）——runtime.hub 缺席（设计 §4.2 接缝）"
    return hub


def pump_failure(runtime: object) -> BaseException | None:
    """投递器在档故障（隔离/完整性/程序错误——生命周期监督观察面）。"""
    failure: BaseException | None = pump_of(runtime).failure  # type: ignore[attr-defined]
    return failure


def pump_stopped(runtime: object) -> bool:
    """投递任务已收敛退出。"""
    stopped: bool = pump_of(runtime).stopped  # type: ignore[attr-defined]
    return stopped


def hold_gate(runtime: object, checkpoint: str) -> None:
    """暂停屏障置位（scan=首扫前／ack=分发后确认前——测试上下文）。"""
    pump_of(runtime).hold(checkpoint)  # type: ignore[attr-defined]


def wait_gate_entered(runtime: object, checkpoint: str, timeout: float = _HOLD_TIMEOUT_S) -> None:
    """观察到投递器已进入该屏障等待（§8.1——不以 sleep 猜时序）。"""
    pump_of(runtime).wait_entered(checkpoint, timeout)  # type: ignore[attr-defined]


def release_gate(runtime: object, checkpoint: str) -> None:
    """屏障放行（幂等；open_paused 的 finally 与本助手共用同一出口）。"""
    pump_of(runtime).release(checkpoint)  # type: ignore[attr-defined]


# ── 事件写面（回滚重号/跨项目交错/系统作用域——对照一～三构造面）────
def append_event(  # noqa: PLR0913  # 设计 §3.4 冻结签名（tx/project_id/type/aggregate/payload 面）
    runtime: object,
    *,
    project_id: str,
    event_type: EventType,
    aggregate: EventAggregate,
    payload: EventPayload,
    commit: bool = True,
) -> int:
    """单事件写事务（真 EventWriter；commit=False=分配后回滚——未提交号可再用）。"""
    with runtime.connections.write_uow() as uow:  # type: ignore[attr-defined]
        seq = EventWriter().append(
            uow, project_id=project_id, event_type=event_type,
            aggregate=aggregate, payload=payload, occurred_at=_OCCURRED_AT,
        )
        uow.commit() if commit else uow.rollback()
    return seq


def append_design(runtime: object, project_id: str, *, commit: bool = True) -> int:
    """设计创建事件（固定文法样例载荷；逐事件新 UUID——合法 L0 构造）。"""
    payload = DesignRevisionCreated(
        project_id=project_id, process_design_id=project_id,
        design_revision_id=str(uuid.uuid4()), revision=1, base_revision_id=None,
        process_hash="0" * 64, actor_id="w3-dispatch-test", request_id=project_id,
    )
    return append_event(
        runtime, project_id=project_id, event_type=EventType.DESIGN_REVISION_CREATED,
        aggregate=EventAggregate(type="DesignRevision", id=project_id),
        payload=payload, commit=commit,
    )


def append_system_report(runtime: object, *, commit: bool = True) -> int:
    """reconciliation_report（@system 内部作用域；载荷无项目字段）。"""
    report_id = str(uuid.uuid4())
    payload = ReconciliationReport(
        report_id=report_id, service_instance_id="w3-dispatch-test",
        restart_kind="graceful", scanned_counts={}, reclassified_runs=(),
        interrupted_ai_turns=(), orphan_actions=(), details_ref=None,
    )
    return append_event(
        runtime, project_id="@system", event_type=EventType.RECONCILIATION_REPORT,
        aggregate=EventAggregate(type="ReconciliationReport", id=report_id),
        payload=payload, commit=commit,
    )


# ── 独立 SQL 观察（期望面不经生产判定）──────────────────────────────
def delivered_through(db: Path) -> int:
    """检查点 D（独立 SELECT）。"""
    with sql_ro(db) as conn:
        return int(conn.execute(
            "SELECT delivered_through FROM event_checkpoint WHERE id = 0").fetchone()[0])


def watermark(db: Path) -> int:
    """已提交水位 W（独立 SELECT event_clock——绝不从热表重建）。"""
    with sql_ro(db) as conn:
        return int(conn.execute("SELECT high FROM event_clock WHERE id = 0").fetchone()[0])


def outbox_rows(db: Path) -> list[tuple[int, str | None]]:
    """outbox 全行 (seq, delivered_at)——确认痕迹与待发面（行不删除）。"""
    with sql_ro(db) as conn:
        return [(int(row[0]), None if row[1] is None else str(row[1])) for row in
                conn.execute("SELECT seq, delivered_at FROM outbox ORDER BY seq").fetchall()]


def event_rows(db: Path) -> list[tuple[int, bytes]]:
    """events 全行 (seq, 原始信封字节)——digest 独立 hashlib 的对照源。"""
    with sql_ro(db) as conn:
        return [(int(row[0]), bytes(row[1])) for row in
                conn.execute("SELECT seq, envelope_bytes FROM events ORDER BY seq").fetchall()]


# ── 破坏助手（完整性故障构造——独立 hashlib 重算，不经产品判定）────
def tamper_event_content(db: Path, seq: int) -> str:
    """同号异内容：改写为合法异体信封＋同步重算核验摘要；返回新摘要。"""
    with sql_ro(db) as conn:
        original = bytes(conn.execute(
            "SELECT envelope_bytes FROM events WHERE seq = ?", (seq,)).fetchone()[0])
    envelope = EventEnvelope.model_validate_json(original)
    mutated = EventEnvelope(
        seq=envelope.seq, type=envelope.type, schema_version=envelope.schema_version,
        aggregate=envelope.aggregate,
        payload=envelope.payload.model_copy(update={"actor_id": "tampered-same-seq"}),
        occurred_at=envelope.occurred_at,
    )
    body = canonicalize_json(mutated.model_dump(mode="json"))
    digest = hashlib.sha256(body).hexdigest()  # 独立复算（对照 norms 手算面）
    conn = sqlite3.connect(db)
    try:
        conn.execute("UPDATE events SET envelope_bytes = ? WHERE seq = ?", (body, seq))
        conn.execute("UPDATE event_evidence SET envelope_sha256 = ? WHERE seq = ?", (digest, seq))
        conn.commit()
    finally:
        conn.close()
    return digest


def tamper_event_scope(db: Path, seq: int, scope: str) -> None:
    """作用域篡改：核验行 scope_key 改写为他项目（热表 project_id 不动）。"""
    conn = sqlite3.connect(db)
    try:
        conn.execute("UPDATE event_evidence SET scope_key = ? WHERE seq = ?", (scope, seq))
        conn.commit()
    finally:
        conn.close()


# ── 有界条件等待（谓词驱动轮询——非 sleep 猜时序）───────────────────
def wait_until(
    predicate: Callable[[], bool], *, timeout: float = 30.0, message: str = "条件未在时限内成立"
) -> None:
    """轮询谓词至成立或时限（独立观察面：SQL/投递器状态）。"""
    deadline = time.monotonic() + timeout
    while True:
        if predicate():
            return
        if time.monotonic() > deadline:
            raise AssertionError(f"{message}（时限 {timeout}s）")
        time.sleep(0.02)


def is_delivered_at(text: str | None) -> bool:
    """ACK 时间戳文法（服务端 UTC——对照一）。"""
    return text is not None and _DELIVERED_AT.match(text) is not None
