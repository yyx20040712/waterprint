"""municipal 一致业务快照镜像（W1 三 nodeid）：三族真头、并发读边界、各读自身水位。

输入:  真实工厂进程内 TestClient＋独立只读连接（同根惯例显式导入 test_storage.py
       私有上下文与 wp2_case_layout_support／wp2_sql_observers 支撑件——不 import
       其他 test_* 函数、不加 conftest、不重复收集）；三族发布走真实实发包装；
       期望值唯一来源=docs/norms/municipal-events.md WM 生效段手排对照（及
       municipal-storage.md SQL/CAS/PAGE 既有生效段），不从产品常量导出
输出:  断言——test_index_heads（三族头逐 ID 对 SQL＋空父保留＋布局头≠成员 ID＋
       错父头按损坏隔离）、test_snapshot_commit_boundary（两连接在项目/子列表/
       水位读之间精确提交下一版：旧读全旧、新读全新）、test_each_model_watermark
       （#2/5/10、#7/8/12/13/16、创建/重放各用实际包装核 W；text/plain 表示不变）
"""

# ══════════════════════════════════════════════════════════════════
# 规格：norms municipal-events.md WM 生效段（WP2-B4 设计 §3.3；ADR-036
# 决策 1）。三族头按显式版本 ID 填（布局头=布局修订 ID，非 layout_id）；
# 未发布空父保留成员且值 null；错父头（头 ID 与 versions 五项失配）按
# StoreIntegrityError 损坏隔离；聚合读边界保留 FROM aggregates … ORDER BY
# aggregate_id（屏障观测面，兼承接 test_storage.py 既有 trace）。红绿纪律：
# 固定 null（生产缺陷）／错父头／以成员 ID 替代 layout revision／拆事务／
# 把 W 缓存一份复用各取得至少一次红。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sqlite3
import sys
import threading
import uuid
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）

import pytest
from fastapi.testclient import TestClient
from test_storage import W2_TOKEN
from wp2_case_layout_support import (
    JSON,
    ONE_BODY,
    boundary_design_body,
    case_bound_body,
    design_ref_of,
    layout_body,
    open_isolated,
    post_version,
    seed_case,
    seed_design,
    seed_layout,
    seed_project,
)
from wp2_sql_observers import sql_ro

from waterprint_server.services.municipal_projects import ProjectRepository
from waterprint_server.services.municipal_runtime import StoreIntegrityError

_AUTH = [("authorization", f"Bearer {W2_TOKEN}")]


def _heads(client: TestClient, runtime: object) -> dict[str, object]:
    """一项目三族各真发布一版＋一个未发布空父设计（norms WM 手算对照一种子序）。

    返回 ID 对照表（含首发布原 body 字节与幂等键——重放行复用；W 手排=3）。
    """
    pid = seed_project(client)
    design_id = seed_design(client, project_id=pid)
    design_body = boundary_design_body()
    design_key = str(uuid.uuid4())
    made = post_version(client, f"/api/v2/process-designs/{design_id}/revisions",
                        key=design_key, body=design_body)
    assert made.status_code == 200, made.text
    design_etag = str(made.headers["ETag"])  # 该版持久化强 tag（重放行/再发布 If-Match 用）
    design_detail = made.json()
    db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
    with sql_ro(db) as conn:
        signature = str(conn.execute("SELECT signature FROM boundary_catalog").fetchone()[0])
    case_id = seed_case(client, project_id=pid)
    made = post_version(client, f"/api/v2/cases/{case_id}/versions",
                        key=str(uuid.uuid4()), body=case_bound_body(signature))
    assert made.status_code == 200, made.text
    case_version_id = str(made.json()["case_version"]["case_version_id"])
    layout_id = seed_layout(client, project_id=pid)
    made = post_version(client, f"/api/v2/site-layouts/{layout_id}/revisions",
                        key=str(uuid.uuid4()), body=layout_body(design_ref_of(design_detail)))
    assert made.status_code == 200, made.text
    with sql_ro(db) as conn:  # 布局修订 ID 不在发布 ref（三字段正典）——以本族头行取
        head = conn.execute(
            "SELECT head_version_id FROM aggregates WHERE aggregate_id = ?", (layout_id,)
        ).fetchone()
    blank_id = seed_design(client, project_id=pid, label="空父")
    return {"project_id": pid, "db": db, "design_id": design_id, "design_body": design_body,
            "design_key": design_key, "design_revision_id":
            str(design_detail["design_revision"]["design_revision_id"]),
            "design_snapshot_seq": design_detail["snapshot_seq"],
            "design_etag": design_etag, "case_id": case_id,
            "case_version_id": case_version_id, "layout_id": layout_id,
            "layout_revision_id": str(head[0]), "blank_id": blank_id}


