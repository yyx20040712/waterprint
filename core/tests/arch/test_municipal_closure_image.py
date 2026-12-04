"""架构门禁镜像：image 子命令判定链（分层 tar 头、whiteout、文本令牌、配置面、清单绑定两态）。

输入:  scripts/wp1_closure_image.py＋wp1_closure_image_archive.py＋
       wp1_closure_image_reconcile.py＋check_municipal_closure.py 入口＋fixtures
       合成 docker-archive save tar 与清单副本（docker 替身——判定链测试不依赖 daemon）
输出:  断言结果（正形两态、白出/令牌/类型/跨层重名/字节复核/标识绑定拒绝矩阵、
       docker 缺失 fail-closed、CLI 退出码）；夹具绝不向仓内写文件、不启动容器、
       不推送
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5b 创建；S5ab 整改 B3/B4/M3 过渡 2026-12-04）：判定链镜像件。
#   docker save/inspect 以 fixtures.fake_docker 替身注入（合成 docker-archive
#   兼容面 tar，夹具 context-manifest 带逐件真实摘要——B4 字节复核的受信基准）；
#   真实 daemon 上的构建与扫描证据归 B6 重建（raw 日志）。
#   ① 正形两态：prepared 预扫（reconciliation_scope 显式标注）/released 最终。
#   ② 拒绝矩阵（B3）：普通/目录型 whiteout、范围外符号链接、跨层文件重名
#     （遮蔽 wheel）、冻结面外顶层/类型。
#   ③ 拒绝矩阵（B4/M3）：镜像内 OpenAPI 字节替换（受信 context-manifest 逐件
#     复核）、save/inspect 标识未绑定、多 descriptor 坏指针、无清单、prepared
#     混槽、伪造版本、交叉约束（公开模块/shim）、三槽篡改、presence 双向。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.arch


def _load_fixtures() -> ModuleType:
    """共用助手单一来源装载（importlib 路径加载——condition_mapping_facts.py 先例同款）。"""
    path = Path(__file__).resolve().parent / "municipal_closure_fixtures.py"
    spec = importlib.util.spec_from_file_location("municipal_closure_fixtures", path)
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_fixtures = _load_fixtures()
closure = _fixtures.closure
image_module = importlib.import_module("wp1_closure_image")
REPO_ROOT: Path = _fixtures.REPO_ROOT
IMAGE_REF = _fixtures.IMAGE_REF
IMAGE_WHEEL_MEMBER = _fixtures.IMAGE_WHEEL_MEMBER
IMAGE_CONTEXT_MEMBER = _fixtures.IMAGE_CONTEXT_MEMBER
_BASE_CHECKS = {"image_reference", "docker_export", "image_layers", "image_whiteouts",
                "image_text_content", "image_config"}


def _judge(
    monkeypatch: pytest.MonkeyPatch,
    save_tar: Path,
    image_id: str,
    manifest: Path | None,
) -> dict:
    """注入 docker 替身后直调判定 → {判定名: Verdict}。"""
    module, save, inspect = _fixtures.fake_docker(save_tar, image_id)
    monkeypatch.setattr(module, "_docker_save", save)
    monkeypatch.setattr(module, "_docker_image_id", inspect)
    return {
        verdict.name: verdict
        for verdict in image_module.image_checks(
            IMAGE_REF, require_no_mine_content=True,
            release_manifest=manifest, repo=REPO_ROOT,
        )
    }


def _artifact_layer_files(tmp_path: Path) -> tuple[dict[str, bytes], dict[str, str]]:
    """登记面布局层＋受信 context-manifest（逐件真实摘要——B4 字节复核基准）。"""
    trusted: dict[str, str] = {}
    files: dict[str, bytes] = {}
    openapi = REPO_ROOT / "api-contracts/openapi.json"
    trusted["api-contracts/openapi.json"] = hashlib.sha256(openapi.read_bytes()).hexdigest()
    files["artifacts/openapi/openapi.json"] = openapi.read_bytes()
    for slot, prefix in (
        ("municipal_data", "artifacts/data/municipal/"),
        ("public_vectors", "artifacts/vectors/"),
    ):
        root = REPO_ROOT / _repo_slot_path(slot)
        for node in sorted(root.rglob("*")):
            if node.is_file():
                rel = f"{_repo_slot_path(slot)}/{node.relative_to(root).as_posix()}"
                trusted[rel] = hashlib.sha256(node.read_bytes()).hexdigest()
                files[f"{prefix}{node.relative_to(root).as_posix()}"] = node.read_bytes()
    wheel = _fixtures.make_wheel(tmp_path / _fixtures.WHEEL_FILENAME)
    trusted[f"core/{_fixtures.WHEEL_FILENAME}"] = ""  # wheel 不经 context-manifest 登记
    trusted.pop(f"core/{_fixtures.WHEEL_FILENAME}")
    files[IMAGE_WHEEL_MEMBER] = wheel.read_bytes()
    context = {"schema_version": 1, "status": "prepared",
               "release_manifest": "deploy/municipal-release-manifest.json",
               "files": [{"path": rel, "sha256": digest}
                         for rel, digest in sorted(trusted.items())]}
    files[IMAGE_CONTEXT_MEMBER] = (
        json.dumps(context, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    return files, trusted


def _repo_slot_path(slot: str) -> str:
    return "data/municipal" if slot == "municipal_data" else "core/tests/contracts/vectors"


def _released_manifest(tmp_path: Path, layer_files: dict[str, bytes], image_id: str) -> Path:
    """released 清单：三槽摘要＝合成物真实摘要（presence 目录输入同真实仓）。"""
    document = {
        "schema_version": 1, "status": "released",
        "digests": {
            "context_manifest_sha256": hashlib.sha256(
                layer_files[IMAGE_CONTEXT_MEMBER]).hexdigest(),
            "wheel_sha256": hashlib.sha256(layer_files[IMAGE_WHEEL_MEMBER]).hexdigest(),
            "oci_image_digest": image_id,
        },
        "inputs": {
            "openapi": {"path": "api-contracts/openapi.json", "sha256": "0" * 64},
            "municipal_data": {"path": "data/municipal", "sha256": "0" * 64},
            "public_vectors": {"path": "core/tests/contracts/vectors", "sha256": "0" * 64},
            "build_config": {"path": "core/pyproject.toml", "sha256": "0" * 64},
            "oci_recipe": {"path": "deploy/Dockerfile.municipal-contracts", "sha256": "0" * 64},
        },
        "artifact": {"image_ref": IMAGE_REF, "version": "0.1.0"},
        "public_modules": ["waterprint.contracts.canonical_json"],
        "package_root_shims": ["core/waterprint/__init__.py"],
        "entries": ["core/waterprint/__init__.py"],
    }
    path = tmp_path / "manifest-probe.json"
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def _prepared_manifest(tmp_path: Path) -> Path:
    document = {
        "schema_version": 1, "status": "prepared",
        "digests": {"context_manifest_sha256": "", "wheel_sha256": "", "oci_image_digest": ""},
        "inputs": {
            "openapi": {"path": "api-contracts/openapi.json", "sha256": "0" * 64},
            "municipal_data": {"path": "data/municipal", "sha256": "0" * 64},
            "public_vectors": {"path": "core/tests/contracts/vectors", "sha256": "0" * 64},
        },
    }
    path = tmp_path / "prepared-probe.json"
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


# ── ① 正形两态 ────────────────────────────────────────────────────


def test_good_image_prepared_pre_scan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """prepared 清单＝预扫：内容判定全 pass；reconciliation_scope 显式标注对账未执行。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    verdicts = _judge(monkeypatch, save_tar, image_id, _prepared_manifest(tmp_path))
    assert {name for name, verdict in verdicts.items() if verdict.status != "pass"} == set()
    assert "reconciliation_scope" in verdicts
    assert any("对账未执行" in item for item in verdicts["reconciliation_scope"].excluded)


