"""W7 F5 中断现场与恢复证据的采集和核对（不收集 nodeid 的同目录支撑件）。

输入:  cuts.preserve 保全的现场（WAL 摘要、独立 SQL、暂存与段文件清单）、重开后的
       真实客户端与运行根、原始未过滤序列（business）
输出:  SSE 原始读取与留存、首段四件独立构造字节、冷热对账与隔离/回执/过期的核对断言、
       sql-ledger 行与 IPC 退出记录。只读 SQL 一律显式 BEGIN，不经产品读取器。
"""

# 期望唯一来源：docs/norms/municipal-events-archive.md「中断位置与重开判据」及其
# 「F5 双项目手排对照」，以及「故障边界对照」中未承诺半段一段。C/D/W 只经产品路径
# 产生；期望一律取独立 SELECT 与 hashlib，段字节由本件独立构造对拍。账面 C/D/W 只取
# 持久现场读数，不取事务内未提交读数。本镜像固定场景：首段 [1,2]，强停时 W=4。

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

import httpx
import wp2_archive_support as archive
import wp2_case_layout_support as layout
import wp2_event_cuts as cuts
import wp2_event_support as events
import wp2_stream_support as streams
from waterprint.contracts.canonical_json import canonicalize_json
from wp2_sql_observers import sql_ro

FILES = ("events.ndjson", "index.ndjson", "manifest.json", "SEALED")
_COLD, _WATERMARK = 2, 4  # 固定场景：首段归档 [1,2]，强停时已提交水位
_RESYNC_BODY = layout.ONE_BODY.replace("粗格栅".encode(), "细格栅".encode())  # 第三个不同内容（非无变化复用）
_SEGMENTS = ("SELECT segment_id, first_seq, last_seq, previous_id, data_sha256, ordered_sha256"
             " FROM event_segments ORDER BY first_seq")


class Sse:
    """回环 SSE 原始读取：阻塞读到完整业务帧；原始字节全留，强停后一次排空。

    读超时有界（不以无限等待让上层截止失效）；先解析已缓冲的完整帧再读下一块，
    同一块内的多帧不丢，截断前残留的原字节保留在 log。
    """

    def __init__(self, client: httpx.Client, path: str, headers: tuple[tuple[str, str], ...]) -> None:
        self._stream = client.stream("GET", path, headers=list(headers), timeout=httpx.Timeout(30.0))
        self._response = self._stream.__enter__()
        self._chunks = self._response.iter_bytes()
        self.status = self._response.status_code
        self.response_headers = self._response.headers.raw  # 原始响应头字节序列（名称与值原样；不含请求头）
        self.log = bytearray()
        self.error: str | None = None
        self.frames: list[bytes] = []
        self._at = 0
        self._ended = False
        if self.status != 200:
            self.log.extend(self._response.read())
            self._ended = True

    def _frame(self) -> bytes | None:
        """已缓冲字节里的下一完整帧（含终止空行，帧间空行分隔）；尚无完整帧返回 None。"""
        end = self.log.find(b"\n\n", self._at)
        if end < 0:
            return None
        frame, self._at = bytes(self.log[self._at:end + 2]), end + 2
        self.frames.append(frame)
        return frame

    def _take(self) -> bytes | None:
        """先取已缓冲的完整帧，再读下一块；连接结束（含强停）返回 None。"""
        frame = self._frame()
        if frame is not None or self._ended:
            return frame
        try:
            for chunk in self._chunks:
                self.log.extend(chunk)
                frame = self._frame()
                if frame is not None:
                    return frame
        except httpx.TimeoutException as error:  # 读超时不是流结束；由上层按截止时间判定
            self.error = type(error).__name__
            return None
        except httpx.HTTPError as error:
            self.error = type(error).__name__
        self._ended = True
        return None

    def next_frame(self) -> bytes:
        """等到下一业务帧（跳过注释帧）；流提前结束或超时即失败。"""
        deadline = time.monotonic() + 90.0
        while time.monotonic() < deadline:
            frame = self._take()
            if frame is None:
                break
            if frame_id(frame) is not None:
                return frame
        raise AssertionError(f"业务帧未到达：error={self.error} 已收 {bytes(self.log[-200:])!r}")

    def residue(self) -> bytes:
        """最后一个完整帧之后的残留（截断尾）原字节。"""
        return bytes(self.log[self._at:])

    def drain(self) -> None:
        """强停后排空在途字节到连接结束（同一块内多帧一并取出）。"""
        while self._take() is not None:
            pass

    def close(self) -> None:
        self._stream.__exit__(None, None, None)


