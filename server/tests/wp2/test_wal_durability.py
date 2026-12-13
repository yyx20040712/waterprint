"""municipal WAL 耐久性镜像测试：崩溃残留侧车经迁移重开不得丢已提交帧。

输入:  waterprint_server services/municipal_migration、净化隔离 tmp 根、
       受控子进程（COMMIT 后 os._exit 硬退模拟崩溃连接未关闭——测试树注入，
       无生产 failpoint、无随机 sleep、无真信号竞态）
输出:  断言——期望唯一登记处=docs/norms/municipal-storage.md SQL 生效段
       （独立 SELECT 直读，不调生产判定或产品常量反算）；两不变量＝已提交
       计数保持（high/events/outbox）＋就绪根无 -wal/-shm 残留
"""

# ══════════════════════════════════════════════════════════════════
# 规格：崩溃残留 WAL 耐久性。上一持有者未净关闭（连接未 close 即消亡）时，
# 已提交帧仍在 -wal；迁移重开（已就绪路径）必须先合入再清侧车，不许盲删。
# 子进程经 -I 隔离解释器执行；COMMIT 返回即断言提交已确认，随后硬退跳过
# 一切关闭钩子（SQLite 末连接净关闭才触发的自动 checkpoint 被排除）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from waterprint_server.services.municipal_migration import migrate_store

# 子进程驱动：建提交后立即硬退，留下含已提交帧的 WAL（手排期望计数 1/1/1）。
_CHILD = r'''
import os, sqlite3, sys
from pathlib import Path
con = sqlite3.connect(Path(sys.argv[1]) / "waterprint.db", isolation_level=None)
con.execute("PRAGMA wal_autocheckpoint=0")
con.execute("BEGIN IMMEDIATE")
con.execute("UPDATE event_clock SET high = 1 WHERE id = 0")
con.execute("INSERT INTO events (seq, project_id, envelope_bytes) VALUES (1, ?, ?)",
            ("wal-durability-child", b"committed-frame-probe"))
con.execute("INSERT INTO outbox (seq, delivered_at) VALUES (1, NULL)")
con.execute("COMMIT")
os._exit(0)  # 跳过连接净关闭：已提交帧只存在于 -wal
'''


def _probe_counts(root: Path) -> tuple[int, int, int]:
    """只读直读三项计数（high/事件数/待发数；独立 SELECT，不经生产判定）。"""
    import sqlite3

    db = root / "waterprint.db"
    con = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)
    try:
        row = con.execute(
            "SELECT high, (SELECT COUNT(*) FROM events),"
            " (SELECT COUNT(*) FROM outbox) FROM event_clock"
        ).fetchone()
    finally:
        con.close()
    assert row is not None
    return int(row[0]), int(row[1]), int(row[2])


def test_crash_residual_wal_survives_ready_reopen(tmp_path: Path) -> None:
    """崩溃残留 WAL 下的已就绪重开：已提交帧合入、就绪根零侧车残留。"""
    root = tmp_path / "store"
    root.mkdir()
    assert migrate_store(root, target=2) == 2  # 显式钉 v2：历史复现库不随 003 演进
    script = tmp_path / "child_driver.py"
    script.write_text(_CHILD, encoding="utf-8")
    subprocess.run(
        [sys.executable, "-I", "-B", str(script), str(root)],
        check=True,
        capture_output=True,
        text=True,
    )
    wal = root / "waterprint.db-wal"
    assert wal.is_file() and wal.stat().st_size > 0  # 崩溃残留确实在场
    assert _probe_counts(root) == (1, 1, 1)  # 提交经只读面可见=已确认
    assert migrate_store(root, target=2) == 2  # 已就绪路径重开（同钉 v2）
    # 就绪清单不变量在返回后立即断言：WAL 库的只读探针连接自身会重建空侧车
    assert not list(root.glob("*-wal")) and not list(root.glob("*-shm"))  # norms 就绪清单
    assert _probe_counts(root) == (1, 1, 1)  # 帧不得丢（缺陷形态=(0,0,0)）
