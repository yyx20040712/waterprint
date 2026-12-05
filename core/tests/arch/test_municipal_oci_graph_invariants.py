"""架构门禁镜像（G4）：B4 描述符角色/基数＋协议成员/畸形输入——声明引用指向唯一实物。

输入:  check_municipal_closure.py image 子命令（fake save/inspect 传输替身）
       ＋不变量工厂＋合成 combined/classic 归档（descriptor 链自洽）＋单变量
       变异钩子与单成员字节重写
输出:  断言结果（正控 exit 0；config 角色媒体伪装/证明双 payload/证明
       reference.digest 错绑/目录形 index.json 回退 classic/坏 oci-layout/
       annotations 非对象/坏 gzip 七个常驻负例＝真实 exit 1 且 docker_export
       定位命中、无未捕获异常逃逸；图未证得时派生判定登记未执行不空证据过）；
       夹具绝不向仓内写文件、不启动容器
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 收尾波，2026-12-05；复验 §3.3/§3.4/§4.1；设计 §3.4
#   「声明引用指向唯一实物，不用摘要字符串冒充实物」）：本件是 B4 图域收
#   尾负例的常驻执法镜像（archive_invariants 件已过 450 行告警线，按职责
#   拆新件）。① 正控：正形 combined 归档 exit 0（新增角色/基数/绑定核零
#   误报）。② 常驻负例（复验探针一一对应，均单变量）：主 config 声明层媒
#   体（角色伪装）、证明 payload 两个（基数>1）、annotation
#   vnd.docker.reference.digest 与主镜像不符（绑定错镜像）、目录形
#   index.json 不能投影成不存在而回退 classic、oci-layout 原字节不可严格
#   解析、annotations 非对象（数组）、坏 gzip——形状错误一律归
#   docker_export 定位命中（fail＋结构化 verdict），不得未捕获异常逃逸。
#   ③ 图未证得（major）：docker_export 保留主因，四个派生判定登记未执行
#   （not_run），presence 仅作独立缺失诊断——不得以空层/空 config 派生
#   pass。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import copy
import importlib
import importlib.util
import io
import json
import sys
import tarfile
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
closure = importlib.import_module("check_municipal_closure")


def _positive_members(tmp_path: Path) -> list:
    """正形基座：受控清单＋正形 wheel＋context 字节→登记面布局层成员。"""
    document = mf.manifest_document()
    _wheel, wheel_bytes = mf.compliant_wheel(tmp_path, document)
    return af.layer_members(document, wheel_bytes, af.context_bytes(document))


def _run_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], save_tar: Path, image_hex: str,
) -> tuple[int, dict]:
    """注入传输替身后跑 image 子命令（prepared 预扫清单；inspect＝正形期望 Id）。"""
    module, save_stub, inspect_stub = af.fake_transport(save_tar, image_hex)
    monkeypatch.setattr(module, "_docker_save", save_stub)
    monkeypatch.setattr(module, "_docker_image_id", inspect_stub)
    manifest = mf.write_manifest(tmp_path, mf.prepared_state(mf.manifest_document()))
    code = closure.main([
        "image", f"--image={af.IMAGE_REF}", "--require-no-mine-content",
        f"--release-manifest={manifest}",
    ])
    return code, json.loads(capsys.readouterr().out)


def _rewrite_member(src: Path, dest: Path, name: str, data: bytes) -> Path:
    """单成员字节替换重打包（其余物理头原样保留——单变量变异载体）。"""
    with tarfile.open(src, "r:*") as source, tarfile.open(dest, "w") as target:
        for info in source.getmembers():
            payload = source.extractfile(info).read() if info.isfile() else None
            if info.name == name:
                payload = data
                replaced = copy.deepcopy(info)
                replaced.size = len(data)
            else:
                replaced = info
            target.addfile(replaced, io.BytesIO(payload) if payload is not None else None)
    return dest


# ── ① 正控 ────────────────────────────────────────────────────────


def test_graph_positive_control(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """正形 combined 归档（prepared 预扫）＝exit 0：角色/基数/绑定核零误报。"""
    members = _positive_members(tmp_path)
    save = af.save_image(tmp_path / "good.tar", [af.file_layer(members)])
    code, report = _run_image(tmp_path, monkeypatch, capsys, save.dest, save.image_manifest_hex)
    assert (code, report["status"]) == (0, "pass"), report


# ── ② 常驻负例（复验探针一一对应；均单变量）──────────────────────


def _camouflage(primary: dict) -> dict:
    primary["config"]["mediaType"] = af.MEDIA_LAYER_GZIP  # 层媒体伪装 config 角色
    return primary


def _two_payloads(attestation: dict) -> dict:
    attestation["layers"].append(dict(attestation["layers"][0]))
    return attestation


def _wrong_reference(children: list) -> list:
    children[1]["annotations"]["vnd.docker.reference.digest"] = "sha256:" + "0" * 64
    return children


def _list_annotations(children: list) -> list:
    children[1]["annotations"] = ["not-an-object"]
    return children


def _case_camouflage(tmp_path: Path, members: list) -> tuple[Path, str]:
    save = af.save_image(tmp_path / "probe.tar", [af.file_layer(members)], primary_mutate=_camouflage)
    return save.dest, save.image_manifest_hex


def _case_two_payloads(tmp_path: Path, members: list) -> tuple[Path, str]:
    save = af.save_image(
        tmp_path / "probe.tar", [af.file_layer(members)], attestation_mutate=_two_payloads)
    return save.dest, save.image_manifest_hex


def _case_wrong_reference(tmp_path: Path, members: list) -> tuple[Path, str]:
    save = af.save_image(
        tmp_path / "probe.tar", [af.file_layer(members)], nested_mutate=_wrong_reference)
    return save.dest, save.image_manifest_hex


def _case_list_annotations(tmp_path: Path, members: list) -> tuple[Path, str]:
    save = af.save_image(
        tmp_path / "probe.tar", [af.file_layer(members)], nested_mutate=_list_annotations)
    return save.dest, save.image_manifest_hex


def _case_index_directory(tmp_path: Path, members: list) -> tuple[Path, str]:
    save = af.save_image(
        tmp_path / "probe.tar", [af.file_layer(members)],
        af.ImageOptions(layout="classic", extra_members=(("index.json", "dir"),)),
    )
    return save.dest, save.image_manifest_hex


def _case_bad_layout(tmp_path: Path, members: list) -> tuple[Path, str]:
    save = af.save_image(tmp_path / "plain.tar", [af.file_layer(members)])
    broken = _rewrite_member(save.dest, tmp_path / "probe.tar", "oci-layout", b"not-json")
    return broken, save.image_manifest_hex


def _case_corrupt_gzip(tmp_path: Path, members: list) -> tuple[Path, str]:
    save = af.save_image(tmp_path / "plain.tar", [af.file_layer(members)])
    name = f"blobs/sha256/{save.layer_hexes[0]}"
    with tarfile.open(save.dest, "r:*") as archive:
        damaged = bytearray(archive.extractfile(name).read())
    damaged[2] = 7  # 破坏 gzip 头（摘要/尺寸仍相符——形状错误只在解压面）
    broken = _rewrite_member(save.dest, tmp_path / "probe.tar", name, bytes(damaged))
    return broken, save.image_manifest_hex


# (例名构造器, docker_export 命中必须含有的片段)
NEGATIVES = (
    pytest.param(_case_camouflage, ("config", "mediaType"), id="config-media-role-camouflage"),
    pytest.param(_case_two_payloads, ("payload",), id="attestation-two-payloads"),
    pytest.param(_case_wrong_reference, ("reference.digest",), id="attestation-reference-digest-mismatch"),
    pytest.param(_case_list_annotations, ("annotations",), id="malformed-annotations-type"),
    pytest.param(_case_index_directory, ("index.json",), id="classic-index-directory-fallback"),
    pytest.param(_case_bad_layout, ("oci-layout",), id="malformed-oci-layout"),
    pytest.param(_case_corrupt_gzip, ("gzip",), id="corrupt-gzip-no-crash"),
)


@pytest.mark.parametrize(("builder", "fragments"), NEGATIVES)
def test_graph_negative_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], builder, fragments: tuple[str, ...],
) -> None:
    """常驻负例：单变量断边＝exit 1、docker_export fail 且定位命中（无异常逃逸）。"""
    members = _positive_members(tmp_path)
    save_tar, image_hex = builder(tmp_path, members)
    code, report = _run_image(tmp_path, monkeypatch, capsys, save_tar, image_hex)
    assert code == 1, (code, report)
    export = {c["name"]: c for c in report["checks"]}["docker_export"]
    assert export["status"] == "fail", export
    joined = "\n".join(export["hits"])
    assert all(fragment in joined for fragment in fragments), (fragments, export["hits"])


# ── ③ 图未证得＝派生判定登记未执行（major：不签发空证据 pass）────


def test_graph_miss_defers_derived_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """唯一外 descriptor 仍声明同一 Id、单删被指 blob：四派生判定登记未执行（非 pass）。

    presence 以空账本作独立缺失诊断（登记面未装入镜像命中），绝不以空层/
    空 config 派生内容检查通过。
    """
    members = _positive_members(tmp_path)
    plain = af.save_image(tmp_path / "plain.tar", [af.file_layer(members)])
    broken = af.save_image(
        tmp_path / "broken.tar", [af.file_layer(members)],
        af.ImageOptions(omit_names=(f"blobs/sha256/{plain.image_manifest_hex}",)),
    )
    code, report = _run_image(tmp_path, monkeypatch, capsys, broken.dest, plain.image_manifest_hex)
    assert code == 1, report
    checks = {c["name"]: c for c in report["checks"]}
    assert checks["docker_export"]["status"] == "fail", checks["docker_export"]
    for name in ("image_layers", "image_whiteouts", "image_text_content", "image_config"):
        assert checks[name]["status"] != "pass", (name, checks[name])
        assert any(f"{name}:" in item for item in report["not_run"]), (name, report["not_run"])
    assert checks["image_artifact_presence"]["status"] == "fail", checks["image_artifact_presence"]
    assert any("登记面未装入镜像" in hit for hit in checks["image_artifact_presence"]["hits"])
