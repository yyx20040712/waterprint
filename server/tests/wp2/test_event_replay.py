"""municipal 事件回放实发（W4 #28＋W5 #27）：生效入口与 H3 矩阵双列。

输入:  wp2_event_support 真工厂（open_live＝投递器真实运行；open_paused＝受控
       暂停于首扫前——D=0 未分发可见面）＋写面事件助手＋独立 SQL 观察＋SSE
       帧独立解析（W5 迁入）；wp2_case_layout_support 真实授权创建/发布机件
       （锚=回环真 HTTP）
输出:  断言——期望唯一登记处=docs/norms/municipal-events.md PROTOCOL 生效段
       （手算对照六/七＋HAND H3 双列）＋W5 起分册 municipal-events-stream.md
       （PROTOCOL-S/对照八/九——#27 帧面/交错/恢复；独立 SELECT/独立 hashlib/
       独立帧解析，不调生产判定）；W5 锚=test_get_event_stream（运行清单锚）＋
       test_replay_live_interleavings／test_cross_project_and_system／
       test_pull_event_log_cursor_matrix #27 列／test_snapshot_resync
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sqlite3
import sys
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）

import httpx
import pytest
import wp2_case_layout_support as layout
import wp2_event_support as support
import wp2_stream_faces as faces
import wp2_stream_support as streams
from fastapi.testclient import TestClient
from waterprint.contracts.event_envelope import EventEnvelope, EventEnvelopePage
from wp2_sql_observers import sql_ro

from waterprint_server.municipal import create_app
from waterprint_server.services.municipal_replay import (
    CursorExpired,
    CursorInvalid,
    ProjectInvisible,
    ReplayService,
)
from waterprint_server.settings import Settings

# 手排镜像（norms 对照七）：#28 范围查询骨架（字面值归一后逐字符全等）。
_MIRROR_RANGE_SQL = (
    "SELECT seq FROM events WHERE project_id = ? AND seq > ? AND seq <= ?"
    " ORDER BY seq LIMIT ?"
)
_AUTH = support.AUTH
_EVENT_BASE = "/api/v2/projects/{project_id}/event-log"


def _skeleton(sql: str) -> str:
    """SQL 骨架（字面值归一为 ?）——实际语句与 norms 镜像的结构比对。"""
    return re.sub(r"'[^']*'", "?", re.sub(r"\b\d+\b", "?", sql))


# W4 私有实发件按职责迁 wp2_event_support（W5 起两件共用）；本件保持原调用形。
_pull = support.pull
_pull_page = support.pull_page
_seqs = support.page_seqs
_publish_design = support.publish_design


def _assert_range_plan(client: TestClient, project_id: str, db: Path,
                       monkeypatch: pytest.MonkeyPatch) -> None:
    """EXPLAIN：实发捕获范围 SQL——骨架=norms 镜像；计划走 (project_id, seq)
    索引 SEARCH、无 TEMP B-TREE 排序、无全表 SCAN（对照七）。"""
    captured: list[str] = []
    original_connect = sqlite3.connect

    def traced(*args: object, **kwargs: object) -> sqlite3.Connection:
        conn = original_connect(*args, **kwargs)  # type: ignore[arg-type]
        conn.set_trace_callback(lambda sql: captured.append(sql)
                                if "FROM events WHERE project_id" in sql
                                and "ORDER BY seq" in sql else None)
        return conn

    monkeypatch.setattr(sqlite3, "connect", traced)
    traced_page = _pull_page(client, project_id, after_seq="1", limit="2")
    monkeypatch.undo()
    assert (traced_page.status_code, _seqs(traced_page)) == (200, [2, 3])
    assert captured, "未捕获 #28 范围查询 SQL（实发面未触发）"
    assert _skeleton(captured[-1]) == _skeleton(_MIRROR_RANGE_SQL)
    with sql_ro(db) as conn:
        plan = conn.execute("EXPLAIN QUERY PLAN " + captured[-1]).fetchall()
    detail = [row[3] for row in plan]
    assert any("SEARCH" in row and "events_project_seq" in row for row in detail), detail
    assert not any("TEMP B-TREE" in row for row in detail)
    assert not any(row.startswith("SCAN events") for row in detail)


def test_pull_event_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """运行清单锚（回环真 HTTP）：实际授权创建＋发布→页对拍/边界 limit/空页/
    并发页/EXPLAIN 与无签名游标副作用（norms 对照七）。"""
    streams.check_pull_loopback(tmp_path)
    with support.open_live(tmp_path, package=True) as (client, runtime):
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        # 真实授权创建＋发布：#1 建项目（零事件）→#4 建空父（零事件）→#6 发布
        # （各 1 事件）——手算 W=2，独立 SELECT event_clock 核（不从响应导出）。
        pid = layout.seed_project(client, label="回放锚")
        _publish_design(client, pid)
        _publish_design(client, pid)
        assert support.watermark(db) == 2
        stored = support.event_rows(db)
        assert [seq for seq, _body in stored] == [1, 2]
        # 缺省页＝首次最早保留起：页形恰 {snapshot_seq, items}（无 next/offset/
        # 签名游标副作用）；页对拍 EventEnvelopePage 与独立 SQL 信封逐条全等。
        default = _pull_page(client, pid)
        assert default.status_code == 200, default.text
        assert set(default.json()) == {"snapshot_seq", "items"}
        assert (default.json()["snapshot_seq"], _seqs(default)) == (2, [1, 2])
        expected = EventEnvelopePage(
            snapshot_seq=2,
            items=tuple(EventEnvelope.model_validate_json(bytes(body)) for _seq, body in stored),
        )
        response_page = EventEnvelopePage(
            snapshot_seq=default.json()["snapshot_seq"],
            items=tuple(EventEnvelope.model_validate(item) for item in default.json()["items"]),
        )
        assert response_page == expected
        # 独立 hashlib：信封 canonical 字节摘要与核验行恰等（重复 seq 必同内容面）。
        with sql_ro(db) as conn:
            evidence = dict(conn.execute(
                "SELECT seq, envelope_sha256 FROM event_evidence ORDER BY seq").fetchall())
        assert evidence == {seq: hashlib.sha256(bytes(body)).hexdigest()
                            for seq, body in stored}
        # 边界 limit：1／1000 受理；前导零同法（0001≡1）；越界归入参负例节点。
        one = _pull_page(client, pid, limit="1")
        assert (one.status_code, _seqs(one), one.json()["snapshot_seq"]) == (200, [1], 2)
        assert _pull_page(client, pid, limit="1000").json() == default.json()
        assert _pull_page(client, pid, limit="0001").json() == one.json()
        # 空页＝本快照下无剩余可见项（n=W₀ 不是 404）。
        empty = _pull_page(client, pid, after_seq="2")
        assert (empty.status_code, empty.json()["items"], empty.json()["snapshot_seq"]) == (
            200, [], 2)
        # 并发页：独立页允许 W 增加——发第三事件后按页尾 seq 续页（不跳水位）。
        _publish_design(client, pid)
        assert support.watermark(db) == 3
        grown = _pull_page(client, pid, after_seq="2")
        assert (grown.json()["snapshot_seq"], _seqs(grown)) == (3, [3])
        _assert_range_plan(client, pid, db, monkeypatch)


def test_pull_event_log_inputs(tmp_path: Path) -> None:
    """#28 入参负例矩阵（对照七）：游标文法/解码恰一次/重复不后值覆盖/limit 边界。"""
    with support.open_live(tmp_path, package=True) as (client, runtime):
        pid = layout.seed_project(client, label="入参面")
        assert support.append_design(runtime, pid) == 1  # type: ignore[attr-defined]
        base = _pull_page(client, pid).json()
        # 游标文法负例：空/缺等号/负/符号/浮点/指数/乱码/全角/坏 UTF-8/解码恰
        # 一次（%2532→"%32" 非数字）/超长数（防溢出——不转整数）→ 422 invalid。
        for raw in ("after_seq=", "after_seq", "after_seq=-1", "after_seq=+1",
                    "after_seq=1.5", "after_seq=1e3", "after_seq=abc", "after_seq=１",
                    "after_seq=%FF", "after_seq=%2532", "after_seq=" + "9" * 400,
                    "after_seq=" + "9" * 4400):
            made = _pull(client, pid, raw)
            assert (made.status_code, made.json()["code"]) == (422, "event_cursor_invalid"), raw
            assert made.json()["retryable"] is False
        # 解码恰一次：%31→"1"（同 after_seq=1 空页快照——解码值实际生效）；
        # %32→"2">W₀=1 → 422 invalid（解码后的值按判定面参与比较，非字面透传）。
        decoded = _pull(client, pid, "after_seq=%31")
        assert decoded.status_code == 200
        assert decoded.json() == _pull_page(client, pid, after_seq="1").json()
        deep = _pull(client, pid, "after_seq=%32")
        assert (deep.status_code, deep.json()["code"]) == (422, "event_cursor_invalid")
        # 重复查询不后值覆盖：同值亦歧义；解码后同名（after%5Fseq）并入识别。
        for raw in ("after_seq=0&after_seq=1", "after_seq=1&after_seq=1",
                    "after%5Fseq=1&after_seq=0"):
            made = _pull(client, pid, raw)
            assert (made.status_code, made.json()["code"]) == (422, "validation_failed"), raw
        # limit 严格 1..1000（缺省 100）：零/越上界/空/非数字/超长→422 validation_failed。
        for raw in ("limit=0", "limit=1001", "limit=", "limit=abc",
                    "limit=" + "9" * 400, "limit=" + "9" * 4400):
            made = _pull(client, pid, raw)
            assert (made.status_code, made.json()["code"]) == (422, "validation_failed"), raw
        for limit in ("1", "1000", "0001"):
            made = _pull_page(client, pid, limit=limit)
            assert made.status_code == 200, limit
        assert _pull_page(client, pid, limit="0001").json()["items"] == base["items"]
        # 未声明参数不赋予含义：cursor/foo 与缺省页恰同（无第二位置语义）。
        assert _pull(client, pid, "cursor=5&foo=bar").json() == base
        # 携带合法凭据＋query token：token 无认证效果、亦无副作用（仍 200 同页）。
        assert _pull(client, pid, "token=probe-token").json() == base