def test_index_heads(tmp_path: Path) -> None:
    """三族真发布后 #3 逐 ID 对 SQL（含空父）；错父头按损坏隔离不当空头。"""
    with open_isolated(tmp_path) as (client, runtime):
        ids = _heads(client, runtime)
        pid = str(ids["project_id"])
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        made = client.get(f"/api/v2/projects/{pid}", headers=_AUTH)
        assert made.status_code == 200, made.text
        body = made.json()
        # 独立 SQL 对照（norms WM 手算对照二）：成员集＋头 ID＋五项联接 EXISTS 控制行
        with sql_ro(db) as conn:
            members = conn.execute(
                "SELECT aggregate_id, kind, head_version_id,"
                " EXISTS (SELECT 1 FROM versions v WHERE v.version_id = aggregates.head_version_id"
                " AND v.project_id = aggregates.project_id AND v.kind = aggregates.kind"
                " AND v.aggregate_id = aggregates.aggregate_id"
                " AND v.revision = aggregates.head_revision) FROM aggregates"
                " WHERE project_id = ? ORDER BY kind, aggregate_id", (pid,)).fetchall()
        sql_head = {row[0]: row[2] for row in members}
        assert all(row[3] == 1 for row in members if row[2] is not None)
        assert all(row[3] == 0 for row in members if row[2] is None)
        assert (body["snapshot_seq"], body["project_snapshot_index"]["snapshot_seq"]) == (3, 3)
        index = body["project_snapshot_index"]
        designs = {i["process_design_id"]: i["current_revision_id"] for i in index["process_designs"]}
        cases = {i["case_id"]: i["current_version_id"] for i in index["cases"]}
        layouts = {i["site_layout_id"]: i["current_revision_id"] for i in index["site_layouts"]}
        assert set(designs) | set(cases) | set(layouts) == set(sql_head)  # 空父不丢成员
        assert designs[str(ids["design_id"])] == str(ids["design_revision_id"]) == sql_head[str(ids["design_id"])]
        assert designs[str(ids["blank_id"])] is None and sql_head[str(ids["blank_id"])] is None
        assert cases[str(ids["case_id"])] == str(ids["case_version_id"]) == sql_head[str(ids["case_id"])]
        assert layouts[str(ids["layout_id"])] == str(ids["layout_revision_id"]) == sql_head[str(ids["layout_id"])]
        # 布局头≠成员 ID（norms WM 手算对照二末行）；#16 以索引修订 ID 寻址
        assert ids["layout_revision_id"] != ids["layout_id"]
        assert client.get(f"/api/v2/layout-revisions/{ids['layout_revision_id']}",
                          headers=_AUTH).status_code == 200
        assert client.get(f"/api/v2/layout-revisions/{ids['layout_id']}",
                          headers=_AUTH).status_code == 404
        # 错父头（norms WM 手算对照三）：空父补发布后，把已发布设计的头改指他聚合版本行
        made = post_version(client, f"/api/v2/process-designs/{ids['blank_id']}/revisions",
                            key=str(uuid.uuid4()), body=ONE_BODY)
        assert made.status_code == 200, made.text
        other_version = str(made.json()["design_revision"]["design_revision_id"])
        corrupt = sqlite3.connect(db)
        corrupt.execute("PRAGMA foreign_keys = ON")
        corrupt.execute("UPDATE aggregates SET head_version_id = ? WHERE aggregate_id = ?",
                        (other_version, str(ids["design_id"])))
        corrupt.commit()
        corrupt.close()
        broken = client.get(f"/api/v2/projects/{pid}", headers=_AUTH)
        assert (broken.status_code, broken.json()["code"]) == (500, "internal_error")
        with pytest.raises(StoreIntegrityError), runtime.connections.read_uow() as tx:  # type: ignore[union-attr]
            ProjectRepository().aggregates_by_kind(tx, pid, "ProcessDesign")  # 仓储级同证（不吞不当空头）


