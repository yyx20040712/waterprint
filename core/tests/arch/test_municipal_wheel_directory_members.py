"""架构门禁镜像（D，五波 B2 增量）：wheel 物理投影分离——目录头、目录与普通文件
三分，dist-info 文件集只读普通文件投影（零尾段）。
输入:  scripts/check_municipal_closure.py wheel 子命令（进程内实际 CLI 入口）
       ＋不变量清单工厂（prepared 合成 wheel＋受控清单副本）＋zipfile 物理层
       注入（不经会替目录补 RECORD 的 files= 捷径）
输出:  断言结果（050 原题＝两零字节目录头 prepared 六项全过、not_run=[]，目录头
       如实披露于 archive_members.excluded；目录形携字节/额外真实 dist-info 文件
       拒绝；symlink/FIFO 类型位的 dist-info 件按物理路径拒绝、显式普通类型与类型
       未声明正控六项全过；类型位/名字形互扮双向拒绝；METADATA 无 Version 行得正规
       fail 判定、带 Version 行正控全过）；夹具绝不向仓内写文件
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 第五波，2026-12-05；design §2.3/§3 B2 增量；常驻
#   r699-wheel-050-zero-directory-positive）：目录条目不计入普通文件投影——空相
#   对尾段不折算进 dist-info 文件集；恰一 dist-info 顶层身份独立看物理顶层；目
#   录形带字节记 hit、纯目录记 excluded；重名/额外文件/RECORD/文本/清单对账义
#   务全部保持。负探针自证：变异合成物必被对应判定命中。
#   【第六波 2026-12-05，design §3 #4/#5】wheel 物理分类统一：Unix（create_system=3）
#   且类型位已声明时按 S_IFMT 判型——显式 symlink/FIFO 等非普通类型不得靠名字形
#   充任普通文件/合法目录，archive_members 同一 hit 点明完整路径与非普通类型；类型
#   未声明（仅权限）与显式 S_IFREG 沿既有判定。ZIP 物理层只变指定头，先核成员顺序/
#   字节（含 RECORD）/其余头不变；文件集缺项的泛化诊断不作类型定位。
#   【第六波第六项，主控裁决纳入】METADATA 在场而无 Version 行（含 0 字节）须得
#   正规 fail 判定（严格 JSON 报告、exit 1、命中落既有检查 archive_members），不得
#   进程崩溃；RECORD 随 METADATA 重算，故 record_integrity 不受扰；released 态同
#   样走完整六项；近邻正控＝同一构造带 Version 行六项全过。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import importlib.util
import json
import stat
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.arch


def _load(stem: str) -> ModuleType:
    """共用助手装载（sys.modules 登记——工厂间同目录互 import 可解析）。"""
    path = Path(__file__).resolve().parent / f"{stem}.py"
    spec = importlib.util.spec_from_file_location(stem, path)
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[stem] = module
    spec.loader.exec_module(module)
    return module


mf = _load("municipal_invariant_manifest_fixtures")
fixtures = _load("municipal_closure_fixtures")
closure = fixtures.closure
WHEEL_NAME = mf.WHEEL_FILENAME
DIST_INFO = mf.DIST_INFO
PREPARED6 = ("wheel_readable", "archive_members", "record_integrity", "text_content",
             "wheel_closure_equality", "reconciliation_scope")
RELEASED6 = (*PREPARED6[:4], "wheel_closure_equality", "wheel_digest_reconciliation")
METADATA_MEMBER = f"{DIST_INFO}/METADATA"


def _rewrite(base: Path, dest: Path, heads: tuple[tuple[str, bytes], ...] = ()) -> Path:
    """在合成 wheel 物理层最前注入 (name, bytes) 条目（不走 files=/RECORD 捷径——RECORD
    行集保持只覆盖真实普通文件）；注入头给显式 Unix 类型位：尾 / 目录名＝目录、其余
    ＝普通文件（【第六波】物理分类看类型位——额外文件不得误带目录类型位）。"""
    with zipfile.ZipFile(base) as archive:
        members = [(info, archive.read(info)) for info in archive.infolist()]
    injected = []
    for name, data in heads:
        info = zipfile.ZipInfo(name)
        info.external_attr = (0o40755 if name.endswith("/") else 0o100644) << 16
        injected.append((info, data))
    with zipfile.ZipFile(dest, "w") as archive:
        for info, data in [*injected, *members]:
            archive.writestr(info, data)
    return dest


def _prepared_manifest(tmp_path: Path) -> Path:
    """prepared 正形清单：受控副本空态（三摘要＋version/image_ref 全空）。"""
    path = tmp_path / "manifest-probe.json"
    path.write_text(
        json.dumps(mf.prepared_state(mf.manifest_document()), ensure_ascii=False,
                   indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def _run(wheel: Path, tmp_path: Path, capsys, manifest: Path | None = None) -> tuple[int, dict]:
    """实际 CLI 入口（进程内 closure.main）→（退出码, 报告 JSON）；缺省绑 prepared 清单。"""
    bound = manifest if manifest is not None else _prepared_manifest(tmp_path)
    code = closure.main(["wheel", "--wheel", str(wheel), "--require-no-mine-content",
                         f"--release-manifest={bound}"])
    return code, json.loads(capsys.readouterr().out)


def _released_manifest(tmp_path: Path, wheel: Path) -> Path:
    """released 清单：wheel_sha256 按该 wheel 字节实算（其余登记照正形清单）。"""
    document = mf.manifest_document()
    document["digests"]["wheel_sha256"] = hashlib.sha256(wheel.read_bytes()).hexdigest()
    return mf.write_manifest(tmp_path, document, stem="manifest-released")


def test_zero_directory_headers_prepared_pass(tmp_path: Path, capsys) -> None:
    """050 原题：两零字节目录头＝prepared 六项全过、not_run=[]，目录头披露于
    archive_members.excluded；先主动核两头物理形态与 RECORD 行集再走 CLI。"""
    base, _bytes = mf.compliant_wheel(tmp_path, mf.manifest_document())
    wheel = _rewrite(base, tmp_path / WHEEL_NAME,
                     (("waterprint/", b""), (f"{DIST_INFO}/", b"")))
    with zipfile.ZipFile(wheel) as archive:
        infos = archive.infolist()
        assert [info.filename for info in infos[:2]] == ["waterprint/", f"{DIST_INFO}/"]
        assert all(info.file_size == 0 and info.is_dir() for info in infos[:2])
        real_files = [info for info in infos[2:] if not info.is_dir()]
        assert len(real_files) == 46  # 43 包内 .py＋dist-info 三件
        record = archive.read(f"{DIST_INFO}/RECORD").decode("utf-8")
    recorded = {row.split(",")[0] for row in record.splitlines() if row}
    assert recorded == {info.filename for info in real_files}
    code, report = _run(wheel, tmp_path, capsys)
    assert (code, report["exit_code"], report["status"]) == (0, 0, "pass"), report
    by_name = {check["name"]: check for check in report["checks"]}
    assert len(report["checks"]) == 6 and report["not_run"] == []
    assert all(check["status"] == "pass" for check in report["checks"])
    assert set(by_name["archive_members"]["excluded"]) == {
        "纯目录项（零字节）：waterprint/",
        f"纯目录项（零字节）：{DIST_INFO}/",
    }


def test_directory_entry_with_bytes_rejected(tmp_path: Path, capsys) -> None:
    """目录形条目携字节＝archive_members 命中（过滤目录不洗掉非法成员）。"""
    base, _bytes = mf.compliant_wheel(tmp_path, mf.manifest_document())
    wheel = _rewrite(base, tmp_path / "fat-directory.whl",
                     (("waterprint/", b"stowaway"),))
    code, report = _run(wheel, tmp_path, capsys)
    assert (code, report["status"]) == (1, "fail")
    members_check = next(c for c in report["checks"] if c["name"] == "archive_members")
    assert any("目录形条目携带字节" in hit for hit in members_check["hits"])


def test_extra_real_dist_info_file_rejected(tmp_path: Path, capsys) -> None:
    """额外真实 dist-info 文件＝文件集破坏命中（普通文件投影恰三件）。"""
    base, _bytes = mf.compliant_wheel(tmp_path, mf.manifest_document())
    wheel = _rewrite(base, tmp_path / WHEEL_NAME,
                     ((f"{DIST_INFO}/RELEASE.jnk", b"extra\n"),))
    code, report = _run(wheel, tmp_path, capsys)
    assert (code, report["status"]) == (1, "fail")
    members_check = next(c for c in report["checks"] if c["name"] == "archive_members")
    assert any("dist-info 文件集须恰" in hit and "RELEASE.jnk" in hit
               for hit in members_check["hits"])


def _retype(base: Path, dest: Path, member: str, mode: int) -> Path:
    """只改指定成员的物理头：Unix（create_system=3）＋external_attr 高 16 位＝mode
    （显式类型＋权限，或仅权限＝类型未声明）；成员顺序与全部字节（含 RECORD）不变。"""
    with zipfile.ZipFile(base) as archive:
        members = [(info, archive.read(info)) for info in archive.infolist()]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w") as archive:
        for info, data in members:
            if info.filename == member:
                info.create_system = 3
                info.external_attr = mode << 16
            archive.writestr(info, data)
    return dest


def _assert_only_head_changed(base: Path, wheel: Path, member: str, mode: int) -> None:
    """自证：成员顺序/逐件字节（含 RECORD）/其余物理头不变；指定头 Unix 且类型位如设。"""
    with zipfile.ZipFile(base) as before, zipfile.ZipFile(wheel) as after:
        old, new = before.infolist(), after.infolist()
        assert [info.filename for info in new] == [info.filename for info in old]
        for x, y in zip(old, new, strict=True):
            assert before.read(x) == after.read(y) and (x.file_size, x.CRC) == (y.file_size, y.CRC)
            if x.filename != member:
                assert (x.create_system, x.external_attr) == (y.create_system, y.external_attr)
        head = next(info for info in new if info.filename == member)
        assert head.create_system == 3 and stat.S_IFMT(head.external_attr >> 16) == stat.S_IFMT(mode)


@pytest.mark.parametrize(("member", "mode", "type_word"), [
    pytest.param(f"{DIST_INFO}/METADATA", stat.S_IFLNK | 0o777, "符号链接",
                 id="r5-wheel-037-symlink-metadata"),
    pytest.param(f"{DIST_INFO}/WHEEL", stat.S_IFIFO | 0o777, "FIFO",
                 id="r5-wheel-038-fifo-wheel-metadata"),
])
def test_special_type_member_rejected(
    tmp_path: Path, capsys, member: str, mode: int, type_word: str
) -> None:
    """037/038 原题：同 prepared 基座、原 basename，仅 dist-info 一件的 Unix 类型位换成
    symlink/FIFO（字节与 RECORD 不变）＝archive_members 同一 hit 点明完整路径与非普通
    类型、prepared 六项均执行、exit 1（文件集缺项的泛化诊断不算类型定位）。"""
    (base_dir := tmp_path / "base").mkdir()
    base, _bytes = mf.compliant_wheel(base_dir, mf.manifest_document())
    wheel = _retype(base, tmp_path / "mutated" / WHEEL_NAME, member, mode)
    _assert_only_head_changed(base, wheel, member, mode)
    code, report = _run(wheel, tmp_path, capsys)
    assert (code, report["exit_code"], report["status"]) == (1, 1, "fail"), report
    assert [check["name"] for check in report["checks"]] == list(PREPARED6)
    assert report["not_run"] == [], report["not_run"]
    members_check = next(c for c in report["checks"] if c["name"] == "archive_members")
    assert any(member in hit and "非普通类型" in hit and type_word in hit
               for hit in members_check["hits"]), members_check["hits"]


@pytest.mark.parametrize(("member", "mode"), [
    pytest.param(f"{DIST_INFO}/METADATA", stat.S_IFREG | 0o644,
                 id="pair-r5-wheel-037-unix-regular-metadata"),
    pytest.param(f"{DIST_INFO}/WHEEL", 0o644, id="pair-r5-wheel-038-type-unspecified"),
])
def test_regular_or_untyped_member_passes(tmp_path: Path, capsys, member: str, mode: int) -> None:
    """037/038 配对正控：仅换为显式普通类型 S_IFREG／Unix 仅权限无类型位（沿名字形规则）
    ＝prepared 六项全过、not_run=[]（字节与 RECORD 同样不变）。"""
    (base_dir := tmp_path / "base").mkdir()
    base, _bytes = mf.compliant_wheel(base_dir, mf.manifest_document())
    wheel = _retype(base, tmp_path / "retyped" / WHEEL_NAME, member, mode)
    _assert_only_head_changed(base, wheel, member, mode)
    code, report = _run(wheel, tmp_path, capsys)
    assert (code, report["exit_code"], report["status"]) == (0, 0, "pass"), report
    assert [check["name"] for check in report["checks"]] == list(PREPARED6)
    assert all(check["status"] == "pass" for check in report["checks"])
    assert report["not_run"] == [], report["not_run"]


@pytest.mark.parametrize(("member", "mode", "fragment"), [
    pytest.param(f"{DIST_INFO}/METADATA", stat.S_IFDIR | 0o755, "目录形条目携带字节",
                 id="r6-wheel-037-pair-explicit-directory-not-file"),
    pytest.param("waterprint/extra/", stat.S_IFREG | 0o644, "包内成员后缀须 .py",
                 id="r6-wheel-037-pair-explicit-file-not-directory"),
])
def test_explicit_type_wins_over_name_shape(
    tmp_path: Path, capsys, member: str, mode: int, fragment: str
) -> None:
    """【第六波】类型位优先于名字形：显式目录不充任文件（文件名被标目录即按携字节
    目录命中，不入文件集、不进 excluded）；显式普通文件不借尾 / 充任合法目录（不作为
    纯目录项披露）。两向都拒绝，exit 1。"""
    (base_dir := tmp_path / "base").mkdir()
    base, _bytes = mf.compliant_wheel(base_dir, mf.manifest_document())
    staged = base
    if member not in zipfile.ZipFile(base).namelist():  # 新增尾 / 条目：先注入零字节头
        staged = _rewrite(base, tmp_path / "staged.whl", ((member, b""),))
    wheel = _retype(staged, tmp_path / "masquerade" / WHEEL_NAME, member, mode)
    if staged is base:
        _assert_only_head_changed(base, wheel, member, mode)
    code, report = _run(wheel, tmp_path, capsys)
    assert (code, report["exit_code"], report["status"]) == (1, 1, "fail"), report
    assert [check["name"] for check in report["checks"]] == list(PREPARED6)
    members_check = next(c for c in report["checks"] if c["name"] == "archive_members")
    assert any(fragment in hit and member in hit for hit in members_check["hits"]), \
        members_check["hits"]
    assert all(member not in note for note in members_check["excluded"]), members_check["excluded"]


_VERSIONLESS_METADATA = "Metadata-Version: 2.1\nName: waterprint-core\n"


@pytest.mark.parametrize(("metadata", "released", "rejected"), [
    pytest.param(_VERSIONLESS_METADATA, False, True,
                 id="r6-wheel-039-metadata-version-missing"),
    pytest.param("", False, True, id="r6-wheel-039-metadata-empty-file"),
    pytest.param(_VERSIONLESS_METADATA, True, True,
                 id="r6-wheel-039-metadata-version-missing-released"),
    pytest.param(_VERSIONLESS_METADATA + "Version: 0.1.0\n", False, False,
                 id="pair-r6-wheel-039-metadata-version-present"),
])
def test_metadata_without_version_gets_regular_verdict(
    tmp_path: Path, capsys, metadata: str, released: bool, rejected: bool
) -> None:
    """【第六波第六项】METADATA 在场而无 Version 行（含 0 字节）＝archive_members 正规
    fail（严格 JSON 报告、exit 1、同一 hit 点明缺 Version 与完整路径；RECORD 随之重算
    故 record_integrity 不受扰、其余项照常执行、not_run=[]），prepared/released 两态
    同；近邻正控＝同一构造带 Version 行 prepared 六项全过。"""
    wheel, _bytes = mf.compliant_wheel(tmp_path, mf.manifest_document(),
                                       files={METADATA_MEMBER: metadata})
    manifest = _released_manifest(tmp_path, wheel) if released else None
    code, report = _run(wheel, tmp_path, capsys, manifest)
    expected_names = list(RELEASED6 if released else PREPARED6)
    assert [check["name"] for check in report["checks"]] == expected_names, report
    assert report["not_run"] == [], report["not_run"]
    members_check = next(c for c in report["checks"] if c["name"] == "archive_members")
    if not rejected:
        assert (code, report["exit_code"], report["status"]) == (0, 0, "pass"), report
        assert all(check["status"] == "pass" for check in report["checks"]), report
        return
    assert (code, report["exit_code"], report["status"]) == (1, 1, "fail"), report
    assert members_check["status"] == "fail", members_check
    assert any("METADATA 缺 Version" in hit and METADATA_MEMBER in hit
               for hit in members_check["hits"]), members_check["hits"]
    if not released:  # RECORD 已随 METADATA 重算：失败只在 archive_members
        assert all(check["status"] == "pass" for check in report["checks"]
                   if check["name"] != "archive_members"), report
