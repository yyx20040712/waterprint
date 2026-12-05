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
#   2 archive_members：成员投影取自 wp1_closure_wheel_members.project_members
#     （【B2 整改】按 ZipInfo 物理遍历——重名物理成员逐个可见；【第六波】
#     四个消费面同源取件）；成员形状冻结面——顶层恰一包 `waterprint/` 与
#     恰一 `<name>.dist-info/`；重名物理成员即命中；【B2 五波】目录形条目
#     携带字节即命中（纯目录项计入排除项如实披露），目录形不产生文件，普通
#     文件投影（零长度普通文件也是文件）才进包内/文件集判定；恰一 dist-info
#     顶层身份独立看物理顶层（含目录头）；dist-info 文件集只读普通文件投影
#     （相对尾段非空，保留完整相对路径不取 basename）；【第六波】Unix 且类型
#     位已声明时按 S_IFMT 判型——显式符号链接/FIFO/设备等特殊类型记「类型＋
#     路径」命中，不借名字形充任普通文件/合法目录；显式目录不充任文件；非
#     Unix 或类型位为 0 沿 ZIP 名形规则；冻结面之外类型/路径（含名为
#     waterprint 的顶层普通文件）即命中；包内成员后缀恰 .py（数据文件不入
#     包）；dist-info 文件集恰 {METADATA, WHEEL, RECORD}；成员名禁入令牌
#     （与 data_package 同组令牌，单一来源）；METADATA Name 归一化须为
#     waterprint-core，Version 与 dist-info 目录名、wheel 文件名三处一致，
#     无 Version 行（含 0 字节）记「METADATA 缺 Version 行」命中（【第六项，
#     主控裁决纳入】正规 fail 判定，不得崩溃）。
#   3 record_integrity：RECORD 为合法 CSV；【B2 整改】逐行对账——每成员
#     恰一行（重复行命中）；RECORD 自身行必须存在（空 hash/size）；其余行
#     sha256=<urlsafe-b64 无填充> 与字节实算一致、size 十进制非负且与实际
#     大小一致（负数/形态非法/不符逐条命中）。【第六波】RECORD 与成员集取自
#     同一投影，摘要/size 按成员对应的 ZipInfo 读字节（不按名字重开命中另一
#     个同名成员）；特殊类型成员不入成员集，其 RECORD 行按「无对应成员」命中
#     （不伪造或删改行）。
#   4 text_content：文本面成员（登记文本后缀与 dist-info 三件）UTF-8 可解码
#     ＋逐行禁入令牌扫描（含式、不区分大小写，命中报 成员:行号）；不可解码
#     即命中；其余成员计入排除项（如实披露扫描范围，registry §4.2）。
#     【第六波】逐普通文件物理头各按自身 ZipInfo 读字节扫描（重名尾本不漏
#     扫、不重复读另一同名成员的字节）；特殊类型成员不读文本、不充任文件。
#   5 清单绑定（【M3 整改】CLI --release-manifest 必绑；缺绑=argparse 拒）：
#     prepared 态＝预扫——内容判定＋闭包 equality 照常，digests 空态无登记
#     基准，reconciliation_scope 判定显式登记「摘要对账未执行，本结果不得
#     作为最终判定」（报告 inputs.mode="pre-scan"）；released 态＝最终——
#     全量执法：闭包 equality 双向恰等＋摘要 reconciliation（登记≠实算双值）
#     ＋交叉约束（public_modules 逐名解析到仓内模块；package_root_shims 在
#     场且为包根 __init__.py；METADATA Version == artifact.version——伪造
#     版本即拒），inputs.mode="final"。【第六波】包内成员集与 METADATA 版本
#     同取自同一投影（按其 ZipInfo 读 METADATA，不重开 zip 按名字取件）。
#   6 wheel_closure_equality：wheel 包内成员集 ≡ 清单 entries 的
#     core/waterprint/** 子集（映射去 core/ 前缀），双向恰等——wheel 装入
#     恰为登记闭包 core 区，无多件（休眠内容）无缺件。
#
# 【失败纪律】任一命中即整项 fail；未执行项（wheel 不可读、清单不可用）
#   绝不冒充通过；两态输出显式区分（inputs.mode）。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_common＋wp1_closure_wheel_members
#   （【第六波拆件】MemberProjection／project_members／metadata_version；成员级纯
#   助手 _mine_tokens、_split_name、_text_member、_normalized、_metadata_fields 与
#   形状/后缀常量已随迁该件——禁入令牌单一来源仍是 wp1_closure_data_package.
#   _MINE_TOKENS，经该件以私有名转取）＋wp1_closure_release_manifest（清单绑定，
#   released 交叉约束经其内的 wp1_closure_sources.module_file）；全仓无循环
#   import、无函数内 import。自身私有助手：_record_rows、_digest_matches、
#   _record_hits、_text_hits、_manifest_verdicts（本件四个消费面只消费同一
#   MemberProjection，按对应 ZipInfo 读字节）。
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
from wp1_closure_common import FAIL, PASS, Verdict, _reason  # noqa: E402
from wp1_closure_release_manifest import bind_release_manifest  # noqa: E402
from wp1_closure_wheel_members import (  # noqa: E402
    _PACKAGE_PREFIX,
    MemberProjection,
    _mine_tokens,
    _text_member,
    metadata_version,
    project_members,
)

