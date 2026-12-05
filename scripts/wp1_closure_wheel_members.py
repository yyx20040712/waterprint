"""closure wheel 子命令判定规则核：archive 物理成员投影（物理头分类、冻结面诊断、
目录披露、普通文件投影与 dist-info 身份）。

输入:  已打开的 ZipFile＋其完整有序 ZipInfo 列表＋wheel 文件名（路径只取
       文件名一处，用于 Version 三处一致）
输出:  MemberProjection（archive_members 命中/排除项、普通文件 ZipInfo 投影、
       RECORD 与合格 METADATA 身份）＋wheel 判定链消费的成员级纯助手（路径
       拆分/文本成员谓词/METADATA 头字段/禁入令牌/合格 METADATA 取版本）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 第六波创建，2026-12-05；design §2.4 #4/#5；自
#   wp1_closure_wheel 按职责拆出——行数预算只以拆分满足，先登记后建）：一次
#   物理投影供四个消费面（成员冻结面、RECORD 对账、文本扫描、清单对账）同源
#   取件，不各自按名字枚举成员。
#   【投影】按 ZipInfo 物理遍历（不只 namelist 集合）——重名物理成员逐个可见
#   即命中，只留首见件入投影。每个物理头先保留完整路径与顶层根，再分类：
#   Unix（create_system==3）且类型位已声明时看 stat.S_IFMT(external_attr>>16)
#   ——S_IFDIR＝目录形、S_IFREG＝普通文件、其余（符号链接/FIFO/设备/套接字
#   等）＝特殊类型，记「类型＋路径」命中，不借名字形充任普通文件或合法目录、
#   不产生文件；显式目录不能充任文件；非 Unix 或类型位为 0（仅权限）沿既有
#   ZIP 名形规则（尾 /=目录形，其余=文件）。目录形条目携带字节记 hit、零字
#   节记 excluded 如实披露，二者都不产生文件；普通文件投影（零长度普通文件
#   也是文件）才进包内/文件集判定；恰一 dist-info 顶层身份独立看物理顶层
#   （含目录头与特殊成员，不因过滤漏掉第二个根或丢额外非法成员）；冻结面之
#   外类型/路径（含名为 waterprint 的顶层普通文件）即命中；包内成员后缀恰
#   .py（数据文件不入包）；成员名禁入令牌（与 data_package 同组令牌，单一来
#   源）；dist-info 文件集恰 {METADATA, WHEEL, RECORD}，只读普通文件投影
#   （相对尾段非空，保留完整相对路径不取 basename）；METADATA Name 归一化须
#   为 waterprint-core，Version 与 dist-info 目录名、wheel 文件名三处一致；
#   METADATA 在场而无 Version 行（含 0 字节）记「METADATA 缺 Version 行」命中
#   （【第六项，主控裁决纳入】正规 fail 判定，不得以 None 参与排序而崩溃）。
#   【同源取件】投影另给出 RECORD（首个以 .dist-info/RECORD 结尾的普通文件）
#   与合格 METADATA（恰一 dist-info 内的 METADATA 普通文件）的 ZipInfo；
#   wp1_closure_wheel 的四个消费面只从同一投影选件、按对应 ZipInfo 读字节，
#   不按名字重开命中另一个同名成员；合格 METADATA 不可得（无恰一 dist-info
#   或无该普通文件）时版本为空串（released 版本交叉约束既有守卫照旧跳过）。
#   【依赖】依赖方向单一：本模块 → wp1_closure_data_package（_MINE_TOKENS 单一
#   来源，不复制数据）；不反向 import wp1_closure_wheel；全仓无循环 import、无
#   函数内 import。纯标准库（re/stat/zipfile）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import re
import stat
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_data_package import _MINE_TOKENS  # noqa: E402

__all__ = ["MemberProjection", "metadata_version", "project_members"]

_PACKAGE = "waterprint"
_PACKAGE_PREFIX = "waterprint/"
_DIST_INFO_SUFFIX = ".dist-info"
_DIST_INFO_FILES = frozenset({"METADATA", "WHEEL", "RECORD"})
_PACKAGE_SUFFIX = ".py"
_RECORD_NAME = f"{_DIST_INFO_SUFFIX}/RECORD"
_TEXT_SUFFIXES = frozenset({".py", ".json", ".toml", ".txt", ".cfg", ".md", ".yaml", ".yml"})
_MIN_DIST_INFO_DEPTH = 2  # <dist-info>/<文件> 形态的最少路径段数
_WHEEL_NAME = "waterprint-core"  # C-14 冻结面：新主干契约 wheel 名（build_config 单源）
_DIRECTORY, _REGULAR, _SPECIAL = "directory", "regular", "special"  # 物理头三分类
_SPECIAL_WORDS = (
    (stat.S_IFLNK, "符号链接"), (stat.S_IFIFO, "FIFO"), (stat.S_IFCHR, "字符设备"),
    (stat.S_IFBLK, "块设备"), (stat.S_IFSOCK, "套接字"),
)  # 特殊类型报告用词（按 S_IFMT；未列者＝其他类型）


@dataclass(frozen=True)
class MemberProjection:
    """archive_members 物理投影（规则见规格头【投影】）：hits＝命中；excluded＝纯
    目录项披露；entries＝全部普通文件物理头（原序，含重名尾本——文本扫描逐头各读
    自身字节）；files＝普通文件 ZipInfo（原序，重名只留首见——包内成员/文件集/RECORD
    对账的成员投影）；dist_info＝恰一时的 dist-info 顶层名（否则空串）；
    record/metadata＝RECORD 与合格 METADATA 的 ZipInfo（无则 None）。"""

    hits: tuple[str, ...]
    excluded: tuple[str, ...]
    entries: tuple[zipfile.ZipInfo, ...]
    files: tuple[zipfile.ZipInfo, ...]
    dist_info: str
    record: zipfile.ZipInfo | None
    metadata: zipfile.ZipInfo | None


def _mine_tokens(text: str) -> tuple[str, ...]:
    """成员名/文本行的禁入令牌命中（含式、不区分大小写；与 data_package 同组）。"""
    folded = text.casefold()
    return tuple(token for token in _MINE_TOKENS if token in folded)


def _physical_kind(info: zipfile.ZipInfo) -> str:
    """物理头分类（规格头【投影】）：Unix 且类型位已声明按 S_IFMT 判型（显式目录不
    充任文件、特殊类型不充任文件/目录）；非 Unix 或类型位为 0 沿 ZIP 名形规则。"""
    file_type = stat.S_IFMT(info.external_attr >> 16) if info.create_system == 3 else 0
    if file_type == stat.S_IFDIR:
        return _DIRECTORY
    if file_type not in (0, stat.S_IFREG):
        return _SPECIAL
    if not file_type and info.filename.endswith("/"):  # 类型未声明：沿 ZIP 名形规则
        return _DIRECTORY
    return _REGULAR


def _special_label(info: zipfile.ZipInfo) -> str:
    """特殊类型字样＋八进制类型位（如「符号链接 0o120000」）。"""
    file_type = stat.S_IFMT(info.external_attr >> 16)
    word = next((word for kind, word in _SPECIAL_WORDS if kind == file_type), "其他类型")
    return f"{word} {oct(file_type)}"


def _normalized(name: str) -> str:
    """PEP 503 包名归一化。"""
    return re.sub(r"[-_.]+", "-", name).lower()


def _split_name(member: str) -> tuple[str, str]:
    """成员路径 →（顶层段, 段内余路径）。"""
    head, _, tail = member.partition("/")
    return head, tail


def _text_member(member: str) -> bool:
    """文本面成员判定：登记文本后缀，或 dist-info 三件（无后缀）。"""
    if Path(member).suffix.lower() in _TEXT_SUFFIXES:
        return True
    parts = member.split("/")
    return len(parts) >= _MIN_DIST_INFO_DEPTH and parts[-2].endswith(_DIST_INFO_SUFFIX)


def _metadata_fields(text: str) -> dict[str, str]:
    """METADATA 头部字段（Name/Version 行；正文不入）。"""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            break
        key, sep, value = line.partition(":")
        if sep:
            fields.setdefault(key.strip().lower(), value.strip())
    return fields


def project_members(
    archive: zipfile.ZipFile, infos: list[zipfile.ZipInfo], wheel_path: Path
) -> MemberProjection:
    """archive_members 物理投影（B2 物理遍历）与排除项（纯目录项披露）。"""
    hits: list[str] = []
    excluded: list[str] = []
    seen: set[str] = set()
    names: list[str] = []
    entries: list[zipfile.ZipInfo] = []
    files: list[zipfile.ZipInfo] = []
    for info in infos:
        name = info.filename
        kind = _physical_kind(info)
        if name in seen:
            hits.append(
                f"重名物理成员（{info.file_size} 字节尾本，冻结面外类型）：{name}"
            )
            if kind == _REGULAR:
                entries.append(info)  # 重名尾本仍是物理头：文本扫描逐头各读自身字节
            continue
        seen.add(name)
        names.append(name)
        if kind == _SPECIAL:
            hits.append(
                f"非普通类型物理成员（{_special_label(info)}，不借名字形充任文件/目录）：{name}"
            )
            if tokens := _mine_tokens(name):
                hits.append(f"成员名含禁入令牌 {list(tokens)}：{name}")
            continue  # 特殊类型不产生文件、不充任合法目录
        if kind == _DIRECTORY:
            if info.file_size or info.compress_size:
                hits.append(f"目录形条目携带字节（冻结面外类型）：{name}")
            else:
                excluded.append(f"纯目录项（零字节）：{name}")
            continue  # 目录（头）不产生文件、不入普通文件投影
        entries.append(info)
        files.append(info)
        top, _ = _split_name(name)
        is_package = name.startswith(_PACKAGE_PREFIX)
        is_dist_info = top.endswith(_DIST_INFO_SUFFIX) and "/" in name
        if name == _PACKAGE:
            hits.append(f"名为 {_PACKAGE} 的顶层普通文件（冻结面外类型）：{name}")
        elif not is_package and not is_dist_info:
            hits.append(f"wheel 顶层含冻结面之外条目：{name}")
        elif is_package and not name.endswith(_PACKAGE_SUFFIX):
            hits.append(f"包内成员后缀须 .py（数据文件不入包）：{name}")
        if tokens := _mine_tokens(name):
            hits.append(f"成员名含禁入令牌 {list(tokens)}：{name}")
    dist_infos = sorted(
        {top for top in (_split_name(name)[0] for name in names)
         if top.endswith(_DIST_INFO_SUFFIX)}
    )
    record = next((info for info in files if info.filename.endswith(_RECORD_NAME)), None)
    if len(dist_infos) != 1:
        hits.append(f"dist-info 目录须恰一：{dist_infos}")
        return MemberProjection(tuple(hits), tuple(excluded), tuple(entries), tuple(files),
                                 "", record, None)
    dist_info = dist_infos[0]
    info_files = sorted(
        _split_name(info.filename)[1] for info in files
        if info.filename.startswith(f"{dist_info}/")
    )
    if set(info_files) != _DIST_INFO_FILES:
        hits.append(f"dist-info 文件集须恰 {sorted(_DIST_INFO_FILES)}：{info_files}")
    metadata = next((info for info in files if info.filename == f"{dist_info}/METADATA"), None)
    if metadata is not None:
        fields = _metadata_fields(archive.read(metadata).decode("utf-8", "replace"))
        if _normalized(fields.get("name", "")) != _WHEEL_NAME:
            hits.append(f"METADATA Name 归一化须为 {_WHEEL_NAME}：{fields.get('name')!r}")
        version = fields.get("version")
        if version is None:
            # 【第六项】无 Version 行（含 0 字节 METADATA）：三处一致无从核起——记正规
            # 命中；None 不得进入排序比较（有效输入崩溃＝失败，不是能力外）
            hits.append(f"METADATA 缺 Version 行（三处一致无从核起）：{metadata.filename}")
        else:
            stem = wheel_path.name.split("-")[1] if "-" in wheel_path.name else ""
            versions = {
                version,
                dist_info.removesuffix(_DIST_INFO_SUFFIX).rsplit("-", 1)[-1],
                stem,
            }
            if len(versions) != 1:
                hits.append(f"Version 须三处一致（METADATA/dist-info/文件名）：{sorted(versions)}")
    return MemberProjection(tuple(hits), tuple(excluded), tuple(entries), tuple(files),
                             dist_info, record, metadata)


def metadata_version(archive: zipfile.ZipFile, projection: MemberProjection) -> str:
    """合格 METADATA 的 Version（不可得=空串）：按其 ZipInfo 读字节，不按名字重开。"""
    metadata = projection.metadata
    if metadata is None:
        return ""
    try:
        return _metadata_fields(
            archive.read(metadata).decode("utf-8", "replace")
        ).get("version", "")
    except (OSError, zipfile.BadZipFile, KeyError):
        return ""
