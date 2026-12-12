"""municipal CAS 对象存储：服务端摘要寻址、不可覆盖发布与验证后打开。

输入:  运行根 Path（blobs/sha256 桶目录与 staging/）；待发布字节
输出:  BlobStore（publish/open/read_bytes）；BlobHandle（digest/
       byte_length）；路径只接受已校验小写 SHA-256 hex；损坏→隔离根
       （拒读封新写）；同卷 os.link 不可覆盖发布＋目录 fsync（设计 §3.3）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §3.3——镜像测试 server/tests/wp2/test_storage.py）
#
# 【发布协议】独占随机 staging 文件 → 一次性写全量字节 → 文件 fsync →
#   os.link 同卷原子发布（目标已存在即失败，绝不 os.replace 覆盖）→
#   fsync 桶目录 → unlink staging → fsync staging 目录。新目录父链逐级
#   落盘（fsync 各新建父目录）。
# 【去重/碰撞】目标已存在时重开普通文件比长度与真实摘要（逐字节物证）；
#   一致仅去重（返回同一 BlobHandle）；不一致=既有对象损坏，保留证据并
#   隔离根（不原地改写/删除，不覆盖坏字节）。
# 【拒绝面】digest 仅小写 hex 64（按摘要两级分桶，绝不接受请求路径）；
#   符号链接逃逸/特殊文件/跨卷（EXDEV）/硬链接或目录 fsync 不支持
#   （EPERM/ENOSYS/EOPNOTSUPP）→ StorageUnavailable。
# 【摘要】canonical JSON 用 L0 canonicalize_json（消费方按其产出字节调
#   publish）；对实际字节一律 hash_evidence_bytes——不加工程域、不按文件
#   名/mtime 核实。SQL 引用只登记已耐久发布的对象（blob_refs 由调用方在
#   发布返回后登记；本件不触 SQL）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import errno
import os
import re
import secrets
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Final, NoReturn

from waterprint.contracts.canonical_json import hash_evidence_bytes

from waterprint_server.services.municipal_runtime import StorageUnavailable, StoreIntegrityError

__all__ = ["BlobHandle", "BlobStore"]

_DIGEST_PATTERN: Final[re.Pattern[str]] = re.compile(r"[0-9a-f]{64}\Z")
_STAGING_DIR: Final[str] = "staging"
_BLOBS_DIR: Final[str] = "blobs"
_HASH_DIR: Final[str] = "sha256"
_BUCKET_DEPTH: Final[int] = 2  # 摘要前缀桶字符数（目录布局代号，非工程数值）
_RANDOM_STAGING_BYTES: Final[int] = 16  # staging 随机名字节数（唯一性，非容量承诺）
_UNSUPPORTED_LINK = frozenset({errno.EPERM, errno.ENOSYS, errno.EOPNOTSUPP, errno.ENOTSUP})


def _fsync_directory(path: Path) -> None:
    """目录 fsync（元数据持久化屏障；不支持的平台=StorageUnavailable）。"""
    handle = os.open(path, os.O_RDONLY)
    try:
        os.fsync(handle)
    except OSError as exc:  # 目录 fsync 缺失的部署不进可写模式（设计 §3.1）
        raise StorageUnavailable(f"目录 fsync 不受支持：{path}（{exc}）") from exc
    finally:
        os.close(handle)


def _mkdir_persisted(directory: Path) -> None:
    """逐级建目录并 fsync 各新建父目录（新目录父链亦须持久化——§3.3）。"""
    missing: list[Path] = []
    probe = directory
    while not probe.exists():
        missing.append(probe)
        probe = probe.parent
    for candidate in reversed(missing):
        candidate.mkdir(exist_ok=True)
        _fsync_directory(candidate.parent)


@dataclass(frozen=True)
class BlobHandle:
    """已耐久发布对象的寻址句柄（digest=小写 hex；byte_length=实际字节长）。"""

    digest: str
    byte_length: int


class BlobStore:
    """摘要寻址对象存储（不可覆盖发布、验证后打开、损坏隔离根）。"""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._sealed_reason: str | None = None

    # ── 隔离面 ────────────────────────────────────────────────────
    @property
    def sealed(self) -> bool:
        """根是否已被完整性隔离（拒读封新写）。"""
        return self._sealed_reason is not None

    def _seal(self, reason: str) -> NoReturn:
        """隔离根并拒绝本操作（保留现场，不自动修复/降级——设计 §3.3）。"""
        self._sealed_reason = reason
        raise StoreIntegrityError(reason)

    def _reject_if_sealed(self) -> None:
        if self._sealed_reason is not None:
            raise StoreIntegrityError(f"存储根已隔离，拒绝后续访问：{self._sealed_reason}")

    # ── 路径面 ────────────────────────────────────────────────────
    def _validate_digest(self, digest: str) -> Path:
        if not _DIGEST_PATTERN.fullmatch(digest):
            raise StoreIntegrityError(f"非法对象摘要（仅小写 SHA-256 hex）：{digest!r}")
        return self._root / _BLOBS_DIR / _HASH_DIR / digest[:_BUCKET_DEPTH] / digest

    def _reject_symlink_or_special(self, path: Path) -> None:
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode):
            self._seal(f"对象路径含符号链接（逃逸拒绝）：{path}")
        if not stat.S_ISREG(info.st_mode):
            self._seal(f"对象路径非普通文件：{path}")

    # ── 验证面 ────────────────────────────────────────────────────
    def _verify_object(self, path: Path, digest: str, byte_length: int) -> None:
        """重开普通文件比长度与真实摘要（不一致=损坏，隔离根保留证据）。"""
        self._reject_symlink_or_special(path)
        actual = path.read_bytes()
        if len(actual) != byte_length or hash_evidence_bytes(actual) != digest:
            self._seal(f"既有对象与摘要不符（保留证据并隔离）：{path}")

    # ── 发布面 ────────────────────────────────────────────────────
    def publish(self, data: bytes) -> BlobHandle:
        """发布字节（同卷 staging→fsync→link 不可覆盖→目录 fsync→清 staging）。"""
        self._reject_if_sealed()
        digest = hash_evidence_bytes(data)
        handle = BlobHandle(digest=digest, byte_length=len(data))
        final = self._validate_digest(digest)
        if final.exists():
            self._verify_object(final, digest, handle.byte_length)
            return handle  # 已存在一致对象：仅去重，不重写
        _mkdir_persisted(final.parent)
        staging = self._root / _STAGING_DIR / secrets.token_hex(_RANDOM_STAGING_BYTES)
        _mkdir_persisted(staging.parent)  # staging 目录缺失即建（父链逐级 fsync）
        descriptor = os.open(staging, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(descriptor, data)
            os.fsync(descriptor)  # 文件 fsync（未确认落盘不得发布）
        finally:
            os.close(descriptor)
        try:
            os.link(staging, final)  # 同卷不覆盖原子发布（绝不 os.replace）
        except FileExistsError:
            return self._dedupe_after_race(staging, final, handle)
        except OSError as exc:
            staging.unlink(missing_ok=True)
            if exc.errno == errno.EXDEV:
                raise StorageUnavailable("staging 与桶跨卷——拒绝发布（设计 §3.3）") from exc
            if exc.errno in _UNSUPPORTED_LINK:
                raise StorageUnavailable(
                    f"同卷硬链接发布不受支持（{exc}）——拒可写模式（设计 §3.3）"
                ) from exc
            raise
        _fsync_directory(final.parent)  # 目标目录 fsync（目录项持久化）
        staging.unlink()
        _fsync_directory(staging.parent)  # staging 目录 fsync（删除项持久化）
        return handle

    def _dedupe_after_race(
        self, staging: Path, final: Path, handle: BlobHandle
    ) -> BlobHandle:
        """另一发布者已链接：复用者亦须核验一致并持久屏障后方可交 SQL 引用。"""
        self._verify_object(final, handle.digest, handle.byte_length)
        _fsync_directory(final.parent)
        staging.unlink()
        _fsync_directory(staging.parent)
        return handle

    # ── 读取面 ────────────────────────────────────────────────────
    def open(self, digest: str) -> BlobHandle:
        """验证后打开（长度+真实摘要核实；缺失/不符不回默认不出坏字节）。"""
        self._reject_if_sealed()
        final = self._validate_digest(digest)
        if not final.is_file():
            self._seal(f"被引用对象缺失：{digest}")
        self._verify_object(final, digest, final.stat().st_size)
        return BlobHandle(digest=digest, byte_length=final.stat().st_size)

    def read_bytes(self, digest: str) -> bytes:
        """读对象字节（读取后复核摘要；损坏即隔离，不出坏字节）。"""
        self._reject_if_sealed()
        final = self._validate_digest(digest)
        if not final.is_file():
            self._seal(f"被引用对象缺失：{digest}")
        actual = final.read_bytes()
        if hash_evidence_bytes(actual) != digest:
            self._seal(f"对象字节与摘要不符：{digest}")
        return actual