def test_pull_event_log_permissions(tmp_path: Path) -> None:
    """#28 权限负例（对照七）：401 先于披露/未知与不可见同 404/query token 无认证效果。"""
    with support.open_live(tmp_path, package=True) as (client, runtime):
        pid = layout.seed_project(client, label="权限面")
        assert support.append_design(runtime, pid) == 1  # type: ignore[attr-defined]
        url = _EVENT_BASE.format(project_id=pid)
        bare = client.get(url)
        assert (bare.status_code, bare.json()["code"]) == (401, "authentication_required")
        bad = client.get(url, headers=[("authorization", "Bearer not-the-token-0123456789")])
        assert (bad.status_code, bad.json()["code"]) == (401, "authentication_required")
        tokened = client.get(url + "?token=whatever")  # query token 无认证效果
        assert (tokened.status_code, tokened.json()["code"]) == (401, "authentication_required")
        for made in (bare, bad, tokened):
            assert "snapshot_seq" not in made.text and "oldest_available_seq" not in made.text
        # 未知 UUIDv4 项目 → 404 resource_not_found（未知与不可见同面；不泄边界）。
        missing = _pull(client, str(uuid.uuid4()))
        assert (missing.status_code, missing.json()["code"],
                missing.json()["details"]) == (404, "resource_not_found", {"field": "project_id"})
        assert "snapshot_seq" not in missing.text and "items" not in missing.text
        # 对照：同主体已知项目 200（负例面不掩成功面）。
        ok = _pull_page(client, pid)
        assert (ok.status_code, _seqs(ok)) == (200, [1])


