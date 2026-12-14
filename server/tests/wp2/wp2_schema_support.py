"""municipal 存储拆件支撑（W2）：账本读取、旧格式建样、破坏助手、v3 摘要对照与切点机件。

输入:  隔离 tmp 根、随包静态迁移 SQL、独立 sqlite3 连接、自有可回收子进程
      （SQL trace 屏障确认＋SIGKILL——期望面不经生产代码；期望值登记处=
       docs/norms/municipal-storage.md SQL 生效段）
输出:  _sql（immutable 只读连接——仅限已合入 WAL、封闭不变的旧版账本；
       活库观察一律用 wp2_sql_observers.sql_ro）、_ledger（账本行＋
       user_version 独立 SELECT）、_ready_root/_tamper_root/_corrupt_middle
      （旧格式建样与破坏助手，自 test_storage.py 按职责迁出——原 API 经
       test_storage 再导出保留接缝，原 nodeid 与断言语义零损失）、
       _KNOWN_TABLES（历史 v2 表闭集）、V3_TABLES/V3_EXPLICIT_INDEXES
      （缺省 v3 表/索引闭集）、migration_sql_sha256（独立 hashlib 复算
       迁移文件原字节摘要——外部 sha256sum 同式，不调生产判定）、
       run_v3_cut（v3 账本前后子进程切点机件——COMMIT 前屏障回滚面/
       COMMIT 后硬退面，装置全在调用方 tmp_path 用后即清）；不收集
       nodeid——仅供 test_storage/test_storage_cuts/test_event_migration
       显式导入
"""

# ══════════════════════════════════════════════════════════════════
# 规格：norms municipal-storage.md SQL/CAS 生效段＋WP2-B4 设计 §3.2/§8.1
# （拆件行）。迁移样本两族：显式钉版建样（_ready_root(target) 语义不变，
# 缺省钉 v2——历史 v2 核对不随 003 演进）与破坏助手（_tamper_root 独立连
# 接改库构造拒启现场、_corrupt_middle 保头截断中段）。v3 摘要对照：账本
# sql_sha256 期望=对随包 SQL 文件原字节的独立 sha256（与 norms 手排行同
# 值），不从产品 _load_sql 反算。切点机件先例=test_storage_cuts._run_cut
# 与 test_idempotency F2（外部确认屏障，不用 sleep、不用生产 failpoint）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import contextlib
import hashlib
import os
import select
import signal
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

from waterprint_server.services.municipal_migration import migrate_store

_MIGRATION_DIR = Path(__file__).resolve().parents[2] / "waterprint_server" / "services" / "municipal_migrations"

# norms SQL/CAS 手排账本值（原字节 SHA-256，外部 sha256sum 同值；W2 增 003 行）。
_SHA001 = "274622ec8ffef8a3ba884d135e97dfad75ef62ab485cf0ace8dcc0d4ffef5ec2"
_SHA002 = "01a57a30a9564abd8b171fbe25d56d38f95be9fcd41ab1691211549999eb7c8a"

# 历史 v2 表闭集（恰 14；norms SQL/CAS 手排）与缺省 v3 表闭集（恰 17）。
_KNOWN_TABLES = frozenset({
    "schema_version", "store_meta", "event_clock", "insert_clock", "actor_acl_epoch",
    "projects", "project_access", "aggregates", "versions", "blob_refs",
    "boundary_catalog", "receipts", "events", "outbox",
})
V3_TABLES = _KNOWN_TABLES | {"event_evidence", "event_segments", "event_checkpoint"}
V3_EXPLICIT_INDEXES = frozenset({
    "events_project_seq", "outbox_pending_seq", "projects_created_id", "aggregates_listing",
})


@contextlib.contextmanager
def _sql(db: Path) -> Iterator[sqlite3.Connection]:
    """独立只读连接（immutable；仅限已合入 WAL、封闭不变的旧版账本）。"""
    conn = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    try:
        yield conn
    finally:
        conn.close()


def _ledger(db: Path) -> tuple[list[tuple[int, str, str]], int]:
    """账本行＋user_version（独立 SELECT；norms 手排对照面）。"""
    with _sql(db) as conn:
        rows = [(int(r[0]), str(r[1]), str(r[2])) for r in conn.execute("SELECT version, name, sql_sha256 FROM schema_version ORDER BY version")]
        return rows, int(conn.execute("PRAGMA user_version").fetchone()[0])


def migration_sql_sha256(name: str) -> str:
    """迁移文件原字节独立摘要（hashlib——外部 sha256sum 同式对照）。"""
    return hashlib.sha256((_MIGRATION_DIR / name).read_bytes()).hexdigest()


def _ready_root(tmp_path: Path, name: str, *, target: int | None = 2) -> Path:
    """就地就绪化一个存储根（缺省显式钉 v2——历史账本不随默认版演进）。"""
    root = tmp_path / name
    root.mkdir()
    migrate_store(root, target=target)
    return root


