"""municipal 事件归档段：流式不可覆盖封存、最终路径核验与 SQL 承诺链复核。

输入:  运行根、已核验 EventRow 与 ACK 时间迭代流，或只读 SQLite 连接
输出:  SealedSegment 冻结段描述；逐条归档事件流；单条核验读取；完整链核验
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B4 设计 §6.1；镜像 server/tests/wp2/test_checkpoint.py）
# 【封存】staging 同卷随机独占目录；逐条重验事件和 ACK 后同时写数据与索引，
#   不缓存全段原始字节。文件 fsync 后依次不可覆盖发布数据/索引/manifest，
#   先 fsync 段目录再发布 SEALED，随后按段目录→segments→event-archive→root
#   逐级 fsync；最终路径新句柄全量重读通过后再补齐同一屏障才返回。新建父目录仍逐级 fsync。
# 【复用】同名目录只有清单、封存标记、每条数据、索引及摘要全等才可复用；半段、
#   链接、特殊文件、额外成员和错内容均拒，不覆盖、不删除既有最终段。失败留下的
#   staging 或最终半件保留供受控复验，真实 I/O 异常原样交上层转 write_hold。
# 【核验】manifest/SEALED 必须严格 canonical；NDJSON 每行按 L0 输入上限有界，
#   逐条核连续 seq、偏移、长度、作用域、ACK、原信封和摘要，末尾不得有额外字节。
#   verify_chain 先无创建地核 event-archive/segments 与 staging 父链（缺目录且
#   无段合法，C=0 也拒既有链接），再从 SQL tip 回溯首段并正序核完整 1..C。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import os
import re
import secrets
import sqlite3
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Final, NoReturn

from pydantic import TypeAdapter, ValidationError
from waterprint.contracts.canonical_json import (
    INPUT_MAX_BYTES,
    CanonicalizationError,
    canonicalize_json,
    hash_evidence_bytes,
    parse_json_strict,
)
from waterprint.contracts.schema_common import Timestamp

from waterprint_server.services.municipal_archive_io import (
    _check_directory_chain,
    _create_file,
    _require_directory,
    _sync_file,
    fsync_directory,
    mkdir_persisted,
    open_regular,
    write_new,
)
from waterprint_server.services.municipal_event_store import EventRow, _assemble_row
from waterprint_server.services.municipal_runtime import StoreIntegrityError

__all__ = ["ArchiveStore", "SealedSegment"]

_FORMAT: Final[str] = "municipal-event-archive/1"
_CONTENT_FILES: Final[tuple[str, ...]] = ("events.ndjson", "index.ndjson", "manifest.json")
_FILES: Final[tuple[str, ...]] = (*_CONTENT_FILES, "SEALED")
_DIGEST: Final[re.Pattern[str]] = re.compile(r"[0-9a-f]{64}\Z")
_LINE_READ_LIMIT: Final[int] = INPUT_MAX_BYTES + 2  # 原行至多 L0 上限＋LF；再读一字拒超长
_TIMESTAMP: Final[TypeAdapter[str]] = TypeAdapter(Timestamp)
_MANIFEST_KEYS: Final[frozenset[str]] = frozenset({
    "format_version", "root_id", "first_seq", "last_seq", "count", "previous_id",
    "ordered_sha256", "data_sha256", "backup_id", "backup_manifest_sha256",
})
_INDEX_KEYS: Final[frozenset[str]] = frozenset({
    "seq", "scope_key", "offset", "length", "envelope_sha256", "delivered_at",
})
_SEAL_KEYS: Final[frozenset[str]] = frozenset({"segment_id", "format_version"})
_SQL_FIELDS: Final[tuple[str, ...]] = (
    "segment_id", "first_seq", "last_seq", "count", "format_version", "previous_id",
    "ordered_sha256", "data_sha256", "backup_id", "backup_manifest_sha256",
)
_SQL_COLUMNS: Final[str] = ", ".join(_SQL_FIELDS)


@dataclass(frozen=True)
class SealedSegment:
    """SQL event_segments 全列及段所属 root_id；任何字段都可独立重算核对。"""

    segment_id: str
    first_seq: int
    last_seq: int
    count: int
    format_version: str
    previous_id: str | None
    ordered_sha256: str
    data_sha256: str
    backup_id: str
    backup_manifest_sha256: str
    root_id: str


def _reject(message: str) -> NoReturn:
    raise StoreIntegrityError(message)


def _text(value: object, *, field: str, empty: bool = False) -> str:
    if not isinstance(value, str) or (not empty and not value):
        _reject(f"归档字段 {field} 必须为非空字符串")
    return value


def _integer(value: object, *, field: str) -> int:
    if type(value) is not int:
        _reject(f"归档字段 {field} 必须为整数")
    return value


def _digest(value: object, *, field: str) -> str:
    text = _text(value, field=field)
    if _DIGEST.fullmatch(text) is None:
        _reject(f"归档字段 {field} 不是小写 SHA-256")
    return text


def _ack(value: object) -> str:
    text = _text(value, field="delivered_at")
    try:
        return _TIMESTAMP.validate_python(text, strict=True)
    except ValidationError as exc:
        raise StoreIntegrityError(f"归档 ACK 时间非法：{text!r}") from exc


def _make_segment(
    values: dict[str, object], *, segment_id: object, root_id: object
) -> SealedSegment:
    """严格标量与区间校验；SQL 和 manifest 共用同一构造入口。"""
    first = _integer(values["first_seq"], field="first_seq")
    last = _integer(values["last_seq"], field="last_seq")
    amount = _integer(values["count"], field="count")
    previous_value = values["previous_id"]
    previous = None if previous_value is None else _digest(previous_value, field="previous_id")
    if first < 1 or last < first or amount != last - first + 1:
        _reject("归档段区间或记录数非法")
    if (first == 1) != (previous is None):
        _reject("首段 previous_id 必须为 null，后续段必须链接前段")
    if _text(values["format_version"], field="format_version") != _FORMAT:
        _reject("不支持的归档格式版本")
    return SealedSegment(
        segment_id=_digest(segment_id, field="segment_id"), first_seq=first, last_seq=last,
        count=amount, format_version=_FORMAT, previous_id=previous,
        ordered_sha256=_digest(values["ordered_sha256"], field="ordered_sha256"),
        data_sha256=_digest(values["data_sha256"], field="data_sha256"),
        backup_id=_text(values["backup_id"], field="backup_id"),
        backup_manifest_sha256=_digest(
            values["backup_manifest_sha256"], field="backup_manifest_sha256"
        ),
        root_id=_text(root_id, field="root_id"),
    )


def _canonical_object(path: Path) -> tuple[dict[str, object], bytes]:
    with open_regular(path) as handle:
        raw = handle.read(INPUT_MAX_BYTES + 1)
    if not raw or len(raw) > INPUT_MAX_BYTES:
        _reject(f"归档 JSON 为空或超 L0 字节上限：{path}")
    try:
        value = parse_json_strict(raw)
        if not isinstance(value, dict) or canonicalize_json(value) != raw:
            _reject(f"归档 JSON 非严格 canonical 对象：{path}")
    except (CanonicalizationError, ValueError) as exc:
        raise StoreIntegrityError(f"归档 JSON 严格解析失败：{path}") from exc
    return value, raw


def _read_manifest(directory: Path, segment_id: str) -> SealedSegment:
    value, raw = _canonical_object(directory / "manifest.json")
    if frozenset(value) != _MANIFEST_KEYS:
        _reject("归档 manifest 键集不符")
    if hash_evidence_bytes(raw) != segment_id:
        _reject("segment_id 与 manifest 原始字节摘要不符")
    return _make_segment(value, segment_id=segment_id, root_id=value["root_id"])


def _verify_sealed(directory: Path, segment: SealedSegment) -> None:
    value, _ = _canonical_object(directory / "SEALED")
    if frozenset(value) != _SEAL_KEYS:
        _reject("SEALED 键集不符")
    if value != {"segment_id": segment.segment_id, "format_version": _FORMAT}:
        _reject("SEALED 与段身份或格式不符")


def _read_line(handle: BinaryIO, *, name: str) -> tuple[bytes, bytes]:
    raw = handle.readline(_LINE_READ_LIMIT)
    if not raw.endswith(b"\n"):
        _reject(f"{name} 缺行、半行、断行或超 L0 字节上限")
    body = raw[:-1]
    if not body or len(body) > INPUT_MAX_BYTES:
        _reject(f"{name} 空行或正文超 L0 字节上限")
    return body, raw


def _index_entry(raw: bytes) -> dict[str, object]:
    try:
        value = parse_json_strict(raw)
        if not isinstance(value, dict) or canonicalize_json(value) != raw:
            _reject("归档索引行不是严格 canonical 对象")
    except (CanonicalizationError, ValueError) as exc:
        raise StoreIntegrityError("归档索引行严格解析失败") from exc
    if frozenset(value) != _INDEX_KEYS:
        _reject("归档索引行键集不符")
    return value


def _stage_rows(
    staging: Path, previous_id: str | None, rows: Iterable[tuple[EventRow, str]]
) -> tuple[int, int, int, str, str]:
    """逐条重验并写双文件，只保留当前行、累计偏移与流式摘要。"""
    data_hash = hashlib.sha256()
    index_hash = hashlib.sha256()
    first_seq: int | None = None
    expected_seq = 0
    offset = 0
    count = 0
    with (
        _create_file(staging / "events.ndjson") as data,
        _create_file(staging / "index.ndjson") as index,
    ):
        for item in rows:
            if not isinstance(item, tuple):
                _reject("rows 每项必须为 (EventRow, delivered_at)")
            try:
                source, delivered_value = item
            except ValueError as exc:
                raise StoreIntegrityError("rows 每项必须恰含事件和 ACK") from exc
            if not isinstance(source, EventRow) or type(source.seq) is not int:
                _reject("rows 含非法 EventRow")
            delivered_at = _ack(delivered_value)
            if first_seq is None:
                first_seq = source.seq
                expected_seq = source.seq
                if first_seq < 1 or ((first_seq == 1) != (previous_id is None)):
                    _reject("段首号与 previous_id 链关系非法")
            if source.seq != expected_seq:
                _reject("待封存事件号必须严格连续升序")
            row = _assemble_row(
                seq=source.seq, project_id=source.project_id,
                envelope_bytes=source.envelope_bytes, digest=source.envelope_sha256,
                scope_key=source.scope_key,
            )
            data_line = row.envelope_bytes + b"\n"
            index_line = canonicalize_json({
                "seq": row.seq, "scope_key": row.scope_key, "offset": offset,
                "length": len(row.envelope_bytes),
                "envelope_sha256": row.envelope_sha256, "delivered_at": delivered_at,
            }) + b"\n"
            data.write(data_line)
            index.write(index_line)
            data_hash.update(data_line)
            index_hash.update(index_line)
            offset += len(data_line)
            count += 1
            expected_seq += 1
        if first_seq is None:
            _reject("不得封存空段")
        _sync_file(data)
        _sync_file(index)
    return first_seq, expected_seq - 1, count, data_hash.hexdigest(), index_hash.hexdigest()


class ArchiveStore:
    """固定运行根下的事件段封存、流式核验读取和 SQL 全链核对。"""

    def __init__(self, root: Path) -> None:
        self._root = root.absolute()

    def _directory(self, segment_id: str) -> Path:
        _digest(segment_id, field="segment_id")
        _require_directory(self._root)
        archive = self._root / "event-archive"
        segments = archive / "segments"
        _require_directory(archive)
        _require_directory(segments)
        directory = segments / segment_id
        _require_directory(directory)
        return directory

    def _verify_rows(self, segment: SealedSegment) -> Iterator[tuple[EventRow, str]]:
        directory = self._directory(segment.segment_id)
        try:
            entries = {item.name for item in directory.iterdir()}
        except FileNotFoundError as exc:
            raise StoreIntegrityError("归档段目录在核验时缺失") from exc
        if entries != frozenset(_FILES):
            _reject("归档段成员集不完整或含额外成员")
        actual = _read_manifest(directory, segment.segment_id)
        if actual != segment:
            _reject("调用方段描述与最终 manifest 逐列不符")
        _verify_sealed(directory, segment)
        data_hash = hashlib.sha256()
        index_hash = hashlib.sha256()
        offset = 0
        data_path = directory / "events.ndjson"
        index_path = directory / "index.ndjson"
        with open_regular(data_path) as data, open_regular(index_path) as index:
            for seq in range(segment.first_seq, segment.last_seq + 1):
                body, data_line = _read_line(data, name="events.ndjson")
                index_body, index_line = _read_line(index, name="index.ndjson")
                data_hash.update(data_line)
                index_hash.update(index_line)
                item = _index_entry(index_body)
                item_seq = _integer(item["seq"], field="index.seq")
                item_offset = _integer(item["offset"], field="index.offset")
                length = _integer(item["length"], field="index.length")
                scope = _text(item["scope_key"], field="index.scope_key")
                digest = _digest(item["envelope_sha256"], field="index.envelope_sha256")
                delivered_at = _ack(item["delivered_at"])
                if (item_seq, item_offset, length) != (seq, offset, len(body)):
                    _reject(f"归档索引序号、偏移或长度在第 {seq} 行不符")
                row = _assemble_row(
                    seq=seq, project_id=scope, envelope_bytes=body,
                    digest=digest, scope_key=scope,
                )
                offset += len(data_line)
                yield row, delivered_at
            if data.read(1) or index.read(1):
                _reject("归档数据或索引含额外尾行/尾字节")
        if (data_hash.hexdigest(), index_hash.hexdigest()) != (
            segment.data_sha256, segment.ordered_sha256
        ):
            _reject("归档数据或索引全文件摘要不符")

    def iter_rows(self, segment: SealedSegment) -> Iterator[tuple[EventRow, str]]:
        """从最终路径新句柄逐条全核验交出；迭代至末尾同时核双摘要和尾字节。"""
        if not isinstance(segment, SealedSegment):
            _reject("iter_rows 只接受 SealedSegment")
        return self._verify_rows(segment)

    def read_row(self, segment: SealedSegment, seq: int) -> tuple[EventRow, str]:
        """单条读取仍流式核完整段，只保留目标行；任何尾部损坏同样拒绝。"""
        if not isinstance(segment, SealedSegment):
            _reject("read_row 只接受 SealedSegment")
        if type(seq) is not int or not segment.first_seq <= seq <= segment.last_seq:
            _reject("请求事件号不在归档段范围内")
        found: tuple[EventRow, str] | None = None
        for row, delivered_at in self.iter_rows(segment):
            if row.seq == seq:
                found = (row, delivered_at)
        if found is None:
            _reject(f"归档段缺少请求事件 {seq}")
        return found

    def _sync_segment_chain(self, final: Path) -> None:
        """新段与复用段均显式落实段目录→segments→event-archive→root 屏障。"""
        for directory in (final, final.parent, final.parent.parent, self._root):
            fsync_directory(directory)

    def _publish(self, staging: Path, segment: SealedSegment) -> None:
        """不可覆盖发布并核最终段；只有核验通过才清理本次 staging。"""
        final = self._root / "event-archive" / "segments" / segment.segment_id
        mkdir_persisted(final.parent)
        try:
            final.mkdir()
        except FileExistsError:
            _require_directory(final)  # 既有段只走下方全量验同，绝不补半件
        else:
            fsync_directory(final.parent)
            for name in _CONTENT_FILES:
                try:
                    os.link(staging / name, final / name, follow_symlinks=False)
                except FileExistsError as exc:
                    raise StoreIntegrityError("新建归档段发生同名冲突——保留现场") from exc
            fsync_directory(final)  # 标记发布前屏障：三件内容目录项须先持久化
            try:
                os.link(staging / "SEALED", final / "SEALED", follow_symlinks=False)
            except FileExistsError as exc:
                raise StoreIntegrityError("新建 SEALED 发生同名冲突——保留现场") from exc
        self._sync_segment_chain(final)  # 新段标记后及同名复用均先补齐四级持久性
        for _ in self.iter_rows(segment):
            pass
        self._sync_segment_chain(final)  # 重读后再次确认，任一级 EIO 都不得返回成功
        for name in _FILES:
            (staging / name).unlink()
        staging.rmdir()
        fsync_directory(staging.parent)

    def seal(
        self, *, root_id: str, previous_id: str | None, backup_id: str,
        backup_manifest_sha256: str, rows: Iterable[tuple[EventRow, str]],
    ) -> SealedSegment:
        """流式生成并耐久发布一个非空连续段；异常保留未承诺现场。"""
        _text(root_id, field="root_id")
        _text(backup_id, field="backup_id")
        _digest(backup_manifest_sha256, field="backup_manifest_sha256")
        if previous_id is not None:
            _digest(previous_id, field="previous_id")
        _require_directory(self._root)
        staging_parent = self._root / "staging"
        segments = self._root / "event-archive" / "segments"
        _check_directory_chain(staging_parent)
        _check_directory_chain(segments)  # 任何 staging 写入前先排除最终父链逃逸
        mkdir_persisted(staging_parent)
        staging = staging_parent / secrets.token_hex(10)
        staging.mkdir()
        fsync_directory(staging_parent)
        first_seq, last_seq, count, data_sha256, ordered_sha256 = _stage_rows(
            staging, previous_id, rows
        )
        manifest_value = {
            "format_version": _FORMAT, "root_id": root_id, "first_seq": first_seq,
            "last_seq": last_seq, "count": count, "previous_id": previous_id,
            "ordered_sha256": ordered_sha256, "data_sha256": data_sha256,
            "backup_id": backup_id, "backup_manifest_sha256": backup_manifest_sha256,
        }
        manifest = canonicalize_json(manifest_value)
        segment_id = hash_evidence_bytes(manifest)
        segment = _make_segment(manifest_value, segment_id=segment_id, root_id=root_id)
        write_new(staging / "manifest.json", manifest)
        write_new(staging / "SEALED", canonicalize_json(
            {"segment_id": segment_id, "format_version": _FORMAT}
        ))
        self._publish(staging, segment)
        return segment

    def _reverse_chain(
        self, conn: sqlite3.Connection, root_id: str, archived: int, tip: object
    ) -> list[SealedSegment]:
        """仅从 SQL 沿 tip 回溯；正序物理内容核验由调用方逐段执行。"""
        total = _integer(
            conn.execute("SELECT count(*) FROM event_segments").fetchone()[0], field="count"
        )
        if archived == 0:
            if total != 0:
                _reject("C=0 时 event_segments 必须为空")
            return []
        current: str | None = _digest(tip, field="tip_id")
        reverse: list[SealedSegment] = []
        visited: set[str] = set()
        expected_last = archived
        while current is not None:
            if current in visited:
                _reject("SQL 段链存在环")
            visited.add(current)
            row = conn.execute(
                f"SELECT {_SQL_COLUMNS} FROM event_segments WHERE segment_id = ?", (current,)
            ).fetchone()
            if row is None:
                _reject(f"SQL 段链断裂：{current}")
            segment = _make_segment(
                dict(zip(_SQL_FIELDS, row, strict=True)), segment_id=row[0], root_id=root_id
            )
            if segment.last_seq != expected_last:
                _reject("SQL 段链区间不连续")
            reverse.append(segment)
            expected_last = segment.first_seq - 1
            current = segment.previous_id
        if expected_last != 0 or len(reverse) != total:
            _reject("SQL 段链未恰好覆盖至 1，或存在链外段")
        return reverse

    def verify_chain(self, conn: sqlite3.Connection) -> None:
        """SQL 逐列对账＋tip 回溯＋正序全内容核验，完整覆盖闭区间 [1,C]。"""
        _check_directory_chain(self._root / "event-archive" / "segments")
        _check_directory_chain(self._root / "staging")  # 缺目录合法；C=0 也拒既有链接
        roots = conn.execute("SELECT root_id FROM store_meta").fetchall()
        checkpoints = conn.execute(
            "SELECT archived_through, tip_id FROM event_checkpoint"
        ).fetchall()
        if len(roots) != 1 or len(checkpoints) != 1:
            _reject("store_meta/event_checkpoint 必须为单行")
        root_id = _text(roots[0][0], field="store_meta.root_id")
        archived = _integer(checkpoints[0][0], field="archived_through")
        tip = checkpoints[0][1]
        if archived < 0 or ((archived == 0) != (tip is None)):
            _reject("SQL C/tip 关系非法")
        reverse = self._reverse_chain(conn, root_id, archived, tip)
        if not reverse:
            return
        expected_first = 1
        previous: str | None = None
        for sql_segment in reversed(reverse):
            if sql_segment.first_seq != expected_first or sql_segment.previous_id != previous:
                _reject("正序段链重排、错前段或覆盖不全")
            for _ in self.iter_rows(sql_segment):
                pass
            expected_first = sql_segment.last_seq + 1
            previous = sql_segment.segment_id
        if expected_first != archived + 1 or previous != tip:
            _reject("归档链末段与 SQL C/tip 不符")
