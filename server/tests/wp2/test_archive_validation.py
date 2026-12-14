"""municipal 段读取、封存输入与独立备份验证的补充镜像（WP2-B4 W6）。

输入:  wp2_archive_support 的真实应用/独立备份、真实三族版本和 SQL 原始字节
输出:  read_row 整段核验、seal 原始行拒绝、manifest/SEALED/index 严格检查、
       备用清单/COMPLETE/路径/inode/侧车/CAS-SQL 关联及可验旧备份断言。
"""

# 期望唯一来源：docs/norms/municipal-events-archive.md。故障件在外层摘要可重算
# 时同步重签目录、SEALED、manifest 或 COMPLETE，确保不是只因旧摘要漂移拒绝。
# 新产品模块一律在测试执行时局部导入，便于 P 批前像收集；不进入 W7。

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import sys
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import wp2_archive_support as archive
import wp2_case_layout_support as layout
import wp2_event_support as events
from wp2_sql_observers import sql_ro


def _json(value: object, *, pretty: bool = False) -> bytes:
    """规范所述排序紧凑 JSON；pretty 仅用于明确的非 canonical 负例。"""
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        indent=2 if pretty else None, separators=None if pretty else (",", ":"),
    ).encode()


def _seal_pair(runtime: Any) -> tuple[Any, Any, dict[int, bytes], dict[int, str], list[Any]]:
    """两个真实发布行封成合法段；返回独立 SQL 字节/ACK 和原始行。"""
    from waterprint_server.services.municipal_event_archive import ArchiveStore
    from waterprint_server.services.municipal_event_store import verify_event_row

    store = ArchiveStore(runtime.store_root)
    with sql_ro(runtime.store_root / "waterprint.db") as conn:
        rows = [verify_event_row(conn, seq) for seq in (1, 2)]
        bodies = {seq: bytes(conn.execute(
            "SELECT envelope_bytes FROM events WHERE seq = ?", (seq,),
        ).fetchone()[0]) for seq in (1, 2)}
        acks = {seq: str(conn.execute(
            "SELECT delivered_at FROM outbox WHERE seq = ?", (seq,),
        ).fetchone()[0]) for seq in (1, 2)}
    segment = store.seal(
        root_id=runtime.root_id, previous_id=None, backup_id="validation-copy",
        backup_manifest_sha256="a" * 64,
        rows=[(row, acks[row.seq]) for row in rows],
    )
    return store, segment, bodies, acks, rows


def _rewrite_manifest(
    root: Path, segment: Any, updates: dict[str, object] | None = None, *, form: str = "canonical",
) -> Any:
    """同步重算段目录名与 SEALED，让负例进入目标字段而非止于目录名不符。"""
    directory = root / "event-archive" / "segments" / segment.segment_id
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    manifest.update(updates or {})
    raw = _json(manifest, pretty=form == "pretty")
    if form == "duplicate":
        raw = b'{"backup_id":"duplicate",' + raw[1:]
    (directory / "manifest.json").write_bytes(raw)
    segment_id = hashlib.sha256(raw).hexdigest()
    (directory / "SEALED").write_bytes(_json({
        "segment_id": segment_id, "format_version": "municipal-event-archive/1",
    }))
    renamed = directory.with_name(segment_id)
    directory.rename(renamed)
    return replace(
        segment, segment_id=segment_id,
        ordered_sha256=str(manifest["ordered_sha256"]),
        data_sha256=str(manifest["data_sha256"]),
    )


def _rewrite_index(root: Path, segment: Any, mode: str) -> Any:  # noqa: PLR0912  # 规范字段变体表
    """改索引后真实重签 ordered_sha256 和外层段身份。"""
    directory = root / "event-archive" / "segments" / segment.segment_id
    path = directory / "index.ndjson"
    lines = path.read_bytes().splitlines()
    entries = [json.loads(line) for line in lines]
    item = entries[0]
    if mode == "fields":
        item["extra"] = 1
    elif mode == "seq-type":
        item["seq"] = "1"
    elif mode == "wrong-seq":
        item["seq"] = 2
    elif mode == "offset":
        item["offset"] = 1
    elif mode == "length":
        item["length"] += 1
    elif mode == "length-type":
        item["length"] = str(item["length"])
    elif mode == "ack":
        item["delivered_at"] = "not-a-time"
    elif mode == "ack-type":
        item["delivered_at"] = 1
    elif mode == "scope":
        item["scope_key"] = "different-scope"
    elif mode == "digest":
        item["envelope_sha256"] = "0" * 64
    elif mode == "order":
        entries.reverse()
    if mode == "pretty":
        raw = _json(entries[0], pretty=True) + b"\n" + lines[1] + b"\n"
    elif mode == "duplicate":
        raw = b'{"seq":1,' + lines[0][1:] + b"\n" + lines[1] + b"\n"
    else:
        raw = b"".join(_json(entry) + b"\n" for entry in entries)
    path.write_bytes(raw)
    return _rewrite_manifest(
        root, segment, {"ordered_sha256": hashlib.sha256(raw).hexdigest()},
    )


