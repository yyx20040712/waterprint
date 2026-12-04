"""架构门禁镜像：发布清单判定与严格上下文生成器（S5a 判定面端到端、拒绝矩阵、严格登记门）。

输入:  scripts/wp1_closure_release_manifest.py＋scripts/prepare_municipal_context.py
       ＋真实仓 deploy/municipal-release-manifest.json 与闭包引擎（只读）
       ＋tmp_path 下的清单副本与合成仓（变异只施加于副本）
输出:  断言结果（真实清单逐规则过、骨架/篡改摘要/清单外路径/重复输出拒绝、
       生成器正反面、--require-wp1-complete 严格门）；夹具绝不向仓内写文件
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5a，2026-12-04；registry-boundary §4、implementation-plan
#   §7.1～§7.2、§8 S5a 行；U-5）：发布清单（release_manifest_rules）与上下文
#   生成器（prepare_municipal_context）的 pytest 件（wp1/test-manifest.json
#   预登记件，executor=core uv）。判定面单源=wp1_closure_release_manifest
#   （source 门禁与生成器同一执法面），生成器只做编排——本件按该分层镜像：
#   ① 判定面逐规则（直接调用，tmp 清单副本变异）；
#   ② source 门禁 CLI 级 16 入口正形与清单反例（子进程，真实仓）；
#   ③ 生成器正反面（子进程；--out 纪律与拒绝面）；
#   ④ 严格登记门（check_structure --require-wp1-complete）。
#   红绿纪律：repo 态相关正向用例（真实清单 pass、生成器 exit 0）在清单
#   仍为骨架时保存失败输出（s5a/raw），填实后同配置保存通过输出；拒绝矩
#   阵用例自证负探针（变异副本必被拒）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.arch

sources = importlib.import_module("wp1_closure_sources")
release_manifest = importlib.import_module("wp1_closure_release_manifest")
REPO_ROOT = Path(__file__).resolve().parents[3]
MANIFEST_PATH = REPO_ROOT / "deploy" / "municipal-release-manifest.json"
OPENAPI = REPO_ROOT / "api-contracts" / "openapi.json"
VERSION = "municipal-structure-1.0"
ENTRIES_16 = (
    "waterprint.contracts.canonical_json",
    "waterprint.contracts.preimages_design",
    "waterprint.contracts.preimages_context",
    "waterprint.contracts.derived_preimages",
    "waterprint.contracts.run_fingerprint",
    "waterprint.contracts.request_fingerprint",
    "waterprint.contracts.idempotency_conditional_save",
    "waterprint.contracts.result_fingerprints",
    "waterprint.contracts.source_set",
    "waterprint.contracts.staleness",
    "waterprint.registry.municipal",
    "waterprint.registry.municipal_package",
    "waterprint.registry.municipal_design_revision",
    "waterprint.registry.quantity_policies",
    "waterprint_server.services.openapi_catalog",
    "waterprint_server.services.openapi_schema",
)
CLOSURE = sources.import_closure(ENTRIES_16)


def _stdlib_python() -> str:
    base = getattr(sys, "_base_executable", "")
    return base if base and Path(base).is_file() else sys.executable


def _run_script(script: str, argv: list[str]) -> subprocess.CompletedProcess[str]:
    """子进程隔离直跑 scripts/ 下脚本（真实仓 cwd；-I 隔离）。"""
    return subprocess.run(
        [_stdlib_python(), "-I", str(REPO_ROOT / "scripts" / script), *argv],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=REPO_ROOT, check=False,
    )


def _closure_args(manifest: str) -> list[str]:
    """§7.2 命令块 16 入口正形（--release-manifest 可指向仓外绝对路径）。"""
    return [
        "source", *("--entry=" + name for name in ENTRIES_16),
        f"--registry-version={VERSION}",
        "--openapi=api-contracts/openapi.json",
        "--data-root=data/municipal",
        f"--release-manifest={manifest}",
    ]


def _judge(manifest: Path, closure_files: tuple[str, ...] = CLOSURE.files):
    """判定面直调（repo=真实仓根）。"""
    return release_manifest.release_manifest_check(
        manifest, closure_files, registry_version=VERSION, repo=REPO_ROOT
    )


def _write_manifest(tmp_path: Path, document: object) -> Path:
    copy = tmp_path / "manifest-probe.json"
    copy.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return copy


def _repo_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _valid_manifest_copy(tmp_path: Path) -> Path:
    """真实清单的 tmp 副本（内容同仓内填实件）——--out 纪律用例与仓态解耦。"""
    copy = tmp_path / "manifest-copy.json"
    copy.write_bytes(MANIFEST_PATH.read_bytes())
    return copy


def _skeleton_manifest() -> dict:
    """S0 骨架态复刻（status=skeleton、各集合空、摘要槽空）。

    【S5b】inputs 槽集＝五槽（openapi/municipal_data/public_vectors＋
    build_config/oci_recipe 构建配方槽，见判定面规格头）。
    """
    return {
        "schema_version": 1, "status": "skeleton",
        "artifact": {"name": "waterprint-municipal-contracts", "kind": "oci-contract-artifact",
                     "registry_version": VERSION, "api_version": "2.0.0",
                     "version": "", "image_ref": ""},
        "entries": [], "allowlist": [], "public_modules": [], "package_root_shims": [],
        "inputs": {slot: {"path": "", "sha256": ""}
                   for slot in ("openapi", "municipal_data", "public_vectors",
                                "build_config", "oci_recipe")},
        "digests": {"context_manifest_sha256": "", "wheel_sha256": "", "oci_image_digest": ""},
    }


# ── ① 判定面逐规则 ────────────────────────────────────────────────


def test_real_manifest_passes_all_rules() -> None:
    """真实清单：逐规则 pass；entries≡闭包（55）；S5b 构建后 released 摘要实态。

    【过渡记录】S5a 期本例断言 prepared 空态（digests 全空串）；S5b 构建
    回填后过渡为 released 断言（三槽 64hex＋version/image_ref 非空——回填
    值与构建物对账归 wheel/image 判定面，见 test_municipal_closure_wheel/
    _image.py；红绿证据 s5b/raw/15）。
    """
    verdict = _judge(MANIFEST_PATH)
    assert verdict.status == "pass", (verdict.detail, verdict.hits)
    assert verdict.hits == ()
    manifest = _repo_manifest()
    assert sorted(manifest["entries"]) == manifest["entries"] == list(CLOSURE.files)
    assert len(manifest["entries"]) == 55
    assert manifest["status"] == "released"
    for slot in ("context_manifest_sha256", "wheel_sha256", "oci_image_digest"):
        digest = manifest["digests"][slot]
        assert len(digest) == 64 and digest == digest.lower() and all(
            c in "0123456789abcdef" for c in digest
        ), digest
    assert manifest["artifact"]["version"] != "" and manifest["artifact"]["image_ref"] != ""


def test_skeleton_manifest_is_rejected(tmp_path: Path) -> None:
    """骨架清单（S0 过渡态）：判定 fail——状态与空集两向命中，绝不冒充通过。"""
    verdict = _judge(_write_manifest(tmp_path, _skeleton_manifest()))
    assert verdict.status == "fail"
    joined = "\n".join(verdict.hits)
    assert "骨架清单被拒" in joined
    assert "entries 须为非空数组" in joined and "allowlist 须为非空数组" in joined
    assert "public_modules 须为非空数组" in joined


def test_entries_must_equal_closure_both_directions(tmp_path: Path) -> None:
    """entries≡闭包双向恰等：清单外休眠内容与闭包文件未登记分别命中。"""
    document = _repo_manifest()
    document["entries"].append("core/waterprint/units_lib/__init__.py")
    hits = _judge(_write_manifest(tmp_path, document)).hits
    assert any("entries 多于闭包（清单外休眠内容）" in hit for hit in hits), hits
    document = _repo_manifest()
    document["entries"] = [p for p in document["entries"] if not p.endswith("staleness.py")]
    hits = _judge(_write_manifest(tmp_path, document)).hits
    assert any("闭包文件未登记于 entries" in hit and "staleness.py" in hit for hit in hits)


def test_entry_outside_allowlist_is_rejected(tmp_path: Path) -> None:
    """正允许清单禁令：entries/inputs 落在 allowlist 之外的路径即命中。"""
    document = _repo_manifest()
    document["inputs"]["openapi"]["path"] = "docs/status.md"
    hits = _judge(_write_manifest(tmp_path, document)).hits
    assert any("allowlist 清单外路径：docs/status.md" in hit for hit in hits), hits


@pytest.mark.parametrize(
    ("value", "fragment"),
    [
        ("/etc/passwd", "绝对路径"),
        ("core/../deploy/x.json", "含 .."),
        ("core\\x.py", "含反斜杠"),
        ("", "须为非空字符串"),
    ],
    ids=["absolute", "dotdot", "backslash", "empty"],
)
def test_entry_path_violations_rejected(tmp_path: Path, value: str, fragment: str) -> None:
    """entries 路径纪律：绝对路径/..、反斜杠/空串逐形态拒绝。"""
    document = _repo_manifest()
    document["entries"].append(value)
    hits = _judge(_write_manifest(tmp_path, document)).hits
    assert any(f"entries 路径违规（{fragment}）" in hit for hit in hits), hits


def test_symlink_escape_entry_rejected(tmp_path: Path) -> None:
    """符号链接逃逸：仓外目标的链接文件不得借 entries 入上下文（合成仓直调）。"""
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    fake_repo = tmp_path / "repo"
    fake_repo.mkdir()
    (fake_repo / "link.json").symlink_to(outside)
    document = _skeleton_manifest() | {
        "entries": ["link.json"], "allowlist": ["link.json"],
        "public_modules": ["waterprint.contracts.canonical_json"],
        "package_root_shims": ["link.json"],
        "inputs": {slot: {"path": "link.json", "sha256": "0" * 64}
                   for slot in ("openapi", "municipal_data", "public_vectors")},
    }
    verdict = release_manifest.release_manifest_check(
        _write_manifest(fake_repo, document), ("link.json",),
        registry_version=VERSION, repo=fake_repo,
    )
    assert verdict.status == "fail"
    assert any("符号链接逃逸出仓根" in hit for hit in verdict.hits), verdict.hits


@pytest.mark.parametrize(
    ("slot", "tamper"),
    [("openapi", "0" * 64), ("municipal_data", "a" * 64), ("public_vectors", "b" * 64),
     ("build_config", "c" * 64), ("oci_recipe", "d" * 64)],
    ids=["openapi", "municipal_data", "public_vectors", "build_config", "oci_recipe"],
)
def test_tampered_input_digest_rejected(tmp_path: Path, slot: str, tamper: str) -> None:
    """输入摘要篡改：五槽任一 sha256 与实算不符即拒（登记≠实算双值在案）。"""
    document = _repo_manifest()
    document["inputs"][slot]["sha256"] = tamper
    hits = _judge(_write_manifest(tmp_path, document)).hits
    assert any(f"inputs/{slot} 摘要不符（疑似被篡改）" in hit for hit in hits), hits
    assert any("实算=" in hit for hit in hits)


def test_duplicate_entries_rejected(tmp_path: Path) -> None:
    """重复输出禁令：entries 重复路径即拒（升序无重复）。"""
    document = _repo_manifest()
    document["entries"].append(document["entries"][0])
    hits = _judge(_write_manifest(tmp_path, document)).hits
    assert any("entries 须升序且无重复（重复输出禁令）" in hit for hit in hits), hits


def test_non_object_entry_rejected(tmp_path: Path) -> None:
    """非对象/非字符串条目：entries 混入数字即拒。"""
    document = _repo_manifest()
    document["entries"].append(42)
    hits = _judge(_write_manifest(tmp_path, document)).hits
    assert any("entries 条目须为字符串路径" in hit for hit in hits), hits


def test_fabricated_digest_slot_rejected(tmp_path: Path) -> None:
    """摘要槽空态：prepared 态任一摘要槽非空=虚构摘要，拒。

    【S5b】仓内清单已 released——prepared 空态口径以合成副本复刻（构建前
    的合法空态仍是判定面规则；released 态摘要值与构建物的对账归 wheel/
    image 判定面）。
    """
    document = _repo_manifest() | {
        "status": "prepared",
        "digests": dict.fromkeys(
            ("context_manifest_sha256", "wheel_sha256", "oci_image_digest"), ""
        ),
        "artifact": _repo_manifest()["artifact"] | {"version": "", "image_ref": ""},
    }
    document["digests"]["wheel_sha256"] = "c" * 64
    hits = _judge(_write_manifest(tmp_path, document)).hits
    assert any("digests/wheel_sha256 构建前须为空串（不得虚构摘要）" in hit for hit in hits)


def test_released_status_requires_real_digests(tmp_path: Path) -> None:
    """released 态口径：摘要槽须 64 位十六进制、version/image_ref 须非空（S5b 后生效）。

    【S5b】红面以合成空摘要副本复刻（仓内清单已回填真实摘要，直接取仓态
    不再产生红面）；绿面沿用合成 64hex。
    """
    document = _repo_manifest() | {
        "status": "released",
        "digests": dict.fromkeys(
            ("context_manifest_sha256", "wheel_sha256", "oci_image_digest"), ""
        ),
        "artifact": _repo_manifest()["artifact"] | {"version": "", "image_ref": ""},
    }
    hits = _judge(_write_manifest(tmp_path, document)).hits
    assert any("构建后须为 64 位小写十六进制" in hit for hit in hits), hits
    assert any("artifact/version 构建后须为非空字符串" in hit for hit in hits)
    document["digests"] = dict.fromkeys(
        ("context_manifest_sha256", "wheel_sha256", "oci_image_digest"), "d" * 64
    )
    document["artifact"] = document["artifact"] | {"version": "1.0.0-wp1", "image_ref": "registry/waterprint-municipal-contracts@sha256:" + "d" * 64}
    assert _judge(_write_manifest(tmp_path, document)).status == "pass"


def test_public_modules_and_shims_must_resolve_into_entries(tmp_path: Path) -> None:
    """公开模块须解析∈entries；shim 须∈entries 且为包根 __init__。"""
    document = _repo_manifest()
    document["public_modules"].append("waterprint.nope")
    document["package_root_shims"].extend([
        "core/tests/arch/test_municipal_release_context.py",  # 不在 entries
        "core/waterprint/contracts/canonical_json.py",  # 在 entries 但非包根 __init__
    ])
    hits = _judge(_write_manifest(tmp_path, document)).hits
    assert any("public_modules 解析不到仓内模块：waterprint.nope" in hit for hit in hits), hits
    assert any("package_root_shims 不在 entries" in hit for hit in hits)
    assert any("package_root_shims 须为包根 __init__.py" in hit for hit in hits)


# ── ② source 门禁 CLI 级（真实仓，§7.2 正形与清单反例） ────────────


def test_source_gate_full_16_entries_exit_zero() -> None:
    """真实仓 §7.2 完整 16 入口命令：exit 0、全判定 pass、not_run 空。"""
    result = _run_script("check_municipal_closure.py", _closure_args(str(MANIFEST_PATH)))
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr
    report = json.loads(result.stdout)
    assert report["status"] == "pass" and report["not_run"] == []
    assert report["summary"] == {"fail": 0, "not_implemented": 0, "pass": 11}


@pytest.mark.parametrize(
    ("mutate", "fragments"),
    [
        pytest.param(
            lambda d: d.update(status="skeleton", entries=[]),
            ("骨架清单被拒",), id="skeleton",
        ),
        pytest.param(
            lambda d: d["inputs"]["openapi"].update(sha256="0" * 64),
            ("inputs/openapi 摘要不符（疑似被篡改）",), id="tampered-sha",
        ),
        pytest.param(
            lambda d: d["entries"].append("webapp/src/probe.ts"),
            ("entries 多于闭包（清单外休眠内容）：webapp/src/probe.ts", "allowlist 清单外路径"), id="outside-entry",
        ),
    ],
)
def test_source_gate_rejects_bad_manifests(tmp_path: Path, mutate, fragments) -> None:
    """经 CLI：骨架/篡改摘要/清单外条目均被拒且诊断可读（fail 优先于 exit 2）。"""
    document = _repo_manifest()
    mutate(document)
    probe = _write_manifest(tmp_path, document)
    result = _run_script("check_municipal_closure.py", _closure_args(str(probe)))
    assert result.returncode == 1, result.stdout[-2000:]
    report = json.loads(result.stdout)
    check = next(c for c in report["checks"] if c["name"] == "release_manifest_rules")
    assert check["status"] == "fail"
    joined = "\n".join(check["hits"])
    assert all(fragment in joined for fragment in fragments), check["hits"]


# ── ③ 生成器正反面 ────────────────────────────────────────────────


def _generate(manifest: str | Path, out: Path) -> subprocess.CompletedProcess[str]:
    return _run_script(
        "prepare_municipal_context.py", ["--manifest", str(manifest), "--out", str(out)]
    )


def test_generator_builds_context_from_real_manifest(tmp_path: Path) -> None:
    """真实清单 → 空新 --out：entries＋inputs（含构建配方槽）全量复制、逐文件 SHA-256、exit 0。"""
    out = tmp_path / "municipal"
    result = _generate(MANIFEST_PATH, out)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr
    summary = json.loads(result.stdout)
    assert summary["status"] == "ok" and summary["shims"] == 5
    context = json.loads((out / "context-manifest.json").read_text(encoding="utf-8"))
    manifest = _repo_manifest()
    copied = {item["path"]: item["sha256"] for item in context["files"]}
    expected = set(manifest["entries"]) | {
        "api-contracts/openapi.json",
        "core/pyproject.toml",
        "deploy/Dockerfile.municipal-contracts",
        *(p.relative_to(REPO_ROOT).as_posix()
          for p in (REPO_ROOT / "data/municipal").rglob("*") if p.is_file()),
        *(p.relative_to(REPO_ROOT).as_posix()
          for p in (REPO_ROOT / "core/tests/contracts/vectors").rglob("*") if p.is_file()),
    }
    assert set(copied) == expected
    assert context["status"] == manifest["status"]  # 镜像清单状态（prepared→released 随源）
    assert summary["files"] == len(copied)
    for rel in ("core/waterprint/contracts/canonical_json.py", "api-contracts/openapi.json",
                "data/municipal/manifest.json", "server/waterprint_server/__init__.py",
                "core/pyproject.toml", "deploy/Dockerfile.municipal-contracts"):
        actual = hashlib.sha256((REPO_ROOT / rel).read_bytes()).hexdigest()
        assert copied[rel] == hashlib.sha256((out / rel).read_bytes()).hexdigest() == actual
    assert (out / "core/waterprint/__init__.py").read_bytes() == (
        REPO_ROOT / "core/waterprint/__init__.py").read_bytes()  # 包根 shim 字节不变


def test_generator_refuses_skeleton_and_tampered_manifests(tmp_path: Path) -> None:
    """生成器拒绝面：骨架清单与被篡改摘要均拒、诊断可读、不写 --out。"""
    document = _skeleton_manifest()
    out = tmp_path / "municipal"
    result = _generate(_write_manifest(tmp_path, document), out)
    assert result.returncode == 1 and not out.exists()
    assert json.loads(result.stdout)["status"] == "refused"
    document = _repo_manifest()
    document["inputs"]["municipal_data"]["sha256"] = "1" * 64
    result = _generate(_write_manifest(tmp_path, document), out)
    assert result.returncode == 1 and not out.exists()
    assert any("疑似被篡改" in hit for hit in json.loads(result.stdout)["hits"])


def test_generator_refuses_nonempty_out(tmp_path: Path) -> None:
    """--out 已存在且非空：不复用、不删除、不覆盖（本次构建专属）。"""
    out = tmp_path / "municipal"
    out.mkdir()
    (out / "keep.txt").write_text("keep", encoding="utf-8")
    result = _generate(_valid_manifest_copy(tmp_path), out)
    assert result.returncode == 1
    assert "不复用" in json.loads(result.stdout)["reason"]
    assert (out / "keep.txt").read_text(encoding="utf-8") == "keep"  # 未被覆盖


def test_generator_refuses_out_inside_repo(tmp_path: Path) -> None:
    """--out 落在主仓内：拒绝（不写主仓源码）；夹具兜底清理防实现回归污染。"""
    out = REPO_ROOT / ".wp1-s5a-context-probe"
    try:
        result = _generate(_valid_manifest_copy(tmp_path), out)
        assert result.returncode == 1
        assert "不得落在主仓内" in json.loads(result.stdout)["reason"]
    finally:
        shutil.rmtree(out, ignore_errors=True)


def test_generator_refuses_unregistered_path_via_rules(tmp_path: Path) -> None:
    """未登记路径禁令：entries 混入清单外路径（判定的 entries≡闭包双向恰等）即拒。"""
    document = _repo_manifest()
    document["entries"].append("scripts/wp1_closure_release_manifest.py")
    out = tmp_path / "municipal"
    result = _generate(_write_manifest(tmp_path, document), out)
    assert result.returncode == 1 and not out.exists()
    assert any("清单外休眠内容" in hit for hit in json.loads(result.stdout)["hits"])


# ── ④ 严格登记门 ──────────────────────────────────────────────────


def test_strict_registration_gate_complete() -> None:
    """--require-wp1-complete 批末口径：预登记文件全部已创建、无 [PENDING]、exit 0。"""
    result = _run_script("check_structure.py", ["--require-wp1-complete"])
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr
    assert "[PENDING]" not in result.stdout
    drift = _run_script("gen_contract_lines.py", ["--check-wp1"])
    assert drift.returncode == 0, drift.stdout[-2000:]


# ── ⑤ S5ab 整改：冻结面恰等（B1）、path-first 固定字节向量（M2）、
#    install_verify_tests 权威集（M5）────────────────────────────────


def test_reduced_attestation_rejected(tmp_path: Path) -> None:
    """B1 拒绝样本：削减公开模块＋重复 shim 的清单，source 与生成器两端同拒。"""
    document = _repo_manifest()
    document["public_modules"] = [document["public_modules"][0]]
    document["package_root_shims"] = [document["package_root_shims"][0]] * 5
    probe = _write_manifest(tmp_path, document)
    verdict = _judge(probe)
    assert verdict.status == "fail"
    joined = "\n".join(verdict.hits)
    assert "public_modules 须恰等 §7.2 十六入口冻结面" in joined
    assert "package_root_shims 须恰等五包根冻结面" in joined
    out = tmp_path / "reduced-context"
    result = _generate(probe, out)
    assert result.returncode == 1 and not out.exists()
    assert "发布清单判定不过" in json.loads(result.stdout)["reason"]


def test_truncated_closure_rejected_end_to_end(tmp_path: Path) -> None:
    """B1 拒绝样本：闭包削减至单片（entries/公开模块/shim 同步削减）生成器拒。

    审核实证：entries≡closure 双向恰等对「同缩」清单恒真——生成器侧绕过
    验收输入面。现判定面的公开模块/shim 冻结面恰等使削减清单在判定即拒。
    """
    document = _repo_manifest()
    document.update(
        public_modules=["waterprint.contracts.canonical_json"],
        package_root_shims=["core/waterprint/__init__.py",
                            "core/waterprint/contracts/__init__.py"],
        entries=sorted(["core/waterprint/__init__.py",
                        "core/waterprint/contracts/__init__.py",
                        "core/waterprint/contracts/canonical_json.py"]),
    )
    probe = _write_manifest(tmp_path, document)
    out = tmp_path / "truncated-context"
    result = _generate(probe, out)
    assert result.returncode == 1 and not out.exists()
    assert any("十六入口冻结面" in hit for hit in json.loads(result.stdout)["hits"])


def test_swapped_openapi_slot_rejected(tmp_path: Path) -> None:
    """B1 拒绝样本：openapi 槽被换成 build_config 值（path/sha 均真实自洽），两端同拒。"""
    document = _repo_manifest()
    document["inputs"]["openapi"] = dict(document["inputs"]["build_config"])
    probe = _write_manifest(tmp_path, document)
    verdict = _judge(probe)
    assert verdict.status == "fail"
    assert any(
        "inputs/openapi 路径须恰为 'api-contracts/openapi.json'" in hit for hit in verdict.hits
    ), verdict.hits
    out = tmp_path / "swapped-context"
    result = _generate(probe, out)
    assert result.returncode == 1 and not out.exists()


def _independent_dir_digest(root: Path) -> str:
    """独立实现（非产品摘要助手）：路径升序逐行 `路径  sha256\\n` 拼接后 SHA-256。"""
    import hashlib
    rows = ""
    for node in sorted(p for p in root.rglob("*") if p.is_file()):
        digest = hashlib.sha256(node.read_bytes()).hexdigest()
        rows += f"{node.relative_to(root).as_posix()}  {digest}\n"
    return hashlib.sha256(rows.encode("utf-8")).hexdigest()


def test_path_first_dir_digest_fixed_byte_vector(tmp_path: Path) -> None:
    """M2 固定字节向量：path-first 目录摘要算法（C-16#3 勘误后唯一格式）。

    期望值由本测试内独立实现算出并与硬编码字面量比对（不用产品摘要助手
    生成期望）；再对真实清单登记的两个目录输入独立复算对账。
    """
    root = tmp_path / "vec"
    (root / "b").mkdir(parents=True)
    contents = {"a.txt": b"alpha\n", "b/beta.json": b'{"beta": 1}\n', "b/gamma.txt": b"g\n"}
    for rel, data in contents.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    expected_lines = "".join(
        f"{rel}  {hashlib.sha256(data).hexdigest()}\n" for rel, data in sorted(contents.items())
    )
    expected = hashlib.sha256(expected_lines.encode("utf-8")).hexdigest()
    assert expected == "01ab476db6a592a4e98d9924968abb19c51d2487fc8fd51c93713f43cef59eab"
    assert _independent_dir_digest(root) == expected
    assert release_manifest._dir_digest(root) == (expected, "")  # 产品实现↔独立实现同值
    manifest = _repo_manifest()
    for slot in ("municipal_data", "public_vectors"):
        root_dir = REPO_ROOT / manifest["inputs"][slot]["path"]
        assert _independent_dir_digest(root_dir) == manifest["inputs"][slot]["sha256"], slot


def test_install_verify_tests_authority_set(tmp_path: Path) -> None:
    """M5 权威集：install_verify_tests 须存在、非空、core/tests/**.py、升序无重复。

    拒绝样本：缺键/空表/越面路径/不存在的文件/重复。真实清单含 EV-CM-N1-01
    与 CS-E2E-01 的 core 可执行件（CS-E2E-01 完整链按 WP2 归属，注记见清单）。
    """
    manifest = _repo_manifest()
    verify = manifest["install_verify_tests"]
    assert verify and verify == sorted(set(verify))
    assert all(p.startswith("core/tests/") and p.endswith(".py") for p in verify)
    assert "core/tests/contracts/test_condition_mapping_n_minus_one.py" in verify
    assert "core/tests/contracts/test_conditional_save_version_head.py" in verify
    for fragment, mutate in (
        ("install_verify_tests 须为非空数组", lambda d: d.update(install_verify_tests=[])),
        ("路径违规", lambda d: d.update(install_verify_tests=["/etc/passwd"])),
        ("须为 core/tests/**.py", lambda d: d.update(
            install_verify_tests=["scripts/check_ruff.py"])),
        ("文件不在场", lambda d: d.update(
            install_verify_tests=["core/tests/contracts/test_ghost.py"])),
        ("install_verify_tests 须升序且无重复", lambda d: d.update(
            install_verify_tests=[verify[0], verify[0]])),
    ):
        document = _repo_manifest() | {"install_verify_tests": _repo_manifest()["install_verify_tests"]}
        mutate(document)
        hits = _judge(_write_manifest(tmp_path, document)).hits
        assert any(fragment in hit for hit in hits), (fragment, hits)
