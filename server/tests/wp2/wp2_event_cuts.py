"""W7 F5 进程切点机件支撑（不收集 nodeid 的同目录支撑件）。

输入:  隔离运行根的 Settings、自有子进程真服务（stdin/stdout 行 IPC）、强停后的
       数据库与 WAL 侧车、暂存区与归档段目录
输出:  CutChild（ARM/ROTATE、等「已到」、SIGKILL 交回退出码与 IPC 日志）、Evidence
       （ipc/raw-frames/sql-ledger/segments/wal 落盘）、preserve/copy_sql/wal_summary
       （现场取证）、cold_rows（独立冷段读取）、逐切点操作日志前缀与文件类别期望表。
       屏障只由测试侧包装到达并阻塞到父进程强停；产品无 failpoint，不用 sleep 猜时序。
"""

# ══════════════════════════════════════════════════════════════════
# 规格：docs/norms/municipal-events-archive.md「中断位置与重开判据」及其「F5 双项目
# 手排对照」（期望与封存操作顺序 OPS）。受控适配器只把 staging 文件的缓冲写出改经
# os.write，字节、次序与 fsync 点不变；SQL 钩子只报到达，不在其中抛异常改事务。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import wp2_event_support as events

_SERVER_ROOT = Path(__file__).resolve().parents[2]
SIGKILL = -9
_LIMIT = 90.0
DISPATCH_CUTS = (
    "committed-before-dispatch", "enqueued-before-ack", "ack-updated-before-commit",
    "ack-committed-unapplied",
)
# 一次完整封存经包装点可见的操作序列（S=暂存件，F=最终段）；父侧按切点取前缀比对。
# 数据与索引各自「写全→同步」（缓冲在同步前才落盘），之后清单、封存标记同样各一写一同步。
_OPS_TEXT = (
    "fsync:STAGING;write:S/events.ndjson;fsync:S/events.ndjson;write:S/index.ndjson;"
    "fsync:S/index.ndjson;write:S/manifest.json;fsync:S/manifest.json;write:S/SEALED;"
    "fsync:S/SEALED;fsync:ROOT;fsync:ARCH;fsync:SEG;link:F/events.ndjson;link:F/index.ndjson;"
    "link:F/manifest.json;fsync:F;link:F/SEALED;fsync:F;fsync:SEG;fsync:ARCH;fsync:ROOT;"
    "reread:begin;reread:end;fsync:F;fsync:SEG;fsync:ARCH;fsync:ROOT;fsync:STAGING"
)
OPS = tuple(tuple(item.split(":", 1)) for item in _OPS_TEXT.split(";"))
_JOURNAL_CUTS = (
    "data-half index-half manifest-half sealed-half data-fsync-before data-fsync-after"
    " index-fsync-before index-fsync-after manifest-fsync-before manifest-fsync-after"
    " sealed-fsync-before sealed-fsync-after published dir-sync-before dir-sync-after"
    " sealed-before sealed-after chain-sync-after reread-before reread-after"
)
JOURNAL_AT = dict(zip(_JOURNAL_CUTS.split(),  # 切点 → 屏障前已完成并记录的操作数
                      (2, 4, 6, 8, 2, 3, 4, 5, 6, 7, 8, 9, 15, 15, 16, 16, 17, 21, 22, 23), strict=True))
# 暂存区 events/index/manifest/SEALED 的类别：E 空、H 半写、F 完整；缺位即不存在。
STAGING_AT = {
    "data-half": "HE", "index-half": "FH", "manifest-half": "FFH", "sealed-half": "FFFH",
    "data-fsync-before": "FE", "data-fsync-after": "FE",
    "index-fsync-before": "FF", "index-fsync-after": "FF",
    "manifest-fsync-before": "FFF", "manifest-fsync-after": "FFF",
    "sealed-fsync-before": "FFFF", "sealed-fsync-after": "FFFF",
}
# 最终路径只发布三件内容而未封存的切点；其后 SEALED 已链接，暂存区四件完整。
FINAL_CONTENT = frozenset({"published", "dir-sync-before", "dir-sync-after", "sealed-before"})
SEALED_CUTS = ("sealed-after", "chain-sync-after", "reread-before", "reread-after")
SEGMENT_CUTS = (*STAGING_AT, *sorted(FINAL_CONTENT), *SEALED_CUTS)
BOUNDARY_CUTS = (
    "after-insert", "after-advance", "after-delete-outbox", "after-delete-evidence",
    "before-commit", "after-commit",
)