def _matrix_http_layer(client: TestClient, runtime: object, db: Path) -> tuple[str, str]:
    """HTTP 层（暂停根 D=0；H1 同构样本 (1:A, 2:B, 3:A)）——返回 (A, B) 项目 ID。"""
    pid_a = layout.seed_project(client, label="游标甲")
    pid_b = layout.seed_project(client, label="游标乙")
    # H1 同构样本：写面提交全局 (1:A, 2:B, 3:A)；暂停根 D=0（未分发可见面）。
    assert support.append_design(runtime, pid_a) == 1  # type: ignore[attr-defined]
    assert support.append_design(runtime, pid_b) == 2  # type: ignore[attr-defined]
    assert support.append_design(runtime, pid_a) == 3  # type: ignore[attr-defined]
    assert (support.watermark(db), support.delivered_through(db)) == (3, 0)
    assert all(stamp is None for _seq, stamp in support.outbox_rows(db))
    # A 缺省页 [1,3]（项目过滤跳号）；裸 0 与缺省恰同页（H3 行）。
    default = _pull_page(client, pid_a)
    assert (default.status_code, default.json()["snapshot_seq"], _seqs(default)) == (
        200, 3, [1, 3])
    assert _pull_page(client, pid_a, after_seq="0").json() == default.json()
    # 按页尾 seq 续（不以水位 3 跳页）；limit=1 续页尾项 3 必在页内
    # （页上界=本快照 W——窗口算术 through=after+limit 者跳号即红）。
    assert _pull_page(client, pid_a, after_seq="1").json() == {
        "snapshot_seq": 3, "items": default.json()["items"][1:]}
    assert _seqs(_pull_page(client, pid_a, after_seq="1", limit="1")) == [3]
    # n=W₀ 空页不是 404；n>W₀ 422。
    empty_w = _pull_page(client, pid_a, after_seq="3")
    assert (empty_w.status_code, empty_w.json()["items"],
            empty_w.json()["snapshot_seq"]) == (200, [], 3)
    invalid = _pull_page(client, pid_a, after_seq="4")
    assert (invalid.status_code, invalid.json()["code"]) == (422, "event_cursor_invalid")
    # 项目最大号≠W：B 最大号 2、W=3——after_seq=2/3 均空页 snapshot_seq=3
    # （把项目最大号当 W 者对 B after_seq=3 误 422 即红）。
    for after in ("2", "3"):
        page_b = _pull_page(client, pid_b, after_seq=after)
        assert (page_b.status_code, page_b.json()["items"],
                page_b.json()["snapshot_seq"]) == (200, [], 3), after
    # 未分发已提交可见（delivered_at 误筛者空页即红）；W 误取 D=0 者对此误 422。
    pending = _pull_page(client, pid_a, after_seq="2")
    assert (pending.status_code, _seqs(pending), pending.json()["snapshot_seq"]) == (
        200, [3], 3)
    # 页与独立 SQL 对拍：A 页恰为该项目持久信封（独立 SELECT，不调生产判定）。
    rows_a = [bytes(body) for seq, body in support.event_rows(db) if seq in (1, 3)]
    assert [EventEnvelope.model_validate_json(item) for item in rows_a] == [
        EventEnvelope.model_validate(item) for item in default.json()["items"]]
    return pid_a, pid_b