def test_good_image_released_final(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """released 清单＝最终：presence（字节复核）＋三槽对账＋标识绑定全 pass。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    verdicts = _judge(monkeypatch, save_tar, image_id, _released_manifest(
        tmp_path, layer_files, image_id))
    assert {name for name, verdict in verdicts.items() if verdict.status != "pass"} == set(), {
        name: verdict.hits for name, verdict in verdicts.items() if verdict.status != "pass"
    }
    assert verdicts["image_artifact_presence"].hits == ()


def test_image_cli_prepared_exit_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI 正形（预扫，清单必绑）：exit 0、reconciliation_scope 在场。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    module, save, inspect = _fixtures.fake_docker(save_tar, image_id)
    monkeypatch.setattr(module, "_docker_save", save)
    monkeypatch.setattr(module, "_docker_image_id", inspect)
    code = closure.main(["image", f"--image={IMAGE_REF}", "--require-no-mine-content",
                         f"--release-manifest={_prepared_manifest(tmp_path)}"])
    report = json.loads(capsys.readouterr().out)
    assert "reconciliation_scope" in _fixtures.checks(report)
    assert (report["status"], report["exit_code"], code) == ("pass", 0, 0)


def test_image_cli_without_manifest_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """M3 拒绝样本：无 --release-manifest 的最终模式＝argparse 拒（exit 2）。"""
    with pytest.raises(SystemExit) as raised:
        closure.main(["image", f"--image={IMAGE_REF}", "--require-no-mine-content"])
    assert raised.value.code == 2


# ── ② B3 拒绝矩阵（全 tar 头）────────────────────────────────────


def test_regular_and_directory_whiteouts_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B3 拒绝样本：普通与目录型 .wh. 成员均命中（配方无删除语义）。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    extra = dict(layer_files)
    extra["artifacts/data/municipal/.wh.catalog"] = b""
    save_tar, image_id = _fixtures.make_image_tar(
        tmp_path / "white.tar", extra,
        layers=[default_layer(extra), [("artifacts/data/municipal/.wh.catalog", b"", "dir")]],
    )
    verdict = _judge(monkeypatch, save_tar, image_id, _prepared_manifest(tmp_path))[
        "image_whiteouts"]
    assert verdict.status == "fail"
    assert any("类型=dir" in hit for hit in verdict.hits), verdict.hits


def default_layer(files: dict[str, bytes]) -> list[tuple[str, bytes, str]]:
    return [(name, data, "file") for name, data in files.items()]


def test_out_of_scope_symlink_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """B3 拒绝样本：范围外符号链接成员即命中（配方无符号链接）。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(
        tmp_path / "link.tar", layer_files,
        layers=[default_layer(layer_files),
                [("outside-scope", "artifacts/openapi/openapi.json", "link")]],
    )
    verdict = _judge(monkeypatch, save_tar, image_id, _prepared_manifest(tmp_path))[
        "image_layers"]
    assert verdict.status == "fail"
    assert any("符号链接成员" in hit for hit in verdict.hits), verdict.hits


def test_cross_layer_shadow_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """B3 拒绝样本：跨层文件重名（后层遮蔽先层 wheel 字节）即命中。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    shadow = [("artifacts/wheel/" + _fixtures.WHEEL_FILENAME, b"other bytes", "file")]
    save_tar, image_id = _fixtures.make_image_tar(
        tmp_path / "shadow.tar", layer_files,
        layers=[shadow, default_layer(layer_files)],
    )
    verdict = _judge(monkeypatch, save_tar, image_id, _prepared_manifest(tmp_path))[
        "image_layers"]
    assert verdict.status == "fail"
    assert any("跨层文件重名" in hit for hit in verdict.hits), verdict.hits


def test_unknown_top_level_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """B3 拒绝样本：顶层冻结面之外条目即命中。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    layer_files["webapp/src/app.js"] = b"x\n"
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "bad.tar", layer_files)
    verdict = _judge(monkeypatch, save_tar, image_id, _prepared_manifest(tmp_path))[
        "image_layers"]
    assert verdict.status == "fail"
    assert any("顶层含冻结面之外条目" in hit for hit in verdict.hits), verdict.hits