def frame_id(frame: bytes) -> int | None:
    """业务帧位点（id 字段；注释帧无 id）。"""
    for line in frame.split(b"\n"):
        if line.startswith(b"id: "):
            return int(line[4:])
    return None


def wire(ev: Any, name: str, stream: Sse) -> list[bytes]:
    """留存一条连接的原始字节：实际响应状态、原始响应头（无请求头与凭据）、正文原字节与截断尾。"""
    head = f"GET (stream) -> {stream.status}\n".encode() + b"".join(
        name + b": " + value + b"\n" for name, value in stream.response_headers)
    tail = stream.residue()
    ev.path(f"raw-frames/{name}.bin").write_bytes(
        head + b"\n" + bytes(stream.log) + f"\n[truncated-tail {len(tail)} bytes: {tail!r}]\n".encode())
    return list(stream.frames)


def assert_wire(plan: Plan, cut: str, live: dict[str, Sse]) -> dict[str, list[int]]:
    """强停后逐连接核对已收完整业务帧（原始 data、类型、ID、作用域与次序；对照＝独立 SQL）。

    甲只允许 [1] 或 [1, 3]（后者只在已入队后可能出现），乙只允许 [2]；不假定 3 在强停前一定送达。
    """
    allowed = {plan.a: ((1,), (1, 3)), plan.b: ((2,),)}
    seen: dict[str, list[int]] = {}
    for pid, stream in live.items():
        kept = [frame for frame in wire(plan.ev, f"{cut}-sse-{pid[:8]}", stream) if frame_id(frame) is not None]
        fields = [streams.frame_fields(frame) for frame in kept]  # 注释帧（ping）不计位点，原字节仍全量留存
        seqs = [streams.seq_of(item) for item in fields]
        assert tuple(seqs) in allowed[pid], (pid[:8], seqs)
        for item, seq in zip(fields, seqs, strict=True):
            streams.assert_event_frame(item, seq=seq, envelope_bytes=plan.base["events"][seq][1])
            assert json.loads(dict(item)["data"])["payload"]["project_id"] == pid  # 同期别的项目事件不得发给该订阅
        seen[pid] = seqs
    return seen


def ipc(ev: Any, cut: str, child: Any, code: int) -> None:
    """IPC 与退出：全部子进程输出、强停退出码与 stderr 末尾。"""
    ev.text(f"ipc/{cut}.log", "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in child.lines)
            + f"exit={code}\n" + child.stderr[-4000:])


def business(root: Path) -> dict[str, Any]:
    """独立 SELECT 的原始未过滤序列与业务面（后续对拍基准）。"""
    with sql_ro(root / "waterprint.db") as conn:
        return {
            "events": {seq: (project, bytes(body)) for seq, project, body in conn.execute(
                "SELECT seq, project_id, envelope_bytes FROM events ORDER BY seq")},
            "ack": dict(conn.execute("SELECT seq, delivered_at FROM outbox ORDER BY seq").fetchall()),
            "digest": dict(conn.execute(
                "SELECT seq, envelope_sha256 FROM event_evidence ORDER BY seq").fetchall()),
            "heads": conn.execute("SELECT aggregate_id, head_version_id, head_revision FROM aggregates"
                                  " ORDER BY aggregate_id").fetchall(),
            "versions": conn.execute("SELECT version_id FROM versions ORDER BY version_id").fetchall(),
            "receipts": archive.receipt_bytes(root),
        }


def state(root: Path) -> dict[str, Any]:
    """一次重开后的完整读数（独立只读 SQL）：三边界、段链、热区三表与回执摘要。"""
    with sql_ro(root / "waterprint.db") as conn:
        return {
            "bounds": archive.bounds(root),
            "segments": [list(row) for row in conn.execute(_SEGMENTS).fetchall()],
            "events": [row[0] for row in conn.execute("SELECT seq FROM events ORDER BY seq")],
            "evidence": [row[0] for row in conn.execute("SELECT seq FROM event_evidence ORDER BY seq")],
            "outbox": [list(row) for row in conn.execute("SELECT seq, delivered_at FROM outbox ORDER BY seq")],
            "receipts": [hashlib.sha256(bytes(row[0])).hexdigest() for row in conn.execute(
                "SELECT response_bytes FROM receipts ORDER BY receipt_id")],
        }