def test_pull_event_log_cursor_matrix(tmp_path: Path) -> None:
    """H3 双列：HTTP 层（暂停根 D=0＋活动根）＋判定/映射层（C=3,W=8 手算）。

    期望真源＝对照六/七（#28 列）＋分册对照八（#27 列——帧/头/双游标/等 live）。
    """
    with support.open_paused(tmp_path, package=True) as (client, runtime):
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        pid_a, pid_b = _matrix_http_layer(client, runtime, db)
    faces.stream_matrix_paused(tmp_path, pid_a, pid_b)
    faces.stream_matrix_live(tmp_path)
    _matrix_judgment_and_mapping()
def _matrix_judgment_and_mapping() -> None:
    """判定层（H3 C=3, W=8——纯判定直调，不经 DB、不直接改 C）＋映射层（三域
    异常 handler 在册、直调信封逐字段；HTTP 级 409 面归 W6 真实封存链）。"""
    start = ReplayService.cursor_start(None, watermark=8, archived_through=3)
    assert (start.after_seq, start.watermark) == (3, 8)
    assert ReplayService.cursor_start("0", watermark=8, archived_through=3) == start
    assert ReplayService.cursor_start("3", watermark=8, archived_through=3).after_seq == 3
    assert ReplayService.cursor_start("8", watermark=8, archived_through=3).after_seq == 8
    assert ReplayService.cursor_start("08", watermark=8, archived_through=3).after_seq == 8
    assert ReplayService.cursor_start("007", watermark=8, archived_through=3).after_seq == 7
    assert ReplayService.cursor_start(
        "00", watermark=8, archived_through=3
    ) == ReplayService.cursor_start(None, watermark=8, archived_through=3)
    with pytest.raises(CursorInvalid):
        ReplayService.cursor_start("9", watermark=8, archived_through=3)
    with pytest.raises(CursorInvalid):
        ReplayService.cursor_start("9" * 400, watermark=8, archived_through=3)
    with pytest.raises(CursorInvalid):
        ReplayService.cursor_start("9" * 4400, watermark=8, archived_through=3)
    with pytest.raises(CursorExpired) as expired:
        ReplayService.cursor_start("2", watermark=8, archived_through=3)
    assert (expired.value.oldest_available_seq, expired.value.watermark) == (4, 8)
    # ── 映射层：三域异常 handler 在册；直调信封逐字段（HTTP 级 409 面归 W6）。
    app = create_app(Settings(host="127.0.0.1", api_token=""))
    assert {CursorExpired, CursorInvalid, ProjectInvisible} <= set(app.exception_handlers)
    response = asyncio.run(app.exception_handlers[CursorExpired](None, expired.value))  # type: ignore[arg-type]
    assert response.status_code == 409
    body = json.loads(response.body)
    assert (body["code"], body["details"], body["retryable"]) == (
        "event_cursor_expired",
        {"oldest_available_seq": 4, "watermark": 8, "resync_required": True},
        False,
    )
    invalid_response = asyncio.run(
        app.exception_handlers[CursorInvalid](None, CursorInvalid("越界")))  # type: ignore[arg-type]
    assert (invalid_response.status_code,
            json.loads(invalid_response.body)["code"]) == (422, "event_cursor_invalid")
    invisible_response = asyncio.run(
        app.exception_handlers[ProjectInvisible](None, ProjectInvisible("p")))  # type: ignore[arg-type]
    assert (invisible_response.status_code,
            json.loads(invisible_response.body)["code"]) == (404, "resource_not_found")


