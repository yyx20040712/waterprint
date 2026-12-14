"""W6 事件归档测试支撑（不收集 nodeid 的同目录支撑件）。

输入:  隔离活动根、目标备份根、tmp_path 与真实产品事件写面
输出:  make_backup——独立 SQLite 一致备份及按备份 DB 复制的 CAS/已承诺段；
       open_archive——真实 create_app/TestClient 与隔离缩窗；事件时刻样本和
       独立 SQL/文件观察助手。所有 C/D/W 均由产品写、投递、归档路径产生。
"""

# 规格：docs/norms/municipal-events-archive.md 全册及 municipal-events.md H2/H3。
# 备份清单只含规范字段；COMPLETE 最后写入。不得用活动库路径、硬链接、侧车、
# verified=True 或直接 UPDATE C/D 代替真实备份与投递。缩窗只改隔离假设清单。

from __future__ import annotations

import contextlib
import hashlib
import json
import shutil
import sqlite3
import stat
import uuid
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import Any

import wp2_event_support as events
from fastapi.testclient import TestClient
from waterprint.contracts.canonical_json import canonicalize_json
from waterprint.contracts.event_envelope import EventAggregate, EventType
from waterprint.contracts.event_payloads_domain import DesignRevisionCreated
from wp2_sql_observers import cas_path, sql_ro

from waterprint_server.municipal import create_app
from waterprint_server.services.municipal_events import EventWriter

_PKG_SRC = Path(__file__).resolve().parents[3] / "data" / "municipal"
_SEGMENT_FILES = ("events.ndjson", "index.ndjson", "manifest.json", "SEALED")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 128), b""):
            digest.update(block)
    return digest.hexdigest()


def _copy_regular(source: Path, destination: Path) -> dict[str, object]:
    """逐分量只收普通文件；复制字节而非链接，返回清单证据。"""
    info = source.lstat()
    assert stat.S_ISREG(info.st_mode) and not stat.S_ISLNK(info.st_mode), source
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    assert source.stat().st_ino != destination.stat().st_ino
    return {"size": destination.stat().st_size, "sha256": _sha256(destination)}


def _relative(root: Path, path: Path) -> str:
    relative = PurePosixPath(path.relative_to(root).as_posix())
    assert not relative.is_absolute() and ".." not in relative.parts
    return relative.as_posix()


@contextlib.contextmanager
def _immutable_ro(db: Path) -> Iterator[sqlite3.Connection]:
    """只读静态备份；immutable 防止普通只读连接新建 SQLite 侧车。"""
    conn = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    try:
        yield conn
    finally:
        conn.close()


def make_backup(root: Path, dest: Path) -> Path:  # noqa: PLR0915  # 完整备份协议顺序及逐项物证
    """生成可独立打开的完整备份，返回备份根。

    SQLite Connection.backup 固定一致快照；随后只按备份 DB 的 blob_refs 与
    event_segments 复制普通文件。manifest 绑定全部字节，COMPLETE 绑定清单摘要。
    """
    root = root.absolute()
    dest = dest.absolute()
    assert root != dest and not dest.is_relative_to(root) and not root.is_relative_to(dest)
    dest.mkdir(parents=True)
    source_db = root / "waterprint.db"
    backup_db = dest / "waterprint.db"
    source = sqlite3.connect(f"file:{source_db}?mode=ro", uri=True)
    target = sqlite3.connect(backup_db)
    try:
        source.backup(target)
        target.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        assert target.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert target.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        target.close()
        source.close()
    assert backup_db.stat().st_ino != source_db.stat().st_ino
    assert not any(Path(f"{backup_db}{suffix}").exists() for suffix in ("-wal", "-shm"))

    with _immutable_ro(backup_db) as conn:
        root_id = str(conn.execute("SELECT root_id FROM store_meta WHERE id = 0").fetchone()[0])
        ledger = [dict(zip(
            ("version", "name", "sql_sha256", "applied_at", "min_reader", "min_writer"),
            row, strict=True,
        )) for row in conn.execute(
            "SELECT version, name, sql_sha256, applied_at, min_reader, min_writer"
            " FROM schema_version ORDER BY version"
        ).fetchall()]
        archived, delivered, tip = conn.execute(
            "SELECT archived_through, delivered_through, tip_id"
            " FROM event_checkpoint WHERE id = 0"
        ).fetchone()
        watermark = int(conn.execute("SELECT high FROM event_clock WHERE id = 0").fetchone()[0])
        blobs = [str(row[0]) for row in conn.execute(
            "SELECT digest FROM blob_refs ORDER BY digest"
        ).fetchall()]
        segments = [str(row[0]) for row in conn.execute(
            "SELECT segment_id FROM event_segments ORDER BY first_seq"
        ).fetchall()]

    files: dict[str, dict[str, object]] = {
        "waterprint.db": {"size": backup_db.stat().st_size, "sha256": _sha256(backup_db)},
    }
    copied: list[tuple[Path, Path]] = []
    for digest in blobs:
        copied.append((cas_path(root, digest), cas_path(dest, digest)))
    for segment_id in segments:
        for name in _SEGMENT_FILES:
            relative = Path("event-archive") / "segments" / segment_id / name
            copied.append((root / relative, dest / relative))
    for source_path, dest_path in copied:
        files[_relative(dest, dest_path)] = _copy_regular(source_path, dest_path)

    backup_id = str(uuid.uuid4())
    manifest = {
        "backup_id": backup_id, "root_id": root_id, "schema_version": ledger,
        "archived_through": int(archived), "delivered_through": int(delivered),
        "watermark": watermark, "tip_id": tip, "files": files,
    }
    manifest_bytes = canonicalize_json(manifest)
    (dest / "manifest.json").write_bytes(manifest_bytes)
    assert not any(Path(f"{backup_db}{suffix}").exists() for suffix in ("-wal", "-shm"))
    complete = canonicalize_json({
        "backup_id": backup_id, "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
    })
    (dest / "COMPLETE").write_bytes(complete)
    assert not any(Path(f"{backup_db}{suffix}").exists() for suffix in ("-wal", "-shm"))
    return dest