def _three_family_backup(client: Any, runtime: Any, tmp_path: Path) -> tuple[Path, Path]:
    """真实 #6/#11/#15 及回执；W=3 的旧副本先于后两条发布。"""
    for kind in ("case", "design"):
        spec = layout.family_prep(client, kind)
        made = layout.post_version(
            client, str(spec["path"]), key=str(uuid.uuid4()), body=spec["bodies"][0],
        )
        assert made.status_code == 200, made.text
    db = runtime.store_root / "waterprint.db"
    events.wait_until(lambda: events.delivered_through(db) == 3)
    older = archive.make_backup(runtime.store_root, tmp_path / "three-family-older")
    spec = layout.family_prep(client, "layout")
    made = layout.post_version(
        client, str(spec["path"]), key=str(uuid.uuid4()), body=spec["bodies"][0],
    )
    assert made.status_code == 200, made.text
    events.wait_until(lambda: events.delivered_through(db) == 5)
    good = archive.make_backup(runtime.store_root, tmp_path / "three-family-good")
    with sql_ro(db) as conn:
        assert conn.execute("SELECT count(DISTINCT kind) FROM versions").fetchone()[0] == 3
        operations = {row[0] for row in conn.execute(
            "SELECT DISTINCT operation_id FROM receipts WHERE operation_id LIKE 'publish%'"
        )}
    assert operations == {
        "publishDesignRevision", "publishCaseVersion", "publishSiteLayoutRevision",
    }
    return older, good


def _damage_backup(root: Path, candidate: Path, mode: str) -> None:  # noqa: PLR0912, PLR0915  # 独立变体装配表
    """每项保留或重建正确外层物证，最后才施加 canonical/标记自身错误。"""
    manifest_path = candidate / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if mode == "manifest-fields":
        manifest["extra"] = True
    elif mode == "manifest-type":
        manifest["backup_id"] = 1
    elif mode == "bad-root":
        manifest["root_id"] = "0" * 32
    elif mode == "ledger":
        manifest["schema_version"][0]["name"] = "unknown"
    elif mode == "path-escape":
        outside = candidate.parent / "waterprint.db"
        outside.write_bytes(b"outside")
        manifest["files"]["../waterprint.db"] = {"size": 0, "sha256": "0" * 64}
    elif mode == "cas-omitted":
        relative = next(name for name in manifest["files"] if name.startswith("blobs/"))
        del manifest["files"][relative]
        (candidate / relative).unlink()
    elif mode in {"db-alias", "cas-alias", "parent-link"}:
        if mode == "db-alias":
            (candidate / "waterprint.db").unlink()
            os.link(root / "waterprint.db", candidate / "waterprint.db")
        elif mode == "cas-alias":
            relative = next(name for name in manifest["files"] if name.startswith("blobs/"))
            (candidate / relative).unlink()
            os.link(root / relative, candidate / relative)
        else:
            (candidate / "blobs").rename(candidate / "blobs-real")
            (candidate / "blobs").symlink_to(candidate / "blobs-real", target_is_directory=True)
    elif mode in {"cas-sql-length", "winning-id", "original-header", "wrong-version"}:
        conn = sqlite3.connect(candidate / "waterprint.db")
        try:
            if mode == "cas-sql-length":
                assert conn.execute("UPDATE blob_refs SET byte_length = byte_length + 1"
                                    ).rowcount > 0
            elif mode == "winning-id":
                assert conn.execute("UPDATE versions SET winning_request_id = 'bad'"
                                    ).rowcount > 0
            elif mode == "original-header":
                assert conn.execute("UPDATE receipts SET response_headers = '{}'"
                                    " WHERE rowid IN (SELECT min(rowid) FROM receipts"
                                    " WHERE operation_id LIKE 'publish%' GROUP BY operation_id)"
                                    ).rowcount == 3
            else:
                assert conn.execute("UPDATE versions SET domain_hash = 'bad'"
                                    ).rowcount > 0
            conn.commit()
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.close()
    manifest_path.write_bytes(_json(manifest))
    archive.reseal_backup(candidate)
    complete_path = candidate / "COMPLETE"
    complete = json.loads(complete_path.read_text(encoding="utf-8"))
    if mode == "complete-fields":
        complete["extra"] = True
    elif mode == "complete-type":
        complete["backup_id"] = 1
    elif mode == "complete-pretty":
        complete_path.write_bytes(_json(complete, pretty=True))
        return
    elif mode == "manifest-pretty":
        raw = _json(manifest, pretty=True)
        manifest_path.write_bytes(raw)
        complete["manifest_sha256"] = hashlib.sha256(raw).hexdigest()
    elif mode == "manifest-duplicate":
        raw = manifest_path.read_bytes()
        raw = b'{"backup_id":"duplicate",' + raw[1:]
        manifest_path.write_bytes(raw)
        complete["manifest_sha256"] = hashlib.sha256(raw).hexdigest()
    elif mode == "sidecar":
        (candidate / "waterprint.db-wal").write_bytes(b"nonempty-sidecar")
        return
    complete_path.write_bytes(_json(complete))


