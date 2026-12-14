"""municipal F5 进程切点常驻镜像（WP2-B4 W7）。

输入:  wp2_event_cuts（自有子进程真服务、IPC 屏障与强停、现场与 WAL 取证）、
       wp2_cut_evidence（现场采集与对拍核对）、wp2_archive_support 独立备份与真实重开、
       wp2_case_layout_support 真实命令
输出:  分发四位置、归档段各文件边界、检查点提交两侧共 30 切点的断言：强停前保全 WAL
       现场，重开两次核对业务头、原键回执、D/W/C、冷热无交无洞、跨项目隔离、未决写
       阻断、公开补发与过期恢复。
"""

# 期望唯一来源：docs/norms/municipal-events-archive.md「中断位置与重开判据」（中断位置与
# 可接受的持久结果对照表）、「F5 双项目手排对照」及「故障边界对照」中未承诺半段一段。
# 强停不是断电模拟：屏障报告已到达，父进程再切断；每处先留 WAL 现场，再两次真实重开。
# 事务内读数只证明切点已到，不作为重开后可接受的持久结果。

from __future__ import annotations

import sys
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录件自挂（既有 S 通道）

import wp2_archive_support as archive
import wp2_case_layout_support as layout
import wp2_cut_evidence as evidence
import wp2_event_cuts as cuts
import wp2_event_support as events
import wp2_stream_support as streams

from waterprint_server.services.municipal_runtime import StorageUnavailable

_ALL, _TAIL = [1, 2, 3, 4], [3, 4]  # 「F5 双项目手排对照」：全、尾
# 最终事务内可见序号：切点 →（C、events、event_evidence、outbox 留存号）。
_TXN = {
    "after-insert": (0, _ALL, _ALL, _ALL), "after-advance": (2, _ALL, _ALL, _ALL),
    "after-delete-outbox": (2, _ALL, _ALL, _TAIL), "after-delete-evidence": (2, _ALL, _TAIL, _TAIL),
    "before-commit": (2, _TAIL, _TAIL, _TAIL), "after-commit": (2, _TAIL, _TAIL, _TAIL),
}


def _settings(tmp_path: Path) -> Any:
    """首次生命周期：真实 lifespan 就绪化空根与隔离数据包（隔离假设保留 2 号热事件）。"""
    settings = events.settings_of(tmp_path, name="f5")
    with archive.open_archive(tmp_path, name="f5", hot=2):
        pass
    return settings


def _root(tmp_path: Path) -> Path:
    return tmp_path / "f5-store"


def _command(plan: evidence.Plan, http: Any, design: str, body: bytes, etag: str | None) -> list[Any]:
    """一次真实 #6 发布（新键）；留存原始响应，返回重放所需的原路径、键、体与原响应。"""
    path, key = f"/api/v2/process-designs/{design}/revisions", str(uuid.uuid4())
    response = layout.post_version(http, path, key=key, body=body, if_match=etag)
    plan.ev.response(f"{plan.cut}-publish{len(plan.commands) + 1}", "POST", path, response)
    return [path, key, body, etag, response]


def _clock(child: Any) -> str:
    return next(item["fixed"] for item in child.lines if item.get("ipc") == "clock")


def _cut(tmp_path: Path, cut: str) -> tuple[evidence.Plan, Any, dict[str, Any], int, dict[str, Any]]:
    """经真实命令建立 1:甲 2:乙 3:甲 4:乙，取独立备份，轮转至屏障后强停并保全现场。"""
    plan = evidence.Plan(ev=cuts.Evidence(tmp_path), cut=cut, a="", b="")
    child = cuts.CutChild(tmp_path, _settings(tmp_path))
    try:
        child.listen()
        with httpx.Client(base_url=child.base_url, trust_env=False, timeout=30.0) as http:
            plan.a, plan.b = (layout.seed_project(http, label=label) for label in ("切点甲", "切点乙"))
            plan.da, plan.d2 = layout.seed_design(http, project_id=plan.a), layout.seed_design(http, project_id=plan.b)
            for design, body in (plan.da, layout.MIN_BODY), (plan.d2, layout.MIN_BODY), (plan.da, layout.ONE_BODY), (plan.d2, layout.ONE_BODY):
                etag = next((item[4].headers["ETag"] for item in plan.commands if item[0].endswith(f"{design}/revisions")), None)
                plan.commands.append(_command(plan, http, design, body, etag))
            assert all(item[4].status_code == 200 for item in plan.commands), [item[4].text for item in plan.commands]
            events.wait_until(evidence.delivered(_root(tmp_path) / "waterprint.db", 4), message="四事件未全部确认")
            plan.base = evidence.business(_root(tmp_path))
            plan.backup = archive.make_backup(_root(tmp_path), tmp_path / "backup")
            child.hold(cut)
            hit = child.rotate(plan.backup)
    finally:
        code = child.kill()
    plan.clock = _clock(child)
    scene = cuts.preserve(tmp_path, plan.ev, cut)
    plan.ev.json(f"scene/{cut}.json", {"hit": hit, "exit": code, "journal": child.journal, **scene})
    evidence.ipc(plan.ev, cut, child, code)
    return plan, child, hit, code, scene