def segment_bytes(base: dict[str, Any], backup: Path) -> dict[str, Any]:
    """独立构造首段四件字节（规范封存格式）：数据行＝信封＋LF，目录名＝清单字节摘要。"""
    raw = (backup / "manifest.json").read_bytes()
    listing = json.loads(raw)
    data, index, offset = bytearray(), bytearray(), 0
    for seq in (1, 2):
        body = base["events"][seq][1]
        data += body + b"\n"
        index += canonicalize_json({"seq": seq, "scope_key": base["events"][seq][0], "offset": offset,
                                    "length": len(body), "envelope_sha256": hashlib.sha256(body).hexdigest(),
                                    "delivered_at": base["ack"][seq]}) + b"\n"
        offset += len(body) + 1
    manifest = canonicalize_json({
        "format_version": "municipal-event-archive/1", "root_id": listing["root_id"], "first_seq": 1,
        "last_seq": 2, "count": 2, "previous_id": None, "ordered_sha256": hashlib.sha256(index).hexdigest(),
        "data_sha256": hashlib.sha256(data).hexdigest(), "backup_id": listing["backup_id"],
        "backup_manifest_sha256": hashlib.sha256(raw).hexdigest()})
    digest = hashlib.sha256(manifest).hexdigest()
    return {"events.ndjson": bytes(data), "index.ndjson": bytes(index), "manifest.json": manifest,
            "SEALED": canonicalize_json({"segment_id": digest, "format_version": "municipal-event-archive/1"}),
            "id": digest}


def delivered(db: Path, through: int) -> Any:
    """确认位置等待谓词工厂（不在循环体内直接捕获循环变量）。"""
    return lambda: events.delivered_through(db) == through


async def resume(runtime: Any, pid: str, cursor: int) -> list[tuple[int, bytes]]:
    """自原已应用位置重连：真实登记/定位并取尽补发块（返回位点与原字节）。"""
    principal = runtime.access.authenticate(events.W2_TOKEN)
    assert principal is not None
    hub = runtime.hub
    sub = await hub.register(principal, project_id=pid)
    try:
        await hub.locate(sub, cursor_seq=cursor)
        rows = []
        while block := await hub.replay_block(sub):
            rows.extend((row.seq, row.envelope_bytes) for row in block)
        assert sub.state == "live"
        return rows
    finally:
        hub.unregister(sub)


async def stream_after(app: Any, pid: str, after: int, count: int = 1) -> list[tuple[tuple[str, str], ...]]:
    """#27 自 after 续流收到的前 count 个业务帧（直调 ASGI；读完即断开）。"""
    stream = streams.AsgiStream(app, pid, f"after_seq={after}")
    await stream.start()
    try:
        await stream.wait_started()
        return [await streams.next_business_frame(stream) for _ in range(count)]
    finally:
        await stream.cancel()


@dataclass
class Plan:
    """一个切点的对拍上下文：证据出口、切点名、原始未过滤序列、项目与设计、原命令、备份。"""

    ev: Any
    cut: str
    a: str
    b: str
    base: dict[str, Any] = field(default_factory=dict)
    da: str = ""
    d2: str = ""
    commands: list[list[Any]] = field(default_factory=list)
    backup: Path = Path()
    clock: str = ""
    command: list[Any] = field(default_factory=list)
    probes: list[str] = field(default_factory=list)  # 各轮放行新写的探针键（回执差量的精确集合）


def assert_hot(root: Path, base: dict[str, Any], seqs: list[int], settled: bool = False) -> None:
    """热区三表恰为 seqs，原字节与作用域摘要不变；settled 时原待发号只要求已确认。"""
    hot = archive.hot_snapshot(root)
    assert hot["events"] == [(seq, *base["events"][seq]) for seq in seqs]
    assert hot["event_evidence"] == [(seq, base["digest"][seq], base["events"][seq][0]) for seq in seqs]
    assert [(seq, stamp if base["ack"][seq] is not None else bool(stamp)) for seq, stamp in hot["outbox"]] == [
        (seq, True if settled and base["ack"][seq] is None else base["ack"][seq]) for seq in seqs]


