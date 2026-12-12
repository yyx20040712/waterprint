"""municipal F2 版本侧断点机件支撑（§6.2 I 行；不收集 nodeid 的同目录支撑件）。

输入:  _f2_cut 提供的切点结果（计数＋幂等键）、切点侧种子/实发调用方、
       test_storage 同根私有上下文（_settings/_sql——只取夹具，不 import
       其他 test_* 函数、不加 conftest）
输出:  _VERSION_BARRIERS/_CUT_NEEDLES（断点参数与子进程 SQL 针脚）、
       seed_version_cut（父行预置）、fire_version_cut（#6 首发实发）、
       version_counts（独立 SQL 差集面）、version_f2_cut（重开重放全套判据）
       ——供 test_idempotency.test_f2_cut 前五参数与 V 件按需显式导入
"""

# ══════════════════════════════════════════════════════════════════
# 规格：norms VER 生效段「F2 版本侧断点差集」表（设计 §4.3/§6.2 I 行；
# ADR-041 决策 3）。五断点＝#6 首发写段（versions/head/event_clock/events/
# outbox 任一语句已到、COMMIT 前被杀）：重开后全零（最多 CAS 孤儿）、头零
# 推进、原键可执行且只得一套版本/回执/事件。种子 owner=store_meta.root_id
# （子进程唯一获配主体——门序可见性匹配）；数据包=仓内真源（只读）。
# ══════════════════════════════════════════════════════════════════

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
from test_storage import W2_TOKEN, _settings, _sql  # 同根夹具（非 test_* 函数）

from waterprint_server.municipal import create_app

_PKG_SRC = Path(__file__).resolve().parents[3] / "data" / "municipal"
_REPO_DATA = _PKG_SRC.parent  # 仓内真源数据包（只读——重开面的端口装载源）
_AUTH = ("authorization", f"Bearer {W2_TOKEN}")
_JSON = ("content-type", "application/json")
_MIN_BODY = (
    b'{"registry_version":"municipal-structure-1.0","instances":[],"edges":[],'
    b'"boundaries":[],"process_assumptions":{},"method_selections":[]}'
)
_VERSION_BARRIERS = ("after-version", "after-head", "after-seq", "after-event", "after-outbox")
_CUT_PROJECT = "aabbccdd-0011-4222-8333-444455556666"  # 预置父行固定文法样例
_CUT_DESIGN = "bbeeffaa-0011-4222-8333-444455557777"
_CUT_NEEDLES = {
    "after-receipt": "INSERT INTO receipts", "before-commit": "COMMIT",
    "after-version": "INSERT INTO versions", "after-head": "UPDATE aggregates",
    "after-seq": "UPDATE event_clock", "after-event": "INSERT INTO events",
    "after-outbox": "INSERT INTO outbox"}
_CUT_ZERO = dict.fromkeys(("versions", "receipts", "events", "outbox", "heads"), 0)
_CUT_SET = dict.fromkeys(("versions", "receipts", "events", "outbox", "heads"), 1)


def version_counts(db: Path) -> dict[str, int]:
    """版本侧独立 SQL 计数（含头推进数——F2 版本断点差集面）。"""
    with _sql(db) as conn:
        return {
            "versions": conn.execute("SELECT count(*) FROM versions").fetchone()[0],
            "receipts": conn.execute("SELECT count(*) FROM receipts").fetchone()[0],
            "events": conn.execute("SELECT count(*) FROM events").fetchone()[0],
            "outbox": conn.execute("SELECT count(*) FROM outbox").fetchone()[0],
            "heads": conn.execute("SELECT count(*) FROM aggregates WHERE"
                                  " head_version_id IS NOT NULL").fetchone()[0],
        }


def seed_version_cut(db: Path) -> None:
    """预置项目＋ProcessDesign 聚合行（owner=store_meta.root_id——门序可见性匹配）。"""
    conn = sqlite3.connect(db)
    try:
        owner = str(conn.execute("SELECT root_id FROM store_meta").fetchone()[0])
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "INSERT INTO projects (project_id, owner_id, label_zh, created_at, updated_at,"
            " born_ord) VALUES (?, ?, '断点父', '2026-12-12T00:00:00.000000Z',"
            " '2026-12-12T00:00:00.000000Z', 1)", (_CUT_PROJECT, owner))
        conn.execute(
            "INSERT INTO aggregates (aggregate_id, project_id, kind, label_zh, created_at,"
            " updated_at, born_ord, head_version_id, head_revision)"
            " VALUES (?, ?, 'ProcessDesign', '', '2026-12-12T00:00:00.000000Z',"
            " '2026-12-12T00:00:00.000000Z', 2, NULL, NULL)", (_CUT_DESIGN, _CUT_PROJECT))
        conn.execute("UPDATE insert_clock SET generation = generation + 2 WHERE id = 0")
        conn.execute("COMMIT")
    finally:
        conn.close()


def fire_version_cut(port: int, key: str) -> None:
    """父侧实发 #6 首发（无 If-Match；响应丢失即断点面——连接被杀/超时皆可）。"""
    import httpx

    try:
        with httpx.Client(trust_env=False, timeout=10.0) as loopback:
            loopback.post(
                f"http://127.0.0.1:{port}/api/v2/process-designs/{_CUT_DESIGN}/revisions",
                content=_MIN_BODY, headers=[_JSON, ("idempotency-key", key), _AUTH])
    except (httpx.HTTPError, OSError):
        pass


def version_f2_cut(tmp_path: Path, barrier: str, cut: tuple[dict[str, int], str]) -> None:
    """版本侧五断点判据（norms F2 版本侧表——五参数差集一致）。

    重开＝独立新 app＋真实 lifespan（SIGKILL 后锁已释放）；端口装载源=仓内
    真源数据包（只读）。原键可执行且零 Replayed、只得一套版本/回执/事件。
    """
    _ = barrier
    counts, key = cut
    db = tmp_path / "store" / "waterprint.db"
    assert counts == _CUT_ZERO, counts
    settings = _settings(tmp_path, municipal_store_root=tmp_path / "store",
                         municipal_state_dir=tmp_path / "state", api_token=W2_TOKEN,
                         data_dir=_REPO_DATA)
    with TestClient(create_app(settings)) as client:
        again = client.post(f"/api/v2/process-designs/{_CUT_DESIGN}/revisions",
                            content=_MIN_BODY, headers=[_JSON, ("idempotency-key", key), _AUTH])
        assert again.status_code == 200, again.text  # 原键可执行
        assert {name.lower() for name in again.headers}.isdisjoint({"idempotency-replayed"})
        assert version_counts(db) == _CUT_SET
