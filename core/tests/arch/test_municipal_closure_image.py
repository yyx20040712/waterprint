"""架构门禁镜像：image 子命令判定链（docker save 分层、whiteout、文本令牌、配置面、清单对账）。

输入:  scripts/wp1_closure_image.py＋check_municipal_closure.py 入口＋fixtures 合成
       docker-archive save tar 与清单副本（docker 替身——判定链测试不依赖 daemon）
输出:  断言结果（正形全 pass、白出/令牌/顶层/配置/对账拒绝矩阵、docker 缺失
       fail-closed、CLI 退出码）；夹具绝不向仓内写文件、不启动容器、不推送
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5b，2026-12-04；implementation-plan §7.2、§7.4、§8 S5b 行；
#   红绿纪律）：S0 骨架态 image 子命令只登记 not_implemented；S5b 实装后的
#   判定链镜像件。docker save/inspect 以 fixtures.fake_docker 替身注入（合
#   成 docker-archive 兼容面 tar），判定逻辑与真实导出同一执行面；真实
#   daemon 上的构建与扫描证据归 S5b evidence（raw 日志）。
#   ① 正形：登记面布局层＋配置面＋导出面全 pass（CLI exit 0）。
#   ② 拒绝矩阵：whiteout 白出、层成员令牌（名/文本）、顶层冻结面外条目、
#     Cmd/Entrypoint、empty_layer 执行层——逐面命中。
#   ③ 清单对账（--release-manifest）：登记面 presence 双向恰等（层并集↔
#     映射期望，目录输入自真实仓枚举）；三槽摘要 released 态真实对账
#     （镜像内 context-manifest/wheel 字节＋inspect .Id；篡改任一必 fail，
#     登记≠实算双值在案）；prepared 拒；清单不可用 fail-closed。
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
    manifest: Path | None = None,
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


def _artifact_layer_files(tmp_path: Path) -> dict[str, bytes]:
    """登记面布局层（COPY 目标挂 /artifacts；目录输入自真实仓枚举——presence 判定同一枚举口径）。"""
    files: dict[str, bytes] = {
        "artifacts/openapi/openapi.json": (REPO_ROOT / "api-contracts/openapi.json").read_bytes(),
        IMAGE_CONTEXT_MEMBER: b'{"schema_version": 1, "files": []}\n',
    }
    for slot, prefix in (
        ("data/municipal", "artifacts/data/municipal/"),
        ("core/tests/contracts/vectors", "artifacts/vectors/"),
    ):
        for node in sorted((REPO_ROOT / slot).rglob("*")):
            if node.is_file():
                files[f"{prefix}{node.relative_to(REPO_ROOT / slot).as_posix()}"] = node.read_bytes()
    wheel = _fixtures.make_wheel(tmp_path / _fixtures.WHEEL_FILENAME)
    files[IMAGE_WHEEL_MEMBER] = wheel.read_bytes()
    return files


def _released_manifest(tmp_path: Path, layer_files: dict[str, bytes], image_id: str) -> Path:
    """released 清单：三槽摘要＝合成物真实摘要（presence 目录输入同真实仓）。"""
    document = {
        "schema_version": 1, "status": "released",
        "digests": {
            "context_manifest_sha256": hashlib.sha256(layer_files[IMAGE_CONTEXT_MEMBER]).hexdigest(),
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
    }
    path = tmp_path / "manifest-probe.json"
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


# ── ① 正形 ────────────────────────────────────────────────────────


def test_good_image_passes_all_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """登记面布局 save tar：六判定全 pass（导出/分层/白出/文本/配置）。"""
    layer_files = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    verdicts = _judge(monkeypatch, save_tar, image_id)
    assert set(verdicts) == _BASE_CHECKS
    assert {name for name, verdict in verdicts.items() if verdict.status != "pass"} == set()
    assert verdicts["image_layers"].hits == ()
    assert any(IMAGE_WHEEL_MEMBER in item
               for item in verdicts["image_text_content"].excluded)  # wheel 二进制如实披露


def test_image_cli_exit_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI 正形（§7.2 命令形状，无清单参数）：exit 0、检查集恰六。"""
    layer_files = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    module, save, inspect = _fixtures.fake_docker(save_tar, image_id)
    monkeypatch.setattr(module, "_docker_save", save)
    monkeypatch.setattr(module, "_docker_image_id", inspect)
    code = closure.main(["image", f"--image={IMAGE_REF}", "--require-no-mine-content"])
    report = json.loads(capsys.readouterr().out)
    assert set(_fixtures.checks(report)) == _BASE_CHECKS
    assert (report["status"], report["exit_code"], code) == ("pass", 0, 0)