def test_h3_three_state_cursor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """H3 #27 三态合并与同次 C/W 定位纯判定（C>0 HTTP 归 W6）。"""
    faces.h3_three_state_face(tmp_path, monkeypatch)


@pytest.mark.parametrize(
    "face",
    [faces.terminated_locate_face, faces.terminated_replay_face, faces.terminated_preflight_face],
    ids=["locate", "replay", "preflight"],
)
def test_terminated_waiter_does_not_revive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    face: Callable[[Path, pytest.MonkeyPatch], None],
) -> None:
    """定位/补发/预检等待期间终止均保持释放，名额恰释放一次。"""
    face(tmp_path, monkeypatch)

# ══ W5 #27 真帧（分册对照八/九——运行清单锚与 §7.2 W5 行锚）══════════

def test_get_event_stream(tmp_path: Path) -> None:
    """运行清单锚（真实回环 HTTP——对照八）：头三件、三字段帧、实时性、断开重连。"""
    entry = support.LiveEntry(tmp_path, name="anchor")
    base_url = entry.start()
    try:
        with httpx.Client(base_url=base_url, timeout=30.0) as http:
            pid = layout.seed_project(http, label="流锚")
            support.publish_design(http, pid)
            support.publish_design(http, pid)  # W=2（真实授权发布）
            rows = support.entry_event_rows(entry, pid)
            # 头三件实发锁定＋首帧连接打开即可读（真 TCP 增量——不靠 EOF 缓冲）。
            with http.stream("GET", f"{base_url}{support.entry_stream(pid, 'after_seq=0')}",
                             headers=[support.AUTH]) as response:
                assert response.status_code == 200
                assert response.headers["content-type"] == "text/event-stream; charset=utf-8"
                assert response.headers["cache-control"] == "no-cache"
                assert response.headers["x-accel-buffering"] == "no"
                reader = streams.FrameReader(response)
                for fields, seq in zip(reader.read_count(2), (1, 2), strict=True):
                    streams.assert_event_frame(fields, seq=seq, envelope_bytes=rows[seq])
            # 断开后重连：after_seq=0 重放同帧（重复必同内容——位点位点面）。
            with http.stream("GET", f"{base_url}{support.entry_stream(pid, 'after_seq=0')}",
                             headers=[support.AUTH]) as response:
                assert response.status_code == 200
                reader = streams.FrameReader(response)
                for fields, seq in zip(reader.read_count(2), (1, 2), strict=True):
                    streams.assert_event_frame(fields, seq=seq, envelope_bytes=rows[seq])
    finally:
        rc, out, err = entry.close()
    # uvicorn 0.52 惯形：SIGTERM 优雅停机完成后重发捕获信号——进程以信号态
    # 退出（-15）；「完整停机」由 stderr 的 Application shutdown complete 证。
    assert rc in (0, -15) and "Application shutdown complete" in err, (rc, out, err)