def test_read_row_first_last_bounds_and_tail(tmp_path: Path) -> None:
    """read_row 首/末逐字对拍；越界与任一文件尾部损坏都拒绝整段读取。"""
    from waterprint_server.services.municipal_runtime import StoreIntegrityError

    with archive.open_archive(tmp_path) as (_client, runtime):
        for _ in range(2):
            events.publish_design(_client, layout.seed_project(_client))
        events.wait_until(
            lambda: events.delivered_through(runtime.store_root / "waterprint.db") == 2)
        store, segment, bodies, acks, _rows = _seal_pair(runtime)
        for seq in (1, 2):
            row, ack = store.read_row(segment, seq)
            assert (row.envelope_bytes, ack) == (bodies[seq], acks[seq])
        for seq in (0, 3):
            with pytest.raises(StoreIntegrityError):
                store.read_row(segment, seq)
        directory = runtime.store_root / "event-archive" / "segments" / segment.segment_id
        for name in ("events.ndjson", "index.ndjson"):
            path = directory / name
            original = path.read_bytes()
            try:
                path.write_bytes(original + b"unexpected-tail")
                with pytest.raises(StoreIntegrityError):
                    store.read_row(segment, 1)
            finally:
                path.write_bytes(original)
        assert store.read_row(segment, 2)[0].envelope_bytes == bodies[2]


@pytest.mark.parametrize(
    "mode", ["noncontiguous", "duplicate", "content", "scope", "no-ack"],
)
def test_seal_rejects_invalid_source_rows(tmp_path: Path, mode: str) -> None:
    """seal 不收非连续、重复、内容/作用域错配和无 ACK 的原始行。"""
    from waterprint_server.services.municipal_runtime import StoreIntegrityError

    with archive.open_archive(tmp_path) as (_client, runtime):
        for _ in range(2):
            events.publish_design(_client, layout.seed_project(_client))
        events.wait_until(
            lambda: events.delivered_through(runtime.store_root / "waterprint.db") == 2)
        store, _segment, _bodies, acks, rows = _seal_pair(runtime)
        first, second = rows
        bad_rows: list[tuple[Any, Any]]
        if mode == "noncontiguous":
            bad_rows = [(second, acks[2])]
        elif mode == "duplicate":
            bad_rows = [(first, acks[1]), (first, acks[1])]
        elif mode == "content":
            changed = replace(first, envelope_bytes=first.envelope_bytes[:-1] + b"]")
            bad_rows = [(changed, acks[1])]
        elif mode == "scope":
            bad_rows = [(replace(first, scope_key="different-scope"), acks[1])]
        else:
            bad_rows = [(first, None)]
        segments = runtime.store_root / "event-archive" / "segments"
        before = {path.name for path in segments.iterdir()}
        with pytest.raises(StoreIntegrityError):
            store.seal(
                root_id=runtime.root_id, previous_id=None, backup_id="bad-source",
                backup_manifest_sha256="b" * 64, rows=bad_rows,
            )
        assert {path.name for path in segments.iterdir()} == before