__all__ = ["wheel_checks"]

_RECORD_COLUMNS = 3
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_UNREADABLE_NOTE = "wheel 缺失或不是合法 zip"
_MODE_PRE_SCAN = "pre-scan（prepared 空态，摘要对账未执行）"
_MODE_FINAL = "final（released，对账已执法）"


def _record_rows(
    archive: zipfile.ZipFile, projection: MemberProjection
) -> tuple[dict[str, tuple[str, str]], list[str], str]:
    """解析 RECORD：返回（成员→(摘要, size) 映射, 重复路径, 失败原因）。

    【B2】重复行独立返回（首行入库、其余记重复）；RECORD 自身行的存在性
    由调用方对账（不在 rows 即缺自身行）。【第六波】RECORD 取自同一投影，
    按其 ZipInfo 读字节。
    """
    record = projection.record
    if record is None:
        return {}, [], "RECORD 缺失"
    try:
        text = archive.read(record).decode("utf-8")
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
        if path == record.filename:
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


def _record_hits(archive: zipfile.ZipFile, projection: MemberProjection) -> list[str]:
    """record_integrity 命中（B2 逐行对账）；成员集＝同一投影的普通文件。"""
    members = [info.filename for info in projection.files]
    rows, duplicates, reason = _record_rows(archive, projection)
    if reason:
        return [f"RECORD 不可解析（{reason}）"]
    hits = [f"RECORD 重复行（{count} 处）：{name}" for name, count in (
        (name, duplicates.count(name)) for name in sorted(set(duplicates))
    )]
    record_member = projection.record.filename if projection.record else ""
    if record_member and record_member not in rows:
        hits.append("RECORD 缺自身行（自身行必须存在且空 hash/size）")
    recorded = set(rows) - {record_member}
    hits.extend(f"RECORD 行无对应成员：{name}" for name in sorted(recorded - set(members)))
    hits.extend(
        f"成员未在 RECORD：{name}" for name in sorted(set(members) - recorded - {record_member})
    )
    by_name = {info.filename: info for info in projection.files}
    for name in sorted(recorded & set(members)):
        digest, size = rows[name]
        data = archive.read(by_name[name])  # 该成员自己的物理头（不按名字重开命中重名另一本）
        if not _digest_matches(digest, data):
            hits.append(f"RECORD 摘要不符：{name}")
        if not size.isdigit():
            hits.append(f"RECORD size 形态非法（十进制非负）：{name} → {size!r}")
        elif int(size) != len(data):
            hits.append(f"RECORD size 与实际不符：{name} 登记={size} 实际={len(data)}")
    return hits


def _text_hits(archive: zipfile.ZipFile, projection: MemberProjection) -> tuple[list[str], list[str]]:
    """text_content 命中与二进制披露：文本面成员逐行令牌扫描（逐物理头按自身
    ZipInfo 读字节——重名尾本不漏扫，也不重复读另一同名成员的字节）。"""
    hits: list[str] = []
    binary: list[str] = []
    for info in projection.entries:
        member = info.filename
        if not _text_member(member):
            binary.append(member)
            continue
        try:
            text = archive.read(info).decode("utf-8")
        except (UnicodeDecodeError, zipfile.BadZipFile) as exc:
            hits.append(f"文本成员不可解码为 UTF-8（{_reason(exc)}）：{member}")
            continue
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
    projection = project_members(archive, infos, wheel_path)
    members_verdict = Verdict(
        "archive_members", FAIL if projection.hits else PASS,
        f"物理成员 {len(infos)}；冻结面=waterprint 包＋恰一 dist-info；"
        "重名/目录形带字节/顶层普通文件/非普通类型即拒（B2）",
        projection.hits, projection.excluded,
    )
    record_hit_list = _record_hits(archive, projection)
    record_verdict = Verdict(
        "record_integrity", FAIL if record_hit_list else PASS,
        "RECORD 逐行对账（自身行/重复行/摘要/size）", tuple(record_hit_list), (),
    )
    text_hit_list, binary = _text_hits(archive, projection)
    scanned = len(projection.entries) - len(binary)
    text_verdict = Verdict(
        "text_content", FAIL if text_hit_list else PASS,
        f"文本扫描 {scanned} 个成员；其余 {len(binary)} 个（如实披露）",
        tuple(text_hit_list), tuple(binary),
    )
    verdicts = [readable, members_verdict, record_verdict, text_verdict]
    verdicts.extend(_manifest_verdicts(release_manifest, archive, wheel_path, projection, repo))
    return tuple(verdicts)


