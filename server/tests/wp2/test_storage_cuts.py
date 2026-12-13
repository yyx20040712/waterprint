"""municipal 故障注入拆件：f1 迁移/CAS 断点矩阵与受控子进程屏障。

输入:  waterprint_server services/municipal_*（存储件）、净化隔离 tmp 根、
       受控子进程（IPC 屏障确认＋SIGKILL——测试树注入，无生产 failpoint、
       无随机 sleep；同根惯例显式导入 test_storage.py 私有上下文——不 import
       其他 test_* 函数、不加 conftest、不重复收集）
输出:  断言结果——期望唯一登记处=docs/norms/municipal-storage.md SQL/CAS 生
       效段（独立 SELECT/独立文件读取/hashlib 对照，不调生产判定或产品常量
       反算；自 test_storage.py 按职责迁出，nodeid 与断言零变化——W2 拆件）
"""

# ══════════════════════════════════════════════════════════════════
# 规格：norms SQL/CAS 组 F1 断点表（7 nodeid 均不充当业务锚）。夹具仅本件
# 私有（_DRIVER/_run_cut 自原件同义迁出）；F1 屏障=子进程内 patch
# os.write/os.fsync/os.link/sqlite3.connect 发「已到」信号后阻塞等 SIGKILL；
# 屏障未到达=失败（变异「去掉 fsync/link」的红证形态）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import select
import subprocess
import sys
import time
from pathlib import Path
from pathlib import Path as _Path

import pytest