@pytest.mark.parametrize(
    "mode",
    ["fields", "count-type", "previous", "version", "ordered-digest",
     "pretty", "duplicate", "sealed-fields", "sealed-id", "sealed-version"],
)
def test_segment_manifest_and_sealed_validation(tmp_path: Path, mode: str) -> None:
    """manifest/SEALED 的字段、类型、前序、版本、摘要和 canonical 均严格。"""
    from waterprint_server.services.municipal_runtime import StoreIntegrityError

    with archive.open_archive(tmp_path) as (_client, runtime):
        for _ in range(2):
            events.publish_design(_client, layout.seed_project(_client))
        events.wait_until(
            lambda: events.delivered_through(runtime.store_root / "waterprint.db") == 2)
        store, segment, _bodies, _acks, _rows = _seal_pair(runtime)
        updates = {
            "fields": {"extra": 1}, "count-type": {"count": "2"},
            "previous": {"previous_id": "0" * 64},
            "version": {"format_version": "municipal-event-archive/2"},
            "ordered-digest": {"ordered_sha256": "0" * 64},
        }.get(mode, {})
        form = "pretty" if mode == "pretty" else "duplicate" if mode == "duplicate" else "canonical"
        damaged = _rewrite_manifest(runtime.store_root, segment, updates, form=form)
        if mode.startswith("sealed-"):
            path = (runtime.store_root / "event-archive" / "segments"
                    / damaged.segment_id / "SEALED")
            marker = json.loads(path.read_text(encoding="utf-8"))
            if mode == "sealed-fields":
                marker["extra"] = 1
            elif mode == "sealed-id":
                marker["segment_id"] = "0" * 64
            else:
                marker["format_version"] = "municipal-event-archive/2"
            path.write_bytes(_json(marker))
        with pytest.raises(StoreIntegrityError):
            store.read_row(damaged, 1)


@pytest.mark.parametrize(
    "mode",
    ["fields", "seq-type", "wrong-seq", "offset", "length", "length-type",
     "ack", "ack-type", "scope", "digest", "order", "pretty", "duplicate"],
)
def test_segment_index_validation(tmp_path: Path, mode: str) -> None:
    """index 外层重签后仍逐条拒绝字段/类型/序号/offset/长度/ACK 等错误。"""
    from waterprint_server.services.municipal_runtime import StoreIntegrityError

    with archive.open_archive(tmp_path) as (_client, runtime):
        for _ in range(2):
            events.publish_design(_client, layout.seed_project(_client))
        events.wait_until(
            lambda: events.delivered_through(runtime.store_root / "waterprint.db") == 2)
        store, segment, _bodies, _acks, _rows = _seal_pair(runtime)
        damaged = _rewrite_index(runtime.store_root, segment, mode)
        with pytest.raises(StoreIntegrityError):
            store.read_row(damaged, 1)


def test_three_family_backup_and_verifiable_older_copy(tmp_path: Path) -> None:
    """三族真实版本回执构成合法对照；W 较旧的完整副本仍可证明其连续前缀。"""
    from waterprint_server.services.municipal_event_backup import verify_backup_coverage

    with archive.open_archive(tmp_path) as (client, runtime):
        older, good = _three_family_backup(client, runtime, tmp_path)
        assert verify_backup_coverage(runtime.store_root, older, 3).delivered_through == 3
        assert verify_backup_coverage(runtime.store_root, good, 5).delivered_through == 5


