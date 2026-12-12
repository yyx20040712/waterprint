"""municipal 独立 SQL 状态观察机件（不收集 nodeid 的同目录支撑件）。

输入:  store 内 waterprint.db 路径（迁移后的受控库；期望面不经生产代码）
输出:  sql_ro（显式 BEGIN 持锁一致读快照——读窗内他连接提交不可见，出口回
       滚并关闭）、state_of（版本/回执/事件/outbox/头/目录/指针独立 SELECT
       投影）、cas_path（摘要分桶 CAS 物理路径定位）——供 test_versions/
       test_version_matrices/test_sql_snapshot 显式导入
"""

# ══════════════════════════════════════════════════════════════════
# 规格：norms VER/SQL 独立 SELECT 面（b3 整改 m1 拆件 2026-12-13——自
# wp2_case_layout_support 按职责迁出）。
# 【一致快照】sql_ro＝mode=ro 连接后显式 BEGIN：窗内首条 SELECT 固定快照，
#   他连接此后提交在本窗不可见；出口 ROLLBACK 并 close（读事务即弃）。
#   不用 immutable——WAL 自动 checkpoint 重写主文件时会撕裂读。
# 【独立期望】期望值=独立 SELECT（不调 server 产品判定、不反算随机值——
#   UUIDv4/token/时间戳只检文法与关系）。
# ══════════════════════════════════════════════════════════════════

import contextlib
import sqlite3
from collections.abc import Iterator
from pathlib import Path


@contextlib.contextmanager
def sql_ro(db: Path) -> Iterator[sqlite3.Connection]:
    """独立只读连接＋显式 BEGIN（持锁一致快照——读窗内他连接提交不可见）。"""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    begun = False
    try:
        conn.execute("BEGIN")  # 窗内首条 SELECT 固定快照（非 BEGIN 语句本身）
        begun = True
        yield conn
    finally:
        if begun:
            conn.execute("ROLLBACK")  # 读事务即弃（mode=ro 无写副作用）
        conn.close()


def state_of(db: Path, kind: str = "ProcessDesign") -> dict[str, object]:
    """独立 SQL 观察（版本/回执/事件/outbox/头/目录/指针——norms 独立 SELECT 面）。"""
    with sql_ro(db) as conn:
        return {
            "versions": conn.execute(
                "SELECT version_id, revision, prior_id, blob_digest, byte_length,"
                " edit_digest, domain_hash, token, boundary_signature,"
                " source_design_version_id, geometry_fingerprint FROM versions"
                " WHERE kind = ? ORDER BY revision", (kind,)).fetchall(),
            "receipts": conn.execute("SELECT count(*) FROM receipts").fetchone()[0],
            "events": conn.execute("SELECT seq, envelope_bytes FROM events ORDER BY"
                                   " seq").fetchall(),
            "outbox": conn.execute(
                "SELECT seq, delivered_at FROM outbox ORDER BY seq").fetchall(),
            "head": conn.execute("SELECT head_version_id, head_revision FROM aggregates"
                                 " WHERE kind = ?", (kind,)).fetchone(),
            "catalog": conn.execute("SELECT signature, interface_digest FROM"
                                    " boundary_catalog").fetchall(),
            "blob_refs": conn.execute("SELECT digest, byte_length FROM blob_refs").fetchall(),
            "clock": conn.execute("SELECT high FROM event_clock WHERE id = 0").fetchone()[0],
        }


def cas_path(store_root: Path, digest: str) -> Path:
    """CAS 物理路径定位（摘要分桶——norms SQL/CAS 手排）。"""
    return store_root / "blobs" / "sha256" / digest[:2] / digest
