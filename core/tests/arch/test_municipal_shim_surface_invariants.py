"""架构门禁镜像（F）：shim 导出面是带来源的全映射，不是成功枚举到多少算多少。

输入:  scripts/wp1_closure_shim_reconcile.py（预置 rig/dev dump 注入，跳过
       子进程）＋tmp_path 预置件
输出:  断言结果（正控 NO_DRIFT=0；整导出表一起清空的假绿断言 CLI 1、stdout
       DRIFT、--out 指明该面缺名）；不启动子进程、不依赖隔离环境
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改第二波，2026-12-04；S5 收尾波 2026-12-05；设计
#   §3.5/§5）：本件是 B5 的常驻执法镜像。rig 的一个公开面 names 与
#   exports 一起清空时，dev 有 hash_semantic——比较器必须双向差集先收
#   齐（E、rig 面域、dev 面域三者双向相等；set(rig.names)==keys(
#   rig.exports)==keys(dev.exports)==set(dev.names)），缺名即漂移并退出
#   非零；不能遍历 rig 正好为空就 NO_DRIFT。断言 --out.drift 指明该面缺
#   名，不从 stdout 搜详细原因。收尾波增：成功记录值类型按 dump 合同逐
#   字段验（module/kind/origin 须字符串、signature 字符串或 null——双侧
#   同坏不得 NO_DRIFT）；未验证名单不进集合运算（public_names=[[]] 须
#   DRIFT 定位而非 TypeError）；矩阵基座先用可证旧名来源建立干净
#   NO_DRIFT 正控，再施加唯一变异。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.arch

reconcile = importlib.import_module("wp1_closure_shim_reconcile")
REPO_ROOT = Path(__file__).resolve().parents[3]
RIG_PREFIX = "/rig/site-packages"
PUBLIC = "waterprint.contracts.canonical_json"
PUBLIC_NAME = "hash_semantic"
PACKAGE_ROOTS = (
    "waterprint", "waterprint.contracts", "waterprint.registry",
    "waterprint_server", "waterprint_server.services",
)


def _face(origin_file: str, names: list[str], exports: dict, prefix: str) -> dict:
    return {"file": origin_file, "public_names": names, "exports": exports, "prefix": prefix}


def _dumps() -> tuple[dict, dict]:
    """预置 rig/dev 导出面（正形）：单公开面 hash_semantic＋五包根空面。"""
    rig_entry = {
        "module": PUBLIC, "origin": f"{RIG_PREFIX}/waterprint/contracts/canonical_json.py",
        "signature": "(obj: object) -> DigestResult", "kind": "function",
    }
    dev_entry = dict(rig_entry, origin=str(REPO_ROOT / "core/waterprint/contracts/canonical_json.py"))
    rig: dict = {"mode": "rig", "sys_prefix": RIG_PREFIX}
    dev: dict = {"mode": "dev", "sys_prefix": "/dev-prefix"}
    rig[PUBLIC] = _face(rig_entry["origin"], [PUBLIC_NAME], {PUBLIC_NAME: rig_entry}, "public_module")
    dev[PUBLIC] = _face(dev_entry["origin"], [PUBLIC_NAME], {PUBLIC_NAME: dev_entry}, "public_module")
    for root in PACKAGE_ROOTS:
        stem = root.replace(".", "/")
        rig[root] = _face(f"{RIG_PREFIX}/{stem}/__init__.py", [], {}, "package_root")
        dev[root] = _face(str(REPO_ROOT / f"core/{stem}/__init__.py"), [], {}, "package_root")
    dev["waterprint_server"]["file"] = str(REPO_ROOT / "server/waterprint_server/__init__.py")
    dev["waterprint_server.services"]["file"] = str(
        REPO_ROOT / "server/waterprint_server/services/__init__.py")
    return rig, dev


def _run(tmp_path: Path, rig: dict, dev: dict) -> tuple[int, dict, dict]:
    """预置件注入比对：返回（退出码, stdout 摘要, --out verdict）。"""
    rig_path = tmp_path / "rig.json"
    dev_path = tmp_path / "dev.json"
    out_path = tmp_path / "verdict.json"
    rig_path.write_text(json.dumps(rig, ensure_ascii=False, indent=2), encoding="utf-8")
    dev_path.write_text(json.dumps(dev, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "public_modules": [PUBLIC],
        "entries": ["core/waterprint/contracts/canonical_json.py"],
    }), encoding="utf-8")
    code = reconcile.main([
        "--repo", str(REPO_ROOT), "--release-manifest", str(manifest),
        "--rig-dump", str(rig_path), "--dev-dump", str(dev_path),
        "--out", str(out_path),
    ])
    return code, json.loads(out_path.read_text(encoding="utf-8")), out_path


# ── ① 正控 ────────────────────────────────────────────────────────


def test_shim_positive_control(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """正形预置件（rig＝dev 全映射）＝NO_DRIFT、退出 0。"""
    rig, dev = _dumps()
    code, verdict, _out = _run(tmp_path, rig, dev)
    captured = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert (code, captured["conclusion"], verdict["conclusion"]) == (0, "NO_DRIFT", "NO_DRIFT")


# ── ② 常驻负例（B5 假绿一一对应）─────────────────────────────────


def test_rig_entire_export_missing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """B5 常驻负例：rig 该公开面 names 与 exports 一起清空、dev 有 hash_semantic。

    CLI 退出 1、stdout conclusion=DRIFT、--out.drift 指明该面缺名（不靠遍历
    正好为空的 NO_DRIFT）。
    """
    rig, dev = _dumps()
    rig[PUBLIC]["public_names"] = []
    rig[PUBLIC]["exports"] = {}
    code, verdict, _out = _run(tmp_path, rig, dev)
    captured = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert code == 1, (code, captured, verdict)
    assert captured["conclusion"] == "DRIFT"
    assert verdict["conclusion"] == "DRIFT"
    assert any(
        PUBLIC in drift and PUBLIC_NAME in drift for drift in verdict["drift"]
    ), verdict["drift"]


# ── ②b 收尾波常驻负例（B5 值类型合同与可折叠性）──────────────────


def test_record_value_types_drift(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """成功记录值类型：module 双侧同坏（[]）→ DRIFT 定位，不得 NO_DRIFT（dump 合同）。"""
    rig, dev = _dumps()
    rig[PUBLIC]["exports"][PUBLIC_NAME]["module"] = []
    dev[PUBLIC]["exports"][PUBLIC_NAME]["module"] = []
    code, verdict, _out = _run(tmp_path, rig, dev)
    captured = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert code == 1, (code, captured, verdict)
    assert captured["conclusion"] == "DRIFT"
    assert verdict["conclusion"] == "DRIFT"
    assert any(
        PUBLIC in drift and PUBLIC_NAME in drift and "module" in drift
        for drift in verdict["drift"]
    ), verdict["drift"]


def test_unhashable_public_names_no_crash(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """public_names=[[]] 双侧同坏 → DRIFT 定位退出 1；未验证名单不得进集合运算（TypeError）。"""
    rig, dev = _dumps()
    rig[PUBLIC]["public_names"] = [[]]
    dev[PUBLIC]["public_names"] = [[]]
    code, verdict, _out = _run(tmp_path, rig, dev)
    captured = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert code == 1, (code, captured, verdict)
    assert captured["conclusion"] == "DRIFT"
    assert any("public_names 须为合法非空名字序列" in drift for drift in verdict["drift"]), \
        verdict["drift"]


# ── ③ 全映射矩阵（B5：域/四表/记录形状/来源证据）─────────────────

_ROOT = "waterprint.contracts"
_OLD_NAME = "legacy_face"
_OLD_ENTRY = {
    "module": _ROOT, "origin": "", "signature": None, "kind": "module",
}


def _dumps_with_old_name(dev_origin: str) -> tuple[dict, dict]:
    """正形＋旧名例外基座：包根 contracts 含一个 rig 不可解析的旧面名。"""
    rig, dev = _dumps()
    rig_entry = dict(_OLD_ENTRY, error="ModuleNotFoundError")
    dev_entry = dict(_OLD_ENTRY, origin=dev_origin)
    rig[_ROOT]["public_names"] = [_OLD_NAME]
    rig[_ROOT]["exports"] = {_OLD_NAME: rig_entry}
    dev[_ROOT]["public_names"] = [_OLD_NAME]
    dev[_ROOT]["exports"] = {_OLD_NAME: dev_entry}
    return rig, dev


def test_old_name_provable_outside_closure_positive(tmp_path: Path) -> None:
    """五包根唯一例外正例：rig 显式不可解析、dev 定义文件可证且在闭包外＝NO_DRIFT。"""
    outside = tmp_path / "outside-tree" / "legacy_impl.py"
    outside.parent.mkdir(parents=True)
    outside.write_text("X = 1\n", encoding="utf-8")
    rig, dev = _dumps_with_old_name(str(outside))
    code, verdict, _out = _run(tmp_path, rig, dev)
    assert (code, verdict["conclusion"]) == (0, "NO_DRIFT"), verdict["drift"]


def _outside_definition_file(tmp_path: Path) -> str:
    """矩阵基座用的旧名定义文件（真实存在、在已核闭包之外）。"""
    tree = tmp_path / "outside-tree"
    tree.mkdir(exist_ok=True)
    source = tree / "legacy_impl.py"
    source.write_text("X = 1\n", encoding="utf-8")
    return str(source)


def test_matrix_base_clean_no_drift(tmp_path: Path) -> None:
    """矩阵基座正控（复验 §4.2：先建干净基座再施加唯一变异）＝NO_DRIFT、退出 0。"""
    rig, dev = _dumps_with_old_name(_outside_definition_file(tmp_path))
    code, verdict, _out = _run(tmp_path, rig, dev)
    assert (code, verdict["conclusion"]) == (0, "NO_DRIFT"), verdict["drift"]


@pytest.mark.parametrize(("case", "mutate", "fragment"), (
    pytest.param(
        "rig-missing-face",
        lambda rig, dev: rig.pop("waterprint"),
        "rig 侧 dump 缺面：waterprint", id="rig-missing-face",
    ),
    pytest.param(
        "rig-extra-face",
        lambda rig, dev: rig.update({"ghost.module": _face("/x", [], {}, "package_root")}),
        "rig 侧 dump 多面（作用域外）：ghost.module", id="rig-extra-face",
    ),
    pytest.param(
        "dev-missing-face",
        lambda rig, dev: dev.pop(PUBLIC),
        "dev 侧 dump 缺面", id="dev-missing-face",
    ),
    pytest.param(
        "rig-names-dropped",
        lambda rig, dev: rig[PUBLIC].update(public_names=[]),
        "rig.names 与 rig.exports 名集不互恰", id="rig-names-dropped",
    ),
    pytest.param(
        "rig-exports-key-dropped",
        lambda rig, dev: rig[PUBLIC]["exports"].pop(PUBLIC_NAME),
        "名集不互恰", id="rig-exports-key-dropped",
    ),
    pytest.param(
        "rig-exports-extra-key",
        lambda rig, dev: rig[PUBLIC]["exports"].update(ghost={}),
        "名集不互恰", id="rig-exports-extra-key",
    ),
    pytest.param(
        "duplicate-names",
        lambda rig, dev: rig[PUBLIC].update(public_names=[PUBLIC_NAME, PUBLIC_NAME]),
        "public_names 含重复名", id="duplicate-names",
    ),
    pytest.param(
        "both-tables-shrunk",
        lambda rig, dev: rig[PUBLIC].update(public_names=[], exports={}),
        "rig.exports 与 dev.exports 名集不互恰", id="both-tables-shrunk",
    ),
    pytest.param(
        "module-drift",
        lambda rig, dev: rig[PUBLIC]["exports"][PUBLIC_NAME].update(module="other.module"),
        "module 漂移", id="module-drift",
    ),
    pytest.param(
        "signature-drift",
        lambda rig, dev: rig[PUBLIC]["exports"][PUBLIC_NAME].update(signature="(changed)"),
        "signature 漂移", id="signature-drift",
    ),
    pytest.param(
        "kind-drift",
        lambda rig, dev: rig[PUBLIC]["exports"][PUBLIC_NAME].update(kind="type"),
        "kind 漂移", id="kind-drift",
    ),
    pytest.param(
        "success-record-missing-field",
        lambda rig, dev: rig[PUBLIC]["exports"][PUBLIC_NAME].pop("kind"),
        "成功记录字段须恰", id="success-record-missing-field",
    ),
    pytest.param(
        "similar-prefix-directory",
        lambda rig, dev: rig[PUBLIC].update(
            file="/rig/site-packages-evil/waterprint/contracts/canonical_json.py"),
        "安装来源不符", id="similar-prefix-directory",
    ),
    pytest.param(
        "root-all-order-drift",
        lambda rig, dev: dev["waterprint"].update(
            public_names=["z_placeholder"], exports={"z_placeholder": {
                "module": "waterprint", "origin": str(REPO_ROOT / "core/waterprint/__init__.py"),
                "signature": None, "kind": "module"}}),
        "__all__ 清单漂移（原序）", id="root-all-order-drift",
    ),
    pytest.param(
        "old-name-origin-missing",
        lambda rig, dev: dev[_ROOT]["exports"][_OLD_NAME].pop("origin"),
        "旧名来源不可证", id="old-name-origin-missing",
    ),
    pytest.param(
        "old-name-origin-inside-closure",
        lambda rig, dev: dev[_ROOT]["exports"][_OLD_NAME].update(
            origin=str(REPO_ROOT / "core/waterprint/contracts/canonical_json.py")),
        "定义文件在发布闭包内", id="old-name-origin-inside-closure",
    ),
    pytest.param(
        "old-name-origin-garbage-suffix",
        lambda rig, dev: dev[_ROOT]["exports"][_OLD_NAME].update(origin="quantity.py"),
        "旧名来源不可证", id="old-name-origin-garbage-suffix",
    ),
))
def test_surface_mapping_matrix(
    tmp_path: Path, case: str, mutate, fragment: str,
) -> None:
    """全映射矩阵：单变量变异即漂移且 --out.drift 指明侧/面/名（不从 stdout 搜原因）。"""
    rig, dev = _dumps_with_old_name(_outside_definition_file(tmp_path))
    mutate(rig, dev)
    code, verdict, _out = _run(tmp_path, rig, dev)
    assert code == 1, (case, verdict)
    assert verdict["conclusion"] == "DRIFT", case
    assert any(fragment in drift for drift in verdict["drift"]), (case, verdict["drift"])


def test_scope_subset_still_compared(tmp_path: Path) -> None:
    """显式子集（少面作用域）仍核同一比较器：清空面在子集内照样漂移。"""
    reconcile_core = importlib.import_module("wp1_closure_shim_invariants")
    rig, dev = _dumps()
    rig[PUBLIC]["public_names"] = []
    drifts = reconcile_core.surface_drifts(
        [PUBLIC], (), rig, dev, closure_entries=(), repo=REPO_ROOT,
    )
    assert drifts and any(PUBLIC in drift for drift in drifts), drifts
