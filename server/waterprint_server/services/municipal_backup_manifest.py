"""municipal 备份清单核验：canonical 标记、文件路径、独立性与真实摘要。

输入:  受协调者保护的独立备份根，以及同次核验的活动根（仅作 inode 对拍）
输出:  BackupManifest/read_backup_manifest；包内私有文件安全助手；任何副本
       不可信→StorageUnavailable，活动根路径或对象自身损坏→StoreIntegrityError
"""

# WP2-B4 §6.2 的无 SQL 半面：清单六列账本行、C/D/W/tip 与文件证据逐项核型；
# COMPLETE 绑定 manifest 原始字节摘要。清单路径逐分量拒链接、特殊文件与逃逸，
# DB/引用文件不得与活动文件同 inode，封闭 DB 不得携带 SQLite 侧车。

from __future__ import annotations

import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Final, NoReturn, TypeGuard, cast

from waterprint.contracts.canonical_json import (
    INPUT_MAX_BYTES,
    CanonicalizationError,
    canonicalize_json,
    parse_json_strict,
)

from waterprint_server.services.municipal_limits import MUNICIPAL_READ_LIMIT_BYTES
from waterprint_server.services.municipal_runtime import StorageUnavailable, StoreIntegrityError

__all__ = ["BackupManifest", "read_backup_manifest"]

_SCHEMA_COLUMNS: Final[tuple[str, ...]] = (
    "version", "name", "sql_sha256", "applied_at", "min_reader", "min_writer",
)
_DIGEST_CHARS: Final[frozenset[str]] = frozenset("0123456789abcdef")
_DIGEST_LENGTH: Final[int] = len(hashlib.sha256(b"").hexdigest())


@dataclass(frozen=True)
class BackupManifest:
    """严格读取的备份清单及绑定其原始字节的 SHA-256。"""

    backup_id: str
    root_id: str
    manifest_sha256: str
    archived_through: int
    delivered_through: int
    watermark: int
    tip_id: str | None
    ledger: tuple[tuple[object, ...], ...]
    files: dict[str, tuple[int, str]]


def _unavailable(reason: str, exc: Exception | None = None) -> NoReturn:
    error = StorageUnavailable(f"独立备份覆盖核验失败：{reason}")
    if exc is None:
        raise error
    raise error from exc


def _integrity(reason: str, exc: Exception | None = None) -> NoReturn:
    error = StoreIntegrityError(f"活动存储根完整性故障：{reason}")
    if exc is None:
        raise error
    raise error from exc


def _fields(value: object, expected: set[str], label: str) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) != expected:
        _unavailable(f"{label} 字段集不符")
    return cast("dict[str, object]", value)