def _manifest_verdicts(
    release_manifest: Path, archive: zipfile.ZipFile, wheel_path: Path,
    projection: MemberProjection, repo: Path,
) -> tuple[Verdict, ...]:
    """清单绑定判定：inspection＋绑定两段；按已证状态选择义务（B1/M3 一份前置）。

    prepared＝预扫（reconciliation_scope 显式标注对账未执行；B1/M3 诊断归本
    判定）；released/非法＝wheel_digest_reconciliation 全量执法（一定 fail 于
    非法状态）；equality（内容恰等）独立运行不受形状失败阻断。
    """
    binding = bind_release_manifest(
        release_manifest, registry_version=None, repo=repo,
    )
    inspection = binding.inspection
    if not binding.document:
        return (Verdict(
            "wheel_manifest_readable", FAIL,
            "发布清单不可用，对账两项未执行",
            tuple(binding.reasons), (),
            ("wheel_closure_equality/wheel_digest_reconciliation: 清单不可用，未执行",),
        ),)
    expected = {
        entry.removeprefix("core/")
        for entry in inspection.entries
        if entry.startswith("core/waterprint/")
    }
    actual = {
        info.filename for info in projection.files if info.filename.startswith(_PACKAGE_PREFIX)
    }
    eq_hits = [f"wheel 多于清单闭包（休眠内容）：{name}" for name in sorted(actual - expected)]
    eq_hits.extend(f"清单闭包未入 wheel：{name}" for name in sorted(expected - actual))
    equality = Verdict(
        "wheel_closure_equality", FAIL if eq_hits else PASS,
        f"wheel 包内 {len(actual)} ≡ 清单 core 区闭包 {len(expected)}",
        tuple(eq_hits), (),
    )
    shape_errors = [*inspection.errors, *binding.reasons]
    if inspection.state == "prepared":
        scope_hits = [*inspection.state_errors, *shape_errors]
        if scope_hits:
            return equality, Verdict(
                "reconciliation_scope", FAIL,
                "prepared 形状/空态纪律破坏——摘要对账未执行且本清单不得进入构建",
                tuple(scope_hits), ("digests 摘要对账未执行（prepared 声明但形状/空态破坏）",),
            )
        return equality, Verdict(
            "reconciliation_scope", PASS,
            "预扫口径（status='prepared'）：digests 空态无登记基准——摘要对账未执行，"
            "本结果不得作为最终判定（最终判定须以 released 态清单复扫）",
            (), ("digests 摘要对账未执行（prepared 空态）",),
        )
    digest_hits = [*inspection.state_errors, *shape_errors]
    if inspection.state != "released":
        digest_hits.insert(0, f"status 须为 prepared（预扫）或 released（最终）：{inspection.status!r}")
    declared = inspection.digests.get("wheel_sha256")
    wheel_version = metadata_version(archive, projection)
    declared_version = inspection.artifact.get("version")
    if declared_version is not None and wheel_version and declared_version != wheel_version:
        digest_hits.append(
            f"artifact/version 与 wheel METADATA 不符（疑似伪造）：登记={declared_version!r}"
            f" wheel={wheel_version!r}"
        )
    if isinstance(declared, str) and _HEX64.fullmatch(declared):
        actual_hex = hashlib.sha256(wheel_path.read_bytes()).hexdigest()
        if declared != actual_hex:
            digest_hits.append(
                "digests/wheel_sha256 与构建物不符（疑似被篡改）"
                f"登记={declared!r} 实算={actual_hex!r}"
            )
    reconciliation = Verdict(
        "wheel_digest_reconciliation", FAIL if digest_hits else PASS,
        f"released 全量执法：摘要＋版本＋交叉约束（{_MODE_FINAL}）",
        tuple(digest_hits), (),
    )
    return equality, reconciliation
