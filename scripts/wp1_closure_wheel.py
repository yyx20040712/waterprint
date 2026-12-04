"""closure wheel 子命令判定规则：archive 成员、RECORD 完整性、文本结构与摘要对账。

输入:  --wheel（新主干 wheel 路径）＋可选 --release-manifest（发布清单；登记摘要
       与闭包 equality 对账基准）
输出:  Verdict 判定数据（wheel_readable/archive_members/record_integrity/
       text_content/wheel_closure_equality/wheel_digest_reconciliation：名称/
       状态/详情/命中/排除/未执行；Check 包装与报告归 check_municipal_closure）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5b，2026-12-04；implementation-plan §7.2、§7.4；U-5；
#   C-03 §7.6.1 拆件形态：入口只留编排与报告，判定规则归本模块）。纯标准库、
#   系统 Python 直跑；zip/csv/hashlib 解析，不 import pydantic 与 waterprint
#   包；矿井水内容零容忍（--require-no-mine-content 登记，扫描无条件执行）。
#
# 【判定链】逐条：
#   1 wheel_readable：文件可读且为合法 zip（zipfile 校验）；不可读=该命中＋
#     后续三项登记未执行（fail-closed，不冒充通过）。
#   2 archive_members：成员形状冻结面——顶层恰一包 `waterprint/` 与恰一
#     `<name>.dist-info/`；包内成员后缀恰 .py（闭包为纯 Python，数据文件
#     不入包）；dist-info 文件集恰 {METADATA, WHEEL, RECORD}；成员名禁入
#     令牌（与 data_package 同组令牌，单一来源）；METADATA Name 归一化须为
#     waterprint-core，Version 与 dist-info 目录名、wheel 文件名三处一致。
#   3 record_integrity：RECORD 为合法 CSV；除 RECORD 自身（空 hash/size 行）
#     外每成员在册且 sha256=<urlsafe-b64 无填充> 与字节实算一致；缺行/多行/
#     摘要不符逐条命中。
#   4 text_content：文本面成员（登记文本后缀与 dist-info 三件）UTF-8 可解码
#     ＋逐行禁入令牌扫描（含式、不区分大小写，命中报 成员:行号）；不可解码
#     即命中；其余成员计入排除项（如实披露扫描范围，registry §4.2）。
#   5 wheel_closure_equality（仅 --release-manifest 给出时）：wheel 包内成员
#     集 ≡ 清单 entries 的 core/waterprint/** 子集（映射去 core/ 前缀），
#     双向恰等——wheel 装入恰为登记闭包 core 区，无多件（休眠内容）无缺件。
#   6 wheel_digest_reconciliation（仅 --release-manifest 给出时）：released 态
#     才可对账（prepared 态无登记基准即命中）；wheel 文件字节 SHA-256 须等
#     于 digests.wheel_sha256（登记≠实算双值在案）——摘要值与构建物的真实
#     对账（s5a proposal §7 口径，归 wheel/image 面）。
#
# 【失败纪律】任一命中即整项 fail；未执行项（wheel 不可读、清单不可用）
#   绝不冒充通过；未给 --release-manifest 时 equality/reconciliation 不注册
#   （§7.2 命令形状维持——构建期清单尚为 prepared 空态）。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_common＋wp1_closure_data_package
#   （_MINE_TOKENS 单一来源，同目录兄弟模块私有 import 先例）；全仓无循环
#   import、无函数内 import。自身私有助手：_mine_tokens、_normalized、
#   _split_name、_text_member、_metadata_fields、_record_rows、
#   _digest_matches、_members_hits、_record_hits、_text_hits、
#   _manifest_verdicts。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import base64
import csv
import hashlib
import io
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import FAIL, PASS, Verdict, _load_json, _reason  # noqa: E402
from wp1_closure_data_package import _MINE_TOKENS  # noqa: E402

__all__ = ["wheel_checks"]

_PACKAGE = "waterprint"
_PACKAGE_PREFIX = "waterprint/"
_DIST_INFO_SUFFIX = ".dist-info"
_DIST_INFO_FILES = frozenset({"METADATA", "WHEEL", "RECORD"})
_PACKAGE_SUFFIX = ".py"
_RECORD_NAME = f"{_DIST_INFO_SUFFIX}/RECORD"
_TEXT_SUFFIXES = frozenset({".py", ".json", ".toml", ".txt", ".cfg", ".md", ".yaml", ".yml"})
_RECORD_COLUMNS = 3
_MIN_DIST_INFO_DEPTH = 2  # <dist-info>/<文件> 形态的最少路径段数
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_WHEEL_NAME = "waterprint-core"  # C-14 冻结面：新主干契约 wheel 名（build_config 单源）
_UNREADABLE_NOTE = "wheel 缺失或不是合法 zip"


def _mine_tokens(text: str) -> tuple[str, ...]:
    """成员名/文本行的禁入令牌命中（含式、不区分大小写；与 data_package 同组）。"""
    folded = text.casefold()
    return tuple(token for token in _MINE_TOKENS if token in folded)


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


def _record_rows(archive: zipfile.ZipFile) -> tuple[dict[str, str], str, str]:
    """解析 RECORD：返回（成员→摘要映射, RECORD 成员名, 失败原因）。"""
    record_member = next(
        (name for name in archive.namelist() if name.endswith(_RECORD_NAME)), ""
    )
    if not record_member:
        return {}, "", "RECORD 缺失"
    try:
        text = archive.read(record_member).decode("utf-8")
    except (UnicodeDecodeError, zipfile.BadZipFile) as exc:
        return {}, record_member, f"RECORD 不可解码（{_reason(exc)}）"
    rows: dict[str, str] = {}
    for row in csv.reader(io.StringIO(text)):
        if not row:
            continue
        if len(row) != _RECORD_COLUMNS:
            return {}, record_member, f"RECORD 行列数非法：{row!r}"
        path, digest, size = row
        if path == record_member:
            if digest or size:
                return {}, record_member, "RECORD 自身行须空 hash/size"
            continue
        if not digest.startswith("sha256="):
            return {}, record_member, f"RECORD 摘要形态非法：{path}"
        rows[path] = digest.removeprefix("sha256=")
    return rows, record_member, ""


def _digest_matches(b64digest: str, data: bytes) -> bool:
    """RECORD b64url 无填充摘要 ↔ 字节实算比对。"""
    expected = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    return expected == b64digest


def _members_hits(
    archive: zipfile.ZipFile, members: list[str], wheel_path: Path
) -> list[str]:
    """archive_members 命中：顶层冻结面、包内后缀、令牌、METADATA 三处一致。"""
    hits: list[str] = []
    tops = sorted({_split_name(member)[0] for member in members})
    dist_infos = [top for top in tops if top.endswith(_DIST_INFO_SUFFIX)]
    hits.extend(
        f"wheel 顶层含冻结面之外条目：{top}"
        for top in tops if top != _PACKAGE and top not in dist_infos
    )
    if len(dist_infos) != 1:
        hits.append(f"dist-info 目录须恰一：{dist_infos}")
        return hits
    dist_info = dist_infos[0]
    hits.extend(
        f"包内成员后缀须 .py（数据文件不入包）：{member}"
        for member in members
        if member.startswith(_PACKAGE_PREFIX) and not member.endswith(_PACKAGE_SUFFIX)
    )
    hits.extend(
        f"成员名含禁入令牌 {list(tokens)}：{member}"
        for member in members if (tokens := _mine_tokens(member))
    )
    info_files = sorted(
        _split_name(member)[1] for member in members if member.startswith(f"{dist_info}/")
    )
    if set(info_files) != _DIST_INFO_FILES:
        hits.append(f"dist-info 文件集须恰 {sorted(_DIST_INFO_FILES)}：{info_files}")
    meta_name = f"{dist_info}/METADATA"
    if meta_name in members:
        fields = _metadata_fields(archive.read(meta_name).decode("utf-8", "replace"))
        if _normalized(fields.get("name", "")) != _WHEEL_NAME:
            hits.append(f"METADATA Name 归一化须为 {_WHEEL_NAME}：{fields.get('name')!r}")
        stem = wheel_path.name.split("-")[1] if "-" in wheel_path.name else ""
        versions = {
            fields.get("version"),
            dist_info.removesuffix(_DIST_INFO_SUFFIX).rsplit("-", 1)[-1],
            stem,
        }
        if len(versions) != 1:
            hits.append(
                f"Version 须三处一致（METADATA/dist-info/文件名）：{sorted(versions)}"
            )
    return hits


def _record_hits(archive: zipfile.ZipFile, members: list[str]) -> list[str]:
    """record_integrity 命中：缺行/多行/摘要不符。"""
    rows, record_member, reason = _record_rows(archive)
    if reason:
        return [f"RECORD 不可解析（{reason}）"]
    hits = [f"RECORD 行无对应成员：{name}" for name in sorted(set(rows) - set(members))]
    hits.extend(
        f"成员未在 RECORD：{name}" for name in sorted(set(members) - set(rows) - {record_member})
    )
    hits.extend(
        f"RECORD 摘要不符：{name}"
        for name in sorted(set(rows) & set(members))
        if not _digest_matches(rows[name], archive.read(name))
    )
    return hits


def _text_hits(archive: zipfile.ZipFile, members: list[str]) -> tuple[list[str], list[str]]:
    """text_content 命中与二进制披露：文本面成员逐行令牌扫描。"""
    hits: list[str] = []
    binary: list[str] = []
    scanned = 0
    for member in members:
        if not _text_member(member):
            binary.append(member)
            continue
        try:
            text = archive.read(member).decode("utf-8")
        except (UnicodeDecodeError, zipfile.BadZipFile) as exc:
            hits.append(f"文本成员不可解码为 UTF-8（{_reason(exc)}）：{member}")
            continue
        scanned += 1
        for number, line in enumerate(text.splitlines(), start=1):
            if tokens := _mine_tokens(line):
                hits.append(f"文本扫描命中禁入令牌 {list(tokens)}：{member}:{number}")
                break
    return hits, binary


def wheel_checks(
    wheel_path: Path,
    *,
    require_no_mine_content: bool,
    release_manifest: Path | None,
) -> tuple[Verdict, ...]:
    """wheel 子命令判定链（fail-closed；见规格头逐条规则）。"""
    del require_no_mine_content  # U-5：扫描无条件执行；旗标随入口 inputs 登记
    try:
        archive = zipfile.ZipFile(wheel_path)
        corrupt = archive.testzip()
        members = [name for name in archive.namelist() if not name.endswith("/")]
    except (OSError, zipfile.BadZipFile) as exc:
        reason = f"{_UNREADABLE_NOTE}（{_reason(exc)}）：{wheel_path.name}"
        deferred = tuple(
            Verdict(name, FAIL, f"{_UNREADABLE_NOTE}，本判定未执行", (), (), (f"{name}: {reason}",))
            for name in ("archive_members", "record_integrity", "text_content")
        )
        return (Verdict("wheel_readable", FAIL, reason, (reason,), ()), *deferred)
    readable = Verdict(
        "wheel_readable",
        PASS if corrupt is None else FAIL,
        f"zip 文件成员 {len(members)}（目录项不计）" if corrupt is None else "zip 校验失败",
        () if corrupt is None else (corrupt,),
        (),
    )
    members_hit_list = _members_hits(archive, members, wheel_path)
    members_verdict = Verdict(
        "archive_members", FAIL if members_hit_list else PASS,
        f"成员 {len(members)}；顶层 {len({_split_name(m)[0] for m in members})}；"
        f"冻结面={_PACKAGE} 包＋恰一 dist-info",
        tuple(members_hit_list), (),
    )
    record_hit_list = _record_hits(archive, members)
    record_verdict = Verdict(
        "record_integrity", FAIL if record_hit_list else PASS,
        "RECORD 摘要与成员对账", tuple(record_hit_list), (),
    )
    text_hit_list, binary = _text_hits(archive, members)
    text_verdict = Verdict(
        "text_content", FAIL if text_hit_list else PASS,
        f"文本扫描 {len(members) - len(binary)} 个成员；其余 {len(binary)} 个（如实披露）",
        tuple(text_hit_list), tuple(binary),
    )
    verdicts = [readable, members_verdict, record_verdict, text_verdict]
    if release_manifest is not None:
        verdicts.extend(_manifest_verdicts(release_manifest, wheel_path, members))
    return tuple(verdicts)


def _manifest_verdicts(
    release_manifest: Path, wheel_path: Path, members: list[str]
) -> tuple[Verdict, ...]:
    """发布清单对账：闭包 equality＋wheel 摘要 reconciliation（released 态）。

    清单不可用时只出一张 fail 判定（wheel_manifest_readable）并登记两项
    未执行——可独立执行的规则不被单点失败阻断，但未执行项绝不冒充通过。
    """
    try:
        document = _load_json(release_manifest.read_bytes())
        if not isinstance(document, dict):
            raise ValueError("顶层须为对象")
    except (OSError, ValueError) as exc:
        return (Verdict(
            "wheel_manifest_readable", FAIL,
            "发布清单不可用，对账两项未执行",
            (f"发布清单不可读或不可解析（{_reason(exc)}）：{release_manifest.name}",),
            (),
            ("wheel_closure_equality/wheel_digest_reconciliation: 清单不可用，未执行",),
        ),)
    entries = document.get("entries") if isinstance(document.get("entries"), list) else []
    expected = {
        entry.removeprefix("core/")
        for entry in entries
        if isinstance(entry, str) and entry.startswith("core/waterprint/")
    }
    actual = {member for member in members if member.startswith(_PACKAGE_PREFIX)}
    eq_hits = [f"wheel 多于清单闭包（休眠内容）：{name}" for name in sorted(actual - expected)]
    eq_hits.extend(f"清单闭包未入 wheel：{name}" for name in sorted(expected - actual))
    equality = Verdict(
        "wheel_closure_equality", FAIL if eq_hits else PASS,
        f"wheel 包内 {len(actual)} ≡ 清单 core 区闭包 {len(expected)}",
        tuple(eq_hits), (),
    )
    status = document.get("status")
    digests = document.get("digests") if isinstance(document.get("digests"), dict) else {}
    declared = digests.get("wheel_sha256")
    digest_hits: list[str] = []
    if status != "released":
        digest_hits.append(f"wheel_sha256 对账须 released 态（status={status!r}）")
    elif not (isinstance(declared, str) and _HEX64.fullmatch(declared)):
        digest_hits.append(f"digests/wheel_sha256 须 64 位小写十六进制：{declared!r}")
    else:
        actual_hex = hashlib.sha256(wheel_path.read_bytes()).hexdigest()
        if declared != actual_hex:
            digest_hits.append(
                "digests/wheel_sha256 与构建物不符（疑似被篡改）"
                f"登记={declared!r} 实算={actual_hex!r}"
            )
    reconciliation = Verdict(
        "wheel_digest_reconciliation", FAIL if digest_hits else PASS,
        f"wheel 文件 SHA-256 ↔ digests.wheel_sha256（status={status!r}）",
        tuple(digest_hits), (),
    )
    return equality, reconciliation
