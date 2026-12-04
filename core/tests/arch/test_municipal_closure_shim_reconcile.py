"""架构门禁镜像：shim 对账工具（B5——漂移必须退出非零；dump/compare 分离）。

输入:  scripts/wp1_closure_shim_reconcile.py＋tmp_path 注入的预置 dump JSON
       （合成 rig/dev 面——不依赖隔离环境与 docker）
输出:  断言结果（干净面 NO_DRIFT exit 0；公开模块不可解析/安装来源不符/
       签名漂移/旧名来源不可证/旧名落闭包内/__all__ 漂移逐类 exit 1 且
       drift 含预期片段）；夹具绝不向仓内写文件
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5ab 整改 2026-12-04，B5＋主控裁定 4）：S5b 证据脚本的对账
# 无退出码语义（NO_DRIFT 假绿、DRIFT 仍 exit 0）——本件按工具化后的语义
# 镜像：compare 纯函数注入预置 dump，逐攻击类断言 verdict 与退出码；
# dump_faces 另有 dev 模式真仓冒烟（face 结构与点名字段在场）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import importlib
import importlib.util
import io
import json
from contextlib import redirect_stdout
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
tool = importlib.import_module("wp1_closure_shim_reconcile")
REPO_ROOT: Path = _fixtures.REPO_ROOT
RIG_PREFIX = "/rig/site-packages"
PUBLIC_OK = "waterprint.contracts.canonical_json"
ROOTS = ("waterprint", "waterprint.contracts", "waterprint.registry",
         "waterprint_server", "waterprint_server.services")  # 五包根（冻结面字面，与工具同源）


def _exports(entries: dict[str, dict]) -> dict:
    """导出面构造（直接给逐名条目）。"""
    return dict(entries)


def _entry(module: str, origin: str, signature: str | None) -> dict:
    return {"module": module, "origin": origin, "signature": signature, "kind": "type"}


def _dump(prefix: str, public: dict, roots: dict) -> dict:
    dump: dict = {"mode": "x", "sys_prefix": prefix}
    for name, face in {**roots, **public}.items():
        dump[name] = face
    return dump


def _root_face(public_names, exports, file=None):
    return {"file": file or f"{RIG_PREFIX}/waterprint/contracts/__init__.py",
            "public_names": public_names, "exports": exports, "prefix": "package_root"}


def _public_face(names, exports, file="/rig/site-packages/waterprint/contracts/x.py"):
    return {"file": file, "public_names": names, "exports": exports,
            "prefix": "public_module"}


def _clean_dumps() -> tuple[dict, dict]:
    """干净面：公开模块两件＋包根（含一个旧面不可解析名，来源可证且闭包外）。"""
    public_exports = _exports({
        "hash_semantic": _entry("waterprint.contracts.canonical_json",
                                f"{RIG_PREFIX}/waterprint/contracts/canonical_json.py",
                                "(obj: object) -> DigestResult"),
    })
    rig = _dump(RIG_PREFIX, {PUBLIC_OK: _public_face(["hash_semantic"], public_exports)}, {
        "waterprint.contracts": _root_face(
            ["Quantity"], _exports({
                "Quantity": {"error": "ModuleNotFoundError"},
            })),
        **{root: _root_face([], {}) for root in ROOTS if root != "waterprint.contracts"},
    })
    dev = _dump("/dev/repo/core", {PUBLIC_OK: _public_face(["hash_semantic"], _exports({
        "hash_semantic": _entry("waterprint.contracts.canonical_json",
                                str(REPO_ROOT / "core/waterprint/contracts/canonical_json.py"),
                                "(obj: object) -> DigestResult"),
    }))}, {
        "waterprint.contracts": _root_face(
            ["Quantity"], _exports({
                "Quantity": _entry("waterprint.contracts.quantity",
                                   str(REPO_ROOT / "core/waterprint/contracts/quantity.py"),
                                   None),
            }), file=str(REPO_ROOT / "core/waterprint/contracts/__init__.py")),
        **{root: _root_face([], {}) for root in ROOTS if root != "waterprint.contracts"},
    })
    return rig, dev


def _manifest() -> dict:
    return {
        "public_modules": [PUBLIC_OK],
        "entries": ["core/waterprint/__init__.py",
                    "core/waterprint/contracts/canonical_json.py"],
    }


def _run_compare(tmp_path: Path, rig: dict, dev: dict) -> tuple[int, dict]:
    rig_path = tmp_path / "rig.json"
    dev_path = tmp_path / "dev.json"
    rig_path.write_text(json.dumps(rig, ensure_ascii=False), encoding="utf-8")
    dev_path.write_text(json.dumps(dev, ensure_ascii=False), encoding="utf-8")
    verdict_path = tmp_path / "verdict.json"
    synthetic = tmp_path / "manifest.json"
    synthetic.write_text(json.dumps(_manifest()), encoding="utf-8")
    code = tool.main([
        "--repo", str(REPO_ROOT),
        "--release-manifest", str(synthetic),
        "--rig-dump", str(rig_path), "--dev-dump", str(dev_path),
        "--out", str(verdict_path),
    ])
    verdict = json.loads(verdict_path.read_text(encoding="utf-8"))
    return code, verdict


def test_clean_dumps_exit_zero(tmp_path: Path) -> None:
    """干净面（含可证旧名，闭包外）：NO_DRIFT、exit 0。"""
    rig, dev = _clean_dumps()
    code, verdict = _run_compare(tmp_path, rig, dev)
    assert (code, verdict["conclusion"]) == (0, "NO_DRIFT"), verdict["drift"]


def _assert_drift(tmp_path: Path, mutate, fragment: str) -> None:
    rig, dev = _clean_dumps()
    mutate(rig, dev)
    code, verdict = _run_compare(tmp_path, rig, dev)
    assert code == 1 and verdict["conclusion"] == "DRIFT", verdict
    assert any(fragment in drift for drift in verdict["drift"]), verdict["drift"]


def test_public_module_unresolvable_drift(tmp_path: Path) -> None:
    """B5 拒绝样本：公开模块 rig 侧不可解析＝漂移。"""
    _assert_drift(
        tmp_path,
        lambda rig, dev: rig[PUBLIC_OK]["exports"].update(
            hash_semantic={"error": "ImportError"}),
        f"public_modules {PUBLIC_OK}: 不可解析",
    )


def test_public_module_wrong_origin_drift(tmp_path: Path) -> None:
    """B5 拒绝样本：公开模块安装来源不符（落回开发树）＝漂移。"""
    def mutate(rig, dev):
        rig[PUBLIC_OK]["file"] = "/dev/repo/core/waterprint/contracts/canonical_json.py"
    _assert_drift(tmp_path, mutate, "安装来源不符")


def test_signature_drift(tmp_path: Path) -> None:
    """B5 拒绝样本：公开签名漂移＝漂移。"""
    def mutate(rig, dev):
        rig[PUBLIC_OK]["exports"]["hash_semantic"]["signature"] = "(forensic_witness)"
    _assert_drift(tmp_path, mutate, "signature 漂移")


def test_old_name_origin_unprovable_drift(tmp_path: Path) -> None:
    """B5 拒绝样本：包根旧名来源不可证（无 __module__ 亦无聚合真源）＝漂移。"""
    def mutate(rig, dev):
        dev["waterprint.contracts"]["file"] = \
            "/dev/repo/core/waterprint/registry/__init__.py"
        dev["waterprint.contracts"]["exports"]["Quantity"] = {"error": "ImportError"}
    _assert_drift(tmp_path, mutate, "旧名来源不可证")


def test_old_name_inside_closure_drift(tmp_path: Path) -> None:
    """B5 拒绝样本：不可解析旧名的定义文件落在发布闭包内＝漂移。"""
    def mutate(rig, dev):
        dev["waterprint.contracts"]["exports"]["Quantity"]["origin"] = \
            str(REPO_ROOT / "core/waterprint/contracts/canonical_json.py")
    _assert_drift(tmp_path, mutate, "定义文件在发布闭包内")


def test_all_mismatch_drift(tmp_path: Path) -> None:
    """B5 拒绝样本：包根 __all__ 清单漂移＝漂移。"""
    def mutate(rig, dev):
        dev["waterprint.contracts"]["public_names"] = []
    _assert_drift(tmp_path, mutate, "__all__ 清单漂移")


def test_dump_faces_dev_smoke() -> None:
    """dump_faces dev 冒烟：真仓面结构在场（五包根＋16 公开模块点名）。"""
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        tool.dump_faces("dev", REPO_ROOT)
    dump = json.loads(buffer.getvalue())
    assert all(root in dump for root in ROOTS)
    manifest = json.loads(
        (REPO_ROOT / "deploy/municipal-release-manifest.json").read_bytes())
    assert all(name in dump for name in manifest["public_modules"])