def test_replay_live_interleavings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """交错矩阵（对照九）：迟到不重放、A 只增 8、「先读 W」跨事务水位错位屏障。"""
    monkeypatch.setattr("fastapi.routing._PING_INTERVAL", 0.2)
    with support.open_live(tmp_path, package=True) as (client, runtime):
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        pid_a = layout.seed_project(client, label="交错甲")
        pid_b = layout.seed_project(client, label="交错乙")
        faces.commit_h1_sample(runtime, pid_a, pid_b)
    app = create_app(support.settings_of(tmp_path, name="main"))

    async def live_face() -> None:
        async with app.router.lifespan_context(app):  # 真实 lifespan（同循环投递器）
            live_runtime = app.state.municipal_runtime
            stream = streams.AsgiStream(app, pid_a)  # 无游标＝仅 live
            await stream.start()
            await stream.wait_started()
            # 无游标登记早于 W₀=6 → 放行投递：6 即使迟到也不发（≤W₀ 去重——零帧）。
            # 放行投递（异步等待——阻塞轮询会饿死同循环投递器）。
            await streams.await_condition(lambda: support.delivered_through(db) == 6)
            # 随后 7:B、8:A → A 通道恰增 8（首帧即 8——7 无目标、1..6 去重）。
            assert support.append_design(live_runtime, pid_b) == 7  # type: ignore[attr-defined]
            assert support.append_design(live_runtime, pid_a) == 8  # type: ignore[attr-defined]
            grown = dict(support.event_rows(db))
            # 首业务帧恰 8（7 无目标、1..6 去重；ping 不推进位点、可先于业务帧）。
            streams.assert_event_frame(
                await streams.next_business_frame(stream), seq=8, envelope_bytes=grown[8])
            # 恰一帧面：连读三帧全为注释（无 7 的滞后帧、无 8 重复）。
            tail = [(await stream.read())[0][0] for _ in range(3)]
            assert tail == ["comment", "comment", "comment"], tail
            await stream.cancel()
            # 断开注销（异步等待——同循环面）。
            await streams.await_condition(
                lambda: live_runtime.hub.active_subscriptions() == 0, timeout=10.0)  # type: ignore[attr-defined]

    asyncio.run(live_face())
    faces.watermark_barrier_face(tmp_path, monkeypatch)


