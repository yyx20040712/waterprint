"""架构门禁镜像：发布清单冻结面恰等（B1）、path-first 固定字节向量（M2）、install_verify_tests 权威集（M5）。

输入:  scripts/wp1_closure_release_manifest.py＋真实仓 deploy/municipal-release-manifest.json（只读）
       ＋tmp_path 清单副本（变异只施加于副本）
输出:  断言结果（削减/换槽清单两端同拒、闭包削减端到端拒、摘要算法固定字节向量、
       权威集形状拒绝矩阵）；夹具绝不向仓内写文件
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5ab 整改 2026-12-04；B1/M2/M5，主控裁定）：自
# test_municipal_release_context.py 按整改主题拆出（该件触 500 行预算）。
# 拒绝样本常驻：审核 B1 的生成器侧绕行（削减/换槽清单）、M2 的目录摘要
# 格式歧义（path-first 勘误后固定字节向量，独立实现非产品助手）、M5 的
# install_verify_tests 权威集形状。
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


def _load_fixtures() -> ModuleType:
    """共用助手单一来源装载（importlib 路径加载——condition_mapping_facts.py 先例同款）。"""
    path = Path(__file__).resolve().parent / "municipal_closure_fixtures.py"
    spec = importlib.util.spec_from_file_location("municipal_closure_fixtures", path)
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_fixtures = _load_fixtures()
release_manifest = importlib.import_module("wp1_closure_release_manifest")
REPO_ROOT = Path(__file__).resolve().parents[3]
MANIFEST_PATH = REPO_ROOT / "deploy" / "municipal-release-manifest.json"
VERSION = "municipal-structure-1.0"


def _repo_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _write_manifest(tmp_path: Path, document: object) -> Path:
    copy_path = tmp_path / "manifest-probe.json"
    copy_path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return copy_path


def _judge(manifest: Path) -> object:
    """判定面直调（repo=真实仓根）。"""
    return release_manifest.release_manifest_check(
        manifest, tuple(sorted(set(_repo_manifest()["entries"]))),
        registry_version=VERSION, repo=REPO_ROOT,
    )


def _generate(manifest: str | Path, out: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(REPO_ROOT / "scripts" / "prepare_municipal_context.py"),
         "--manifest", str(manifest), "--out", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=REPO_ROOT, check=False,
    )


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
    assert release_manifest.dir_digest(root) == (expected, "")  # 产品实现↔独立实现同值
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


# ── ⑥ S5ab 整改 M1：--out 纪律（悬空链接拒、既存空目录支持）──────────


def _prepared_copy(tmp_path: Path) -> Path:
    """真实清单的 prepared 态副本（构建前合法空态——生成器可用面）。"""
    document = _repo_manifest() | {
        "status": "prepared",
        "digests": dict.fromkeys(
            ("context_manifest_sha256", "wheel_sha256", "oci_image_digest"), ""
        ),
        "artifact": _repo_manifest()["artifact"] | {"version": "", "image_ref": ""},
    }
    return _write_manifest(tmp_path, document)


def test_out_existing_empty_dir_supported(tmp_path: Path) -> None:
    """M1 支持样本：既存空目录按文档口径可用（不再 FileExistsError）。"""
    out = tmp_path / "existing-empty"
    out.mkdir()
    result = _generate(_prepared_copy(tmp_path), out)
    assert result.returncode == 0, result.stdout[-500:] + result.stderr
    assert json.loads(result.stdout)["status"] == "ok"
    assert (out / "context-manifest.json").is_file()


def test_out_dangling_symlink_refused_without_target(tmp_path: Path) -> None:
    """M1 拒绝样本：悬空符号链接 --out 拒绝且不写解析目标（先查原始路径再 resolve）。"""
    prepared = _prepared_copy(tmp_path)
    dangling = tmp_path / "dangling-out"
    target = tmp_path / "escaped-target"
    dangling.symlink_to(target, target_is_directory=True)
    result = _generate(prepared, dangling)
    assert result.returncode == 1
    assert "符号链接" in json.loads(result.stdout)["reason"]
    assert not target.exists()  # 解析目标未被创建（悬空链接不落盘）