def _integer(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        _unavailable(f"{label} 非非负整数")
    return value


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        _unavailable(f"{label} 非非空字符串")
    return value


def _valid_digest(value: object) -> TypeGuard[str]:
    return (
        isinstance(value, str) and len(value) == _DIGEST_LENGTH
        and set(value) <= _DIGEST_CHARS
    )


def _real_root(path: Path, *, active: bool = False) -> Path:
    """归一化前拒 `..`，随后逐级核验含根以上父链均非链接的真实目录。"""
    if ".." in path.parts:
        if active:
            _integrity("活动根路径含未归一化 ..")
        _unavailable("备份根路径含未归一化 ..")
    absolute = Path(os.path.abspath(path))
    try:
        for directory in (*reversed(absolute.parents), absolute):
            if not stat.S_ISDIR(os.lstat(directory).st_mode):
                raise OSError(f"目录父链含符号链接或非目录：{directory}")
    except OSError as exc:
        if active:
            _integrity("活动根父链不是真实目录", exc)
        _unavailable("备份根父链含链接、非目录或不可读分量", exc)
    return absolute


def _safe_path(root: Path, relative: str, *, active: bool = False) -> Path:
    """逐分量拒链接/特殊文件；相对 POSIX 清单路径不得逃逸。"""
    try:
        pure = PurePosixPath(relative)
        if not relative or pure.is_absolute() or pure.as_posix() != relative or ".." in pure.parts:
            raise ValueError("路径不是规范根相对 POSIX 路径")
        target = root.joinpath(*pure.parts)
        current = root
        for index, part in enumerate(pure.parts):
            current = current / part
            mode = os.lstat(current).st_mode
            final = index == len(pure.parts) - 1
            if (final and not stat.S_ISREG(mode)) or (not final and not stat.S_ISDIR(mode)):
                raise ValueError("路径含链接、特殊文件或非目录父级")
        return target
    except (OSError, ValueError) as exc:
        if active:
            _integrity(f"引用路径不可安全读取：{relative}", exc)
        _unavailable(f"备份路径不可信：{relative}", exc)


def _canonical_file(root: Path, name: str) -> tuple[dict[str, object], bytes]:
    path = _safe_path(root, name)
    try:
        with path.open("rb") as handle:
            raw = handle.read(INPUT_MAX_BYTES + 1)
        if not raw or len(raw) > INPUT_MAX_BYTES:
            _unavailable(f"{name} 为空或超过 L0 INPUT_MAX_BYTES")
        value = parse_json_strict(raw)
        if canonicalize_json(value) != raw:
            _unavailable(f"{name} 非 canonical 原字节")
    except (OSError, CanonicalizationError, TypeError, ValueError) as exc:
        _unavailable(f"{name} 不可严格解码", exc)
    if not isinstance(value, dict):
        _unavailable(f"{name} 非 JSON 对象")
    return cast("dict[str, object]", value), raw


def _ledger(value: object) -> tuple[tuple[object, ...], ...]:
    if not isinstance(value, list):
        _unavailable("schema_version 非完整账本数组")
    rows: list[tuple[object, ...]] = []
    for entry in value:
        row = _fields(entry, set(_SCHEMA_COLUMNS), "schema_version 行")
        values: list[object] = []
        for column in _SCHEMA_COLUMNS:
            item = row[column]
            values.append(
                _integer(item, f"账本 {column}")
                if column in {"version", "min_reader", "min_writer"}
                else _text(item, f"账本 {column}")
            )
        rows.append(tuple(values))
    return tuple(rows)


def read_backup_manifest(root: Path) -> BackupManifest:
    """严格读取 canonical manifest/COMPLETE，并绑定清单实际原始字节。"""
    root = _real_root(root)
    data, manifest_raw = _canonical_file(root, "manifest.json")
    expected = {
        "backup_id", "root_id", "schema_version", "archived_through", "delivered_through",
        "watermark", "tip_id", "files",
    }
    if set(data) != expected:
        _unavailable("manifest.json 字段集不符")
    backup_id = _text(data["backup_id"], "backup_id")
    files_value = data["files"]
    if not isinstance(files_value, dict):
        _unavailable("files 非对象")
    files: dict[str, tuple[int, str]] = {}
    for name, evidence in files_value.items():
        if not isinstance(name, str):
            _unavailable("files 含非字符串路径")
        item = _fields(evidence, {"size", "sha256"}, f"files[{name}]")
        digest = item["sha256"]
        if not _valid_digest(digest):
            _unavailable(f"files[{name}] 摘要文法不符")
        files[name] = (_integer(item["size"], f"files[{name}].size"), digest)
    tip = data["tip_id"]
    if tip is not None and not isinstance(tip, str):
        _unavailable("tip_id 类型不符")
    manifest_sha256 = hashlib.sha256(manifest_raw).hexdigest()
    complete, _ = _canonical_file(root, "COMPLETE")
    if set(complete) != {"backup_id", "manifest_sha256"} or complete["backup_id"] != backup_id:
        _unavailable("COMPLETE 字段或备份 ID 不符")
    if complete["manifest_sha256"] != manifest_sha256:
        _unavailable("COMPLETE 未绑定清单真实摘要")
    return BackupManifest(
        backup_id=backup_id, root_id=_text(data["root_id"], "root_id"),
        manifest_sha256=manifest_sha256,
        archived_through=_integer(data["archived_through"], "archived_through"),
        delivered_through=_integer(data["delivered_through"], "delivered_through"),
        watermark=_integer(data["watermark"], "watermark"), tip_id=tip,
        ledger=_ledger(data["schema_version"]), files=files,
    )


def _hash_file(path: Path, *, active: bool = False) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(MUNICIPAL_READ_LIMIT_BYTES), b""):
                size += len(block)
                digest.update(block)
    except OSError as exc:
        if active:
            _integrity(f"对象不可读：{path}", exc)
        _unavailable(f"备份文件不可读：{path}", exc)
    return size, digest.hexdigest()


def _verify_active_blob(root: Path, digest: object, byte_length: object) -> None:
    """升级与轮转共用的活动 CAS 核验：逐分量查路径，再流式验实际字节。"""
    if not _valid_digest(digest) or type(byte_length) is not int:
        _integrity("活动 CAS 引用摘要或 byte_length 物理类型不符")
    relative = f"blobs/sha256/{digest[:2]}/{digest}"
    path = _safe_path(root, relative, active=True)
    if _hash_file(path, active=True) != (byte_length, digest):
        _integrity(f"活动 CAS 对象长度或摘要损坏：{digest}")


def _prepare_roots(root: Path, backup: Path) -> tuple[Path, Path]:
    root = _real_root(root, active=True)
    backup = _real_root(backup)
    if root == backup or backup.is_relative_to(root) or root.is_relative_to(backup):
        _unavailable("备份根与活动根不独立")
    db = _safe_path(backup, "waterprint.db")
    active_db = _safe_path(root, "waterprint.db", active=True)
    try:
        if os.path.samestat(os.stat(db), os.stat(active_db)):
            _unavailable("备份 DB 与活动 DB 同 inode")
    except OSError as exc:
        _unavailable("备份/活动 DB inode 无法核对", exc)
    for suffix in ("-wal", "-shm", "-journal"):
        if os.path.lexists(f"{db}{suffix}"):
            _unavailable(f"封闭备份含 SQLite 侧车 {suffix}")
    return root, backup


def _verify_manifest_files(root: Path, active: Path, manifest: BackupManifest) -> None:
    if "waterprint.db" not in manifest.files:
        _unavailable("清单未覆盖 waterprint.db")
    for relative, (size, sha256) in manifest.files.items():
        path = _safe_path(root, relative)
        actual_size, actual_sha = _hash_file(path)
        if (actual_size, actual_sha) != (size, sha256):
            _unavailable(f"备份文件字节与清单不符：{relative}")
        counterpart = active.joinpath(*PurePosixPath(relative).parts)
        try:
            linked = os.path.lexists(counterpart) and os.path.samestat(
                os.stat(path), os.stat(counterpart)
            )
        except OSError as exc:
            _unavailable(f"备份文件独立性无法核对：{relative}", exc)
        if linked:
            _unavailable(f"备份文件与活动文件同 inode：{relative}")