def test_cross_project_and_system(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """分流与隔离（对照九）：双通道逐帧对拍 SQL；系统报告不入通道/错误体/日志。"""
    with support.open_live(tmp_path, package=True) as (client, runtime):
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        pid_a = layout.seed_project(client, label="分流甲")
        pid_b = layout.seed_project(client, label="分流乙")
        report_id = faces.commit_h1_sample(runtime, pid_a, pid_b, marker_report=True)
        assert report_id is not None  # 4 号报告含两项目标记（scanned_counts 双键）
        rows = dict(support.event_rows(db))
    app = create_app(support.settings_of(tmp_path, name="main"))

    async def scenario() -> None:
        channel_runtime = app.state.municipal_runtime
        channel_runtime.open()  # 无 lifespan＝补发面（确定性；不经分发）
        try:
            received: dict[str, bytes] = {}
            for label, pid, want in (("甲", pid_a, (1, 3, 6)), ("乙", pid_b, (2, 5))):
                stream = streams.AsgiStream(app, pid, "after_seq=0")
                await stream.start()
                await stream.wait_started()
                frames = [await stream.read() for _ in range(len(want))]
                await stream.cancel()
                received[label] = b"".join(dict(fields)["data"].encode() for fields in frames)
                for fields, seq in zip(frames, want, strict=True):
                    streams.assert_event_frame(fields, seq=seq, envelope_bytes=rows[seq])
            # 通道隔离：甲无报告正文/乙正文；乙无报告正文/甲正文（报告含双标记）。
            for channel, other in (("甲", pid_b), ("乙", pid_a)):
                assert report_id.encode() not in received[channel]
                assert b"w5-cross-check" not in received[channel]
                assert other.encode() not in received[channel]
            # 错误体不泄露：无凭据 401 体不含报告正文或任一项目正文。
            status, body = await streams.asgi_get(
                app, f"/api/v2/projects/{pid_a}/events", bearer=False)
            assert status == 401
            for marker in (report_id, pid_a, pid_b, "w5-cross-check"):
                assert marker.encode() not in body
        finally:
            channel_runtime.close()

    asyncio.run(scenario())
    assert not any(marker in record.getMessage()
                   for record in caplog.records
                   for marker in (report_id, pid_b, "w5-cross-check"))


def test_snapshot_resync(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """快照恢复（对照九）：#3 读 S=8 → 交错 9/10/11 → [9,11] 恰一次；重连必同内容。"""
    monkeypatch.setattr("fastapi.routing._PING_INTERVAL", 0.2)
    with support.open_live(tmp_path, package=True) as (client, runtime):
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        pid_a = layout.seed_project(client, label="恢复甲")
        pid_b = layout.seed_project(client, label="恢复乙")
        faces.commit_h1_sample(runtime, pid_a, pid_b)
        assert support.append_design(runtime, pid_b) == 7  # type: ignore[attr-defined]
        assert support.append_design(runtime, pid_a) == 8  # type: ignore[attr-defined]
        rows = dict(support.event_rows(db))
        # #3 读出 S=8（业务快照头——真实读面）→ 重新登记前提交 9:A（读后提交面）。
        snapshot = client.get(f"/api/v2/projects/{pid_a}", headers=[support.AUTH])
        assert snapshot.status_code == 200 and snapshot.json()["snapshot_seq"] == 8
        assert support.append_design(runtime, pid_a) == 9  # type: ignore[attr-defined]
    app = create_app(support.settings_of(tmp_path, name="main"))

    async def scenario() -> None:
        async with app.router.lifespan_context(app):  # 真实 lifespan（同循环投递器）
            resync_runtime = app.state.municipal_runtime
            loop = asyncio.get_running_loop()  # barrier 回调线程→回环投递（对照九）

            def barrier_first() -> None:
                support.append_design(resync_runtime, pid_b)  # 定位首 SELECT 前：10:B

            def barrier_second() -> None:
                # 取水位后（W₀=10）：另一业务读 S=10（各模型独立位点），再提交 11:A。
                future = asyncio.run_coroutine_threadsafe(
                    streams.asgi_get(app, f"/api/v2/projects/{pid_a}"), loop)
                status, body = future.result(15.0)
                assert status == 200
                assert json.loads(body)["snapshot_seq"] == 10  # 不代本流位点、不跳 9
                support.append_design(resync_runtime, pid_a)

            fired = faces.arm_locate_barriers(monkeypatch, [
                ("SELECT owner_id FROM projects", barrier_first),
                ("SELECT high FROM event_clock", barrier_second),
            ])
            await faces.resync_stream_face(app, db, rows, pid_a, fired)

    asyncio.run(scenario())