def _stage_next_version(
    writer: sqlite3.Connection, pid: str, aggregate_id: str, prior_id: str, kind: str
) -> str:
    """在打开的写事务内登记「下一版」全套行（blob/版本/头推进/水位+1；提交归屏障面）。"""
    next_version = str(uuid.uuid4())
    writer.execute("UPDATE event_clock SET high = high + 1 WHERE id = 0")
    writer.execute("INSERT INTO blob_refs VALUES (?, 4)", ("b" * 64,))
    writer.execute(
        "INSERT INTO versions (version_id, project_id, kind, aggregate_id, revision,"
        " prior_id, blob_digest, byte_length, edit_digest, domain_hash, token, actor_id,"
        " created_at, winning_request_id) VALUES (?, ?, ?, ?, 2, ?, ?, 4,"
        " 'e' * 64, 'd' * 64, ?, 'boundary-test', '2026-12-13T00:00:00.000000Z', ?)",
        (next_version, pid, kind, aggregate_id, prior_id, "b" * 64, "c" * 32, next_version),
    )
    writer.execute(
        "UPDATE aggregates SET head_version_id = ?, head_revision = 2,"
        " updated_at = '2026-12-13T00:00:00.000000Z' WHERE aggregate_id = ?",
        (next_version, aggregate_id),
    )
    return next_version


def _assert_sql_head_and_clock(db: Path, aggregate_id: str, next_version: str) -> None:
    """独立 SQL 对照恰等（norms 手算：头推进与水位独立核，不经生产判定）。"""
    with sql_ro(db) as conn:
        head = conn.execute(
            "SELECT head_version_id, head_revision FROM aggregates WHERE aggregate_id = ?",
            (aggregate_id,)).fetchone()
        assert head == (next_version, 2)
        assert int(conn.execute("SELECT high FROM event_clock WHERE id = 0").fetchone()[0]) == 4


def _watermark_gate(
    original_connect: Callable[..., sqlite3.Connection], barrier: threading.Event,
    gate: threading.Event,
) -> Callable[..., sqlite3.Connection]:
    """追踪连接：#3 的水位读处扣住读者，待测试提交完毕放行（屏障面）。

    扣住点之前可见性检查已固定同读事务快照——同事务旧读全旧；拆事务者
    （成员读换事务）的第二事务段在放行后才开启，必然见到已提交头（判红面）。
    """

    def traced(*args: object, **kwargs: object) -> sqlite3.Connection:
        conn = original_connect(*args, **kwargs)  # type: ignore[arg-type]
        latched: list[bool] = []

        def watch(sql: str) -> None:
            if not latched and "SELECT high FROM event_clock" in sql:
                latched.append(True)
                barrier.set()
                gate.wait(timeout=30.0)  # 扣住读者；测试提交「下一版」后放行

        conn.set_trace_callback(watch)
        return conn

    return traced


