"""closure wheel 子命令判定规则：archive 物理遍历、RECORD 完整性、文本结构与清单绑定对账。

输入:  --wheel（新主干 wheel 路径）＋ --release-manifest（发布清单；CLI 必绑，
       最终判定不得脱离清单，主控裁定 M3）
输出:  Verdict 判定数据（wheel_readable/archive_members/record_integrity/
       text_content/wheel_closure_equality/reconciliation_scope 或
       wheel_digest_reconciliation＋released 交叉约束：名称/状态/详情/命中/
       排除/未执行；Check 包装与报告归 check_municipal_closure）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5b，2026-12-04；S5ab 整改 2026-12-04，B2/M3，主控裁定；
#   implementation-plan §7.2、§7.4；U-5；C-03 §7.6.1 拆件形态）。纯标准库、
#   系统 Python 直跑；zip/csv/hashlib 解析，不 import pydantic 与 waterprint
#   包；矿井水内容零容忍（--require-no-mine-content 登记，扫描无条件执行）。
#
# 【判定链】逐条：
#   1 wheel_readable：文件可读且为合法 zip（zipfile 校验）；不可读=该命中＋
#     后续判定登记未执行（fail-closed，不冒充通过）。
#   2 archive_members：按 ZipInfo 物理遍历（【B2 整改】不只 namelist 集合——
#     重名物理成员逐个可见）；成员形状冻结面——顶层恰一包 `waterprint/`
#     与恰一 `<name>.dist-info/`；重名物理成员即命中；目录形条目携带字节
#     即命中（纯目录项计入排除项如实披露）；冻结面之外类型/路径（含名为
#     waterprint 的顶层普通文件）即命中；包内成员后缀恰 .py（数据文件不入
#     包）；dist-info 文件集恰 {METADATA, WHEEL, RECORD}；成员名禁入令牌
#     （与 data_package 同组令牌，单一来源）；METADATA Name 归一化须为
#     waterprint-core，Version 与 dist-info 目录名、wheel 文件名三处一致。
#   3 record_integrity：RECORD 为合法 CSV；【B2 整改】逐行对账——每成员
#     恰一行（重复行命中）；RECORD 自身行必须存在（空 hash/size）；其余行
#     sha256=<urlsafe-b64 无填充> 与字节实算一致、size 十进制非负且与实际
#     大小一致（负数/形态非法/不符逐条命中）。
#   4 text_content：文本面成员（登记文本后缀与 dist-info 三件）UTF-8 可解码
#     ＋逐行禁入令牌扫描（含式、不区分大小写，命中报 成员:行号）；不可解码
#     即命中；其余成员计入排除项（如实披露扫描范围，registry §4.2）。
#   5 清单绑定（【M3 整改】CLI --release-manifest 必绑；缺绑=argparse 拒）：
#     prepared 态＝预扫——内容判定＋闭包 equality 照常，digests 空态无登记
#     基准，reconciliation_scope 判定显式登记「摘要对账未执行，本结果不得
#     作为最终判定」（报告 inputs.mode="pre-scan"）；released 态＝最终——
#     全量执法：闭包 equality 双向恰等＋摘要 reconciliation（登记≠实算双值）
#     ＋交叉约束（public_modules 逐名解析到仓内模块；package_root_shims 在
#     场且为包根 __init__.py；METADATA Version == artifact.version——伪造
#     版本即拒），inputs.mode="final"。
#   6 wheel_closure_equality：wheel 包内成员集 ≡ 清单 entries 的
#     core/waterprint/** 子集（映射去 core/ 前缀），双向恰等——wheel 装入
#     恰为登记闭包 core 区，无多件（休眠内容）无缺件。
#
# 【失败纪律】任一命中即整项 fail；未执行项（wheel 不可读、清单不可用）
#   绝不冒充通过；两态输出显式区分（inputs.mode）。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_common＋wp1_closure_data_package
#   （_MINE_TOKENS 单一来源）＋wp1_closure_sources（module_file，released
#   交叉约束）；全仓无循环 import、无函数内 import。自身私有助手：
#   _mine_tokens、_normalized、_split_name、_text_member、_metadata_fields、
#   _record_rows、_digest_matches、_members_hits、_record_hits、_text_hits、
#   _load_manifest、_manifest_verdicts。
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
from wp1_closure_sources import module_file  # noqa: E402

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
_MODE_PRE_SCAN = "pre-scan（prepared 空态，摘要对账未执行）"
_MODE_FINAL = "final（released，对账已执法）"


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


def _record_rows(
    archive: zipfile.ZipFile, infos: list[zipfile.ZipInfo]
) -> tuple[dict[str, tuple[str, str]], list[str], str]:
    """解析 RECORD：返回（成员→(摘要, size) 映射, 重复路径, 失败原因）。

    【B2】重复行独立返回（首行入库、其余记重复）；RECORD 自身行的存在性
    由调用方对账（不在 rows 即缺自身行）。
    """
    record_member = next(
        (info.filename for info in infos if info.filename.endswith(_RECORD_NAME)), ""
    )
    if not record_member:
        return {}, [], "RECORD 缺失"
    try:
        text = archive.read(record_member).decode("utf-8")
    except (UnicodeDecodeError, zipfile.BadZipFile) as exc:
        return {}, [], f"RECORD 不可解码（{_reason(exc)}）"
    rows: dict[str, tuple[str, str]] = {}
    duplicates: list[str] = []
    for row in csv.reader(io.StringIO(text)):
        if not row:
            continue
        if len(row) != _RECORD_COLUMNS:
            return {}, [], f"RECORD 行列数非法：{row!r}"
        path, digest, size = row
        if path in rows:
            duplicates.append(path)
            continue
        if path == record_member:
            if digest or size:
                return {}, [], "RECORD 自身行须空 hash/size"
            rows[path] = ("", "")
            continue
        if not digest.startswith("sha256="):
            return {}, [], f"RECORD 摘要形态非法：{path}"
        rows[path] = (digest.removeprefix("sha256="), size)
    return rows, duplicates, ""


def _digest_matches(b64digest: str, data: bytes) -> bool:
    """RECORD b64url 无填充摘要 ↔ 字节实算比对。"""
    expected = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    return expected == b64digest


def _members_hits(
    archive: zipfile.ZipFile, infos: list[zipfile.ZipInfo], wheel_path: Path
) -> tuple[list[str], list[str]]:
    """archive_members 命中（B2 物理遍历）与排除项（纯目录项披露）。"""
    hits: list[str] = []
    excluded: list[str] = []
    seen: set[str] = set()
    members: list[str] = []
    for info in infos:
        name = info.filename
        if name in seen:
            hits.append(
                f"重名物理成员（{info.file_size} 字节尾本，冻结面外类型）：{name}"
            )
            continue
        seen.add(name)
        members.append(name)
        if name.endswith("/") or info.is_dir():
            if info.file_size or info.compress_size:
                hits.append(f"目录形条目携带字节（冻结面外类型）：{name}")
            else:
                excluded.append(f"纯目录项（零字节）：{name}")
            continue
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
        {top for top in (_split_name(member)[0] for member in members)
         if top.endswith(_DIST_INFO_SUFFIX)}
    )
    if len(dist_infos) != 1:
        hits.append(f"dist-info 目录须恰一：{dist_infos}")
        return hits, excluded
    dist_info = dist_infos[0]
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
            hits.append(f"Version 须三处一致（METADATA/dist-info/文件名）：{sorted(versions)}")
    return hits, excluded


def _record_hits(archive: zipfile.ZipFile, infos: list[zipfile.ZipInfo]) -> tuple[list[str], list[str]]:
    """record_integrity 命中（B2 逐行对账）与成员名列表。"""
    members = [info.filename for info in infos if not info.filename.endswith("/")]
    rows, duplicates, reason = _record_rows(archive, infos)
    if reason:
        return [f"RECORD 不可解析（{reason}）"], members
    hits = [f"RECORD 重复行（{count} 处）：{name}" for name, count in (
        (name, duplicates.count(name)) for name in sorted(set(duplicates))
    )]
    record_member = next(
        (info.filename for info in infos if info.filename.endswith(_RECORD_NAME)), ""
    )
    if record_member and record_member not in rows:
        hits.append("RECORD 缺自身行（自身行必须存在且空 hash/size）")
    recorded = set(rows) - {record_member}
    hits.extend(f"RECORD 行无对应成员：{name}" for name in sorted(recorded - set(members)))
    hits.extend(
        f"成员未在 RECORD：{name}" for name in sorted(set(members) - recorded - {record_member})
    )
    for name in sorted(recorded & set(members)):
        digest, size = rows[name]
        data = archive.read(name)
        if not _digest_matches(digest, data):
            hits.append(f"RECORD 摘要不符：{name}")
        if not size.isdigit():
            hits.append(f"RECORD size 形态非法（十进制非负）：{name} → {size!r}")
        elif int(size) != len(data):
            hits.append(f"RECORD size 与实际不符：{name} 登记={size} 实际={len(data)}")
    return hits, members


def _text_hits(archive: zipfile.ZipFile, infos: list[zipfile.ZipInfo]) -> tuple[list[str], list[str]]:
    """text_content 命中与二进制披露：文本面成员逐行令牌扫描。"""
    hits: list[str] = []
    binary: list[str] = []
    scanned = 0
    for info in infos:
        member = info.filename
        if member.endswith("/") or info.is_dir():
            continue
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
    repo: Path,
) -> tuple[Verdict, ...]:
    """wheel 子命令判定链（fail-closed；见规格头逐条规则；M3 清单必绑）。"""
    del require_no_mine_content  # U-5：扫描无条件执行；旗标随入口 inputs 登记
    if release_manifest is None:
        return (Verdict(
            "release_manifest_binding", FAIL,
            "最终判定须绑定发布清单（M3：无清单输出不得作为最终结果）",
            ("--release-manifest 缺失——摘要对账与交叉约束无执法基准",),
            (), ("wheel 全部判定未执行：清单未绑定",),
        ),)
    try:
        archive = zipfile.ZipFile(wheel_path)
        corrupt = archive.testzip()
        infos = archive.infolist()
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
        f"zip 物理成员 {len(infos)}（目录项在内）" if corrupt is None else "zip 校验失败",
        () if corrupt is None else (corrupt,),
        (),
    )
    member_hit_list, member_excluded = _members_hits(archive, infos, wheel_path)
    members_verdict = Verdict(
        "archive_members", FAIL if member_hit_list else PASS,
        f"物理成员 {len(infos)}；冻结面=waterprint 包＋恰一 dist-info；"
        "重名/目录形带字节/顶层普通文件即拒（B2）",
        tuple(member_hit_list), tuple(member_excluded),
    )
    record_hit_list, members = _record_hits(archive, infos)
    record_verdict = Verdict(
        "record_integrity", FAIL if record_hit_list else PASS,
        "RECORD 逐行对账（自身行/重复行/摘要/size）", tuple(record_hit_list), (),
    )
    text_hit_list, binary = _text_hits(archive, infos)
    text_verdict = Verdict(
        "text_content", FAIL if text_hit_list else PASS,
        f"文本扫描 {len(members) - len(binary)} 个成员；其余 {len(binary)} 个（如实披露）",
        tuple(text_hit_list), tuple(binary),
    )
    verdicts = [readable, members_verdict, record_verdict, text_verdict]
    verdicts.extend(_manifest_verdicts(release_manifest, wheel_path, members, repo))
    return tuple(verdicts)


def _load_manifest(release_manifest: Path) -> tuple[dict | None, Verdict | None]:
    """严格读清单；不可用=单张 fail 判定（后续对账登记未执行）。"""
    try:
        document = _load_json(release_manifest.read_bytes())
        if not isinstance(document, dict):
            raise ValueError("顶层须为对象")
    except (OSError, ValueError) as exc:
        return None, Verdict(
            "wheel_manifest_readable", FAIL,
            "发布清单不可用，对账两项未执行",
            (f"发布清单不可读或不可解析（{_reason(exc)}）：{release_manifest.name}",),
            (),
            ("wheel_closure_equality/wheel_digest_reconciliation: 清单不可用，未执行",),
        )
    return document, None


def _manifest_verdicts(
    release_manifest: Path, wheel_path: Path, members: list[str], repo: Path
) -> tuple[Verdict, ...]:
    """清单绑定判定：预扫（prepared）显式标注／最终（released）全量执法。"""
    document, unreadable = _load_manifest(release_manifest)
    if unreadable is not None:
        return (unreadable,)
    status = document.get("status")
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
    if status == "prepared":
        return equality, Verdict(
            "reconciliation_scope", PASS,
            "预扫口径（status='prepared'）：digests 空态无登记基准——摘要对账未执行，"
            "本结果不得作为最终判定（最终判定须以 released 态清单复扫）",
            (), ("digests 摘要对账未执行（prepared 空态）",),
        )
    if status != "released":
        return equality, Verdict(
            "wheel_digest_reconciliation", FAIL,
            f"清单 status 非法（预扫仅认 prepared，最终认 released）：{status!r}",
            (f"status 须为 prepared（预扫）或 released（最终）：{status!r}",),
            (), ("digests 摘要对账未执行：清单状态非法",),
        )
    digests = document.get("digests") if isinstance(document.get("digests"), dict) else {}
    declared = digests.get("wheel_sha256")
    digest_hits: list[str] = []
    metadata_version = ""
    meta_name = next(
        (member for member in members if member.endswith(f"{_DIST_INFO_SUFFIX}/METADATA")), "")
    if meta_name:
        try:
            metadata_version = _metadata_fields(
                zipfile.ZipFile(wheel_path).read(meta_name).decode("utf-8", "replace")
            ).get("version", "")
        except (OSError, zipfile.BadZipFile, KeyError):
            metadata_version = ""
    declared_version = (document.get("artifact") or {}).get("version")
    if declared_version is not None and metadata_version and declared_version != metadata_version:
        digest_hits.append(
            f"artifact/version 与 wheel METADATA 不符（疑似伪造）：登记={declared_version!r}"
            f" wheel={metadata_version!r}"
        )
    if not (isinstance(declared, str) and _HEX64.fullmatch(declared)):
        digest_hits.append(f"digests/wheel_sha256 须 64 位小写十六进制：{declared!r}")
    else:
        actual_hex = hashlib.sha256(wheel_path.read_bytes()).hexdigest()
        if declared != actual_hex:
            digest_hits.append(
                "digests/wheel_sha256 与构建物不符（疑似被篡改）"
                f"登记={declared!r} 实算={actual_hex!r}"
            )
    digest_hits.extend(_cross_constraint_hits(document, repo))
    reconciliation = Verdict(
        "wheel_digest_reconciliation", FAIL if digest_hits else PASS,
        f"released 全量执法：摘要＋版本＋交叉约束（{_MODE_FINAL}）",
        tuple(digest_hits), (),
    )
    return equality, reconciliation


def _cross_constraint_hits(document: dict, repo: Path) -> list[str]:
    """released 交叉约束（M3）：公开模块解析∈仓内、shim 在场且为包根 __init__。"""
    hits: list[str] = []
    for dotted in document.get("public_modules") or []:
        if isinstance(dotted, str) and module_file(dotted) is None:
            hits.append(f"public_modules 解析不到仓内模块：{dotted}（清单交叉约束）")
    for value in document.get("package_root_shims") or []:
        if not isinstance(value, str):
            continue
        if not value.endswith("__init__.py") or not (repo / value).is_file():
            hits.append(
                f"package_root_shims 须为在场的包根 __init__.py：{value}（清单交叉约束）"
            )
    return hits