def _reopen_archive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, plan: evidence.Plan,
                    scene: dict[str, Any]) -> None:
    """两次真实重开：未决态先核拒新写与读面，再受控复验（半段被拒或同名段复用）；全新态直接核。"""
    cut, stuck = plan.cut, plan.cut in cuts.FINAL_CONTENT
    monkeypatch.setattr("waterprint_server.services.municipal_checkpoint._utc_now",
                        lambda: datetime.fromisoformat(plan.clock))
    for round_no in (1, 2):
        with archive.open_archive(tmp_path, name="f5", hot=2) as (client, runtime):
            root, name = runtime.store_root, f"{cut}-r{round_no}"
            assert not runtime.connections.isolated
            if cut != "after-commit" and (round_no == 1 or stuck):
                bounds = archive.bounds(root)
                assert (bounds["C"], bounds["D"], bounds["W"], bounds["rotation_id"]) == (0, 4, 4, scene["sql"]["checkpoint"][0][3])
                evidence.assert_hot(root, plan.base, [1, 2, 3, 4])
                evidence.assert_isolation(plan, name, client, 0, ([1, 3], [2, 4]))
                evidence.assert_receipts(plan, name, client, root)
                evidence.assert_new_write(plan.ev, name, client, refused=True)
                evidence.assert_receipt_set(plan, root)  # 未决拒写不增回执
                if stuck:
                    with pytest.raises(StorageUnavailable):
                        client.portal.call(runtime.checkpoint.recover, plan.backup)
                    assert not runtime.connections.isolated and archive.bounds(root)["write_hold"]
                    evidence.assert_isolation(plan, f"{name}-refused", client, 0, ([1, 3], [2, 4]))  # 热区读取继续
                    evidence.assert_untouched(root, scene, "event-archive", "staging")
                    plan.ev.json(f"reopen/{name}.json", evidence.state(root))
                    continue
                assert client.portal.call(runtime.checkpoint.recover, plan.backup).archived_through == 2
                if cut in cuts.STAGING_AT:  # 未承诺的暂存半件：复验不补写、不覆盖、不删除
                    evidence.assert_untouched(root, scene, "staging")
            evidence.assert_fresh(plan, name, client, root, round_no == 2)
            plan.ev.json(f"reopen/{name}.json", evidence.state(root))


@pytest.mark.parametrize("cut", cuts.SEGMENT_CUTS)
def test_f5_segment_cut(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cut: str) -> None:
    """登记轮转后各文件边界被强停：旧 C 与原热区完整，未决尝试拒新写，不自动采纳新段。"""
    plan, child, hit, code, scene = _cut(tmp_path, cut)
    assert hit["cut"] == cut and code == cuts.SIGKILL
    assert tuple(child.journal) == cuts.OPS[:cuts.JOURNAL_AT[cut]]  # IPC 行按列表收集，与元组表比较前先定形
    evidence.assert_files(scene, cut, evidence.segment_bytes(plan.base, plan.backup))
    evidence.assert_old(scene, plan)
    evidence.ledger(plan, scene, {}, {})
    _reopen_archive(tmp_path, monkeypatch, plan, scene)