# ── ② 拒绝矩阵 ────────────────────────────────────────────────────


def test_whiteout_member_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """whiteout 白出零容忍：.wh. 成员命中（配方无删除语义）。"""
    layer_files = _artifact_layer_files(tmp_path)
    extra = dict(layer_files)
    extra["dist/.wh.stolen.json"] = b""
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "white.tar", extra)
    verdict = _judge(monkeypatch, save_tar, image_id)["image_whiteouts"]
    assert verdict.status == "fail"
    assert any(".wh." in hit for hit in verdict.hits)


@pytest.mark.parametrize(
    ("mutate", "check", "fragment"),
    [
        pytest.param({"data/municipal/manifest.json": b'{"k": "mine_water"}\n'},
                     "image_text_content", "文本扫描命中禁入令牌", id="text-token"),
        pytest.param({"waterprint/contracts/mine_water.py": b"\n"},
                     "image_layers", "成员名含禁入令牌", id="name-token"),
        pytest.param({"webapp/src/app.js": b"fetch(1)\n"},
                     "image_layers", "顶层含冻结面之外条目", id="unknown-top-level"),
    ],
)
def test_layer_violations_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutate: dict, check: str, fragment: str
) -> None:
    """层成员面：文本令牌/成员名令牌/顶层冻结面外条目逐面命中。"""
    layer_files = _artifact_layer_files(tmp_path) | mutate
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "bad.tar", layer_files)
    verdict = _judge(monkeypatch, save_tar, image_id)[check]
    assert verdict.status == "fail"
    assert any(fragment in hit for hit in verdict.hits), verdict.hits


@pytest.mark.parametrize(
    ("config", "fragment"),
    [
        pytest.param({"architecture": "amd64", "os": "linux",
                      "config": {"Cmd": ["python", "-m"]}, "history": []},
                     "镜像配置含 Cmd", id="cmd-set"),
        pytest.param({"architecture": "amd64", "os": "linux", "config": {},
                      "history": [{"created_by": "RUN pip install", "empty_layer": True}]},
                     "empty_layer 执行层", id="run-layer"),
    ],
)
def test_config_violations_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: dict, fragment: str
) -> None:
    """配置面：Cmd/Entrypoint 与 empty_layer 执行层即命中（契约制品不可执行）。"""
    layer_files = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "cfg.tar", layer_files, config=config)
    verdict = _judge(monkeypatch, save_tar, image_id)["image_config"]
    assert verdict.status == "fail"
    assert any(fragment in hit for hit in verdict.hits), verdict.hits


def test_docker_missing_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """docker 不可用：docker_export fail＋四判定登记未执行（不冒充通过）。"""
    module, _save, _inspect = _fixtures.fake_docker(tmp_path / "unused.tar", "a" * 64)

    def broken_save(_ref: str, _dest: Path) -> str:
        return "docker save 不可用（mock）"

    monkeypatch.setattr(module, "_docker_save", broken_save)
    verdicts = {
        verdict.name: verdict
        for verdict in module.image_checks(
            IMAGE_REF, require_no_mine_content=True, release_manifest=None, repo=REPO_ROOT
        )
    }
    assert verdicts["docker_export"].status == "fail"
    for name in ("image_layers", "image_whiteouts", "image_text_content", "image_config"):
        assert verdicts[name].status == "fail"
        assert verdicts[name].not_run, name