def test_snapshot_commit_boundary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """两连接在项目/子列表/水位读之间精确提交下一版：旧读全旧、新读全新。"""
    with open_isolated(tmp_path) as (client, runtime):
        ids = _heads(client, runtime)
        pid, case_id = str(ids["project_id"]), str(ids["case_id"])
        first_case_version = str(ids["case_version_id"])
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        barrier, gate, done = threading.Event(), threading.Event(), threading.Event()
        captured: dict[str, object] = {}
        original_connect = sqlite3.connect
        writer = original_connect(db)
        writer.execute("PRAGMA foreign_keys = ON")
        writer.execute("BEGIN IMMEDIATE")  # 未提交「下一版」（另一连接独立写入面）
        next_version = _stage_next_version(writer, pid, case_id, first_case_version, "Case")

        def issue() -> None:
            # 无 lifespan 二次进入（runtime 已开）；独立 portal 线程实发 #3。
            reader = TestClient(client.app)
            captured["response"] = reader.get(
                f"/api/v2/projects/{pid}", headers={"Authorization": f"Bearer {W2_TOKEN}"}
            )
            done.set()

        monkeypatch.setattr(sqlite3, "connect",
                            _watermark_gate(original_connect, barrier, gate))
        worker = threading.Thread(target=issue)
        worker.start()
        assert barrier.wait(timeout=30.0), "屏障未到达（#3 未落在水位读）"
        writer.execute("COMMIT")  # 水位读之后、成员读之前精确提交下一版（案例族头推进＋水位+1）
        writer.close()
        gate.set()  # 提交完毕才放行（拆事务者第二事务段必然见新——norms 对照四判红面）
        worker.join(timeout=30.0)
        monkeypatch.undo()
        stale = captured["response"].json()  # type: ignore[union-attr]
        # 旧读全旧（norms WM 手算对照四）：同一读快照内项目行/三族子列表/水位全旧
        assert stale["snapshot_seq"] == 3  # 种子序旧 W（norms 手算对照一）
        stale_cases = {i["case_id"]: i["current_version_id"]
                       for i in stale["project_snapshot_index"]["cases"]}
        assert stale_cases[case_id] == first_case_version  # 放行前提交的案例族头旧读不见
        stale_designs = {i["process_design_id"]: i["current_revision_id"]
                         for i in stale["project_snapshot_index"]["process_designs"]}
        assert stale_designs[str(ids["design_id"])] == ids["design_revision_id"]
        assert stale_designs[str(ids["blank_id"])] is None  # 空父旧读仍 null
        fresh = client.get(f"/api/v2/projects/{pid}", headers=_AUTH).json()
        assert fresh["snapshot_seq"] == 4  # 新读才见提交（水位+1）
        assert {i["case_id"]: i["current_version_id"]
                for i in fresh["project_snapshot_index"]["cases"]}[case_id] == next_version
        _assert_sql_head_and_clock(db, case_id, next_version)


def _two_representations(client: TestClient, db: Path, base: str, identity: str) -> None:
    """详情两表示核 W 面（norms WM：JSON snapshot_seq=3；text 正文=显式 ID＋SQL tag，不变）。"""
    detail = client.get(base, headers=_AUTH)
    assert detail.status_code == 200 and detail.json()["snapshot_seq"] == 3
    assert "etag" not in {name.lower() for name in detail.headers}  # JSON 无编辑 ETag
    text = client.get(base, headers=[*_AUTH, ("accept", "text/plain")])
    assert text.status_code == 200 and text.headers["content-type"].startswith("text/plain")
    assert text.content == identity.encode("ascii")  # 表示不变：正文=显式 ID，无水位
    with sql_ro(db) as conn:
        row = conn.execute("SELECT token FROM versions WHERE version_id = ?", (identity,)).fetchone()
    assert text.headers["ETag"] == str(row[0])  # 该版持久化强 tag（独立 SQL 对照）