@contextlib.contextmanager
def open_archive(
    tmp_path: Path, *, name: str = "main", hot: int = 1, days: int = 30, segment: int = 100
) -> Iterator[tuple[TestClient, Any]]:
    """真实工厂和投递器；只改隔离清单，不自动创建项目或事件。"""
    settings = events.settings_of(tmp_path, name=name)
    events.shrunken_assumptions(
        tmp_path / "pkg" / "assumptions" / "municipal-storage.toml",
        {"event_hot_seq": hot, "event_hot_days": days,
         "event_segment_rows": segment, "event_batch_rows": 1},
    )
    package = tmp_path / "pkg" / "municipal"
    package.mkdir(parents=True, exist_ok=True)
    for item in _PKG_SRC.iterdir():
        shutil.copy2(item, package / item.name)
    app = create_app(settings)  # type: ignore[arg-type]
    with TestClient(app) as client:
        yield client, app.state.municipal_runtime


def append_at(runtime: Any, project_id: str, occurred_at: str) -> int:
    """经 EventWriter 与写 UoW 提交一个指定发生时刻的真实事件。"""
    payload = DesignRevisionCreated(
        project_id=project_id, process_design_id=project_id,
        design_revision_id=str(uuid.uuid4()), revision=1, base_revision_id=None,
        process_hash="0" * 64, actor_id="w6-archive-test", request_id=str(uuid.uuid4()),
    )
    with runtime.connections.write_uow() as uow:
        seq = EventWriter().append(
            uow, project_id=project_id, event_type=EventType.DESIGN_REVISION_CREATED,
            aggregate=EventAggregate(type="DesignRevision", id=project_id),
            payload=payload, occurred_at=occurred_at,
        )
        uow.commit()
    return seq


def bounds(root: Path) -> dict[str, object]:
    """独立 SELECT 三边界和维护标记。"""
    with sql_ro(root / "waterprint.db") as conn:
        archived, delivered, tip, rotation, hold = conn.execute(
            "SELECT archived_through, delivered_through, tip_id, rotation_id, write_hold"
            " FROM event_checkpoint WHERE id = 0"
        ).fetchone()
        watermark = conn.execute("SELECT high FROM event_clock WHERE id = 0").fetchone()[0]
    return {"C": archived, "D": delivered, "W": watermark, "tip_id": tip,
            "rotation_id": rotation, "write_hold": hold}


def hot_snapshot(root: Path) -> dict[str, list[tuple[Any, ...]]]:
    """独立读取热区三表；期望不从生产投影生成。"""
    with sql_ro(root / "waterprint.db") as conn:
        return {table: conn.execute(
            f"SELECT * FROM {table} ORDER BY seq"
        ).fetchall() for table in ("events", "event_evidence", "outbox")}


def receipt_bytes(root: Path) -> list[tuple[str, int, bytes, str]]:
    """原回执独立对照（键、状态、原字节、适用头）。"""
    with sql_ro(root / "waterprint.db") as conn:
        return [(str(row[0]), int(row[1]), bytes(row[2]), str(row[3])) for row in conn.execute(
            "SELECT idempotency_key, original_status, response_bytes, response_headers"
            " FROM receipts ORDER BY receipt_id"
        ).fetchall()]


def backup_manifest(root: Path) -> dict[str, Any]:
    """独立解析备份清单，供测试核对复制范围而非信任布尔标记。"""
    return json.loads((root / "manifest.json").read_text(encoding="utf-8"))


