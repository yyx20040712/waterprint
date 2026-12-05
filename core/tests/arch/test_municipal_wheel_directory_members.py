"""架构门禁镜像（D，五波 B2 增量）：wheel 物理投影分离——目录头、目录与普通文件
三分，dist-info 文件集只读普通文件投影（零尾段）。
输入:  scripts/check_municipal_closure.py wheel 子命令（进程内实际 CLI 入口）
       ＋不变量清单工厂（prepared 合成 wheel＋受控清单副本）＋zipfile 物理层
       注入（不经会替目录补 RECORD 的 files= 捷径）
输出:  断言结果（050 原题＝两零字节目录头 prepared 六项全过、not_run=[]，目录头
       如实披露于 archive_members.excluded；目录形携字节/额外真实 dist-info 文件
       拒绝）；夹具绝不向仓内写文件
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 第五波，2026-12-05；design §2.3/§3 B2 增量；常驻
#   r699-wheel-050-zero-directory-positive）：目录条目不计入普通文件投影——空相
#   对尾段不折算进 dist-info 文件集；恰一 dist-info 顶层身份独立看物理顶层；目
#   录形带字节记 hit、纯目录记 excluded；重名/额外文件/RECORD/文本/清单对账义
#   务全部保持。负探针自证：变异合成物必被对应判定命中。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import importlib.util
import json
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


def _rewrite(base: Path, dest: Path, heads: tuple[tuple[str, bytes], ...] = ()) -> Path:
    """在合成 wheel 物理层最前注入 (name, bytes) 目录条目（不走 files=/RECORD
    捷径——RECORD 行集保持只覆盖真实普通文件）。"""
    with zipfile.ZipFile(base) as archive:
        members = [(info, archive.read(info)) for info in archive.infolist()]
    injected = []
    for name, data in heads:
        info = zipfile.ZipInfo(name)
        info.external_attr = 0o40755 << 16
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


def _run(wheel: Path, tmp_path: Path, capsys) -> tuple[int, dict]:
    """实际 CLI 入口（进程内 closure.main）→（退出码, 报告 JSON）。"""
    code = closure.main(["wheel", "--wheel", str(wheel), "--require-no-mine-content",
                         f"--release-manifest={_prepared_manifest(tmp_path)}"])
    return code, json.loads(capsys.readouterr().out)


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