_CHILD = r'''
import asyncio, io, json, os, sqlite3, sys, threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
sys.path.insert(0, sys.argv[1])
cfg = json.loads(sys.argv[2])
ROOT = os.path.abspath(cfg["store"])
FILE = {"data": "S/events.ndjson", "index": "S/index.ndjson", "manifest": "S/manifest.json", "sealed": "S/SEALED"}
AFTER = {"after-insert": "INSERT INTO EVENT_SEGMENTS", "after-advance": "UPDATE EVENT_CHECKPOINT SET ARCHIVED_THROUGH",
         "after-delete-outbox": "DELETE FROM OUTBOX", "after-delete-evidence": "DELETE FROM EVENT_EVIDENCE",
         "after-commit": "COMMIT", "ack-updated-before-commit": "UPDATE EVENT_CHECKPOINT SET DELIVERED_THROUGH",
         "ack-committed-unapplied": "COMMIT"}
armed, lock, loops = None, threading.Lock(), []
flags = {"sealed": False, "chain": 0, "reread": 0, "subs": []}

def emit(**item):
    with lock:
        sys.stdout.write(json.dumps(item, default=str) + "\n")
        sys.stdout.flush()

def reach(cut, **evidence):
    emit(ipc="reached", cut=cut, **evidence)
    threading.Event().wait()

def log(kind, target, **more):
    if armed:
        emit(ipc="op", kind=kind, target=target, **more)

def tag(target):
    text = os.fspath(target)
    text = os.path.abspath(os.readlink(text) if text.startswith("/proc/") else text)
    parts = os.path.relpath(text, ROOT).split(os.sep)
    if parts == ["."]:
        return "ROOT"
    if parts == ["event-archive"]:
        return "ARCH"
    if parts[0] == "staging":
        return "S/" + parts[2] if len(parts) == 3 else "STAGING"
    if parts[:2] == ["event-archive", "segments"]:
        return ("SEG", "F", "F/" + parts[-1])[len(parts) - 2]
    return "/".join(parts)

real = {"write": os.write, "fsync": os.fsync, "link": os.link, "fdopen": os.fdopen}
Raw = type("Raw", (io.RawIOBase,), {"__init__": lambda self, fd: setattr(self, "fd", fd),
                                    "writable": lambda self: True, "fileno": lambda self: self.fd,
                                    "write": lambda self, data: os.write(self.fd, data)})

def fdopen(fd, mode="r", *args, **kwargs):
    if mode == "wb" and not args and not kwargs:
        return io.BufferedWriter(Raw(fd))
    return real["fdopen"](fd, mode, *args, **kwargs)

def write(fd, data):
    target = tag("/proc/self/fd/%d" % fd)
    half = bool(armed) and armed.endswith("-half") and target == FILE[armed[:-5]]
    count = real["write"](fd, memoryview(data)[:max(1, len(data) // 2)]) if half else real["write"](fd, data)
    log("write", target, bytes=count, partial=half)
    if half:
        reach(armed, written=count, size=len(data))
    return count

def fsync(fd):
    target = tag("/proc/self/fd/%d" % fd)
    pre = target == "F" and not flags["sealed"]
    if armed and ((pre and armed == "dir-sync-before") or (armed.endswith("-fsync-before") and target == FILE.get(armed[:-13]))):
        reach(armed)
    real["fsync"](fd)
    log("fsync", target)
    if armed and ((pre and armed == "dir-sync-after") or (armed.endswith("-fsync-after") and target == FILE.get(armed[:-12]))):
        reach(armed)
    if flags["sealed"] and target in ("F", "SEG", "ARCH", "ROOT"):
        flags["chain"] += 1
        if armed == "chain-sync-after" and flags["chain"] == 4:
            reach(armed)

def link(src, dst, *args, **kwargs):
    target = tag(dst)
    if armed == "sealed-before" and target == "F/SEALED":
        reach(armed)
    real["link"](src, dst, *args, **kwargs)
    log("link", target)
    if target == "F/SEALED":
        flags["sealed"] = True
    if armed in ("published", "sealed-after") and target == "F/" + ("manifest.json" if armed == "published" else "SEALED"):
        reach(armed)

os.write, os.fsync, os.link, os.fdopen = write, fsync, link, fdopen

def snapshot(conn):
    one = lambda sql: [row[0] for row in conn.execute(sql).fetchall()]
    full = lambda sql: [tuple(row) for row in conn.execute(sql).fetchall()]
    return {"checkpoint": full("SELECT archived_through, delivered_through, tip_id, rotation_id IS NOT NULL, write_hold IS NOT NULL FROM event_checkpoint"),
            "segments": full("SELECT segment_id, first_seq, last_seq FROM event_segments"),
            "events": one("SELECT seq FROM events ORDER BY seq"),
            "evidence": one("SELECT seq FROM event_evidence ORDER BY seq"),
            "acked": one("SELECT seq FROM outbox WHERE delivered_at IS NOT NULL ORDER BY seq"),
            "pending": one("SELECT seq FROM outbox WHERE delivered_at IS NULL ORDER BY seq")}

class Traced(sqlite3.Connection):
    final, ack = False, False
    def execute(self, sql, *args):
        norm = " ".join(sql.split()).upper()
        if armed == "before-commit" and self.final and norm == "COMMIT":
            reach(armed, snapshot=snapshot(self))
        cursor = super().execute(sql, *args)
        if norm.startswith("INSERT INTO EVENT_SEGMENTS"):
            self.final = True
        if norm.startswith("UPDATE EVENT_CHECKPOINT SET DELIVERED_THROUGH"):
            self.ack = True
        want = AFTER.get(armed)
        if want and norm.startswith(want) and getattr(self, "ack" if armed.startswith("ack-") else "final"):
            reach(armed, sql=norm[:40], snapshot=snapshot(self))
        return cursor

connect = sqlite3.connect
def traced(database, *args, **kwargs):  # 只跟踪主库文件连接：迁移账本的 ":memory:" 参考连接不是现场事务
    if str(database).partition("?")[0].endswith("waterprint.db"):
        kwargs.setdefault("factory", Traced)
    return connect(database, *args, **kwargs)
sqlite3.connect = traced

from waterprint_server.municipal import create_app
from waterprint_server.settings import Settings
from waterprint_server.services.municipal_outbox import OutboxPump
from waterprint_server.services.municipal_runtime import StorageUnavailable, StoreIntegrityError
from waterprint_server.services.municipal_subscriptions import SubscriptionHub
from waterprint_server.services.municipal_event_archive import ArchiveStore
import waterprint_server.services.municipal_checkpoint as checkpoint

original = {"start": OutboxPump.start, "replay": SubscriptionHub.replay_block,
            "dispatch": SubscriptionHub.dispatch, "iter_rows": ArchiveStore.iter_rows}

def subscribers():
    return [{"project": s.project_id, "state": s.state, "held": s.pending_count + len(s.inflight)} for s in flags["subs"]]

async def start(self):
    loops.append(asyncio.get_running_loop())
    await original["start"](self)

async def replay_block(self, subscription):
    if subscription not in flags["subs"]:
        flags["subs"].append(subscription)
    rows = await original["replay"](self, subscription)
    if subscription.state == "live" and not getattr(subscription, "w7_live", False):
        subscription.w7_live = True
        emit(ipc="sub", project=subscription.project_id, start=subscription.start_seq)
    return rows

def dispatch(self, notices):
    seqs = [notice.seq for notice in notices]
    if armed == "committed-before-dispatch":
        reach(armed, seqs=seqs, subs=subscribers())
    original["dispatch"](self, notices)
    if armed == "enqueued-before-ack":
        reach(armed, seqs=seqs, subs=subscribers())

def iter_rows(self, segment):
    first = flags["reread"] == 0  # 首次重读的 begin/end 对所有切点入账；停顿只在 reread-*
    if first:
        flags["reread"] = 1
        log("reread", "begin")
        if armed == "reread-before":
            reach(armed)
    for item in original["iter_rows"](self, segment):
        yield item
    if first:
        log("reread", "end")
        if armed == "reread-after":
            reach(armed)

OutboxPump.start, SubscriptionHub.replay_block = start, replay_block
SubscriptionHub.dispatch, ArchiveStore.iter_rows = dispatch, iter_rows

app = create_app(Settings(_env_file=None, host="127.0.0.1", port=int(cfg["port"]),
                          data_dir=Path(cfg["data"]), projects_dir=Path(cfg["projects"]),
                          exports_dir=Path(cfg["exports"]), municipal_store_root=Path(cfg["store"]),
                          municipal_state_dir=Path(cfg["state"]), api_token=os.environ["WATERPRINT_API_TOKEN"]))

def commands():
    global armed
    for line in sys.stdin:
        item = json.loads(line)
        if item["op"] == "arm":
            armed = item["cut"]
            emit(ipc="armed", cut=armed)
        elif item["op"] == "rotate":
            asyncio.run_coroutine_threadsafe(maintain(item["backup"]), loops[0])

async def maintain(backup):
    conn = sqlite3.connect("file:%s/waterprint.db?mode=ro" % ROOT, uri=True)
    latest = conn.execute("SELECT max(delivered_at) FROM outbox WHERE delivered_at IS NOT NULL").fetchone()[0]
    conn.close()
    fixed = datetime.strptime(latest, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC) + timedelta(days=40)
    checkpoint._utc_now = lambda: fixed
    emit(ipc="clock", fixed=fixed.isoformat())
    try:
        result = await app.state.municipal_runtime.checkpoint.rotate(Path(backup))
        emit(ipc="maintain", archived_through=result.archived_through)
    except (StorageUnavailable, StoreIntegrityError) as error:
        emit(ipc="maintain", error=type(error).__name__, text=str(error))

threading.Thread(target=commands, daemon=True).start()
emit(ipc="ready", pid=os.getpid(), port=int(cfg["port"]))
import uvicorn
uvicorn.run(app, host="127.0.0.1", port=int(cfg["port"]), log_level="warning", access_log=False, log_config=None)
'''