def test_each_model_watermark(tmp_path: Path) -> None:
    """#2/5/10、#7/8/12/13/16、创建/重放各用实际包装核 W；text/plain 表示不变。"""
    with open_isolated(tmp_path) as (client, runtime):
        ids = _heads(client, runtime)
        pid = str(ids["project_id"])
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]

        def clock() -> int:  # 独立 SELECT 水位（期望面不经生产判定——norms WM）
            with sql_ro(db) as conn:
                return int(conn.execute("SELECT high FROM event_clock WHERE id = 0").fetchone()[0])

        assert client.get("/api/v2/projects", headers=_AUTH).json()["snapshot_seq"] == clock() == 3
        designs_page = client.get(f"/api/v2/projects/{pid}/process-designs", headers=_AUTH).json()
        assert designs_page["snapshot_seq"] == 3  # 成员边界≠水位（head_revision 数字不冒充 ID）
        assert {i["design_id"]: i["head_revision"] for i in designs_page["items"]} == {
            str(ids["design_id"]): 1, str(ids["blank_id"]): None}
        cases_page = client.get(f"/api/v2/projects/{pid}/cases", headers=_AUTH).json()
        assert cases_page["snapshot_seq"] == clock() == 3
        # #7 两表示＋#8 content（norms WM 手算对照五；详情体指认所寻址版本）
        revision_id = str(ids["design_revision_id"])
        _two_representations(client, db, f"/api/v2/design-revisions/{revision_id}", revision_id)
        assert client.get(f"/api/v2/design-revisions/{revision_id}",
                          headers=_AUTH).json()["design_revision"]["design_revision_id"] == revision_id
        assert client.get(f"/api/v2/design-revisions/{revision_id}/content",
                          headers=_AUTH).json()["snapshot_seq"] == 3
        case_version_id = str(ids["case_version_id"])
        assert client.get(f"/api/v2/case-versions/{case_version_id}",
                          headers=_AUTH).json()["snapshot_seq"] == 3
        assert client.get(f"/api/v2/case-versions/{case_version_id}/content",
                          headers=_AUTH).json()["snapshot_seq"] == 3
        layout_revision_id = str(ids["layout_revision_id"])
        _two_representations(client, db, f"/api/v2/layout-revisions/{layout_revision_id}",
                             layout_revision_id)  # 同款表示不变
        # 创建：#6 再发布（自事件计入同写事务）→4；#4 建空父（零事件）→不变
        # （已有头再发布按 ADR-041 判定表携 If-Match 当前基线 token——首发布 ETag）
        second = post_version(client, f"/api/v2/process-designs/{ids['design_id']}/revisions",
                              key=str(uuid.uuid4()), body=ONE_BODY,
                              if_match=str(ids["design_etag"]))
        assert second.status_code == 200 and second.json()["snapshot_seq"] == clock() == 4
        created = client.post(
            f"/api/v2/projects/{pid}/process-designs", content='{"label_zh":"空壳"}'.encode(),
            headers=[JSON, ("idempotency-key", str(uuid.uuid4())), *_AUTH],
        )
        assert created.status_code == 200 and created.json()["snapshot_seq"] == clock() == 4
        # 重放（norms WM 重放行）：首发布同键同体重发→原回执水位＋Replayed；零新事件
        replay = post_version(client, f"/api/v2/process-designs/{ids['design_id']}/revisions",
                              key=str(ids["design_key"]), body=ids["design_body"])
        assert replay.status_code == 200 and replay.headers["Idempotency-Replayed"] == "true"
        assert replay.json()["snapshot_seq"] == ids["design_snapshot_seq"] == 1  # 原水位不改写
        assert clock() == 4
        # 缓存 W 复用即红：复读必须见推进后的水位（norms WM 手算对照五末行）
        assert client.get("/api/v2/projects", headers=_AUTH).json()["snapshot_seq"] == 4
        assert client.get(f"/api/v2/design-revisions/{revision_id}",
                          headers=_AUTH).json()["snapshot_seq"] == 4