@pytest.mark.parametrize("cut", cuts.BOUNDARY_CUTS)
def test_f5_boundary_cut(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cut: str) -> None:
    """最终事务各语句间与提交两侧被强停：SQL 只能整旧或整新；冷热去交并集等于原日志。"""
    plan, child, hit, code, scene = _cut(tmp_path, cut)
    want = evidence.segment_bytes(plan.base, plan.backup)
    assert hit["cut"] == cut and code == cuts.SIGKILL and tuple(child.journal) == cuts.OPS
    evidence.assert_files(scene, cut, want)
    archived, hot, proof, outbox = _TXN[cut]
    snapshot = hit["snapshot"]  # IPC 行经 JSON 往返：容器是列表，按列表比较
    assert snapshot["checkpoint"] == [[archived, 4, want["id"] if archived else None, archived == 0, 0]]
    assert [row[1:] for row in snapshot["segments"]] == [[1, 2]]
    assert snapshot["events"] == hot and snapshot["evidence"] == proof
    assert snapshot["acked"] == outbox and snapshot["pending"] == []
    evidence.ledger(plan, scene, {}, {})
    if cut == "after-commit":
        assert scene["wal"]["commits"] and scene["sql"]["checkpoint"] == [(2, 4, want["id"], None, None)]
        assert scene["sql"]["events"] == scene["sql"]["event_evidence"] == [3, 4]
        assert scene["sql"]["outbox"] == [(3, 1), (4, 1)]
    else:
        evidence.assert_old(scene, plan)  # 强停后认定的 C＝0
    _reopen_archive(tmp_path, monkeypatch, plan, scene)


def _sub_of(pid: str) -> Any:
    return lambda item: item.get("ipc") == "sub" and item.get("project") == pid


def _publish_async(plan: evidence.Plan, http: Any) -> threading.Thread:
    """另线程实发切点命令并留证：屏障卡住事件循环时响应不会返回，到达与否只看 IPC。"""
    outcome: dict[str, Any] = {}
    path = f"/api/v2/process-designs/{plan.da}/revisions"
    plan.command = [path, str(uuid.uuid4()), layout.ONE_BODY, plan.commands[0][4].headers["ETag"], None]

    def publish() -> None:
        try:
            outcome["response"] = layout.post_version(http, path, key=plan.command[1],
                                                      body=layout.ONE_BODY, if_match=plan.command[3])
        except (httpx.HTTPError, RuntimeError) as error:
            outcome["lost"] = type(error).__name__
        if "response" in outcome:
            plan.ev.response(f"{plan.cut}-publish3", "POST", path, outcome["response"])
        else:
            plan.ev.text(f"raw-frames/{plan.cut}-publish3.txt", f"POST {path} -> 响应未交付（{outcome}）\n")
        plan.command[4] = outcome.get("response")

    worker = threading.Thread(target=publish, daemon=True)
    worker.start()
    return worker


def _dispatch_cut(tmp_path: Path, cut: str) -> tuple[evidence.Plan, dict[str, Any], int, dict[str, Any], dict[str, list[int]]]:
    """分发场景到强停：真实订阅者甲乙先应用 1、2，置位后发布甲第二版（事件 3）触发切点。"""
    plan = evidence.Plan(ev=cuts.Evidence(tmp_path), cut=cut, a="", b="")
    child = cuts.CutChild(tmp_path, _settings(tmp_path))
    live: dict[str, evidence.Sse] = {}
    try:
        child.listen()
        with httpx.Client(base_url=child.base_url, trust_env=False, timeout=30.0) as http:
            plan.a, plan.b = (layout.seed_project(http, label=label) for label in ("分发甲", "分发乙"))
            plan.da, plan.d2 = layout.seed_design(http, project_id=plan.a), layout.seed_design(http, project_id=plan.b)
            for design in (plan.da, plan.d2):  # 逐次入列：两次发布的证据名互不覆盖
                plan.commands.append(_command(plan, http, design, layout.MIN_BODY, None))
            assert all(item[4].status_code == 200 for item in plan.commands), [item[4].text for item in plan.commands]
            events.wait_until(evidence.delivered(_root(tmp_path) / "waterprint.db", 2), message="前两事件未确认")
            for pid in (plan.a, plan.b):  # 前两条已分发并确认后才订阅：自最早保留位补发，各自只应用第 1、2 条
                live[pid] = evidence.Sse(http, f"/api/v2/projects/{pid}/events?after_seq=0", (events.AUTH,))
            assert all(stream.status == 200 for stream in live.values())
            for pid in (plan.a, plan.b):
                child.wait(_sub_of(pid), "订阅进入 live")
            assert [evidence.frame_id(live[pid].next_frame()) for pid in (plan.a, plan.b)] == [1, 2]  # 已应用：甲 1、乙 2
            child.hold(cut)
            worker = _publish_async(plan, http)
            hit = child.wait(lambda item: item.get("ipc") == "reached", f"屏障 {cut}")  # 到达证据只取 IPC 行
            code = child.kill()  # 已到即强停，再收发布线程的在途结果
            worker.join(timeout=30.0)
            for stream in live.values():
                stream.drain()
                stream.close()
    finally:
        code = child.kill()
    evidence.ipc(plan.ev, cut, child, code)
    scene = cuts.preserve(tmp_path, plan.ev, cut)
    plan.base = evidence.business(tmp_path / f"scene-{cut}")
    seen = evidence.assert_wire(plan, cut, live)  # 强停后逐连接核帧（对照独立 SQL）并留存原始字节
    plan.ev.json(f"scene/{cut}.json", {"hit": hit, "exit": code, "frames": seen, **scene})
    return plan, hit, code, scene, seen


