"""架构门禁镜像（A）：归档物理证据域——完整路径类型史先于任一文件视图。

输入:  scripts/wp1_closure_layer_history.py 判定核＋check_municipal_closure.py
       image 子命令＋不变量工厂＋合成 combined 归档（docker 兼容面＋OCI
       index 双面，descriptor 链自洽）
输出:  断言结果（正控 exit 0；类型史正反矩阵逐面命中、常驻负例断言 真实
       exit 1、义务归属检查 fail 且命中含路径/两层/两类型）；夹具绝不向仓内
       写文件、不启动容器
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改第二波批 1，2026-12-04；设计 §3.3/§5）：本件是 B3/
#   B4 的常驻执法镜像（批 2 增内容寻址引用图矩阵与 B4 常驻负例）。① 正控：
#   正形 combined 归档 exit 0（显式目录脚手架逐层重复＝真品形态）。② 类型
#   史矩阵：先后类型 × 同/异层 × 显式/隐式父目录、两种方向、字节相同
#   file/file、同层两头内容不串、whiteout 目录型不透明标记、非法类型与
#   上层路径。③ 常驻负例（r699 假绿一一对应）：file→dir 跨层类型翻转由
#   image_layers 指出同一路径/两层/两种类型（其余内容与 descriptor 全部
#   有效）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.arch


def _load(stem: str) -> ModuleType:
    """不变量工厂装载（sys.modules 登记——工厂间同目录互 import 可解析）。"""
    path = Path(__file__).resolve().parent / f"{stem}.py"
    spec = importlib.util.spec_from_file_location(stem, path)
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[stem] = module
    spec.loader.exec_module(module)
    return module


mf = _load("municipal_invariant_manifest_fixtures")
af = _load("municipal_invariant_archive_fixtures")
history = importlib.import_module("wp1_closure_layer_history")
closure = importlib.import_module("check_municipal_closure")


def _positive_members(tmp_path: Path) -> tuple[dict, list, bytes]:
    """正形基座：受控清单＋正形 wheel＋context 字节＋登记面布局层成员。"""
    document = mf.manifest_document()
    _wheel, wheel_bytes = mf.compliant_wheel(tmp_path, document)
    context = af.context_bytes(document)
    members = af.layer_members(document, wheel_bytes, context)
    return document, members, context


def _wheel_member_bytes(members: list) -> bytes:
    return next(data for name, data in members if name == af.IMAGE_WHEEL_MEMBER)


def _run_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], save, manifest: Path,
) -> tuple[int, dict]:
    """注入传输替身后跑 image 子命令（inspect .Id＝正形期望 Id）。"""
    module, save_stub, inspect_stub = af.fake_transport(save.dest, save.image_manifest_hex)
    monkeypatch.setattr(module, "_docker_save", save_stub)
    monkeypatch.setattr(module, "_docker_image_id", inspect_stub)
    code = closure.main([
        "image", f"--image={af.IMAGE_REF}", "--require-no-mine-content",
        f"--release-manifest={manifest}",
    ])
    return code, json.loads(capsys.readouterr().out)


def _prepared_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], layers: list,
) -> tuple[tuple[int, dict], object]:
    """prepared 预扫清单＋给定层事件集的 CLI 一轮（隔离被测断边）。"""
    _document, members, _context = _positive_members(tmp_path)
    save = af.save_image(tmp_path / "probe.tar", layers)
    manifest = mf.write_manifest(tmp_path, mf.prepared_state(mf.manifest_document()))
    return _run_image(tmp_path, monkeypatch, capsys, save, manifest), save


# ── ① 正控 ────────────────────────────────────────────────────────


def test_archive_positive_control(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """正形 combined 归档（released 摘要全绑定）＝exit 0；目录脚手架逐层重复合法。"""
    document, members, context = _positive_members(tmp_path)
    save = af.save_image(tmp_path / "image.tar", [
        af.file_layer(members),
        [("artifacts", b"", "dir")],  # 第二层重复显式 artifacts/ 脚手架（真品形态）
    ])
    assert re.fullmatch(r"[0-9a-f]{64}", save.image_manifest_hex)
    document["digests"] = {
        "context_manifest_sha256": hashlib.sha256(context).hexdigest(),
        "wheel_sha256": hashlib.sha256(_wheel_member_bytes(members)).hexdigest(),
        "oci_image_digest": save.image_manifest_hex,
    }
    manifest = mf.write_manifest(tmp_path, document)
    code, report = _run_image(tmp_path, monkeypatch, capsys, save, manifest)
    assert (code, report["status"]) == (0, "pass"), report


# ── ② 类型史矩阵（先后类型 × 同/异层 × 显式/隐式父目录）──────────

# (层事件集构造键, 义务归属检查名, 命中片段)；断边之外全部合法
VIOLATION_MATRIX = (
    pytest.param((None, "image_layers", ("类型史冲突 file↔dir", "file", "dir")), id="file-to-dir-same-layer"),
    pytest.param(("dir-then-file", "image_layers", ("类型史冲突 file↔dir", "dir", "file")), id="dir-to-file-cross-layer"),
    pytest.param(("file-then-file-same", "image_layers", ("跨层文件重名", "字节相同也拒")), id="file-to-file-identical-bytes"),
    pytest.param(("same-layer-two-heads", "image_layers", ("同层重复物理文件头", "决不合并")), id="same-layer-duplicate-heads"),
    pytest.param(("file-then-child", "image_layers", ("已是普通文件又作", "父路径")), id="file-as-parent"),
    pytest.param(("symlink-parent", "image_layers", ("冻结面之外类型", "symlink")), id="symlink-not-hidden"),
    pytest.param(("opaque-whiteout", "image_whiteouts", ("whiteout", "类型=dir")), id="whiteout-opaque-dir-marker"),
    pytest.param(("absolute-path", "image_layers", ("路径违规", "绝对路径")), id="absolute-path-header"),
    pytest.param(("dotdot-path", "image_layers", ("路径违规", "..")), id="dotdot-path-header"),
    pytest.param(("stray-dir", "image_layers", ("始终是目录但非冻结布局/合法成员所需",)), id="unneeded-dir-header"),
)


def _layers_for(kind, members: list) -> list:
    """矩阵例 → 层事件集（单变量：只加被测断边，其余内容合法）。"""
    wheel_member = af.IMAGE_WHEEL_MEMBER
    file_then_file = [(wheel_member, b"x", "file")]
    return {
        # 同层 file→dir：两头同路径
        None: [[(wheel_member, b"payload", "file"), (wheel_member, b"", "dir")]],
        # 跨层 dir→file（两种方向之一）
        "dir-then-file": [[(wheel_member, b"", "dir")], [(wheel_member, b"payload", "file")]],
        # 跨层 file→file，字节相同也拒
        "file-then-file-same": [file_then_file, [(wheel_member, b"x", "file")]],
        # 同层两头不同字节——内容不串
        "same-layer-two-heads": [[(wheel_member, b"head-a", "file"), (wheel_member, b"head-b", "file")]],
        # 文件作父（隐式父目录冲突）
        "file-then-child": [[(f"{wheel_member}/inner", b"x", "file")], [(wheel_member, b"x", "file")]],
        # 符号链接不借目录集合隐身
        "symlink-parent": [[("artifacts/openapi", "artifacts/openapi/openapi.json", "link")]],
        # 不透明目录标记（目录型 whiteout）
        "opaque-whiteout": [[("artifacts/data/municipal/.wh..wh..opq", b"", "dir")]],
        "absolute-path": [[("/etc/passwd", b"x", "file")]],
        "dotdot-path": [[("../outside", b"x", "file")]],
        # 显式目录头不在布局且无成员
        "stray-dir": [[("unrelated", b"", "dir")]],
    }[kind]


@pytest.mark.parametrize("case", VIOLATION_MATRIX)
def test_type_history_violations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], case,
) -> None:
    """类型史矩阵：单变量断边即义务归属检查 fail 且命中义务；报告整体 exit 1。"""
    kind, check_name, fragments = case
    _document, members, _context = _positive_members(tmp_path)
    (code, report), _save = _prepared_run(
        tmp_path, monkeypatch, capsys, _layers_for(kind, members)
    )
    assert code == 1, report
    target = {c["name"]: c for c in report["checks"]}[check_name]
    assert target["status"] == "fail", target
    joined = "\n".join(target["hits"])
    assert all(fragment in joined for fragment in fragments), (fragments, target["hits"])


def test_legal_dir_scaffold_and_header_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """合法 dir/dir 脚手架＋隐式父目录＝exit 0；同层两头字节互不串（账本级）。"""
    document, members, context = _positive_members(tmp_path)
    layers = [
        af.file_layer(members),
        [("artifacts", b"", "dir"), ("artifacts/openapi", b"", "dir")],
    ]
    save = af.save_image(tmp_path / "scaffold.tar", layers)
    document["digests"] = {
        "context_manifest_sha256": hashlib.sha256(context).hexdigest(),
        "wheel_sha256": hashlib.sha256(_wheel_member_bytes(members)).hexdigest(),
        "oci_image_digest": save.image_manifest_hex,
    }
    code, report = _run_image(
        tmp_path, monkeypatch, capsys, save, mf.write_manifest(tmp_path, document)
    )
    assert (code, report["status"]) == (0, "pass"), report
    ledger = history.inventory_layers(
        ((0, "layer", [(0, "p", "file", "", 1, b"a"), (1, "p", "file", "", 1, b"b")]),),
        layout_top="artifacts",
    )
    assert "p" in ledger.ambiguous and "p" not in ledger.files


# ── ③ 常驻负例（r699 假绿一一对应；批 2 增 oci-root-target-missing）───


@pytest.mark.parametrize("case", ["layer-file-then-dir"])
def test_archive_invariant_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], case: str,
) -> None:
    """B3 常驻负例：先层普通 wheel、后层同路径目录——image_layers 指出同一路径、
    两层和两种类型；其他内容与 descriptor 全部有效。"""
    _document, members, _context = _positive_members(tmp_path)
    if case == "layer-file-then-dir":
        # 单变量：同一路径先层普通 wheel、后层目录（其余内容与 descriptor 全有效）
        layers = [af.file_layer(members), [(af.IMAGE_WHEEL_MEMBER, b"", "dir")]]
        (code, report), save = _prepared_run(tmp_path, monkeypatch, capsys, layers)
        target = {c["name"]: c for c in report["checks"]}["image_layers"]
        joined = "\n".join(target["hits"])
        assert code == 1, (code, report)
        assert target["status"] == "fail", target
        assert af.IMAGE_WHEEL_MEMBER in joined, target["hits"]
        assert "file" in joined and "dir" in joined, target["hits"]
        for layer_hex in save.layer_hexes:
            assert layer_hex[:12] in joined, (layer_hex, target["hits"])
    else:
        raise AssertionError(case)