class CutChild:
    """自有子进程真服务；行 IPC（命令入 stdin，已到/操作日志出 stdout）。"""

    def __init__(self, tmp_path: Path, settings: Any) -> None:
        (tmp_path / "f5-child.py").write_text(_CHILD, encoding="utf-8")
        self.port = _free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        cfg = {"store": str(settings.municipal_store_root), "state": str(settings.municipal_state_dir),
               "data": str(settings.data_dir), "projects": str(settings.projects_dir),
               "exports": str(settings.exports_dir), "port": self.port}
        env = {key: value for key, value in os.environ.items()
               if not key.startswith("WATERPRINT_") and key != "PYTHONPATH"}
        env.update(WATERPRINT_API_TOKEN=events.W2_TOKEN, PYTHONDONTWRITEBYTECODE="1")
        self.lines: list[dict[str, Any]] = []
        self.stderr = ""
        self._cond = threading.Condition()
        self._proc = subprocess.Popen(
            [sys.executable, "-B", "-I", str(tmp_path / "f5-child.py"), str(_SERVER_ROOT),
             json.dumps(cfg)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            cwd=tmp_path, env=env)
        self._threads = (threading.Thread(target=self._read, daemon=True),
                         threading.Thread(target=self._drain, daemon=True))
        for thread in self._threads:
            thread.start()

    def _read(self) -> None:
        for line in self._proc.stdout:
            try:
                item = json.loads(line)
            except ValueError:
                item = {"ipc": "raw", "text": line.rstrip()}
            with self._cond:
                self.lines.append(item)
                self._cond.notify_all()
        with self._cond:
            self.lines.append({"ipc": "eof"})
            self._cond.notify_all()

    def _drain(self) -> None:
        self.stderr = self._proc.stderr.read()

    def send(self, **item: Any) -> None:
        self._proc.stdin.write(json.dumps(item) + "\n")
        self._proc.stdin.flush()

    def wait(self, hold: Callable[[dict[str, Any]], bool], what: str) -> dict[str, Any]:
        """等到满足谓词的 IPC 行；子进程先退或超时即带诊断失败（不猜时序）。"""
        deadline = time.monotonic() + _LIMIT
        with self._cond:
            while True:
                for item in self.lines:
                    if hold(item):
                        return {key: value for key, value in item.items() if key != "ipc"}
                exited = any(line.get("ipc") == "eof" for line in self.lines)
                if exited or self._proc.poll() is not None:
                    raise AssertionError(f"{what}：子进程先退出 rc={self._proc.poll()}\n{self.diagnose()}")
                rest = deadline - time.monotonic()
                if rest <= 0:
                    raise AssertionError(f"{what}：{_LIMIT}s 未到达\n{self.diagnose()}")
                self._cond.wait(min(rest, 1.0))

    def diagnose(self) -> str:
        with self._cond:
            return json.dumps(self.lines[-30:], default=str) + "\nstderr: " + self.stderr[-3000:]

    def listen(self) -> None:
        """等到端口可连（或早亡即失败）。"""
        deadline = time.monotonic() + _LIMIT
        while time.monotonic() < deadline and self._proc.poll() is None:
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.5):
                    return
            except OSError:
                time.sleep(0.05)
        raise AssertionError(f"子进程未在 {_LIMIT}s 内监听 rc={self._proc.poll()}\n{self.diagnose()}")

    def hold(self, cut: str) -> None:
        """置位屏障并等到子进程确认（其后的操作日志即本切点现场）。"""
        self.send(op="arm", cut=cut)
        self.wait(lambda item: item == {"ipc": "armed", "cut": cut}, f"ARM {cut}")

    def rotate(self, backup: Path) -> dict[str, Any]:
        """发起轮转并等「已到」屏障（子进程随即阻塞到强停）。"""
        self.send(op="rotate", backup=str(backup))
        return self.wait(lambda item: item.get("ipc") == "reached", "轮转屏障")

    @property
    def journal(self) -> list[tuple[str, str]]:
        return [(item["kind"], item["target"]) for item in self.lines if item.get("ipc") == "op"]

    def kill(self) -> int:
        """父进程强停（SIGKILL）并交回真实退出码。"""
        self._proc.kill()
        code = self._proc.wait(timeout=30)
        for thread in self._threads:
            thread.join(timeout=10)
        for stream in (self._proc.stdin, self._proc.stdout, self._proc.stderr):
            stream.close()
        return code


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class Evidence:
    """证据落盘：仓外目录由调用方经环境变量给出，缺省落 tmp_path；不带凭据。"""

    LEDGER = ("scenario", "cut", "utc", "root", "project", "version", "C", "D", "W", "seq",
              "envelope_sha256", "ack", "receipt_sha256", "cas", "segment_id", "frame", "applied", "status")

    def __init__(self, tmp_path: Path) -> None:
        self.root = Path(os.environ.get("WP2_F5_EVIDENCE_DIR") or tmp_path / "f5-evidence")
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, *parts: str) -> Path:
        target = self.root.joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def json(self, name: str, payload: object) -> None:
        self.path(name).write_text(json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")

    def text(self, name: str, text: str) -> None:
        self.path(name).write_text(text, encoding="utf-8")

    def response(self, name: str, method: str, path: str, response: Any) -> None:
        """原始响应头与无凭据正文（不记请求头与查询串）。"""
        head = "".join(f"{key}: {value}\n" for key, value in response.headers.items())
        self.text(f"raw-frames/{name}.txt",
                  f"{method} {path.split('?', maxsplit=1)[0]} -> {response.status_code}\n{head}\n"
                  + response.content.decode("utf-8", "replace") + "\n")

    def ledger(self, **row: object) -> None:
        target = self.root / "sql-ledger.tsv"
        fresh = not target.exists()
        with target.open("a", encoding="utf-8") as handle:
            handle.write("".join(f"{column}\t" for column in self.LEDGER) * fresh + "\n" * fresh)
            handle.write("".join(f"{row.get(column, '')}\t" for column in self.LEDGER) + "\n")


def wal_summary(path: Path) -> dict[str, Any]:
    """独立解析 WAL：按头部盐值认有效帧，提交帧＝帧头提交页数非零。"""
    raw = path.read_bytes() if path.exists() else b""
    if len(raw) < 32:
        return {"bytes": len(raw), "frames": 0, "commits": []}
    _magic, _version, page, sequence, salt1, salt2, _c1, _c2 = struct.unpack(">8I", raw[:32])
    size, commits, valid = 24 + page, [], 0
    for index in range((len(raw) - 32) // size):
        head = struct.unpack(">6I", raw[32 + index * size:32 + index * size + 24])  # 帧头 24 字节
        if (head[2], head[3]) != (salt1, salt2):
            break
        valid = index + 1
        if head[1]:
            commits.append(index + 1)
    return {"bytes": len(raw), "page": page, "checkpoint_seq": sequence,
            "frames": valid, "commits": commits}


def copy_sql(work: Path) -> dict[str, Any]:
    """强停现场工作副本上的独立 SQL（显式 BEGIN 固定快照；原现场不动）。"""
    conn = sqlite3.connect(work / "waterprint.db")
    try:
        conn.execute("BEGIN")
        state = {
            "checkpoint": conn.execute(
                "SELECT archived_through, delivered_through, tip_id, rotation_id, write_hold"
                " FROM event_checkpoint").fetchall(),
            "segments": conn.execute(
                "SELECT segment_id, first_seq, last_seq, previous_id FROM event_segments"
            ).fetchall(),
            "watermark": conn.execute("SELECT high FROM event_clock").fetchone()[0],
        }
        for table in ("events", "event_evidence"):
            state[table] = [row[0] for row in conn.execute(f"SELECT seq FROM {table} ORDER BY seq")]
        state["outbox"] = conn.execute("SELECT seq, delivered_at IS NOT NULL FROM outbox ORDER BY seq").fetchall()
        conn.execute("ROLLBACK")
        return state
    finally:
        conn.close()


def cold_rows(store: Path, segment_id: str) -> dict[int, bytes]:
    """独立读最终段数据文件：按信封自身 seq 索引原字节（不经产品读取器）。"""
    data = (store / "event-archive" / "segments" / segment_id / "events.ndjson").read_bytes()
    return {json.loads(line)["seq"]: line for line in data.splitlines()}


def preserve(tmp_path: Path, ev: Evidence, name: str) -> dict[str, Any]:
    """重开前保全现场：原样复制 DB/WAL/SHM，在工作副本上读 SQL，列暂存与段文件并留样。

    文件清单每项＝（根相对路径、大小、SHA-256、inode、链接数）。
    """
    store, work = tmp_path / "f5-store", tmp_path / f"scene-{name}"
    work.mkdir()
    for suffix in ("", "-wal", "-shm"):
        source = store / f"waterprint.db{suffix}"
        if source.exists():
            shutil.copy2(source, ev.path("wal", name, source.name))
            shutil.copy2(source, work / source.name)
    summary = wal_summary(ev.path("wal", name, "waterprint.db-wal"))
    ev.json(f"wal/{name}/summary.json", summary)
    items = []
    for base in ("staging", "event-archive"):
        folder = store / base
        for path in sorted(folder.rglob("*")) if folder.is_dir() else ():
            if path.is_file():
                info, relative = path.stat(), path.relative_to(store).as_posix()
                items.append((relative, info.st_size, hashlib.sha256(path.read_bytes()).hexdigest(),
                              info.st_ino, info.st_nlink))
                shutil.copy2(path, ev.path("segments", name, relative))
    return {"wal": summary, "sql": copy_sql(work), "files": items}
