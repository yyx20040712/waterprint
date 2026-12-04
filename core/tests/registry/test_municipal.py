"""WP1 municipal 注册边界契约测试：24 类结构目录、引用形状、显式版本与隔离重放。

输入:  data/municipal（只读）＋独立快照 municipal_registry_v1.json＋tmp_path 副本
       ＋core venv 子进程
输出:  断言结果（REG 1 目录、REG 2 引用形状、REG 4 显式版本、REG 7 隔离与重放）；
       夹具绝不向仓内写文件
覆盖:  test-plan §2.8 REG 1、2、4、7；registry-boundary §1.1.1/§1.2/§5.1/§5.2；
       hashing §5.6（unit_definition_hash 前像）；主控预裁 C-10（2026-11-23）。
       数据包完整性（REG 3）见 test_municipal_package.py；多实例身份与边端口
       （REG 5/6）见 test_municipal_design_revision.py。
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import inspect
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from pydantic import ValidationError

from waterprint.contracts.canonical_json import HashDomain, hash_semantic
from waterprint.contracts.derived_preimages import build_unit_definition_preimage
from waterprint.contracts.unit_registry import PendingSpecRef, UnitTypeDefinition
from waterprint.registry.municipal import MunicipalRegistry, load_municipal_registry


def _load_fixtures() -> ModuleType:
    """共用助手单一来源装载（importlib 路径加载——condition_mapping_facts.py 先例同款）。"""
    path = Path(__file__).resolve().parent / "municipal_fixtures.py"
    spec = importlib.util.spec_from_file_location("municipal_fixtures", path)
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_FIXTURES = _load_fixtures()
# 局部别名：沿用原私有名，使用例体保持拆分前的断言原文
REPO: Path = _FIXTURES.REPO
DATA_DIR: Path = _FIXTURES.DATA_DIR
MANIFEST: Path = _FIXTURES.MANIFEST
STRUCTURE: str = _FIXTURES.STRUCTURE
VERSION: str = _FIXTURES.VERSION
SLOT_KINDS = _FIXTURES.SLOT_KINDS
_load = _FIXTURES.load
_raises = _FIXTURES.expect_error
_digest = _FIXTURES.digest
_package = _FIXTURES.make_package
_patch = _FIXTURES.patch_document

SNAPSHOT = REPO / "core" / "tests" / "contracts" / "vectors" / "municipal_registry_v1.json"
SINCE = "2026-11-23"
DOMAIN_LABEL = "waterprint/unit_definition/jcs-rfc8785+sha256/v1"
REF_KEYS = {"ref_kind", "expected_spec_kind", "expected_spec_key", "status", "since"}
# registry-boundary §1.1.1 表第 2 列（旧拼音 unit_type——仅用于 legacy 映射断言）
LEGACY_UNIT_TYPES = {
    "municipal_cugeshan",
    "municipal_xigeshan",
    "municipal_chenshachi",
    "municipal_chuchenchi",
    "municipal_tiaojiechi",
    "municipal_aao",
    "municipal_cass",
    "municipal_gaomidu",
    "municipal_vxinglvchi",
    "municipal_ziwai",
    "municipal_erchunchi",
    "municipal_bashi_jiliangcao",
    "municipal_wushui_tisheng",
    "sludge_hebing",
    "sludge_shusong",
    "sludge_bengzhan",
    "sludge_nongsuo",
    "sludge_xiaohua",
    "sludge_tuoshui",
    "sludge_ganhua",
    "conveyance_jishuijing",
    "conveyance_peishuijing",
    "conveyance_jipeishuijing",
    "conveyance_peishuiqu",
}
SNAPSHOT_ROWS = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["definitions"]


@pytest.fixture(scope="module")
def registry() -> MunicipalRegistry:
    return _load(MANIFEST)


def _child_env(seed: str | None = None) -> dict[str, str]:
    """子进程环境（【S5ab 整改 M5】PYTHONPATH 自父进程实际落点派生——
    子进程与父进程同源：开发态父进程解析源码树，子进程 PYTHONPATH=源码树
    根；安装态父进程解析隔离 site-packages，子进程同源。钉死开发树路径
    会让安装态验收的子进程腿静默切回仓内（审核 M5 实证）。"""
    import waterprint

    parent_root = str(Path(waterprint.__file__).resolve().parents[1])
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    env["PYTHONPATH"] = parent_root
    if seed:
        env["PYTHONHASHSEED"] = seed
    return env


def _in_core(script: str, *args: str, seed: str | None = None) -> Any:
    """同源子进程执行脚本并解析 JSON 输出（跨进程/不同哈希种子重放）。"""
    result = subprocess.run(
        [sys.executable, "-c", script, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        env=_child_env(seed),
    )
    return json.loads(result.stdout)


# ── REG 1：独立期望目录双向全等 ───────────────────────────────────────
def test_catalog_equals_independent_snapshot(registry: MunicipalRegistry) -> None:
    rows = {row["unit_type"]: row for row in SNAPSHOT_ROWS}
    listing = registry.list(registry_version=VERSION)
    assert [item.unit_type for item in listing] == list(rows)  # 序＝§1.1.1 表序；集合双向全等
    for item in listing:
        row = rows[item.unit_type]
        definition = registry.get(item.unit_type, registry_version=VERSION)
        assert (item.label_zh, item.business_line, item.definition_status) == (
            row["label_zh"], "municipal", "pending")
        assert definition.label_zh == row["label_zh"]
        assert (
            item.unit_definition_hash
            == definition.unit_definition_hash
            == row["expected_unit_definition_hash"]
        )
        assert [port.model_dump() for port in definition.ports] == row["ports"]
        assert len(row["ports"]) == row["port_count"]  # 快照端口数自洽
        assert len(definition.parameter_spec_refs) == row["parameter_slot_count"]
        assert [ref.expected_spec_key for ref in definition.parameter_spec_refs] == row[
            "parameter_expected_spec_keys"]
        assert len(definition.condition_mapping_spec_refs) == row["condition_mapping_slot_count"]
        assert [
            source.model_dump() for source in definition.source_refs
        ] == row["expected_source_refs"]


def test_catalog_is_24_municipal_types_without_mine_water(registry: MunicipalRegistry) -> None:
    listing = registry.list(registry_version=VERSION)
    types = {item.unit_type for item in listing}
    assert len(listing) == 24  # 非旧物理 32 包数
    # 单一口径（含 sludge/conveyance 支持性类型，U-6）
    assert {item.business_line for item in listing} == {"municipal"}
    assert not types & LEGACY_UNIT_TYPES  # legacy 映射断言：新主干不复用旧拼音 ID
    assert not any("mine" in unit_type for unit_type in types)  # 矿井水始终缺席
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert manifest["registry_version"] == VERSION
    assert {entry["role"] for entry in manifest["files"]} == {
        "unit_definitions", "quantity_policies"}
    for entry in manifest["files"]:  # 登记摘要＝磁盘原始字节（独立口径）
        assert _digest(DATA_DIR / entry["path"]) == entry["sha256"]


def test_expected_hashes_recomputable_with_stdlib() -> None:
    """独立期望：快照自身字段经 stdlib 序列化＋sha256 复算（不经产品 canonicalizer）。"""

    def ref(kind: str, key: str | None) -> dict[str, object]:
        return {
            "ref_kind": "PendingSpecRef",
            "expected_spec_kind": kind,
            "expected_spec_key": key,
            "status": "pending_formal_text",
            "since": SINCE,
        }

    for row in SNAPSHOT_ROWS:
        preimage = {
            "schema_version": "unit_definition_preimage/v1",
            "unit_type": row["unit_type"],
            "registry_version": VERSION,
            "business_line": "municipal",
            "definition_status": "pending",
            "label_zh": row["label_zh"],
            "parameter_spec_refs": [
                ref("parameter", key) for key in row["parameter_expected_spec_keys"]
            ],
            "formula_spec_refs": [ref("formula", None)],
            "constraint_spec_refs": [ref("constraint", None)],
            "condition_mapping_spec_refs": (
                [ref("condition_mapping", None)] * row["condition_mapping_slot_count"]
            ),
            "ports": row["ports"],
            "source_refs": row["expected_source_refs"],
        }
        canonical = json.dumps(preimage, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        payload = DOMAIN_LABEL.encode("ascii") + b"\0" + canonical.encode("utf-8")
        assert hashlib.sha256(payload).hexdigest() == row["expected_unit_definition_hash"], (
            row["unit_type"]
        )


# ── REG 2：引用形状逐字段 ─────────────────────────────────────────────
@pytest.mark.parametrize(("kind", "field"), SLOT_KINDS)
def test_pending_refs_exactly_five_keys(registry: MunicipalRegistry, kind: str, field: str) -> None:
    for item in registry.list(registry_version=VERSION):
        refs = getattr(registry.get(item.unit_type, registry_version=VERSION), field)
        if kind in ("formula", "constraint"):
            assert len(refs) == 1  # 公式槽、约束槽各恰一条
        for ref in refs:
            assert set(ref.model_dump()) == REF_KEYS and isinstance(ref, PendingSpecRef)
            assert (ref.ref_kind, ref.expected_spec_kind, ref.status, ref.since) == (
                "PendingSpecRef", kind, "pending_formal_text", SINCE)
            assert (ref.expected_spec_key is None) is (kind != "parameter")  # null 仅限未分配键的槽
            with pytest.raises(ValidationError):
                ref.expected_spec_key = "改"  # type: ignore[misc]  深不可变


def test_definition_rejects_impersonating_reference_shapes(registry: MunicipalRegistry) -> None:
    good = {
        "ref_kind": "PendingSpecRef",
        "expected_spec_kind": "parameter",
        "expected_spec_key": "aao_bioreactor.n",
        "status": "pending_formal_text",
        "since": SINCE,
    }
    payload = json.loads(registry.get("aao_bioreactor", registry_version=VERSION).model_dump_json())
    # 额外键冒充 VersionedSpecRef／缺键／空串键／伪 resolved
    forged_or_broken = (
        {**good, "version": "1.0.0"},
        {**good, "spec_hash": "0" * 64},
        {**good, "expected_spec_key": ""},
        {key: value for key, value in good.items() if key != "since"},
        {**good, "status": "resolved"},
    )
    # 裸 pending／开放 object／空串零摘要冒充
    bare_values = (
        "pending",
        True,
        {},
        None,
        [{"spec_key": "x", "version": "", "spec_hash": "0" * 64}],
    )
    for _, field in SLOT_KINDS:
        for bad in forged_or_broken:
            with pytest.raises(ValidationError):
                PendingSpecRef.model_validate_json(json.dumps(bad))
        for bad in bare_values:
            payload[field] = bad
            with pytest.raises(ValidationError):
                UnitTypeDefinition.model_validate_json(json.dumps(payload, ensure_ascii=False))


def _nodes(node: object) -> Iterator[object]:
    """先序遍历已解析 JSON 的全部节点（对象、数组、叶）。"""
    yield node
    if isinstance(node, dict):
        for child in node.values():
            yield from _nodes(child)
    elif isinstance(node, list):
        for child in node:
            yield from _nodes(child)


def test_structure_file_carries_no_production_values() -> None:
    forbidden = {"default", "grid", "range", "expression", "value", "threshold"}
    document = json.loads((DATA_DIR / STRUCTURE).read_text(encoding="utf-8"))
    for node in _nodes(document):
        if isinstance(node, dict):
            assert not set(node) & forbidden
        elif not isinstance(node, list):
            assert node is None or isinstance(node, str)  # 零数值/布尔叶：结构版本无生产数值声明
    assert set(document) == {"schema_version", "registry_version", "definitions"}
    definition_keys = set(UnitTypeDefinition.model_fields) - {"unit_definition_hash"}
    assert all(set(item) == definition_keys for item in document["definitions"])  # 定义文件不载摘要


def test_wp3_replacement_gets_new_hash_and_pending_hash_not_reused(
    registry: MunicipalRegistry,
) -> None:
    pending = registry.get("aao_bioreactor", registry_version=VERSION)
    payload = json.loads(pending.model_dump_json())
    payload.update(registry_version="municipal-numeric-1.0", definition_status="resolved")
    for kind, field in SLOT_KINDS:
        payload[field] = [
            {
                "spec_key": f"{kind}.aao.{index}",
                "version": "1.0.0",
                "spec_hash": f"{index + 1:064x}",
            }
            for index in range(len(payload[field]))
        ]
    resolved = UnitTypeDefinition.model_validate_json(json.dumps(payload, ensure_ascii=False))
    preimage = build_unit_definition_preimage(resolved)
    # H26
    assert (
        hash_semantic(HashDomain("unit_definition"), preimage).value
        != pending.unit_definition_hash
    )


# ── REG 4：显式 registry_version，无隐式回退 ──────────────────────────
def test_load_requires_explicit_matching_version() -> None:
    _raises(partial(load_municipal_registry, MANIFEST, registry_version="municipal-structure-9.9"),
            "unknown_registry_version", "registry_version")


def test_get_and_list_require_explicit_matching_version(registry: MunicipalRegistry) -> None:
    for call in (partial(registry.get, "aao_bioreactor"), partial(registry.list)):  # 版本参数必填
        with pytest.raises(TypeError):
            call()
    for version in (
        "",
        "municipal-structure-0.9",
        "municipal-numeric-1.0",
        "latest",
        VERSION + " ",
    ):
        _raises(
            partial(registry.get, "aao_bioreactor", registry_version=version),
            "unknown_registry_version",
        )
        _raises(partial(registry.list, registry_version=version), "unknown_registry_version")
    assert registry.registry_version == VERSION
    for unit_type in (
        "mine_dissolved_air_flotation",
        "aao_tank",
        "municipal_aao",
        "aao_bioreactor ",
        "",
    ):
        error = _raises(
            partial(registry.get, unit_type, registry_version=VERSION), "unknown_unit_type"
        )
        assert unit_type in error.message  # 不回退到相近类型、不创建空定义


def test_registry_is_immutable_with_no_mutation_interface(registry: MunicipalRegistry) -> None:
    for method in (registry.get, registry.list):  # Protocol 形状：版本参数必填、仅关键字
        parameter = inspect.signature(method).parameters["registry_version"]
        assert (
            parameter.kind is inspect.Parameter.KEYWORD_ONLY
            and parameter.default is inspect.Parameter.empty
        )
    assert {name for name in dir(registry) if not name.startswith("_")} == {
        "definitions", "get", "list", "registry_version"}  # 无运行期增删接口
    with pytest.raises(AttributeError):
        registry.definitions = ()  # type: ignore[misc]
    with pytest.raises(TypeError):
        registry.definitions[0] = registry.definitions[1]  # type: ignore[index]
    again = _load(MANIFEST)
    assert again == registry and again is not registry  # 两次装载全等


def test_no_directory_scan_and_no_env_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stray = json.loads((DATA_DIR / STRUCTURE).read_text(encoding="utf-8"))
    stray["definitions"].append({**stray["definitions"][0], "unit_type": "stray_unit"})
    (tmp_path / "registry-structure-0.9.json").write_text(json.dumps(stray), encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()  # 真实空目录：env 定位若生效，装到的就不是显式 manifest 登记的 24 类
    monkeypatch.setenv("WATERPRINT_DATA_DIR", str(elsewhere))
    loaded = _load(_package(tmp_path))  # 只读显式 manifest 登记的文件
    assert len(loaded.list(registry_version=VERSION)) == 24
    _raises(partial(loaded.get, "stray_unit", registry_version=VERSION), "unknown_unit_type")


# ── REG 7：隔离与可重放 ───────────────────────────────────────────────
def test_registry_module_never_touches_old_registry() -> None:
    # municipal 主题三件源码：扫描面＝三件；同包兄弟依赖逐模块精确枚举（主控裁定 L4），
    # 其余内部 import 一律以 waterprint.contracts 起头（L1 只向下依赖 L0）
    sibling = "waterprint.registry.municipal_package"
    sources = (
        ("municipal_package.py", set()),
        ("municipal.py", {sibling}),
        ("municipal_design_revision.py", {sibling}),
    )
    for name, siblings in sources:
        source = (REPO / "core" / "waterprint" / "registry" / name).read_text(encoding="utf-8")
        tree = ast.parse(source)
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        names |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        names |= {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        }
        names |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        internal = {name for name in names if name.startswith("waterprint")}
        assert internal and all(
            name.startswith("waterprint.contracts") for name in internal - siblings
        ), name  # L1 只向下依赖 L0
        assert not names & {
            "discover_units", "UNIT_LINES", "MINE_PROJECTIONS", "units_lib", "quantity_policies"
        }, name
    script = (  # 运行期隔离：旧注册器与 quantity_policies 均不入 import 闭包（两个装载/校验入口）
        "import json, sys; from pathlib import Path; "
        "from waterprint.registry.municipal import load_municipal_registry; "
        "from waterprint.registry.municipal_design_revision import validate_design_revision\n"
        f"load_municipal_registry(Path(sys.argv[1]), registry_version={VERSION!r})\n"
        "print(json.dumps([name for name in sys.argv[2:] if name in sys.modules]))")
    assert _in_core(script, str(MANIFEST), "waterprint.units_lib", "waterprint.app",
                    "waterprint.registry.quantity_policies") == []


def test_definition_hash_replays_in_process_and_across_processes(
    registry: MunicipalRegistry,
) -> None:
    for item in registry.list(registry_version=VERSION):
        definition = registry.get(item.unit_type, registry_version=VERSION)
        digest = hash_semantic(
            HashDomain("unit_definition"), build_unit_definition_preimage(definition)
        )
        assert digest.value == item.unit_definition_hash == definition.unit_definition_hash
        assert digest.domain_label == DOMAIN_LABEL and digest.value not in ("0" * 64, "f" * 64)
    script = (
        "import json, sys; from pathlib import Path; from waterprint.registry.municipal import "
        "load_municipal_registry\n"
        f"registry = load_municipal_registry(Path(sys.argv[1]), registry_version={VERSION!r})\n"
        f"print(json.dumps([item.unit_definition_hash "
        f"for item in registry.list(registry_version={VERSION!r})]))"
    )
    assert _in_core(script, str(MANIFEST), seed="987654321") == [
        item.unit_definition_hash for item in registry.list(registry_version=VERSION)]


# ── S5ab 整改 M5：子进程锁源（与父进程同源，不切回仓内）──────────────


def test_child_subprocess_resolves_with_parent() -> None:
    """M5 拒绝样本：子进程环境不设 PYTHONPATH，且与父进程同源解析被测包。

    钉 PYTHONPATH=REPO/core 会让安装态验收的 _in_core 子进程腿静默切回
    开发树（审核 M5）；本例双断言——机制面（_child_env 无 PYTHONPATH）＋
    行为面（子进程 import waterprint 的落点与父进程一致）。
    """
    import waterprint

    parent_root = str(Path(waterprint.__file__).resolve().parents[1])
    assert _child_env()["PYTHONPATH"] == parent_root  # 自父进程落点派生，非钉死仓内路径
    probe = (
        "import json, waterprint.contracts.canonical_json as m;"
        " print(json.dumps({'file': m.__file__}))"
    )
    parent_file = sys.modules["waterprint.contracts.canonical_json"].__file__
    child = _in_core(probe)
    assert child["file"] == parent_file, (child["file"], parent_file)
