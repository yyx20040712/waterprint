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


# ── ③ 引用图矩阵（B4：缺/错/重 blob、错误 size/算法、错角色、伪证明）──


def _size_mutate(children: list) -> list:
    children[0]["size"] = 999
    return children


def _algorithm_mutate(children: list) -> list:
    children[0]["digest"] = "sha512:" + "0" * 128
    return children


def _role_mutate(children: list) -> list:
    children[0]["annotations"] = {
        "vnd.docker.reference.type": "attestation-manifest",
        "vnd.docker.reference.digest": children[0]["digest"],
    }
    return children


def _fake_subject_mutate(attestation: dict) -> dict:
    attestation["subject"]["digest"] = "sha256:" + "f" * 64
    return attestation


def _no_payload_mutate(attestation: dict) -> dict:
    attestation["layers"] = []
    return attestation


def _diffid_mutate(config: dict) -> dict:
    config["rootfs"]["diff_ids"][0] = "sha256:" + "0" * 64
    return config


def _reorder_mutate(descriptors: list) -> list:
    descriptors[0]["Layers"] = list(reversed(descriptors[0]["Layers"]))
    return descriptors


def _read_member(tar_path: Path, name: str) -> bytes:
    import tarfile

    with tarfile.open(tar_path, mode="r") as outer:
        return outer.extractfile(name).read()


# (例名, save_image 关键字变异工厂, 命中片段)；变异工厂收 layer blob 名。
GRAPH_MATRIX = (
    pytest.param(
        ("missing-layer-blob", lambda layer_blob: {"omit_names": (layer_blob,)},
         ("目标 blob 不在场（断边）",)),
        id="missing-layer-blob",
    ),
    pytest.param(
        ("duplicate-outer-member", lambda layer_blob: {"extra_members": ((layer_blob, "file"),)}, ("外层重名（禁止覆盖）",)),
        id="duplicate-outer-member",
    ),
    pytest.param(
        ("same-name-directory-head", lambda layer_blob: {"extra_members": ((layer_blob, "dir"),)}, ("外层重名（禁止覆盖）",)),
        id="same-name-directory-head",
    ),
    pytest.param(
        ("descriptor-size-mismatch", lambda _layer_blob: {"nested_mutate": _size_mutate}, ("size 与实测不符",)),
        id="descriptor-size-mismatch",
    ),
    pytest.param(
        ("descriptor-wrong-algorithm", lambda _layer_blob: {"nested_mutate": _algorithm_mutate}, ("digest 须 sha256:<64小写hex>",)),
        id="descriptor-wrong-algorithm",
    ),
    pytest.param(
        ("wrong-role-attestation-on-primary", lambda _layer_blob: {"nested_mutate": _role_mutate}, ("OCI 图须恰一主镜像：实际 0",)),
        id="wrong-role-attestation-on-primary",
    ),
    pytest.param(
        ("layout-marker-without-index", lambda _layer_blob: {"omit_names": ("index.json",)}, ("有 oci-layout 却缺 index.json",)),
        id="layout-marker-without-index",
    ),
    pytest.param(
        ("nested-index-two-primaries",
         None,  # 第二主镜像 blob 由测试体构造（需先合成另一份 manifest）
         ("OCI 图须恰一主镜像：实际 2",)),
        id="nested-index-two-primaries",
    ),
    pytest.param(
        ("fake-attestation-subject", lambda _layer_blob: {"attestation_mutate": _fake_subject_mutate}, ("subject 绑定主镜像不符（伪证明）",)),
        id="fake-attestation-subject",
    ),
    pytest.param(
        ("attestation-without-payload", lambda _layer_blob: {"attestation_mutate": _no_payload_mutate}, ("缺证明 payload",)),
        id="attestation-without-payload",
    ),
    pytest.param(
        ("classic-config-diffid-mismatch", lambda _layer_blob: {"layout": "classic", "config_mutate": _diffid_mutate}, ("diff_ids[0] 与实际层 tar 字节不符",)),
        id="classic-config-diffid-mismatch",
    ),
    pytest.param(
        ("docker-layers-reordered", lambda _layer_blob: {"manifest_mutate": _reorder_mutate}, ("docker manifest.json Layers 与验出层摘要向量不符",)),
        id="docker-layers-reordered",
    ),
)


@pytest.mark.parametrize("case_bundle", GRAPH_MATRIX)
def test_graph_violations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], case_bundle,
) -> None:
    """图矩阵：单变量断边即 docker_export fail 且命中带边定位；报告整体 exit 1。"""
    case, mutation, fragments = case_bundle
    _document, members, _context = _positive_members(tmp_path)
    if case == "docker-layers-reordered":
        # 层序语义需两层（单层无顺序可言）：登记面拆两半，其余仍全有效
        midpoint = len(members) // 2
        layer = [af.file_layer(members[:midpoint]), af.file_layer(members[midpoint:])]
    else:
        layer = [af.file_layer(members)]
    from wp1_closure_image_archive import read_save_tar

    probe = af.save_image(tmp_path / "resolve.tar", layer)
    probe_archive, _err = read_save_tar(probe.dest)
    layer_blob = json.loads(probe_archive.manifest_raw)[0]["Layers"][0]
    raw = (
        mutation(layer_blob) if mutation is not None
        else _two_primaries_options(tmp_path, layer)
    )
    option_keys = set(af.ImageOptions.__dataclass_fields__)
    options = af.ImageOptions(**{k: v for k, v in raw.items() if k in option_keys})
    hooks = {k: v for k, v in raw.items() if k not in option_keys}
    save = af.save_image(tmp_path / "graph.tar", layer, options, **hooks)
    manifest = mf.write_manifest(tmp_path, mf.prepared_state(mf.manifest_document()))
    code, report = _run_image(tmp_path, monkeypatch, capsys, save, manifest)
    assert code == 1, report
    target = {c["name"]: c for c in report["checks"]}["docker_export"]
    joined = "\n".join(target["hits"])
    assert target["status"] == "fail", target
    assert all(fragment in joined for fragment in fragments), (fragments, target["hits"])