def pull(ev: Any, name: str, client: Any, pid: str, after: int) -> Any:
    page = events.pull_page(client, pid, after_seq=str(after))
    ev.response(f"{name}-after{after}-{pid[:8]}", "GET", f"/api/v2/projects/{pid}/event-log", page)
    return page


def assert_archived(plan: Plan, name: str, root: Path, through: int) -> None:
    """冷 [1,C] 与热 (C,W] 无交无洞，并集逐号等于原日志；段四件字节与 SQL 行逐列可验。"""
    with sql_ro(root / "waterprint.db") as conn:
        rows = conn.execute(_SEGMENTS).fetchall()
    cold: dict[int, bytes] = {}
    originals = {seq: body for seq, (_, body) in plan.base["events"].items()}
    for row in rows:
        lines = cuts.cold_rows(root, row[0])
        assert sorted(lines) == list(range(row[1], row[2] + 1))
        archive.assert_segment(root, row, originals, plan.base["ack"])
        cold.update(lines)
    assert sorted(cold) == list(range(1, through + 1))
    assert [item[0] for item in archive.hot_snapshot(root)["events"]] == list(range(through + 1, len(plan.base["events"]) + 1))
    assert all(body == plan.base["events"][seq][1] and hashlib.sha256(body).hexdigest() == plan.base["digest"][seq]
               for seq, body in cold.items())
    plan.ev.json(f"segments/{name}-cold.json", {seq: hashlib.sha256(body).hexdigest() for seq, body in sorted(cold.items())})


def assert_isolation(plan: Plan, name: str, client: Any, after: int, want: tuple[list[int], list[int]]) -> None:
    """跨项目隔离与公开补发：#28 按位点只出本项目事件，逐字等于原日志。"""
    for pid, seqs in (plan.a, want[0]), (plan.b, want[1]):
        page = pull(plan.ev, name, client, pid, after)
        assert (page.status_code, events.page_seqs(page)) == (200, seqs)
        for item in page.json()["items"]:
            assert canonicalize_json(item) == plan.base["events"][item["seq"]][1]


def receipts_of(root: Path) -> dict[str, tuple[int, bytes, str]]:
    """回执按幂等键索引（状态、原字节、适用头）；receipt_id 是随机号，不据其排序认新增。"""
    return {key: (status, body, headers) for key, status, body, headers in archive.receipt_bytes(root)}


def assert_receipt_set(plan: Plan, root: Path) -> None:
    """原键回执逐键等于原状态、原字节、适用头；新增键恰为此前各轮放行新写的探针键。"""
    current = receipts_of(root)
    base = {key: (status, body, headers) for key, status, body, headers in plan.base["receipts"]}
    assert {key: current.get(key) for key in base} == base
    assert set(current) - set(base) == set(plan.probes)


def replay_of(plan: Plan, name: str, client: Any, command: list[Any],
              receipts: list[tuple[str, int, bytes, str]]) -> None:
    """原键同体重放：基准＝独立 SQL 回执里按键唯一选出的原记录（状态、原字节、适用头）。

    首发响应在档（强停前已返回）时再与它交叉核对；重放标记头必在。
    """
    path, key, body, etag, first = command
    stored = [row for row in receipts if row[0] == key]
    assert len(stored) == 1, key
    again = layout.post_version(client, path, key=key, body=body, if_match=etag)
    plan.ev.response(f"raw-frames/{name}", "POST", path, again)
    assert (again.status_code, again.content) == (stored[0][1], stored[0][2])
    assert again.headers["Idempotency-Replayed"] == "true"
    assert all(again.headers[header] == value for header, value in json.loads(stored[0][3]).items())
    assert first is None or (again.status_code, again.content, again.headers["ETag"]) == (
        first.status_code, first.content, first.headers["ETag"])


def assert_receipts(plan: Plan, name: str, client: Any, root: Path) -> None:
    """业务头与回执原键/原字节：同键同体重放得原状态、原字节、原 ETag，不重执业务。

    版本头与版本逐项等于原基线；重放前后整体热表（事件、确认、摘要）与回执自比逐项
    相等。冷热划分不由本件判断：旧 C 的原始全量比对在 assert_hot，冷热对账在
    assert_archived。
    """
    before, base = business(root), plan.base
    assert (before["heads"], before["versions"]) == (base["heads"], base["versions"])
    assert_receipt_set(plan, root)
    for index, command in enumerate(plan.commands):
        replay_of(plan, f"{name}-replay{index + 1}", client, command, base["receipts"])
    assert business(root) == before  # 重放不新增版本、事件或回执，版本头不动