def _tamper_root(
    tmp_path: Path, name: str, statements: list[str], user_version: int, *, target: int = 2
) -> Path:
    """就绪后直接改库（独立连接）构造负例现场（norms 拒启清单）；钉版可换。"""
    root = _ready_root(tmp_path, name, target=target)
    conn = sqlite3.connect(root / "waterprint.db")
    for statement in statements:
        conn.execute(statement)
    conn.execute(f"PRAGMA user_version = {user_version}")
    conn.commit()
    conn.close()
    return root


def _corrupt_middle(db: Path) -> None:
    """保文件头、截断中段（物理损坏载体；norms「坏库拒启」——页链断裂）。"""
    raw = db.read_bytes()
    db.write_bytes(raw[: len(raw) * 3 // 4])


_V3_CUT_DRIVER = r'''
import os, sqlite3, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
barrier, root = sys.argv[2], Path(sys.argv[3])
def reached():  # IPC「已到」信号＋阻塞等 SIGKILL（无随机 sleep）
    print("REACHED " + barrier, flush=True)
    sys.stdin.buffer.read(1)
from waterprint_server.services.municipal_migration import migrate_store
root.mkdir(parents=True, exist_ok=True)
from waterprint.contracts.canonical_json import canonicalize_json
from waterprint.contracts.event_envelope import EventAggregate, EventEnvelope, EventType
from waterprint.contracts.event_payloads_domain import DesignRevisionCreated
migrate_store(root, target=2)
probe = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"  # 驱动内合法手排信封（迁移数据步逐条验）
payload = DesignRevisionCreated(project_id=probe, process_design_id=probe, design_revision_id=probe, revision=1, base_revision_id=None, process_hash="0" * 64, actor_id="cut-probe", request_id="cut-probe")
blob = canonicalize_json(EventEnvelope(seq=1, type=EventType.DESIGN_REVISION_CREATED, schema_version="1.0.0", aggregate=EventAggregate(type="DesignRevision", id=probe), payload=payload, occurred_at="2026-12-13T00:00:00.000000Z").model_dump(mode="json"))
con = sqlite3.connect(root / "waterprint.db", isolation_level=None)  # v2 原态真实未发事件
con.execute("PRAGMA wal_autocheckpoint=0")  # 已提交帧只存 -wal（旧 WAL 提交保留面）
con.execute("BEGIN IMMEDIATE")
con.execute("UPDATE event_clock SET high = 1 WHERE id = 0")
con.execute("INSERT INTO events (seq, project_id, envelope_bytes) VALUES (1, ?, ?)", (probe, blob))
con.execute("INSERT INTO outbox (seq, delivered_at) VALUES (1, NULL)")
con.execute("COMMIT")
con.close()
if barrier == "before-ledger":  # 003 事务内切点：账本行/user_version 写到即杀（回滚面）
    original_connect = sqlite3.connect
    def traced(*args, **kwargs):
        conn = original_connect(*args, **kwargs)
        conn.set_trace_callback(lambda sql: reached() if "PRAGMA user_version = 3" in sql else None)
        return conn
    sqlite3.connect = traced
    migrate_store(root)
    print("UNREACHED", flush=True)
else:  # after-ledger：v3 完整提交后进程中断（重开不得重跑/重种）
    migrate_store(root)
    print("COMMITTED after-ledger", flush=True)
    os._exit(0)
'''


def run_v3_cut(tmp_path: Path, barrier: str, root: Path) -> None:
    """提交前只在屏障处强停；提交后同时核对提交标记与子进程自身退出码。"""
    if barrier not in {"before-ledger", "after-ledger"}:
        raise ValueError(f"未知迁移切点：{barrier}")
    script = tmp_path / f"v3-cut-driver-{barrier}.py"
    script.write_text(_V3_CUT_DRIVER, encoding="utf-8")
    server_root = Path(__file__).resolve().parents[2]
    argv = [sys.executable, "-I", str(script), str(server_root), barrier, str(root)]
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            if barrier == "after-ledger":
                out, err = proc.communicate(timeout=90)
                assert proc.returncode == 0 and out == b"COMMITTED after-ledger\n", (
                    f"提交后切点证据不符：退出码={proc.returncode}，标记={out!r}，错误={err[-2000:]!r}"
                )
                return
            assert proc.stdout is not None
            readable, _, _ = select.select([proc.stdout], [], [], 90.0)
            # 驱动以一次短写发送标记；不用 readline 等待残缺标记的换行。
            marker = os.read(proc.stdout.fileno(), 128) if readable else b""
            assert marker == b"REACHED before-ledger\n", f"提交前屏障未到达：{marker!r}"
            proc.kill()
            assert proc.wait(timeout=30) == -signal.SIGKILL
        except subprocess.TimeoutExpired as exc:
            raise AssertionError(f"迁移切点等待超时（{barrier}）") from exc
        finally:
            if proc.returncode is None:
                proc.kill()
                proc.wait(timeout=30)