def reseal_backup(root: Path) -> None:
    """对故障副本的全部清单文件真实重签；拒绝不能只靠旧摘要漂移。"""
    for suffix in ("-wal", "-shm"):
        assert not Path(f"{root / 'waterprint.db'}{suffix}").exists()
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for relative in manifest["files"]:
        path = root / relative
        manifest["files"][relative] = {
            "size": path.stat().st_size, "sha256": _sha256(path),
        }
    raw = canonicalize_json(manifest)
    manifest_path.write_bytes(raw)
    complete = canonicalize_json({
        "backup_id": manifest["backup_id"],
        "manifest_sha256": hashlib.sha256(raw).hexdigest(),
    })
    (root / "COMPLETE").write_bytes(complete)
    for suffix in ("-wal", "-shm"):
        assert not Path(f"{root / 'waterprint.db'}{suffix}").exists()


def assert_copy_evidence(tmp_path: Path) -> None:  # noqa: PLR0915  # 三变体共用真实正控与重签流程
    """可靠重签的 CAS/头/关联版本变体必须拒绝，正常副本前后均可核验。"""
    import pytest
    import wp2_case_layout_support as layout

    from waterprint_server.services.municipal_event_backup import verify_backup_coverage
    from waterprint_server.services.municipal_runtime import StorageUnavailable

    with open_archive(tmp_path) as (client, runtime):
        root = runtime.store_root
        project_id = layout.seed_project(client, label="副本物证")
        for _ in range(3):
            events.publish_design(client, project_id)  # 三次真实 #6 发布及关联回执。
        events.wait_until(lambda: events.delivered_through(root / "waterprint.db") == 3)
        good = make_backup(root, tmp_path / "copy-evidence-good")
        assert verify_backup_coverage(root, good, 2).delivered_through == 3

        for mode in ("cas-content", "head", "missing-versions"):
            candidate = tmp_path / f"copy-evidence-{mode}"
            shutil.copytree(good, candidate)
            if mode == "cas-content":
                relative = next(name for name in backup_manifest(candidate)["files"]
                                if name.startswith("blobs/"))
                target = candidate / relative
                original = target.read_bytes()
                target.write_bytes(bytes([original[0] ^ 1]) + original[1:])
                assert target.stat().st_size == len(original)  # 同长改字节，非大小变化拒绝。
                assert target.read_bytes() != original
            else:
                conn = sqlite3.connect(candidate / "waterprint.db")
                try:
                    if mode == "head":
                        assert conn.execute(
                            "UPDATE aggregates SET head_version_id = 'wrong'"
                            " WHERE head_version_id IS NOT NULL"
                        ).rowcount > 0
                    else:
                        assert conn.execute(
                            "UPDATE aggregates SET head_version_id = NULL, head_revision = NULL"
                        ).rowcount > 0
                        assert conn.execute("DELETE FROM versions").rowcount == 3
                        assert conn.execute(
                            "DELETE FROM receipts WHERE operation_id = 'publishDesignRevision'"
                        ).rowcount == 3
                    conn.commit()
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    if mode == "missing-versions":
                        assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == 3
                finally:
                    conn.close()
            reseal_backup(candidate)  # DB、CAS、清单及 COMPLETE 均为真实一致物证。
            assert not list(candidate.glob("waterprint.db-*"))
            with pytest.raises(StorageUnavailable):
                verify_backup_coverage(root, candidate, 2)

        assert verify_backup_coverage(root, good, 2).delivered_through == 3
        assert not list(good.glob("waterprint.db-*"))


def assert_segment(
    root: Path, row: tuple[Any, ...], originals: dict[int, bytes], ack: dict[int, str]
) -> None:
    """从最终路径独立复算段文件、索引偏移和双摘要。"""
    segment_id, first, last, previous, data_sha, ordered_sha = row
    directory = root / "event-archive" / "segments" / segment_id
    manifest_bytes = (directory / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    assert hashlib.sha256(manifest_bytes).hexdigest() == segment_id
    assert (manifest["first_seq"], manifest["last_seq"], manifest["previous_id"]) == (
        first, last, previous)
    expected_data = b"".join(originals[seq] + b"\n" for seq in range(first, last + 1))
    expected_index = bytearray()
    offset = 0
    for seq in range(first, last + 1):
        body = originals[seq]
        expected_index.extend(canonicalize_json({
            "seq": seq, "scope_key": json.loads(body)["payload"]["project_id"],
            "offset": offset, "length": len(body),
            "envelope_sha256": hashlib.sha256(body).hexdigest(), "delivered_at": ack[seq],
        }) + b"\n")
        offset += len(body) + 1
    assert (directory / "events.ndjson").read_bytes() == expected_data
    assert (directory / "index.ndjson").read_bytes() == bytes(expected_index)
    assert (hashlib.sha256(expected_data).hexdigest(),
            hashlib.sha256(expected_index).hexdigest()) == (data_sha, ordered_sha)
    assert (directory / "SEALED").read_bytes() == canonicalize_json({
        "segment_id": segment_id, "format_version": "municipal-event-archive/1",
    })