# ── ③ 发布清单对账（--release-manifest）──────────────────────────


def test_manifest_reconciliation_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """released 清单＋真实摘要：presence 与三槽 reconciliation 全 pass。"""
    layer_files = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    manifest = _released_manifest(tmp_path, layer_files, image_id)
    verdicts = _judge(monkeypatch, save_tar, image_id, manifest)
    assert verdicts["image_artifact_presence"].status == "pass"
    assert verdicts["image_digest_reconciliation"].status == "pass"


@pytest.mark.parametrize(
    ("slot", "tamper"),
    [
        pytest.param("context_manifest_sha256", "0" * 64, id="context-manifest-tamper"),
        pytest.param("wheel_sha256", "1" * 64, id="wheel-tamper"),
        pytest.param("oci_image_digest", "2" * 64, id="image-id-tamper"),
    ],
)
def test_digest_reconciliation_rejects_tamper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, slot: str, tamper: str
) -> None:
    """三槽摘要真实对账：任一登记摘要与构建物不符即 fail，实算双值在案。"""
    layer_files = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    manifest = _released_manifest(tmp_path, layer_files, image_id)
    document = json.loads(manifest.read_text(encoding="utf-8"))
    document["digests"][slot] = tamper
    manifest.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    verdict = _judge(monkeypatch, save_tar, image_id, manifest)["image_digest_reconciliation"]
    assert verdict.status == "fail"
    hit = next(text for text in verdict.hits if slot in text)
    assert "疑似被篡改" in hit and tamper in hit


def test_presence_rejects_both_directions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """presence 双向恰等：镜像多于登记面（休眠内容）与缺装分别命中。"""
    layer_files = _artifact_layer_files(tmp_path)
    extra = dict(layer_files)
    extra["dist/extra.bin"] = b"\x00"
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "more.tar", extra)
    manifest = _released_manifest(tmp_path, layer_files, image_id)
    verdict = _judge(monkeypatch, save_tar, image_id, manifest)["image_artifact_presence"]
    assert verdict.status == "fail"
    assert any("镜像多于登记面（休眠内容）" in hit for hit in verdict.hits)
    sparse = {name: data for name, data in layer_files.items()
              if not name.startswith("artifacts/vectors/")}
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "less.tar", sparse)
    verdict = _judge(monkeypatch, save_tar, image_id, manifest)["image_artifact_presence"]
    assert verdict.status == "fail"
    assert any("登记面未装入镜像" in hit for hit in verdict.hits)


def test_prepared_manifest_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """prepared 态无登记基准：对账拒绝（不虚构、不冒充）。"""
    layer_files = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    manifest = _released_manifest(tmp_path, layer_files, image_id)
    document = json.loads(manifest.read_text(encoding="utf-8"))
    document["status"] = "prepared"
    manifest.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    verdict = _judge(monkeypatch, save_tar, image_id, manifest)["image_digest_reconciliation"]
    assert verdict.status == "fail"
    assert any("摘要对账须 released 态" in hit for hit in verdict.hits)


def test_unreadable_manifest_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """清单不可用：单张 fail 判定＋两项未执行（不冒充通过）。"""
    layer_files = _artifact_layer_files(tmp_path)
    save_tar, image_id = _fixtures.make_image_tar(tmp_path / "good.tar", layer_files)
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    verdicts = _judge(monkeypatch, save_tar, image_id, broken)
    assert set(verdicts) == {*_BASE_CHECKS, "image_manifest_readable"}
    assert verdicts["image_manifest_readable"].status == "fail"
    assert any("清单不可用" in item for item in verdicts["image_manifest_readable"].not_run)


def test_image_cli_reconciliation_exit_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI 对账面：released 三槽一致 exit 0；篡改 oci digest exit 1。"""
    layer_files = _artifact_layer_files(tmp_path)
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
