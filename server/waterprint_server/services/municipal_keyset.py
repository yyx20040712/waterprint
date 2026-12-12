"""municipal keyset 分页游标：签名游标、首屏成员边界与 state 目录安全签发。

输入:  validated.municipal_state_dir、存储根 root_id、受保护基点集（运行根/
       数据包/旧目录——实际不在其内）；授权代次与查询绑定（调用方每次请求
       重查）；不透明游标串
输出:  KeysetPager（issue/resolve）；CursorContext（游标负载投影）；
       CursorRejected（伪造/截断/跨域/旧授权代次/边界不符——422 面）；
       签名材料只落 state 目录（不安全→StorageUnavailable 503 不发 cursor）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §5.2——镜像测试 server/tests/wp2/test_pagination.py）
# 【固定序】created_at ASC, id ASC；首屏同快照读上界 B=insert_clock（不是事
#   件水位）；续页 WHERE born_ord<=B AND (created_at,id)>(last_at,last_id)、
#   LIMIT limit+1、末页 next_cursor:null、无 OFFSET——查询 SQL 在
#   municipal_projects（本件只管游标面）。
# 【游标】不透明有版本：canonical JSON 负载（root_id,actor,scope,operation,
#   filters,sort,upper_ord,last_at,last_id,acl_epoch）＋HMAC-SHA256，
#   base64url 规范编码 `payload.mac` 两段。resolve：有界解码→常时验 MAC→
#   校版本/字段/授权/作用域/排序/首屏边界——任一不符 CursorRejected。
# 【密钥】独立运行签名材料（不复用 Bearer、不入前像/DB/CAS/备份）：按根
#   UUID 隔离落 state 目录 cursor-signing/<root_id>.key。首次签发前重验
#   state 目录与父链：既有分量无链接、目录属主=当前 uid、无组/他者写位；
#   实际不在受保护基点内（词法比较——工厂/开根面已拒重叠，此处再验）；
#   密钥文件原子排他创建（O_EXCL 0600）并复验属主/权限/非链接。任一不安
#   全→StorageUnavailable（受保 503 不发 cursor、链接目标零写入）。反射/
#   未授权读取不触本件；store 中无密钥。
# 【数值】MAC 宽度=SHA-256 输出字节；解码上限为幂积形态常量——均非容量
#   承诺；limit 1/100/1000 引用公开声明（openapi_catalog_common）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import os
import stat
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from waterprint.contracts.canonical_json import canonicalize_json, parse_json_strict

from waterprint_server.services.municipal_blob import _fsync_directory
from waterprint_server.services.municipal_runtime import StorageUnavailable
from waterprint_server.services.openapi_catalog_common import MUNICIPAL_CURSOR_MAX_CHARS

__all__ = ["CursorBinding", "CursorContext", "CursorRejected", "KeysetPager"]

_CURSOR_VERSION: Final[str] = "municipal-cursor/v1"
_SORT_KEY: Final[str] = "created_at,id"
_STATE_SUBDIR: Final[str] = "cursor-signing"
_MAC_BYTES: Final[int] = hashlib.sha256().digest_size  # 标签宽度=SHA-256 输出宽（标准库派生）
# 有界解码上限（声明面＝openapi_catalog_common.MUNICIPAL_CURSOR_MAX_CHARS——
# 负载＋MAC 的远上限；防长串资源耗尽）
_CURSOR_MAX_CHARS: Final[int] = MUNICIPAL_CURSOR_MAX_CHARS
_GROUP_OTHER_WRITE: Final[int] = stat.S_IWGRP | stat.S_IWOTH  # 组/他者写位（标准库派生）
# 0600 形态合格判定＝属主读写之外的权限位全集（S_IRWXU∪G∪O ⊕ 属主读写；标准库派生）
_FILE_MODE_MASK: Final[int] = (
    (stat.S_IRWXU | stat.S_IRWXG | stat.S_IRWXO) ^ (stat.S_IRUSR | stat.S_IWUSR)
)
_CURSOR_FIELDS: Final[tuple[str, ...]] = (
    "root_id", "actor", "scope", "operation", "filters",
    "sort", "upper_ord", "last_at", "last_id", "acl_epoch",
)


class CursorRejected(Exception):  # noqa: N818  # 422 域态非程序缺陷（ConditionalSaveRejected 先例）
    """游标不可信/不符当前查询绑定（伪造/截断/跨域/旧授权代次/边界不符）。"""


@dataclass(frozen=True)
class CursorContext:
    """游标负载投影（§5.2 十字段；filters 闭集由调用方核对）。"""

    root_id: str
    actor: str
    scope: str
    operation: str
    filters: Mapping[str, str]
    sort: str
    upper_ord: int
    last_at: str
    last_id: str
    acl_epoch: int


@dataclass(frozen=True)
class CursorBinding:
    """取页请求的绑定期望（resolve 逐字段恰等校验；任何漂移即拒）。"""

    root_id: str
    actor: str
    scope: str
    operation: str
    filters: Mapping[str, str]
    acl_epoch: int


def _encode_segment(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _decode_segment(text: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(text.encode("ascii"))
    except (binascii.Error, UnicodeEncodeError) as exc:
        raise CursorRejected("游标编码不合法（base64url 规范形态）") from exc


def _mkdir_private(directory: Path) -> None:
    """逐级建 state 私有目录（0o700——不受 umask 放宽；父链逐级 fsync）。"""
    missing: list[Path] = []
    probe = directory
    while not probe.exists():
        missing.append(probe)
        probe = probe.parent
    for candidate in reversed(missing):
        candidate.mkdir(mode=0o700, exist_ok=True)
        _fsync_directory(candidate.parent)


class KeysetPager:
    """作用域签名游标（签发/解析；密钥只在 state 目录安全签发/读取）。"""

    def __init__(self, *, state_dir: Path, root_id: str, sealed_bases: tuple[Path, ...]) -> None:
        self._state_dir = state_dir
        self._root_id = root_id
        self._sealed_bases = sealed_bases

    # ── 签发/解析面 ───────────────────────────────────────────────
    def issue(self, context: CursorContext) -> str:
        """签发下一页游标（需要签名材料；state 不安全→503 不发）。"""
        payload = canonicalize_json(self._payload(context))
        mac = hmac.new(self._signing_key(), payload, "sha256").digest()
        return f"{_encode_segment(payload)}.{_encode_segment(mac)}"

    def resolve(self, token: str, binding: CursorBinding) -> CursorContext:
        """有界解码→常时验 MAC→逐字段校验（先验 MAC 后验字段——不泄差异）。"""
        if not token or len(token) > _CURSOR_MAX_CHARS:
            raise CursorRejected("游标缺失或超有界解码上限")
        head, separator, tail = token.rpartition(".")
        if not separator or not head or not tail:
            raise CursorRejected("游标须为 payload.mac 两段")
        payload_bytes = _decode_segment(head)
        given_mac = _decode_segment(tail)
        expected_mac = hmac.new(self._signing_key(), payload_bytes, "sha256").digest()
        if not hmac.compare_digest(expected_mac, given_mac) or len(given_mac) != _MAC_BYTES:
            raise CursorRejected("游标签名不符")
        payload = parse_json_strict(payload_bytes)
        if not isinstance(payload, dict) or payload.get("version") != _CURSOR_VERSION:
            raise CursorRejected("游标版本不符")
        missing = [name for name in _CURSOR_FIELDS if name not in payload]
        if missing:
            raise CursorRejected(f"游标负载缺字段：{'、'.join(missing)}")
        extra = sorted(set(payload) - set(_CURSOR_FIELDS) - {"version"})
        if extra:
            raise CursorRejected(f"游标负载含未知字段：{'、'.join(extra)}")
        context = self._context(payload)
        self._check_binding(context, binding)
        return context

    # ── 负载面 ────────────────────────────────────────────────────
    def _payload(self, context: CursorContext) -> dict[str, object]:
        return {
            "version": _CURSOR_VERSION,
            **{name: getattr(context, name) for name in _CURSOR_FIELDS},
        }

    def _context(self, payload: dict[str, object]) -> CursorContext:
        try:
            filters = payload["filters"]
            upper_ord = payload["upper_ord"]
            acl_epoch = payload["acl_epoch"]
            if not isinstance(filters, dict) or not all(
                isinstance(key, str) and isinstance(value, str) for key, value in filters.items()
            ):
                raise CursorRejected("游标 filters 形态非法")
            if not isinstance(upper_ord, int) or isinstance(upper_ord, bool) or upper_ord < 0:
                raise CursorRejected("游标首屏边界非法")
            if not isinstance(acl_epoch, int) or isinstance(acl_epoch, bool) or acl_epoch < 0:
                raise CursorRejected("游标授权代次非法")
            for name in ("root_id", "actor", "scope", "operation", "sort", "last_at", "last_id"):
                if not isinstance(payload[name], str) or not payload[name]:
                    raise CursorRejected(f"游标 {name} 非非空字符串")
            if payload["sort"] != _SORT_KEY:
                raise CursorRejected("游标排序键不符")
            return CursorContext(
                root_id=str(payload["root_id"]),
                actor=str(payload["actor"]),
                scope=str(payload["scope"]),
                operation=str(payload["operation"]),
                filters=dict(filters),
                sort=str(payload["sort"]),
                upper_ord=upper_ord,
                last_at=str(payload["last_at"]),
                last_id=str(payload["last_id"]),
                acl_epoch=acl_epoch,
            )
        except CursorRejected:
            raise
        except (KeyError, TypeError) as exc:
            raise CursorRejected("游标负载形态非法") from exc

    def _check_binding(self, context: CursorContext, binding: CursorBinding) -> None:
        mismatches = []
        if context.root_id != binding.root_id:
            mismatches.append("root")
        if context.actor != binding.actor:
            mismatches.append("actor")
        if context.scope != binding.scope:
            mismatches.append("scope")
        if context.operation != binding.operation:
            mismatches.append("operation")
        if dict(context.filters) != dict(binding.filters):
            mismatches.append("filters")
        if context.acl_epoch != binding.acl_epoch:
            mismatches.append("acl_epoch")
        if mismatches:
            raise CursorRejected(f"游标跨域/旧代次（{'、'.join(mismatches)} 不符）")

    # ── 密钥面（state 目录安全签发）────────────────────────────────
    def _signing_key(self) -> bytes:
        """重验 state 目录与父链后读取/排他创建密钥（不安全→503 不发）。"""
        directory = self._state_dir / _STATE_SUBDIR
        self._verify_chain(directory)
        key_path = directory / f"{self._root_id}.key"
        if key_path.exists():
            return self._read_verified_key(key_path)
        _mkdir_private(directory)
        self._verify_chain(directory)
        payload = os.urandom(_MAC_BYTES)
        try:
            descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return self._read_verified_key(key_path)
        except OSError as exc:
            raise StorageUnavailable(f"游标密钥创建失败（state 目录不安全）：{exc}") from exc
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        _fsync_directory(directory)
        return self._read_verified_key(key_path)

    def _verify_chain(self, directory: Path) -> None:
        """核 state 链：既有分量无链接/非目录；state 目录自身及其下属主/权限合格。

        链接逃逸核验及于全部既有分量（不跟随链接）；属主与权限合格核验只
        及于 state 目录自身及其下分量（祖先公共目录——如 /tmp 粘滞位——不属
        本服务所有权面，不苛求）。
        """
        lexical = str(directory)
        for base in self._sealed_bases:
            base_text = str(base)
            if lexical.startswith(base_text + os.sep) or base_text.startswith(lexical + os.sep):
                raise StorageUnavailable(
                    f"state 目录与受保护基点重叠（实际不在存储/旧基点内）：{directory}"
                )
        probe = Path(directory.anchor)
        state_root = str(self._state_dir)
        for part in directory.parts[len(probe.parts):]:
            probe = probe / part
            info = probe.lstat() if probe.exists() else None
            if info is None:
                continue  # 待建分量由 _mkdir_private 落盘后复核
            if stat.S_ISLNK(info.st_mode):
                raise StorageUnavailable(f"state 目录链含符号链接（链接目标零写入）：{probe}")
            if not stat.S_ISDIR(info.st_mode):
                raise StorageUnavailable(f"state 目录链含非目录分量：{probe}")
            owned = probe == self._state_dir or str(probe).startswith(state_root + os.sep)
            if owned:
                if info.st_uid != os.getuid():
                    raise StorageUnavailable(f"state 目录分量属主非当前进程：{probe}")
                if stat.S_IMODE(info.st_mode) & _GROUP_OTHER_WRITE:
                    raise StorageUnavailable(f"state 目录分量权限过宽（组/他者可写）：{probe}")

    def _read_verified_key(self, key_path: Path) -> bytes:
        """读取密钥（复验非链接/属主/权限/宽度——不安全即拒不改用常量）。"""
        info = key_path.lstat()
        if stat.S_ISLNK(info.st_mode):
            raise StorageUnavailable(f"游标密钥为符号链接：{key_path}")
        if not stat.S_ISREG(info.st_mode):
            raise StorageUnavailable(f"游标密钥非普通文件：{key_path}")
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & _FILE_MODE_MASK:
            raise StorageUnavailable(f"游标密钥属主/权限不合格：{key_path}")
        payload = key_path.read_bytes()
        if len(payload) != _MAC_BYTES:
            raise StorageUnavailable(f"游标密钥宽度不符：{key_path}")
        return payload