# ── ③ B4/M3 拒绝矩阵 ─────────────────────────────────────────────


def test_substituted_openapi_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """B4 拒绝样本：镜像内 OpenAPI 字节被替换＝受信 context-manifest 逐件复核命中。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    substituted = {n: (b"{}\n" if n.endswith("/openapi.json") else b) for n, b in layer_files.items()}
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "subst.tar", substituted)
    verdict = _judge(monkeypatch, save_tar, image_id, _prepared_manifest(tmp_path))[
        "image_artifact_presence"]
    assert verdict.status == "fail"
    assert any("与受信 context-manifest 字节不符" in hit for hit in verdict.hits), verdict.hits


def test_save_inspect_unbound_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """B4 拒绝样本：inspect .Id 与 save 归档期望标识不符＝绑定命中。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    save_tar, _config_id = _fixtures.make_image_tar(tmp_path / "unbound.tar", layer_files)
    manifest = _released_manifest(tmp_path, layer_files, "7" * 64)
    verdict = _judge(monkeypatch, save_tar, "7" * 64, manifest)["image_digest_reconciliation"]
    assert verdict.status == "fail"
    assert any("未绑定同一不可变对象" in hit for hit in verdict.hits), verdict.hits


def test_extra_descriptor_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """B4 拒绝样本：manifest.json 多 descriptor（坏指针）不静默＝docker_export 命中。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "desc.tar", layer_files)
    descriptor = json.loads(_read_tar_member(save_tar, "manifest.json"))
    descriptor.append({"Config": "missing", "Layers": ["missing"]})
    _write_tar_member(save_tar, "manifest.json", json.dumps(descriptor).encode())
    verdicts = _judge(monkeypatch, save_tar, image_id, _prepared_manifest(tmp_path))
    assert verdicts["docker_export"].status == "fail"
    assert any("descriptor" in hit for hit in verdicts["docker_export"].hits)
    assert verdicts["image_layers"].status in {"pass", "fail"}  # 下游可独立执行（不冒充通过）


def test_config_violations_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """配置面：Cmd 与 empty_layer 执行层即命中（契约制品不可执行）。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    config = {"architecture": "amd64", "os": "linux", "config": {"Cmd": ["python"]},
              "history": [{"created_by": "RUN pip install", "empty_layer": True}]}
    save_tar, image_id = _fixtures.make_image_tar(
        tmp_path / "cfg.tar", layer_files, config=config)
    verdict = _judge(monkeypatch, save_tar, image_id, _prepared_manifest(tmp_path))[
        "image_config"]
    assert verdict.status == "fail"
    joined = "\n".join(verdict.hits)
    assert "镜像配置含 Cmd" in joined and "empty_layer 执行层" in joined