def _two_primaries_options(tmp_path: Path, layers: list) -> dict:
    """多主构造：独立合成第二份主镜像 blob，子 index 追加其描述符（无证明角色）。"""
    second = af.save_image(
        tmp_path / "second.tar", layers,
        config_mutate=lambda config: {**config, "architecture": "arm64"},  # 内容可辨（异 hex）
    )
    second_manifest = _read_member(second.dest, f"blobs/sha256/{second.primary_manifest_hex}")
    second_hex = second.primary_manifest_hex

    def _append(children: list) -> list:
        children.append({
            "mediaType": af.MEDIA_IMAGE_MANIFEST,
            "size": len(second_manifest),
            "digest": f"sha256:{second_hex}",
            "platform": {"architecture": "amd64", "os": "linux"},
        })
        return children

    return {
        "extra_blobs": {f"blobs/sha256/{second_hex}": second_manifest},
        "nested_mutate": _append,
    }


# ── ④ 三种合法布局正控＋context 行域矩阵 ─────────────────────────


@pytest.mark.parametrize("layout", ["classic", "oci-direct", "combined"])
def test_three_legal_layouts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], layout: str,
) -> None:
    """三种合法布局作正控：prepared 预扫 exit 0（图证得＋类型史干净）。"""
    _document, members, _context = _positive_members(tmp_path)
    save = af.save_image(
        tmp_path / f"{layout}.tar", [af.file_layer(members)], af.ImageOptions(layout=layout),
    )
    manifest = mf.write_manifest(tmp_path, mf.prepared_state(mf.manifest_document()))
    code, report = _run_image(tmp_path, monkeypatch, capsys, save, manifest)
    assert (code, report["status"]) == (0, "pass"), report
    failed = {c["name"] for c in report["checks"] if c["status"] != "pass"}
    assert failed == set(), failed


def test_context_rows_domain(tmp_path: Path) -> None:
    """context 行域比较器：正形零命中；削减/多件/重复/篡改/坏 hex/坏路径/坏行逐面命中。"""
    reconcile = importlib.import_module("wp1_closure_image_reconcile")
    document = mf.manifest_document()
    good = af.context_bytes(document)
    assert reconcile.context_rows_hits(good, document, mf.REPO_ROOT) == []
    rows = json.loads(good)["files"]
    hits = reconcile.context_rows_hits(json.dumps({"files": rows[:-1]}).encode(), document, mf.REPO_ROOT)
    assert any("context 行缺登记" in hit for hit in hits), hits
    extra = json.dumps({"files": [*rows, {"path": "ghost/extra.txt", "sha256": "0" * 64}]}).encode()
    hits = reconcile.context_rows_hits(extra, document, mf.REPO_ROOT)
    assert any("context 行多于期望域（多件）" in hit for hit in hits), hits
    duplicated = json.dumps({"files": [rows[0], rows[0], *rows[1:]]}).encode()
    hits = reconcile.context_rows_hits(duplicated, document, mf.REPO_ROOT)
    assert any("context 行路径重复" in hit for hit in hits), hits
    tampered = json.loads(good)
    tampered["files"][5]["sha256"] = "0" * 64
    hits = reconcile.context_rows_hits(json.dumps(tampered).encode(), document, mf.REPO_ROOT)
    assert any("与仓内受信输入字节不符" in hit for hit in hits), hits
    bad_hex = json.loads(good)
    bad_hex["files"][5]["sha256"] = "ZZZZ"
    hits = reconcile.context_rows_hits(json.dumps(bad_hex).encode(), document, mf.REPO_ROOT)
    assert any("64 位小写十六进制" in hit for hit in hits), hits
    bad_path = json.loads(good)
    bad_path["files"][5]["path"] = "../escape"
    hits = reconcile.context_rows_hits(json.dumps(bad_path).encode(), document, mf.REPO_ROOT)
    assert any("路径违规" in hit for hit in hits), hits
    hits = reconcile.context_rows_hits(json.dumps({"files": ["not-object"]}).encode(), document, mf.REPO_ROOT)
    assert any("须为对象" in hit for hit in hits), hits


# ── ⑤ 常驻负例（r699 假绿一一对应）───────────────────────────────


@pytest.mark.parametrize("case", ["layer-file-then-dir", "oci-root-target-missing"])
def test_archive_invariant_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], case: str,
) -> None:
    """B3/B4 常驻负例：单变量变异后 CLI 真实返回 1，义务归属检查指出具体对象。"""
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
        # 单变量：唯一外 descriptor 仍声明同一 Id（inspect/config/layers 保持），单删被指 blob
        plain = af.save_image(tmp_path / "plain.tar", [af.file_layer(members)])
        broken = af.save_image(
            tmp_path / "broken.tar", [af.file_layer(members)],
            af.ImageOptions(omit_names=("blobs/sha256/" + plain.image_manifest_hex,)),
        )
        manifest = mf.write_manifest(tmp_path, mf.prepared_state(document := mf.manifest_document()))
        del document
        code, report = _run_image(tmp_path, monkeypatch, capsys, broken, manifest)
        target = {c["name"]: c for c in report["checks"]}["docker_export"]
        joined = "\n".join(target["hits"])
        assert code == 1, (code, report)
        assert target["status"] == "fail", target
        assert plain.image_manifest_hex in joined, target["hits"]