sys.path.insert(0, str(_Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）

from test_storage import _ledger, _sql

from waterprint_server.services.municipal_blob import BlobStore
from waterprint_server.services.municipal_migration import StoreFormatError, migrate_store
from waterprint_server.services.municipal_runtime import StoreIntegrityError

_SERVER_ROOT = Path(__file__).resolve().parents[2]
_PAYLOAD = b"f1-cas-payload-W1-barrier-bytes"

_DRIVER = r'''
import hashlib, os, sqlite3, sys
from pathlib import Path
sys.path.insert(0, sys.argv[5])
scenario, barrier, root = sys.argv[1], sys.argv[2], Path(sys.argv[3])
payload = bytes.fromhex(sys.argv[4])
def reached():  # IPC「已到」信号＋阻塞等 SIGKILL（无随机 sleep）
    print("REACHED " + barrier, flush=True)
    sys.stdin.buffer.read(1)
from waterprint_server.services.municipal_migration import migrate_store
root.mkdir(parents=True, exist_ok=True)
if scenario == "cas":
    from waterprint_server.services.municipal_blob import BlobStore
    migrate_store(root)
    prefix = hashlib.sha256(payload).hexdigest()[:2]
    (root / "blobs" / "sha256" / prefix).mkdir(parents=True, exist_ok=True)
    (root / "staging").mkdir(exist_ok=True)
    real_write, real_fsync, real_link, calls = os.write, os.fsync, os.link, 0
    if barrier == "partial":
        def write(fd, data):
            real_write(fd, data[: len(data) // 2])
            reached()
        os.write = write
    else:
        cut_at = {"before-file-fsync": 1, "before-dir-fsync": 3, "after-dir-fsync": 3}.get(barrier)
        def fsync(fd):
            global calls
            calls += 1
            if cut_at == calls and barrier != "after-dir-fsync":
                reached()
            out = real_fsync(fd)
            if cut_at == calls and barrier == "after-dir-fsync":
                reached()
            return out
        os.fsync = fsync
        if barrier == "after-publish":
            def link(src, dst, **kwargs):
                real_link(src, dst, **kwargs)
                reached()
            os.link = link
    BlobStore(root).publish(payload)
    print("UNREACHED", flush=True)
else:
    base, final = int(sys.argv[6]), int(sys.argv[7])
    migrate_store(root, target=base)
    needle = ("CREATE TABLE event_evidence" if base == 2 else "CREATE TABLE project_access") if barrier == "ddl" else "PRAGMA user_version = %d" % final
    original_connect = sqlite3.connect
    def traced(*args, **kwargs):
        conn = original_connect(*args, **kwargs)
        conn.set_trace_callback(lambda sql: reached() if needle in sql else None)
        return conn
    sqlite3.connect = traced
    migrate_store(root, target=final)
    print("UNREACHED", flush=True)
'''


def _run_cut(  # noqa: PLR0913  # 断点参数面（场景/屏障/装置根/载荷/钉版——设计 §8.1 拆件行）
    tmp_path: Path, scenario: str, barrier: str, root: Path, payload: bytes, *, base: int = 1, final: int = 2,
) -> None:
    """受控子进程断点：IPC 确认到达屏障后 SIGKILL（外部确认，不靠 sleep；迁移面带钉版）。"""
    script = tmp_path / f"cut-driver-{scenario}-{barrier}.py"
    script.write_text(_DRIVER, encoding="utf-8")
    argv = [sys.executable, "-I", str(script), scenario, barrier, str(root), payload.hex(), str(_SERVER_ROOT), str(base), str(final)]
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 60.0
    while True:
        readable, _, _ = select.select([proc.stdout], [], [], 1.0)
        if readable and proc.stdout.readline().startswith("REACHED"):
            break
        if proc.poll() is not None:
            err = proc.stderr.read()
            proc.kill()
            pytest.fail(f"子进程早退（{scenario}/{barrier}）：{err[-2000:]}")
        if time.monotonic() > deadline:  # 屏障未到达=协议顺序被破坏（变异红证形态）
            proc.kill()
            proc.wait(timeout=30)
            pytest.fail(f"屏障未到达（{scenario}/{barrier}）")
    proc.kill()
    proc.wait(timeout=30)


@pytest.mark.parametrize("barrier", ["ddl", "version-marker"])
def test_f1_migration_cut(tmp_path: Path, barrier: str) -> None:
    """升级中断（001→002 切点）：重开只见完整旧版或完整新版（无半升）；备份旧态可核可还原。"""
    root = tmp_path / "store"
    _run_cut(tmp_path, "migration", barrier, root, b"")
    rows, uv = _ledger(root / "waterprint.db")
    assert [r[0] for r in rows] == [1] and uv == 1  # 完整旧版（回滚面）
    with _sql(root / "waterprint.db") as conn:
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='projects'").fetchall()
    backup = root / "backup-pre-upgrade-v1.db"
    assert backup.is_file() and _ledger(backup) == (rows, uv)  # 备份=旧根可还原
    assert migrate_store(root, target=2) == 2 and _ledger(root / "waterprint.db")[0][-1][0] == 2  # 收敛完整新版（复开显式钉 v2）


@pytest.mark.parametrize("barrier", ["ddl", "version-marker"])
def test_f1_migration_cut_v3(tmp_path: Path, barrier: str) -> None:
    """002→003 升级中断：重开只见完整 v2 或完整 v3；备份=v2 可核（老比较不换 >=2）。"""
    root = tmp_path / "store"
    _run_cut(tmp_path, "migration", barrier, root, b"", base=2, final=3)
    rows, uv = _ledger(root / "waterprint.db")
    assert [r[0] for r in rows] == [1, 2] and uv == 2  # 完整旧版（回滚面；无 v3 半表）
    with _sql(root / "waterprint.db") as conn:
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='event_evidence'").fetchall()
    backup = root / "backup-pre-upgrade-v2.db"
    assert backup.is_file() and _ledger(backup) == (rows, uv)  # 备份=v2 旧根可还原
    assert migrate_store(root) == 3 and _ledger(root / "waterprint.db")[0][-1][0] == 3  # 当前默认路径收敛 v3


@pytest.mark.parametrize(
    "barrier", ["partial", "before-file-fsync", "after-publish", "before-dir-fsync", "after-dir-fsync"]
)
def test_f1_cas_cut(tmp_path: Path, barrier: str) -> None:
    """CAS 发布断点：staging/final 逐差＋SQL 引用恒零（norms SQL/CAS 手排表）。"""
    root = tmp_path / "store"
    _run_cut(tmp_path, "cas", barrier, root, _PAYLOAD)
    digest = hashlib.sha256(_PAYLOAD).hexdigest()
    bucket = root / "blobs" / "sha256" / digest[:2] / digest
    staging = list((root / "staging").iterdir())
    if barrier == "partial":
        assert len(staging) == 1 and staging[0].read_bytes() == _PAYLOAD[: len(_PAYLOAD) // 2]
        assert not bucket.exists()
    elif barrier == "before-file-fsync":
        assert len(staging) == 1 and staging[0].read_bytes() == _PAYLOAD and not bucket.exists()
    elif barrier == "after-publish":
        assert len(staging) == 1 and bucket.read_bytes() == _PAYLOAD
        assert staging[0].stat().st_ino == bucket.stat().st_ino  # link 同 inode
    else:
        assert staging == [] and bucket.read_bytes() == _PAYLOAD  # staging 已 unlink，final 持久
    with _sql(root / "waterprint.db") as conn:  # SQL 引用差：断点面恒零
        assert conn.execute("SELECT count(*) FROM blob_refs WHERE digest = ?", (digest,)).fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM versions").fetchone()[0] == 0