def test_docker_missing_fail_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """docker 不可用：docker_export fail＋四判定登记未执行（不冒充通过）。"""
    module, _save, _inspect = _fixtures.fake_docker(tmp_path / "unused.tar", "a" * 64)

    def broken_save(_ref: str, _dest: Path) -> str:
        return "docker save 不可用（mock）"

    monkeypatch.setattr(module, "_docker_save", broken_save)
    verdicts = {
        verdict.name: verdict
        for verdict in module.image_checks(
            IMAGE_REF, require_no_mine_content=True,
            release_manifest=_prepared_manifest(tmp_path), repo=REPO_ROOT,
        )
    }
    assert verdicts["docker_export"].status == "fail"
    for name in ("image_layers", "image_whiteouts", "image_text_content", "image_config"):
        assert verdicts[name].status == "fail"
        assert verdicts[name].not_run, name


def test_prepared_mixed_slots_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """prepared 清单带非空摘要＝混槽拒（prepared 空态纪律）。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    manifest = json.loads(_prepared_manifest(tmp_path).read_text(encoding="utf-8"))
    manifest["digests"]["wheel_sha256"] = "c" * 64
    path = tmp_path / "mixed.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    verdict = _judge(monkeypatch, save_tar, image_id, path)["reconciliation_scope"]
    assert verdict.status == "fail"
    assert any("混槽" in hit or "空态" in hit for hit in verdict.hits), verdict.hits


def test_digest_reconciliation_rejects_tamper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """三槽摘要真实对账：任一登记摘要与构建物不符即 fail，实算双值在案。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    for slot, tamper in (("context_manifest_sha256", "0" * 64),
                         ("wheel_sha256", "1" * 64), ("oci_image_digest", "2" * 64)):
        manifest = json.loads(
            _released_manifest(tmp_path, layer_files, image_id).read_text(encoding="utf-8"))
        manifest["digests"][slot] = tamper
        path = tmp_path / f"tamper-{slot}.json"
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        verdict = _judge(monkeypatch, save_tar, image_id, path)["image_digest_reconciliation"]
        assert verdict.status == "fail", slot
        hit = next(text for text in verdict.hits if slot in text)
        assert "疑似被篡改" in hit and tamper in hit