def _dispatch_reopen(tmp_path: Path, plan: evidence.Plan) -> None:
    """两次重开：确认经真实 ACK 追平，原键回执原字节重放，自原已应用位置取回相同信封。"""
    for round_no in (1, 2):
        name = f"{plan.cut}-r{round_no}"
        with archive.open_archive(tmp_path, name="f5", hot=2) as (client, runtime):
            root = runtime.store_root
            events.wait_until(evidence.delivered(root / "waterprint.db", 3), message="重开后确认未追平")
            bounds = archive.bounds(root)
            assert (bounds["C"], bounds["D"], bounds["W"], bounds["rotation_id"]) == (0, 3, 3, None)
            evidence.assert_hot(root, plan.base, [1, 2, 3], settled=True)
            evidence.assert_receipts(plan, name, client, root)
            before = evidence.business(root)
            evidence.replay_of(plan, f"{name}-replay-cut", client, plan.command, before["receipts"])  # 基准＝现场 SQL 原回执
            assert evidence.business(root) == before  # 原键重放不新增版本、事件或回执
            assert client.portal.call(evidence.resume, runtime, plan.a, 1) == [(3, plan.base["events"][3][1])]
            assert client.portal.call(evidence.resume, runtime, plan.b, 2) == []
            for after, want in ((0, ([1, 3], [2])), (1, ([3], [2])), (2, ([3], []))):  # 各自位点续读
                evidence.assert_isolation(plan, f"{name}-at{after}", client, after, want)
            frame = client.portal.call(evidence.stream_after, client.app, plan.a, 0)[0]
            streams.assert_event_frame(frame, seq=1, envelope_bytes=plan.base["events"][1][1])
            plan.probes.append(evidence.assert_new_write(plan.ev, name, client, refused=False))
            plan.ev.json(f"reopen/{name}.json", evidence.state(root))


@pytest.mark.parametrize("cut", cuts.DISPATCH_CUTS)
def test_f5_dispatch_cut(tmp_path: Path, cut: str) -> None:
    """分发四位置被强停：业务与原回执已持久，确认位置按切点保留，原内容可再投可补发。"""
    plan, hit, code, scene, seen = _dispatch_cut(tmp_path, cut)
    persisted = 3 if cut == "ack-committed-unapplied" else 2
    assert hit["cut"] == cut and code == cuts.SIGKILL
    assert scene["sql"]["checkpoint"] == [(0, persisted, None, None, None)]
    assert scene["sql"]["outbox"] == [(1, 1), (2, 1), (3, persisted - 2)]
    assert sorted(plan.base["events"]) == [1, 2, 3] and len(plan.base["versions"]) == 3
    assert plan.command[1] in [row[0] for row in plan.base["receipts"]]  # 业务与回执已提交
    if "subs" in hit:  # 分发前与入队后：未确认，原内容仍可再投
        assert hit["seqs"] == [3]
        assert {item["project"]: item["held"] for item in hit["subs"]} == {plan.a: int(cut == "enqueued-before-ack"), plan.b: 0}
    else:  # 确认事务内（已更新未提交）与提交后：事务内读数 D=3 且三行已标记（IPC 行按列表比较）
        assert hit["snapshot"]["checkpoint"] == [[0, 3, None, 0, 0]]
        assert hit["snapshot"]["acked"] == [1, 2, 3] and hit["snapshot"]["pending"] == []
    if cut == "ack-committed-unapplied":
        assert scene["wal"]["commits"]  # 确认提交帧已在 WAL
    evidence.ledger(plan, scene, seen, {plan.a: 1, plan.b: 2})  # 甲乙各自已收帧位点与已应用位 1、2
    _dispatch_reopen(tmp_path, plan)