def assert_new_write(ev: Any, name: str, client: Any, refused: bool) -> str:
    """未决写阻断（或无未决时放行）：建项目这一新命令的唯一结果，无 Retry-After；返回探针键。"""
    key = str(uuid.uuid4())
    made = client.post("/api/v2/projects", content='{"label_zh":"重开探针"}'.encode(),
                       headers=[layout.JSON, ("idempotency-key", key), layout.AUTH])
    ev.response(f"{name}-new-write-{'refused' if refused else 'allowed'}", "POST", "/api/v2/projects", made)
    assert made.status_code == (503 if refused else 200), made.text
    if refused:
        assert made.json()["code"] == "storage_unavailable"
    assert "retry-after" not in {header.lower() for header in made.headers}
    return key


def assert_expired(plan: Plan, name: str, client: Any, pid: str) -> None:
    """旧位点 409 后完成真 resync：两入口普通位点小于 C 均 409；项目快照 S＝W。"""
    archived, watermark = _COLD, _WATERMARK
    details = {"oldest_available_seq": archived + 1, "watermark": watermark, "resync_required": True}
    page = pull(plan.ev, name, client, pid, archived - 1)
    assert (page.status_code, page.json()["code"], page.json()["retryable"]) == (409, "event_cursor_expired", False)
    assert page.json()["details"] == details
    path = f"/api/v2/projects/{pid}/events"
    for index, (query, headers) in enumerate(((f"after_seq={archived - 1}", None), ("", [("last-event-id", str(archived - 1))]))):
        status, body = client.portal.call(partial(streams.asgi_get, client.app, path, query, headers=headers))
        plan.ev.text(f"raw-frames/{name}-stream{index}.txt", f"GET {path} -> {status}\n{body.decode()}\n")
        assert (status, json.loads(body)["code"], json.loads(body)["details"]) == (409, "event_cursor_expired", details)
    snapshot = client.get(f"/api/v2/projects/{pid}", headers=[events.AUTH])
    plan.ev.response(f"{name}-snapshot", "GET", f"/api/v2/projects/{pid}", snapshot)
    assert snapshot.json()["snapshot_seq"] == watermark