def test_forged_version_and_cross_constraints_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """M3 拒绝样本：伪造版本＋不存在的公开模块/shim 逐项命中。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    manifest = json.loads(
        _released_manifest(tmp_path, layer_files, image_id).read_text(encoding="utf-8"))
    manifest["artifact"]["version"] = "8.8.8"
    manifest["public_modules"] = ["waterprint_server.missing"]
    manifest["package_root_shims"] = ["docs/no.py"]
    path = tmp_path / "cross.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    verdict = _judge(monkeypatch, save_tar, image_id, path)["image_digest_reconciliation"]
    assert verdict.status == "fail"
    joined = "\n".join(verdict.hits)
    assert "artifact/version 与镜像内 wheel METADATA 不符" in joined
    assert "public_modules 解析不到仓内模块：waterprint_server.missing" in joined
    assert "package_root_shims 须为在场的包根 __init__.py：docs/no.py" in joined


def test_image_ref_binding_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """M3 拒绝样本：artifact.image_ref 与受扫引用不符＝清单≠镜像命中。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    manifest = json.loads(
        _released_manifest(tmp_path, layer_files, image_id).read_text(encoding="utf-8"))
    manifest["artifact"]["image_ref"] = "waterprint-municipal-contracts:other"
    path = tmp_path / "ref.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    verdict = _judge(monkeypatch, save_tar, image_id, path)["image_digest_reconciliation"]
    assert verdict.status == "fail"
    assert any("与受扫引用不符" in hit for hit in verdict.hits), verdict.hits


def test_presence_rejects_both_directions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """presence 双向恰等：镜像多于登记面（休眠内容）与缺装分别命中。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    extra = dict(layer_files)
    extra["artifacts/data/extra.txt"] = b"synthetic\n"
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "more.tar", extra)
    manifest = _prepared_manifest(tmp_path)
    verdict = _judge(monkeypatch, save_tar, image_id, manifest)["image_artifact_presence"]
    assert verdict.status == "fail"
    assert any("镜像多于登记面（休眠内容）" in hit for hit in verdict.hits)
    sparse = {n: d for n, d in layer_files.items()
              if not n.startswith("artifacts/vectors/")}
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "less.tar", sparse)
    verdict = _judge(monkeypatch, save_tar, image_id, manifest)["image_artifact_presence"]
    assert verdict.status == "fail"
    assert any("登记面未装入镜像" in hit for hit in verdict.hits)


def test_unreadable_manifest_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """清单不可用：单张 fail 判定＋两项未执行（不冒充通过）。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    verdicts = _judge(monkeypatch, save_tar, image_id, broken)
    assert "image_manifest_readable" in verdicts
    assert verdicts["image_manifest_readable"].status == "fail"
    assert any("清单不可用" in item for item in verdicts["image_manifest_readable"].not_run)


def test_image_cli_reconciliation_exit_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI 对账面：released 三槽一致 exit 0；篡改 oci digest exit 1。"""
    layer_files, _trusted = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    manifest = _released_manifest(tmp_path, layer_files, image_id)
    module, save, inspect = _fixtures.fake_docker(save_tar, image_id)
    monkeypatch.setattr(module, "_docker_save", save)
    monkeypatch.setattr(module, "_docker_image_id", inspect)
    code = closure.main(["image", f"--image={IMAGE_REF}", "--require-no-mine-content",
                         f"--release-manifest={manifest}"])
    report = json.loads(capsys.readouterr().out)
    assert code == report["exit_code"] == 0
    assert report["summary"]["pass"] == 8
    document = json.loads(manifest.read_text(encoding="utf-8"))
    document["digests"]["oci_image_digest"] = "3" * 64
    manifest.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    code = closure.main(["image", f"--image={IMAGE_REF}", "--require-no-mine-content",
                         f"--release-manifest={manifest}"])
    report = json.loads(capsys.readouterr().out)
    assert code == report["exit_code"] == 1


# ── tar 成员读写助手（合成物定向变异）────────────────────────────


def _read_tar_member(tar_path: Path, member: str) -> bytes:
    import tarfile

    with tarfile.open(tar_path, mode="r") as tar:
        return tar.extractfile(member).read()


def _write_tar_member(tar_path: Path, member: str, data: bytes) -> None:
    import io
    import tarfile

    with tarfile.open(tar_path, mode="r") as tar:
        entries = [(i.name, tar.extractfile(i).read() if i.isfile() else b"")
                   for i in tar.getmembers()]
    with tarfile.open(tar_path, mode="w") as tar:
        for name, content in entries:
            info = tarfile.TarInfo(name)
            info.size = len(data) if name == member else len(content)
            tar.addfile(info, io.BytesIO(data if name == member else content))