@pytest.mark.parametrize(
    "mode",
    ["manifest-fields", "manifest-type", "manifest-pretty", "manifest-duplicate",
     "complete-fields", "complete-type", "complete-pretty", "ledger", "bad-root",
     "path-escape", "cas-omitted", "db-alias", "cas-alias", "parent-link", "sidecar",
     "cas-sql-length", "winning-id", "original-header", "wrong-version"],
)
def test_backup_validation_rejects_resealed_damage(tmp_path: Path, mode: str) -> None:
    """备用清单、路径、独立性及 CAS/SQL 差异在真实重签后仍拒绝；好副本前后正控。"""
    from waterprint_server.services.municipal_event_backup import verify_backup_coverage
    from waterprint_server.services.municipal_runtime import StorageUnavailable

    with archive.open_archive(tmp_path) as (client, runtime):
        _older, good = _three_family_backup(client, runtime, tmp_path)
        assert verify_backup_coverage(runtime.store_root, good, 5).delivered_through == 5
        candidate = tmp_path / f"backup-{mode}"
        shutil.copytree(good, candidate)
        _damage_backup(runtime.store_root, candidate, mode)
        with pytest.raises(StorageUnavailable):
            verify_backup_coverage(runtime.store_root, candidate, 5)
        assert verify_backup_coverage(runtime.store_root, good, 5).delivered_through == 5
        assert not list(good.glob("waterprint.db-*"))


def _change_proof(backup: Path, mode: str) -> None:
    """已验过的副本原地换证据；保持 backup_id，除绑定反例外重新签署 COMPLETE。"""
    manifest = archive.backup_manifest(backup)
    files = manifest["files"]
    db = files["waterprint.db"]
    if mode == "ledger-object":
        manifest["schema_version"] = {}
    elif mode == "ledger-column":
        del manifest["schema_version"][0]["applied_at"]
    elif mode == "bool-size":
        db["size"] = True
    elif mode == "files-array":
        manifest["files"] = []
    elif mode == "no-db":
        del files["waterprint.db"]
    elif mode == "file-field":
        db["verified"] = True
    elif mode == "digest":
        db["sha256"] = "g" * 64
    elif mode == "tip":
        manifest["tip_id"] = False
    elif mode == "unreferenced":
        (backup / "extra").write_bytes(b"unreferenced")
        files["extra"] = {"size": 12, "sha256": hashlib.sha256(b"unreferenced").hexdigest()}
    elif mode == "file-size":
        db["size"] += 1
    raw = _json(manifest)
    (backup / "manifest.json").write_bytes(raw)
    digest = "0" * 64 if mode == "binding" else hashlib.sha256(raw).hexdigest()
    (backup / "COMPLETE").write_bytes(_json({
        "backup_id": manifest["backup_id"], "manifest_sha256": digest,
    }))


@pytest.mark.parametrize("mode", [
    "ledger-object", "ledger-column", "bool-size", "files-array", "no-db", "file-field",
    "digest", "tip", "unreferenced", "file-size", "binding", "empty", "non-object",
    "linked-root", "nested-root", "dotdot", "read-error",
])
def test_backup_proof_revalidated_on_every_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    """同路径、同 ID 不等于证据未变；副本失效不隔离健康的活动根。"""
    from waterprint_server.services.municipal_event_backup import verify_backup_coverage
    from waterprint_server.services.municipal_runtime import StorageUnavailable

    with archive.open_archive(tmp_path) as (client, runtime):
        root = runtime.store_root
        project = layout.seed_project(client)
        events.publish_design(client, project)
        events.wait_until(lambda: events.delivered_through(root / "waterprint.db") == 1)
        backup = archive.make_backup(root, tmp_path / "backup")
        assert verify_backup_coverage(root, backup, 1).delivered_through == 1
        if mode == "linked-root":
            backup.symlink_to(backup.rename(tmp_path / "moved"), target_is_directory=True)
        elif mode == "nested-root":
            backup = backup.rename(root / "nested")
        elif mode == "dotdot":
            backup = backup / ".." / backup.name
        elif mode in ("empty", "non-object"):
            (backup / "COMPLETE").write_bytes(b"" if mode == "empty" else b"[]")
        elif mode == "read-error":
            original = Path.open

            def unreadable(path: Path, *args: Any, **kwargs: Any) -> Any:
                if path == backup / "waterprint.db":
                    raise OSError("backup read failed")
                return original(path, *args, **kwargs)

            monkeypatch.setattr(Path, "open", unreadable)
        else:
            _change_proof(backup, mode)
        with pytest.raises(StorageUnavailable):
            verify_backup_coverage(root, backup, 1)
        assert not runtime.connections.isolated
        assert events.page_seqs(events.pull_page(client, project)) == [1]
