"""municipal 归档文件系统原语：安全打开、独占写入与逐级目录持久化。

输入:  归档根内由服务端固定生成的 Path，或有界 canonical JSON 字节
输出:  普通文件只读句柄、独占写句柄、文件及新目录 fsync 持久化屏障
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B4 设计 §6.1；municipal_event_archive 唯一消费方）
# 【路径】任何写入前先以 lstat 逐级检查完整现存父链，拒绝符号链接、特殊文件、
#   非目录及缺失祖先后重现的逃逸形态，不以叶子检查代替；文件打开同时使用
#   O_NOFOLLOW 与 fstat。路径均由归档段摘要和服务端固定文件名生成，不接受
#   project_id、请求文件名或外部相对路径。
# 【创建】独占 O_EXCL 写入，写完 flush＋fsync；目录逐级创建，每个新目录项
#   立即 fsync 其父目录。缺失的已承诺成员是 StoreIntegrityError；权限、空间、
#   跨卷及 fsync 等真实 I/O 异常原样交上层转 write_hold，不在此改写现场。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import BinaryIO

from waterprint_server.services.municipal_runtime import StoreIntegrityError

__all__ = ["fsync_directory", "mkdir_persisted", "open_regular", "write_new"]


def _check_directory_chain(directory: Path) -> list[Path]:
    """在任何写入前核验全部现存祖先，返回按根到叶排列的待建目录。"""
    directory = directory.absolute()
    missing: list[Path] = []
    for candidate in reversed((directory, *directory.parents)):
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            missing.append(candidate)
            continue
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise StoreIntegrityError(f"归档父链含链接、逃逸或非目录：{candidate}")
        if missing:
            raise StoreIntegrityError(f"归档路径在缺失祖先后重新出现：{candidate}")
    return missing


def _require_directory(path: Path) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError as exc:
        raise StoreIntegrityError(f"归档目录缺失：{path}") from exc
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise StoreIntegrityError(f"归档路径不是真实目录或含链接：{path}")


def fsync_directory(path: Path) -> None:
    """持久化目录项；打开前复核完整父链，I/O 失败原样上抛。"""
    _check_directory_chain(path)
    _require_directory(path)
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def mkdir_persisted(directory: Path) -> None:
    """先核完整现存父链，再逐级建目录并 fsync 每个新目录的父目录。"""
    missing = _check_directory_chain(directory)
    for candidate in missing:
        try:
            candidate.mkdir()
        except FileExistsError:
            _check_directory_chain(candidate)
            _require_directory(candidate)
        else:
            fsync_directory(candidate.parent)


def open_regular(path: Path) -> BinaryIO:
    """最终路径新句柄；核全父链，O_NOFOLLOW 与 fstat 拒绝链接和特殊文件。"""
    _check_directory_chain(path.parent)
    try:
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise StoreIntegrityError(f"归档成员不是普通文件或含链接：{path}")
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError as exc:
        raise StoreIntegrityError(f"归档成员缺失：{path}") from exc
    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
        os.close(descriptor)
        raise StoreIntegrityError(f"归档成员不是普通文件：{path}")
    try:
        return os.fdopen(descriptor, "rb")
    except OSError:
        os.close(descriptor)
        raise


def _create_file(path: Path) -> BinaryIO:
    """核全父链后以所有者读写权限独占创建 staging 文件，不覆盖既有路径。"""
    _check_directory_chain(path.parent)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, stat.S_IRUSR | stat.S_IWUSR)
    try:
        return os.fdopen(descriptor, "wb")
    except OSError:
        os.close(descriptor)
        raise


def _sync_file(handle: BinaryIO) -> None:
    handle.flush()
    os.fsync(handle.fileno())


def write_new(path: Path, content: bytes) -> None:
    """独占写入并 fsync 一个有界小文件（manifest 或 SEALED）。"""
    with _create_file(path) as handle:
        handle.write(content)
        _sync_file(handle)
