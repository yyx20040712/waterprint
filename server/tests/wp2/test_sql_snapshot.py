"""sql_ro 持锁一致快照针对性用例（m1 整改镜像：读窗内他连接提交不可见）。

输入:  隔离真实 lifespan app（支撑件 open_isolated——迁移后 store 含全表）＋
       独立 sqlite3 写连接（测试侧受控提交）
输出:  断言——sql_ro 读窗＝同一快照：窗内首读后另一连接提交，同窗复读仍见
       首读值（修复前红＝无显式 BEGIN，每条 SELECT 各自取最新已提交快照）
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）

from wp2_case_layout_support import open_isolated, sql_ro


def test_sql_ro_window_is_consistent_snapshot(tmp_path: Path) -> None:
    """读窗内另一连接提交，观察值仍属同一快照（WAL 读窗一致性）。"""
    with open_isolated(tmp_path) as (_client, runtime):
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        with sql_ro(db) as conn:
            before = conn.execute("SELECT count(*) FROM blob_refs").fetchone()[0]
            writer = sqlite3.connect(db)
            try:
                writer.execute("BEGIN IMMEDIATE")  # 另一连接提交（WAL 允许读写并行）
                writer.execute("INSERT INTO blob_refs (digest, byte_length) VALUES (?, ?)",
                               ("f" * 64, 1))
                writer.commit()
            finally:
                writer.close()
            after = conn.execute("SELECT count(*) FROM blob_refs").fetchone()[0]
        assert after == before  # 同一读窗＝同一快照（他连接已提交仍不可见）
