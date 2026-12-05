"""架构门禁镜像（S）：清单两态状态机、槽位纪律、必填键与固定期望的假绿闭环。

输入:  scripts/check_municipal_closure.py wheel/image 子命令＋两个不变量工厂
       ＋受控清单副本与正形合成物（变异只施加单变量）
输出:  断言结果（两态正控 exit 0；13 假绿的常驻负例逐个断言 真实 exit 1、
       具体检查 fail 且命中义务名与固定期望）；夹具绝不向仓内写文件
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改第二波，2026-12-04；设计 §3.1/§3.2/§5）：本件是
#   B1/M3 的常驻执法镜像——每个历史假绿有自己的红，不让别的失败替它变绿。
#   ① 正控：released/prepared 完整正形（受控清单副本＋正形合成 wheel/
#     combined 归档）必须 exit 0。
#   ② 常驻负例（r699 假绿一一对应，单变量变异）：断言被测 CLI 真实返回
#     1、义务归属检查 fail、命中含义务名与固定期望——不靠 marker 缺失或
#     别的摘要失败顶替。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import subprocess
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


_manifest_fixtures = _load("municipal_invariant_manifest_fixtures")
_archive_fixtures = _load("municipal_invariant_archive_fixtures")
closure = _manifest_fixtures and importlib.import_module("check_municipal_closure")
mf = _manifest_fixtures
af = _archive_fixtures


def _wheel_probe(tmp_path: Path, capsys: pytest.CaptureFixture[str], mutate) -> tuple[int, dict]:
    """wheel 面：正形合成 wheel＋受控清单（wheel 摘要独立实算回填）＋单变量变异。"""
    document = mf.manifest_document()
    wheel, wheel_bytes = mf.compliant_wheel(tmp_path, document)
    document["digests"]["wheel_sha256"] = hashlib.sha256(wheel_bytes).hexdigest()
    mutate(document)
    manifest = mf.write_manifest(tmp_path, document)
    code = closure.main([
        "wheel", "--wheel", str(wheel), "--require-no-mine-content",
        f"--release-manifest={manifest}",
    ])
    return code, json.loads(capsys.readouterr().out)


def _image_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], mutate,
) -> tuple[int, dict]:
    """image 面：正形 combined 归档＋三槽独立实算回填＋单变量变异＋传输替身。"""
    document = mf.manifest_document()
    _wheel, wheel_bytes = mf.compliant_wheel(tmp_path, document)
    context = af.context_bytes(document)
    layer = af.file_layer(af.layer_members(document, wheel_bytes, context))
    save = af.save_image(tmp_path / "image.tar", [layer])
    document["digests"] = {
        "context_manifest_sha256": hashlib.sha256(context).hexdigest(),
        "wheel_sha256": hashlib.sha256(wheel_bytes).hexdigest(),
        "oci_image_digest": save.image_manifest_hex,
    }
    mutate(document)
    manifest = mf.write_manifest(tmp_path, document)
    module, save_stub, inspect_stub = af.fake_transport(save.dest, save.image_manifest_hex)
    monkeypatch.setattr(module, "_docker_save", save_stub)
    monkeypatch.setattr(module, "_docker_image_id", inspect_stub)
    code = closure.main([
        "image", f"--image={af.IMAGE_REF}", "--require-no-mine-content",
        f"--release-manifest={manifest}",
    ])
    return code, json.loads(capsys.readouterr().out)


# ── ① 正控：完整正形两态必须 exit 0 ───────────────────────────────


def test_positive_control_released_and_prepared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """正形合成物（released 与 prepared 各 wheel/image 一轮）＝当前实现 exit 0。"""
    code, report = _wheel_probe(tmp_path, capsys, lambda doc: None)
    assert (code, report["status"]) == (0, "pass"), report
    code, report = _wheel_probe(tmp_path, capsys, mf.prepared_state)
    assert (code, report["status"]) == (0, "pass"), report
    code, report = _image_probe(tmp_path, monkeypatch, capsys, lambda doc: None)
    assert (code, report["status"]) == (0, "pass"), report
    code, report = _image_probe(tmp_path, monkeypatch, capsys, mf.prepared_state)
    assert (code, report["status"]) == (0, "pass"), report


# ── ② 常驻负例：每个历史假绿恰有一个对应的红 ──────────────────────

# (面, 变异, 义务归属检查名, 命中必须同时含有的片段)
CASES = (
    pytest.param((
        "image",
        lambda doc: (
            mf.prepared_state(doc),
            doc["inputs"]["build_config"].update(path="api-contracts/openapi.json"),
        ),
        "reconciliation_scope", ("build_config", "core/pyproject.toml"),
    ), id="prepared-image-build-config"),
    pytest.param((
        "wheel", lambda doc: doc["artifact"].pop("version"),
        "wheel_digest_reconciliation", ("artifact/version",),
    ), id="released-wheel-version-absent"),
    pytest.param((
        "wheel", lambda doc: doc.update(public_modules=[]),
        "wheel_digest_reconciliation", ("public_modules", "空"),
    ), id="released-wheel-public-empty"),
    pytest.param((
        "wheel", lambda doc: (
            mf.prepared_state(doc), doc["digests"].update(wheel_sha256="a" * 64),
        ),
        "reconciliation_scope", ("wheel_sha256",),
    ), id="prepared-wheel-digest-mixed"),
    pytest.param((
        "image", lambda doc: doc.update(status="invalid"),
        "image_digest_reconciliation", ("status",),
    ), id="image-status-invalid"),
    pytest.param((
        "image", lambda doc: doc["artifact"].pop("version"),
        "image_digest_reconciliation", ("version",),
    ), id="released-image-version-absent"),
    pytest.param((
        "image", lambda doc: (
            mf.prepared_state(doc), doc.pop("digests"),
            doc["artifact"].pop("version"), doc["artifact"].pop("image_ref"),
        ),
        "reconciliation_scope", ("digests",),
    ), id="prepared-image-empty-keys-absent"),
)


@pytest.mark.parametrize("case", CASES)
def test_manifest_state_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], case,
) -> None:
    """常驻负例：被测 CLI 真实返回 1、义务归属检查 fail、命中义务名与固定期望。"""
    face, mutate, check_name, fragments = case
    code, report = (
        _wheel_probe(tmp_path, capsys, mutate)
        if face == "wheel"
        else _image_probe(tmp_path, monkeypatch, capsys, mutate)
    )
    assert code == 1, (code, report)
    assert report["status"] == "fail"
    target = {check["name"]: check for check in report["checks"]}[check_name]
    assert target["status"] == "fail", target
    joined = "\n".join(target["hits"])
    assert all(fragment in joined for fragment in fragments), (fragments, target["hits"])


# ── ③ 扩展矩阵：必填键系统变异 × 两态 × 两面（防换一个变量又逃逸）────

# 必填键与逐键变异（缺/额外键/null/错类型/空白/错 hex；重复 JSON 键单列）
_KEYS = (
    pytest.param("digests", "context_manifest_sha256", id="digest-context"),
    pytest.param("digests", "wheel_sha256", id="digest-wheel"),
    pytest.param("digests", "oci_image_digest", id="digest-oci"),
    pytest.param("artifact", "version", id="artifact-version"),
    pytest.param("artifact", "image_ref", id="artifact-image-ref"),
)
_MUTATIONS = (
    pytest.param("missing", lambda doc, group, key: doc[group].pop(key), id="missing"),
    pytest.param("null", lambda doc, group, key: doc[group].update({key: None}), id="null"),
    pytest.param("wrong-type", lambda doc, group, key: doc[group].update({key: 42}), id="wrong-type"),
    pytest.param("container", lambda doc, group, key: doc[group].update({key: []}), id="container"),
    pytest.param("blank", lambda doc, group, key: doc[group].update({key: "   "}), id="blank"),
    pytest.param("bad-hex", lambda doc, group, key: doc[group].update({key: "Z" * 64}), id="bad-hex"),
)


def _released_cases():
    faces = ("wheel", "image")
    keys = {k.id: k.values for k in _KEYS}
    mutations = {m.id: m.values for m in _MUTATIONS}
    for face in faces:
        for key_id, (group, key) in keys.items():
            for mutation_id, (_mutation, mutate) in mutations.items():
                yield pytest.param(
                    (face, group, key, mutation_id, mutate),
                    id=f"{mutation_id}-{face}-{key_id}",
                )


@pytest.mark.parametrize("case", list(_released_cases()))
def test_released_key_mutations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], case,
) -> None:
    """released 态逐键变异（参数打包见 @pytest.mark.parametrize 装配处）。"""
    face, group, key, mutation, mutate = case
    """released 态逐键变异：三摘要/version/image_ref 缺/null/错型/容器/空白/坏 hex
    全部由 *_digest_reconciliation 指名命中（正形 6/8 不受宿主影响）。"""
    if mutation == "bad-hex" and group == "artifact":
        # artifact 键无 hex 约束——64 字符 Z 串是合法非空白字符串；
        # wheel 面通过；image 面 image_ref 换值触发受扫引用绑定命中（键仍指名）
        code, report = _artifact_bad_hex_is_legal(tmp_path, monkeypatch, capsys, face, key)
        if code == 0:
            return
        check_name = (
            "wheel_digest_reconciliation" if face == "wheel" else "image_digest_reconciliation"
        )
        target = {c["name"]: c for c in report["checks"]}[check_name]
        assert key in "\n".join(target["hits"]), (face, key, target["hits"][:3])
        return
    document = mf.manifest_document()
    if face == "wheel":
        wheel, wheel_bytes = mf.compliant_wheel(tmp_path, document)
        document["digests"]["wheel_sha256"] = hashlib.sha256(wheel_bytes).hexdigest()
        mutate(document, group, key)
        code, report = _wheel_probe_doc(tmp_path, capsys, wheel, document)
        check_name, faces = "wheel_digest_reconciliation", 6
    else:
        save, context = _image_positive(tmp_path, document)
        document["digests"] = {
            "context_manifest_sha256": hashlib.sha256(context).hexdigest(),
            "wheel_sha256": _digest_of(tmp_path, document),
            "oci_image_digest": save.image_manifest_hex,
        }
        mutate(document, group, key)
        code, report = _image_probe_doc(tmp_path, monkeypatch, capsys, save, document)
        check_name, faces = "image_digest_reconciliation", 8
    assert code == 1, (mutation, group, key, report)
    target = {c["name"]: c for c in report["checks"]}[check_name]
    assert target["status"] == "fail", (mutation, group, key)
    joined = "\n".join(target["hits"])
    assert key in joined, (mutation, group, key, target["hits"][:2])
    assert report["summary"]["pass"] == faces - 1, report["summary"]


def test_prepared_key_mutations_scope_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """prepared 态五键各变异一次：reconciliation_scope 指名混槽（防组合里仅一项执法）。"""
    cases = [
        ("digests", slot, "c" * 64) for slot in ("context_manifest_sha256", "wheel_sha256", "oci_image_digest")
    ] + [("artifact", "version", "0.2.0"), ("artifact", "image_ref", ":evil")]
    for group, key, value in cases:
        document = mf.manifest_document()
        wheel, wheel_bytes = mf.compliant_wheel(tmp_path, document)
        document["digests"]["wheel_sha256"] = hashlib.sha256(wheel_bytes).hexdigest()
        mf.prepared_state(document)
        document[group][key] = value  # 混槽
        code, report = _wheel_probe_doc(tmp_path, capsys, wheel, document)
        target = {c["name"]: c for c in report["checks"]}["reconciliation_scope"]
        assert code == 1 and target["status"] == "fail", (group, key)
        assert key in "\n".join(target["hits"]), (group, key, target["hits"][:2])


def test_duplicate_json_key_rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """合法 JSON 内重复键＝严格解析拒并断言「重复键」诊断（exit 1；非静默覆盖）。

    复验 §4.2 更正：样本须本身是合法 JSON（此前 "0"*0 注入使样本沦为一般
    畸形 JSON）——重复键拒绝已由探针 new-manifest-valid-duplicate-json-key
    独立证明，本常驻样本对齐同一形态。
    """
    wheel, wheel_bytes = mf.compliant_wheel(tmp_path, mf.manifest_document())
    document = mf.manifest_document()
    document["digests"]["wheel_sha256"] = hashlib.sha256(wheel_bytes).hexdigest()
    body = json.dumps(document, ensure_ascii=False, sort_keys=True)
    needle = '"wheel_sha256"'
    duplicated = body.replace(needle, f'{needle}: "{"0" * 64}", {needle}', 1)
    manifest = tmp_path / "dup.json"
    manifest.write_text(duplicated, encoding="utf-8")
    code = closure.main([
        "wheel", "--wheel", str(wheel), "--require-no-mine-content",
        f"--release-manifest={manifest}",
    ])
    report = json.loads(capsys.readouterr().out)
    assert code == 1 and report["status"] == "fail"
    readable = {c["name"]: c for c in report["checks"]}["wheel_manifest_readable"]
    assert readable["status"] == "fail", readable
    assert any("重复键" in hit for hit in readable["hits"]), readable["hits"]


def test_invalid_status_non_scalar_no_typeerror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """非法 status 非标量（42/[]/{}）＝fail 且不抛 TypeError（诊断可读）。"""
    document = mf.manifest_document()
    wheel, wheel_bytes = mf.compliant_wheel(tmp_path, document)
    document["digests"]["wheel_sha256"] = hashlib.sha256(wheel_bytes).hexdigest()
    for evil in (42, [], {}):
        document["status"] = evil
        code, report = _wheel_probe_doc(tmp_path, capsys, wheel, document)
        assert code == 1, evil
        reconciliation = {c["name"]: c for c in report["checks"]}["wheel_digest_reconciliation"]
        assert reconciliation["status"] == "fail"
        assert any(
            "status 须为 prepared（预扫）或 released（最终）" in h for h in reconciliation["hits"]
        )


# ── ④ 槽位互换/同长替换/缩减重复（source/生成器/wheel 同闭）────────


def _slot_swap_document() -> dict:
    document = mf.manifest_document()
    openapi_spec = document["inputs"]["openapi"]
    document["inputs"]["openapi"] = document["inputs"]["oci_recipe"]
    document["inputs"]["oci_recipe"] = openapi_spec
    return document


def test_slot_swap_rejected_everywhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """输入槽换位（含同步换摘要）：source/生成器/wheel 绑定全部拒绝，生成器不写输出。"""
    swapped = _slot_swap_document()
    manifest = mf.write_manifest(tmp_path, swapped, stem="swapped")
    out = tmp_path / "gen-out"
    gen = subprocess.run(
        [mf_stdlib_python(), "-I", str(mf.REPO_ROOT / "scripts/prepare_municipal_context.py"),
         "--manifest", str(manifest), "--out", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=mf.REPO_ROOT, check=False, timeout=300,
    )
    assert gen.returncode == 1 and "槽位互换" in gen.stdout
    assert not out.exists() or not any(out.iterdir())  # 生成器拒绝时不写输出
    wheel, wheel_bytes = mf.compliant_wheel(tmp_path, mf.manifest_document())
    code, report = _wheel_probe_doc(tmp_path, capsys, wheel, swapped)
    target = {c["name"]: c for c in report["checks"]}["wheel_digest_reconciliation"]
    assert code == 1 and any("inputs/openapi 路径须恰为" in h for h in target["hits"]), target["hits"][:2]


def test_same_length_substitution_rejected(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """同长替换（改一字节的等长路径）：输入摘要不符即拒（长度不构成豁免）。"""
    document = mf.manifest_document()
    document["inputs"]["build_config"]["path"] = "core/pyproject.tol"  # 同长度
    wheel, _bytes = mf.compliant_wheel(tmp_path, mf.manifest_document())
    code, report = _wheel_probe_doc(tmp_path, capsys, wheel, document)
    joined = "\n".join(
        next(c for c in report["checks"] if c["name"] == "wheel_digest_reconciliation")["hits"])
    assert code == 1 and "路径须恰为" in joined, joined[:200]


def test_reduced_and_duplicated_modules_shims_rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """缩减/重复公开模块与 shim：绑定面冻结面恰等拒绝（削减与重复即拒，B1）。"""
    document = mf.manifest_document()
    document["public_modules"] = document["public_modules"][:8]
    document["package_root_shims"] = document["package_root_shims"][:1] * 2
    wheel, wheel_bytes = mf.compliant_wheel(tmp_path, mf.manifest_document())
    document["digests"]["wheel_sha256"] = hashlib.sha256(wheel_bytes).hexdigest()
    code, report = _wheel_probe_doc(tmp_path, capsys, wheel, document)
    target = {c["name"]: c for c in report["checks"]}["wheel_digest_reconciliation"]
    joined = "\n".join(target["hits"])
    assert code == 1 and "十六入口冻结面" in joined and "五包根冻结面" in joined


# ── 直驱 runner（正形文档已回填，变异后直跑 CLI）──────────────────


def _wheel_probe_doc(tmp_path: Path, capsys, wheel: Path, document: dict) -> tuple[int, dict]:
    manifest = mf.write_manifest(tmp_path, document)
    code = closure.main([
        "wheel", "--wheel", str(wheel), "--require-no-mine-content",
        f"--release-manifest={manifest}",
    ])
    return code, json.loads(capsys.readouterr().out)


def _image_positive(tmp_path: Path, document: dict):
    """正形 combined 归档＋context 字节（供 released 摘要回填）。"""
    wheel, _bytes = mf.compliant_wheel(tmp_path, document)
    context = af.context_bytes(document)
    layer = af.file_layer(af.layer_members(document, wheel.read_bytes(), context))
    return af.save_image(tmp_path / "image.tar", [layer]), context


def _digest_of(tmp_path: Path, document: dict) -> str:
    wheel, wheel_bytes = mf.compliant_wheel(tmp_path, document)
    return hashlib.sha256(wheel_bytes).hexdigest()


def _image_probe_doc(
    tmp_path: Path, monkeypatch, capsys, save, document: dict,
) -> tuple[int, dict]:
    manifest = mf.write_manifest(tmp_path, document, stem="manifest-image")
    module, save_stub, inspect_stub = af.fake_transport(save.dest, save.image_manifest_hex)
    monkeypatch.setattr(module, "_docker_save", save_stub)
    monkeypatch.setattr(module, "_docker_image_id", inspect_stub)
    code = closure.main([
        "image", f"--image={af.IMAGE_REF}", "--require-no-mine-content",
        f"--release-manifest={manifest}",
    ])
    return code, json.loads(capsys.readouterr().out)


def mf_stdlib_python() -> str:
    """基座解释器（生成器子进程）。"""
    import sys as _sys

    base = getattr(_sys, "_base_executable", "")
    return base if base and Path(base).is_file() else _sys.executable


def _artifact_bad_hex_is_legal(
    tmp_path: Path, monkeypatch, capsys, face: str, key: str,
) -> tuple[int, dict]:
    """artifact 键的 64 字符 Z 串＝合法非空白字符串（hex 约束只在三摘要槽）。"""
    document = mf.manifest_document()
    if face == "wheel":
        wheel, wheel_bytes = mf.compliant_wheel(tmp_path, document)
        document["digests"]["wheel_sha256"] = hashlib.sha256(wheel_bytes).hexdigest()
        document["artifact"][key] = "Z" * 64
        return _wheel_probe_doc(tmp_path, capsys, wheel, document)
    save, context = _image_positive(tmp_path, document)
    document["digests"] = {
        "context_manifest_sha256": hashlib.sha256(context).hexdigest(),
        "wheel_sha256": _digest_of(tmp_path, document),
        "oci_image_digest": save.image_manifest_hex,
    }
    document["artifact"][key] = "Z" * 64
    return _image_probe_doc(tmp_path, monkeypatch, capsys, save, document)