def assert_files(scene: dict[str, Any], cut: str, want: dict[str, Any]) -> None:
    """暂存区与最终路径的类别与字节：空、半写（前一半字节）、完整；发布件与暂存件同 inode。"""
    files = {path: (size, digest, ino, link) for path, size, digest, ino, link in scene["files"]}
    staged = {path.split("/")[-1]: value for path, value in files.items() if path.startswith("staging/")}
    final = {path.split("/")[-1]: value for path, value in files.items() if path.startswith("event-archive/")}
    classes = "" if cut in cuts.BOUNDARY_CUTS else cuts.STAGING_AT.get(cut, "FFFF")
    assert sorted(staged) == sorted(FILES[:len(classes)])
    for name, kind in zip(FILES, classes, strict=False):
        size, digest, _ino, _link = staged[name]
        body = want[name] if kind == "F" else want[name][:max(1, len(want[name]) // 2)] if kind == "H" else b""
        assert (size, digest) == (len(body), hashlib.sha256(body).hexdigest()), (cut, name)
    if cut in cuts.BOUNDARY_CUTS:  # 最终事务阶段本次 staging 已清理，段四件只剩最终链接
        names, link = FILES, 1
    elif cut in cuts.SEALED_CUTS:
        names, link = FILES, 2
    elif cut in cuts.FINAL_CONTENT:
        names, link = FILES[:3], 2
    else:
        names, link = (), 0
    assert sorted(final) == sorted(names)
    for name in names:
        assert final[name][:2] == staged.get(name, final[name])[:2] == (
            len(want[name]), hashlib.sha256(want[name]).hexdigest())
        assert final[name][3] == link and final[name][2] == staged.get(name, final[name])[2]


def assert_old(scene: dict[str, Any], plan: Plan) -> None:
    """SQL 全旧：C=0、无段、热区三表＝原日志、ACK 齐；未决号已绑定原副本与精确 E。"""
    sql = scene["sql"]
    assert sql["checkpoint"] == [(0, _WATERMARK, None, sql["checkpoint"][0][3], None)]
    raw = (plan.backup / "manifest.json").read_bytes()
    assert sql["checkpoint"][0][3].endswith(
        f"2:{plan.clock}|{json.loads(raw)['backup_id']}:{hashlib.sha256(raw).hexdigest()}")
    assert sql["segments"] == [] and sql["watermark"] == _WATERMARK
    assert sql["events"] == sql["event_evidence"] == [1, 2, 3, 4]  # 键名取保全副本独立 SQL 的表名
    assert sql["outbox"] == [(seq, 1) for seq in (1, 2, 3, 4)]


def assert_untouched(root: Path, scene: dict[str, Any], *prefixes: str) -> None:
    """复验后原现场件不补写、不覆盖、不删除（字节、inode 与链接数同强停现场）。"""
    checked = 0
    for relative, size, digest, ino, link in scene["files"]:
        if relative.startswith(prefixes):
            info = (root / relative).stat()
            assert (info.st_size, info.st_ino, info.st_nlink) == (size, ino, link), relative
            assert hashlib.sha256((root / relative).read_bytes()).hexdigest() == digest, relative
            checked += 1
    assert checked


def ledger(plan: Plan, scene: dict[str, Any], frames: dict[str, list[int]], applied: dict[str, int]) -> None:
    """sql-ledger：C/D/W 取持久现场（保全副本的独立 SQL）。

    每号一行（原文摘要、ACK）、每回执一行（原字节摘要与状态；version 留给交叉核）、
    每条已收业务帧一行（项目、位点与该订阅已应用位置）。
    """
    archived, delivered = scene["sql"]["checkpoint"][0][:2]
    common = {"scenario": plan.cut, "cut": plan.cut, "utc": datetime.now(UTC).isoformat(),
              "C": archived, "D": delivered, "W": scene["sql"]["watermark"]}
    for seq, (project, body) in plan.base["events"].items():
        plan.ev.ledger(**common, project=project, seq=seq,
                       envelope_sha256=hashlib.sha256(body).hexdigest(), ack=plan.base["ack"][seq] or "")
    for _key, status, body, _headers in plan.base["receipts"]:
        plan.ev.ledger(**common, status=status, receipt_sha256=hashlib.sha256(body).hexdigest())
    for pid, seqs in frames.items():
        for seq in seqs:
            plan.ev.ledger(**common, project=pid, seq=seq, frame=seq, applied=applied[pid])


def assert_fresh(plan: Plan, name: str, client: Any, root: Path, resync: bool) -> None:
    """SQL 全新：新段与新 C 可验，热区自 C+1 起，D/W 不回退；写放行；旧位点 409 后自快照位点续传。"""
    db = root / "waterprint.db"
    want = segment_bytes(plan.base, plan.backup)
    state_ = archive.bounds(root)
    assert (state_["C"], state_["D"], state_["W"], state_["tip_id"], state_["rotation_id"], state_["write_hold"]) == (
        _COLD, _WATERMARK, _WATERMARK, want["id"], None, None)
    assert_hot(root, plan.base, [3, 4])
    assert_archived(plan, name, root, _COLD)
    assert_receipts(plan, name, client, root)  # 新 C 下也实发旧键重放：版本头、回执无新效果
    assert_isolation(plan, name, client, _COLD, ([3], [4]))
    assert_expired(plan, name, client, plan.a)
    plan.probes.append(assert_new_write(plan.ev, name, client, refused=False))
    if resync:  # 快照 S 之后新发布的事件可经 #28 与 #27 自快照位点续传
        path, key = f"/api/v2/process-designs/{plan.da}/revisions", str(uuid.uuid4())
        made = layout.post_version(client, path, key=key, body=_RESYNC_BODY, if_match=plan.commands[2][4].headers["ETag"])
        assert made.status_code == 200, made.text
        events.wait_until(delivered(db, 5), message="重开后新事件未确认")
        assert events.page_seqs(pull(plan.ev, name, client, plan.a, _WATERMARK)) == [5]
        row = dict(events.event_rows(db))
        frame = client.portal.call(stream_after, client.app, plan.a, _WATERMARK)[0]
        streams.assert_event_frame(frame, seq=5, envelope_bytes=row[5])
