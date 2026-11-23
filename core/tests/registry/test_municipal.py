"""WP1 municipal 注册边界契约测试：24 类结构目录、装载完整性、显式版本与多实例身份。
validate_design_revision 口径（主控裁定 C-10.10）：载荷进（已解析 JSON 对象）、不可变模型出。

覆盖:  test-plan §2.8 REG 1～7；registry-boundary §1.1.1/§1.2/§5.1/§5.2；
       hashing §5.6（unit_definition_hash 前像）；主控预裁 C-10（2026-11-23）。
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
import os
import shutil
import subprocess
import sys
import uuid
from collections.abc import Callable, Mapping
from functools import partial
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest
from pydantic import ValidationError

from waterprint.contracts.canonical_json import CanonicalizationError, HashDomain, hash_semantic
from waterprint.contracts.derived_preimages import build_unit_definition_preimage
from waterprint.contracts.design_schema import DesignRevision
from waterprint.contracts.unit_registry import PendingSpecRef, UnitTypeDefinition
from waterprint.registry.municipal import (
    MunicipalRegistry,
    RegistryError,
    load_municipal_registry,
    validate_design_revision,
)

REPO = Path(__file__).resolve().parents[3]
DATA_DIR = REPO / "data" / "municipal"
MANIFEST = DATA_DIR / "manifest.json"
STRUCTURE, POLICY = "registry-structure-1.0.json", "quantity-policies-1.0.0.json"
SNAPSHOT = REPO / "core" / "tests" / "contracts" / "vectors" / "municipal_registry_v1.json"
VERSION, SINCE = "municipal-structure-1.0", "2026-11-23"
DOMAIN_LABEL = "waterprint/unit_definition/jcs-rfc8785+sha256/v1"
SLOT_KINDS = (("parameter", "parameter_spec_refs"), ("formula", "formula_spec_refs"),
              ("constraint", "constraint_spec_refs"), ("condition_mapping", "condition_mapping_spec_refs"))
REF_KEYS = {"ref_kind", "expected_spec_kind", "expected_spec_key", "status", "since"}
# registry-boundary §1.1.1 表第 2 列（旧拼音 unit_type——仅用于 legacy 映射断言）
LEGACY_UNIT_TYPES = {
    "municipal_cugeshan", "municipal_xigeshan", "municipal_chenshachi", "municipal_chuchenchi", "municipal_tiaojiechi",
    "municipal_aao", "municipal_cass", "municipal_gaomidu", "municipal_vxinglvchi", "municipal_ziwai", "municipal_erchunchi",
    "municipal_bashi_jiliangcao", "municipal_wushui_tisheng", "sludge_hebing", "sludge_shusong", "sludge_bengzhan", "sludge_nongsuo",
    "sludge_xiaohua", "sludge_tuoshui", "sludge_ganhua", "conveyance_jishuijing", "conveyance_peishuijing", "conveyance_jipeishuijing",
    "conveyance_peishuiqu",
}
Change = Callable[[dict[str, Any]], None]
SNAPSHOT_ROWS = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["definitions"]


@pytest.fixture(scope="module")
def registry() -> MunicipalRegistry:
    return load_municipal_registry(MANIFEST, registry_version=VERSION)


def _load(path: Path) -> MunicipalRegistry:
    return load_municipal_registry(path, registry_version=VERSION)


def _raises(call: Callable[[], object], code: str, path: str | None = None) -> RegistryError:
    """断言结构化拒绝（稳定 code＋字段路径）；返回异常供后续断言。"""
    with pytest.raises(RegistryError) as excinfo:
        call()
    assert excinfo.value.code == code
    if path is not None:
        assert excinfo.value.path == path
    return excinfo.value


def _rejects_load(tmp_path: Path, code: str, path: str, change: Change, name: str = STRUCTURE) -> RegistryError:
    """变异数据包后装载必须以 (code, path) 拒绝（摘要重算，使变异只命中被测判定）。"""
    return _raises(partial(_load, _package(tmp_path, {name: change})), code, path)


def _package(tmp_path: Path, changes: dict[str, Change] | None = None, manifest_change: Change | None = None,
             *, fix_digest: bool = True) -> Path:
    """入库数据包复制到 tmp 并施加变异，返回 manifest 路径。"""
    for name in (STRUCTURE, POLICY, "manifest.json"):
        shutil.copyfile(DATA_DIR / name, tmp_path / name)
    for name, change in {**(changes or {}), **({"manifest.json": manifest_change} if manifest_change else {})}.items():
        document = json.loads((tmp_path / name).read_text(encoding="utf-8"))
        change(document)
        (tmp_path / name).write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    if fix_digest:
        manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
        for entry in manifest["files"]:
            entry["sha256"] = hashlib.sha256((tmp_path / entry["path"]).read_bytes()).hexdigest()
        (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return tmp_path / "manifest.json"


def _patch(index: int | None = None, **fields: Any) -> Change:
    """变异工厂：index=None 改结构文档顶层键，否则改 definitions[index] 的键。"""
    return lambda document: (document if index is None else document["definitions"][index]).update(fields)


def _in_core(script: str, *args: str, seed: str | None = None) -> Any:
    """core venv 子进程执行脚本并解析 JSON 输出（跨进程/不同哈希种子重放）。"""
    env = {**os.environ, "PYTHONPATH": str(REPO / "core")}
    result = subprocess.run([sys.executable, "-c", script, *args], capture_output=True, text=True,
                            encoding="utf-8", check=True, cwd=REPO / "core",
                            env={**env, "PYTHONHASHSEED": seed} if seed else env)
    return json.loads(result.stdout)


# ── REG 1：独立期望目录双向全等 ───────────────────────────────────────
def test_catalog_equals_independent_snapshot(registry: MunicipalRegistry) -> None:
    rows = {row["unit_type"]: row for row in SNAPSHOT_ROWS}
    listing = registry.list(registry_version=VERSION)
    assert [item.unit_type for item in listing] == list(rows)  # 序＝§1.1.1 表序；集合双向全等
    for item in listing:
        row = rows[item.unit_type]
        definition = registry.get(item.unit_type, registry_version=VERSION)
        assert (item.label_zh, item.business_line, item.definition_status) == (row["label_zh"], "municipal", "pending")
        assert definition.label_zh == row["label_zh"]
        assert item.unit_definition_hash == definition.unit_definition_hash == row["expected_unit_definition_hash"]
        assert [port.model_dump() for port in definition.ports] == row["ports"] and len(row["ports"]) == row["port_count"]
        assert len(definition.parameter_spec_refs) == row["parameter_slot_count"]
        assert [ref.expected_spec_key for ref in definition.parameter_spec_refs] == row["parameter_expected_spec_keys"]
        assert len(definition.condition_mapping_spec_refs) == row["condition_mapping_slot_count"]
        assert [source.model_dump() for source in definition.source_refs] == row["expected_source_refs"]


def test_catalog_is_24_municipal_types_without_mine_water(registry: MunicipalRegistry) -> None:
    listing = registry.list(registry_version=VERSION)
    types = {item.unit_type for item in listing}
    assert len(listing) == 24  # 非旧物理 32 包数
    assert {item.business_line for item in listing} == {"municipal"}  # 单一口径（含 sludge/conveyance 支持性类型，U-6）
    assert not types & LEGACY_UNIT_TYPES  # legacy 映射断言：新主干不复用旧拼音 ID
    assert not any("mine" in unit_type for unit_type in types)  # 矿井水始终缺席
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert manifest["registry_version"] == VERSION
    assert {entry["role"] for entry in manifest["files"]} == {"unit_definitions", "quantity_policies"}
    for entry in manifest["files"]:  # 登记摘要＝磁盘原始字节（独立口径）
        assert hashlib.sha256((DATA_DIR / entry["path"]).read_bytes()).hexdigest() == entry["sha256"]


def test_expected_hashes_recomputable_with_stdlib() -> None:
    """独立期望：快照自身字段经 stdlib 序列化＋sha256 复算（不经产品 canonicalizer）。"""
    def ref(kind: str, key: str | None) -> dict[str, object]:
        return {"ref_kind": "PendingSpecRef", "expected_spec_kind": kind, "expected_spec_key": key,
                "status": "pending_formal_text", "since": SINCE}

    for row in SNAPSHOT_ROWS:
        preimage = {"schema_version": "unit_definition_preimage/v1", "unit_type": row["unit_type"],
                    "registry_version": VERSION, "business_line": "municipal", "definition_status": "pending",
                    "label_zh": row["label_zh"],
                    "parameter_spec_refs": [ref("parameter", key) for key in row["parameter_expected_spec_keys"]],
                    "formula_spec_refs": [ref("formula", None)], "constraint_spec_refs": [ref("constraint", None)],
                    "condition_mapping_spec_refs": [ref("condition_mapping", None)] * row["condition_mapping_slot_count"],
                    "ports": row["ports"], "source_refs": row["expected_source_refs"]}
        canonical = json.dumps(preimage, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        payload = DOMAIN_LABEL.encode("ascii") + b"\0" + canonical.encode("utf-8")
        assert hashlib.sha256(payload).hexdigest() == row["expected_unit_definition_hash"], row["unit_type"]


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
    good = {"ref_kind": "PendingSpecRef", "expected_spec_kind": "parameter",
            "expected_spec_key": "aao_bioreactor.n", "status": "pending_formal_text", "since": SINCE}
    payload = json.loads(registry.get("aao_bioreactor", registry_version=VERSION).model_dump_json())
    for _, field in SLOT_KINDS:
        # 额外键冒充 VersionedSpecRef／缺键／空串键／伪 resolved
        for bad in ({**good, "version": "1.0.0"}, {**good, "spec_hash": "0" * 64}, {**good, "expected_spec_key": ""},
                    {k: v for k, v in good.items() if k != "since"}, {**good, "status": "resolved"}):
            with pytest.raises(ValidationError):
                PendingSpecRef.model_validate_json(json.dumps(bad))
        for bad in ("pending", True, {}, None, [{"spec_key": "x", "version": "", "spec_hash": "0" * 64}]):
            payload[field] = bad  # 裸 pending／开放 object／空串零摘要冒充
            with pytest.raises(ValidationError):
                UnitTypeDefinition.model_validate_json(json.dumps(payload, ensure_ascii=False))


def test_structure_file_carries_no_production_values() -> None:
    forbidden = {"default", "grid", "range", "expression", "value", "threshold"}
    stack: list[object] = [json.loads((DATA_DIR / STRUCTURE).read_text(encoding="utf-8"))]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            assert not set(node) & forbidden
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
        else:
            assert node is None or isinstance(node, str)  # 零数值/布尔叶：结构版本无生产数值声明
    document = json.loads((DATA_DIR / STRUCTURE).read_text(encoding="utf-8"))
    assert set(document) == {"schema_version", "registry_version", "definitions"}
    assert all(set(item) == set(UnitTypeDefinition.model_fields) - {"unit_definition_hash"}
               for item in document["definitions"])  # 定义文件不载摘要


def test_wp3_replacement_gets_new_hash_and_pending_hash_not_reused(registry: MunicipalRegistry) -> None:
    pending = registry.get("aao_bioreactor", registry_version=VERSION)
    payload = json.loads(pending.model_dump_json())
    payload.update(registry_version="municipal-numeric-1.0", definition_status="resolved")
    for kind, field in SLOT_KINDS:
        payload[field] = [{"spec_key": f"{kind}.aao.{index}", "version": "1.0.0",
                           "spec_hash": f"{index + 1:064x}"} for index in range(len(payload[field]))]
    resolved = UnitTypeDefinition.model_validate_json(json.dumps(payload, ensure_ascii=False))
    preimage = build_unit_definition_preimage(resolved)
    assert hash_semantic(HashDomain("unit_definition"), preimage).value != pending.unit_definition_hash  # H26


def test_structure_version_rejects_in_place_resolved_rewrite(tmp_path: Path) -> None:
    versioned = [{"spec_key": "x", "version": "1.0.0", "spec_hash": "ab" * 32}]
    rewrite = _patch(5, definition_status="resolved",  # 原地数值改写：四类规格槽全部换为 resolved
                     **dict.fromkeys([field for _, field in SLOT_KINDS], versioned))
    _rejects_load(tmp_path, "validation_failed", "definitions/5/definition_status", rewrite)
    with pytest.raises(ValidationError):  # 同版本 pending/resolved 混装
        _load(_package(tmp_path, {STRUCTURE: _patch(5, formula_spec_refs=versioned)}))


# ── REG 3：装载完整性 fail closed ─────────────────────────────────────
def test_business_line_is_checked_not_inferred_from_prefix(tmp_path: Path) -> None:
    # 第 13 行＝sludge_blending（无 municipal 前缀）配非 municipal 业务线：不得用前缀代替业务线校验
    error = _rejects_load(tmp_path, "validation_failed", "definitions/13/business_line",
                          _patch(13, unit_type="blending_station", business_line="mine_water"))
    assert "mine_water" in error.message and "/home/" not in error.message  # 面向人、不含本地路径
    _rejects_load(tmp_path, "validation_failed", "definitions/13/business_line",  # 前缀像 municipal
                  _patch(13, unit_type="municipal_blending", business_line="conveyance"))
    _rejects_load(tmp_path, "validation_failed", "definitions/13/business_line",  # 业务线必须显式声明
                  lambda document: document["definitions"][13].pop("business_line"))


def test_rejects_duplicate_unit_type_and_version_mix(tmp_path: Path) -> None:
    _rejects_load(tmp_path, "validation_failed", "definitions/24/unit_type",
                  lambda document: document["definitions"].append(dict(document["definitions"][0])))
    _rejects_load(tmp_path, "validation_failed", "files/0/registry_version", _patch(registry_version="municipal-structure-0.9"))
    _rejects_load(tmp_path, "validation_failed", "definitions/0/registry_version",
                  _patch(0, registry_version="municipal-structure-0.9"))
    _rejects_load(tmp_path, "validation_failed", "files/1/registry_version",  # policy 文件自述版本
                  _patch(registry_version="municipal-structure-0.9"), POLICY)


def test_rejects_missing_slots_or_incomplete_reference_shape(tmp_path: Path) -> None:
    _rejects_load(tmp_path, "validation_failed", "definitions/2/ports", _patch(2, ports=[]))
    _rejects_load(tmp_path, "validation_failed", "definitions/2/parameter_spec_refs", _patch(2, parameter_spec_refs=[]))
    for broken in (lambda d: d["definitions"][2].pop("ports"),  # 槽缺失／PendingSpecRef 缺键＝形状非法，
                   lambda d: d["definitions"][0]["parameter_spec_refs"][0].pop("since")):  # 自然落 pydantic
        with pytest.raises(ValidationError):
            _load(_package(tmp_path, {STRUCTURE: broken}))
    _rejects_load(tmp_path, "validation_failed", "definitions/0/unit_definition_hash",  # 不得自带摘要
                  _patch(0, unit_definition_hash="0" * 64))


@pytest.mark.parametrize("role", ["unit_definitions", "quantity_policies"])
def test_rejects_manifest_missing_required_file(tmp_path: Path, role: str) -> None:
    def drop(manifest: dict[str, Any]) -> None:
        manifest["files"] = [entry for entry in manifest["files"] if entry["role"] != role]

    _raises(partial(_load, _package(tmp_path, manifest_change=drop)), "validation_failed", "files")


def test_rejects_digest_mismatch(tmp_path: Path) -> None:
    for name, change, path in ((STRUCTURE, _patch(0, label_zh="改名"), "files/0/sha256"),
                               (POLICY, lambda d: d.update(draft_note="改"), "files/1/sha256")):
        _raises(partial(_load, _package(tmp_path, {name: change}, fix_digest=False)), "validation_failed", path)


@pytest.mark.parametrize("escape", ["dotdot", "absolute", "symlink"])
def test_rejects_path_escape(tmp_path: Path, escape: str) -> None:
    outside = tmp_path.parent / f"outside-{escape}.json"
    shutil.copyfile(DATA_DIR / STRUCTURE, outside)
    if escape == "symlink":
        (tmp_path / "link.json").symlink_to(outside)
    target = {"dotdot": f"../{outside.name}", "absolute": str(outside), "symlink": "link.json"}[escape]
    escape_manifest = _package(tmp_path, manifest_change=lambda m: m["files"][0].update(path=target), fix_digest=False)
    error = _raises(partial(_load, escape_manifest), "validation_failed", "files/0/path")  # 逃逸判定先于读取
    assert str(outside) not in error.message  # 不泄露本地路径


def test_rejects_unreadable_or_unparseable_package(tmp_path: Path) -> None:
    absent = _package(tmp_path, manifest_change=lambda m: m["files"][1].update(path="absent.json"), fix_digest=False)
    error = _raises(partial(_load, absent), "resource_not_found", "files/1")
    assert str(tmp_path) not in error.message  # 不泄露本地路径
    _raises(partial(load_municipal_registry, tmp_path / "absent-manifest.json", registry_version=VERSION),
            "resource_not_found", "manifest")
    _raises(partial(load_municipal_registry, MANIFEST, registry_version="municipal-structure-9.9"),
            "unknown_registry_version", "registry_version")
    text = (DATA_DIR / STRUCTURE).read_text(encoding="utf-8")
    for broken, code in (('{"schema_version": "1.0.0", ', "canonical_unsupported_type"),
                         (text.replace('"ref_kind": "PendingSpecRef"',
                                       '"ref_kind": "PendingSpecRef", "ref_kind": "PendingSpecRef"', 1),
                          "canonical_duplicate_key")):
        (tmp_path / STRUCTURE).write_text(broken, encoding="utf-8")
        manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
        manifest["files"][0]["sha256"] = hashlib.sha256((tmp_path / STRUCTURE).read_bytes()).hexdigest()  # 摘要相符后才到解析
        (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        with pytest.raises(CanonicalizationError) as excinfo:  # 不可解析自然落 CanonicalizationError，不改包
            _load(tmp_path / "manifest.json")
        assert excinfo.value.code == code


# ── REG 4：显式 registry_version，无隐式回退 ──────────────────────────
def test_get_and_list_require_explicit_matching_version(registry: MunicipalRegistry) -> None:
    for call in (partial(registry.get, "aao_bioreactor"), partial(registry.list)):  # 版本参数必填
        with pytest.raises(TypeError):
            call()
    for version in ("", "municipal-structure-0.9", "municipal-numeric-1.0", "latest", VERSION + " "):
        _raises(partial(registry.get, "aao_bioreactor", registry_version=version), "unknown_registry_version")
        _raises(partial(registry.list, registry_version=version), "unknown_registry_version")
    assert registry.registry_version == VERSION
    for unit_type in ("mine_dissolved_air_flotation", "aao_tank", "municipal_aao", "aao_bioreactor ", ""):
        error = _raises(partial(registry.get, unit_type, registry_version=VERSION), "unknown_unit_type")
        assert unit_type in error.message  # 不回退到相近类型、不创建空定义


def test_registry_is_immutable_with_no_mutation_interface(registry: MunicipalRegistry) -> None:
    for method in (registry.get, registry.list):  # Protocol 形状：版本参数必填、仅关键字
        parameter = inspect.signature(method).parameters["registry_version"]
        assert parameter.kind is inspect.Parameter.KEYWORD_ONLY and parameter.default is inspect.Parameter.empty
    assert {name for name in dir(registry) if not name.startswith("_")} == {
        "definitions", "get", "list", "registry_version"}  # 无运行期增删接口
    with pytest.raises(AttributeError):
        registry.definitions = ()  # type: ignore[misc]
    with pytest.raises(TypeError):
        registry.definitions[0] = registry.definitions[1]  # type: ignore[index]
    again = _load(MANIFEST)
    assert again == registry and again is not registry  # 两次装载全等


def test_no_directory_scan_and_no_env_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stray = json.loads((DATA_DIR / STRUCTURE).read_text(encoding="utf-8"))
    stray["definitions"].append({**stray["definitions"][0], "unit_type": "stray_unit"})
    (tmp_path / "registry-structure-0.9.json").write_text(json.dumps(stray), encoding="utf-8")
    monkeypatch.setenv("WATERPRINT_DATA_DIR", str(tmp_path / "elsewhere"))  # 目录不存在：任何 env 定位都会失败
    loaded = _load(_package(tmp_path))  # 只读显式 manifest 登记的文件
    assert len(loaded.list(registry_version=VERSION)) == 24
    _raises(partial(loaded.get, "stray_unit", registry_version=VERSION), "unknown_unit_type")


# ── REG 5/6：多实例身份与边端口 ───────────────────────────────────────
A, B = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
X1, X2 = "33333333-3333-4333-8333-333333333333", "33333333-3333-4333-8333-444444444444"


def _instance(instance_id: str, unit_type: str, label: str,
              parameters: dict[str, object] | None = None, count: int = 2) -> dict[str, Any]:
    return {"instance_id": instance_id, "unit_type": unit_type, "registry_version": VERSION,
            "label_zh": label, "parameters": parameters or {},
            "installation": {"counts": {"n": count}, "dimensions": {
                "depth": {"value": "5000", "scale": 3, "unit": "m", "dimension": "length"}}}}


def _edge(source: str, source_port: str, target: str, target_port: str,
          stream: str = "WATER") -> dict[str, Any]:
    return {"edge_id": str(uuid.uuid4()), "source_instance_id": source, "source_port": source_port,
            "target_instance_id": target, "target_port": target_port, "stream_type": stream}


def _payload(instances: list[dict[str, Any]], edges: list[dict[str, Any]],
             version: str = VERSION) -> dict[str, Any]:
    return {
        "schema_version": "1.0.0", "design_revision_id": str(uuid.uuid4()), "design_id": str(uuid.uuid4()),
        "project_id": str(uuid.uuid4()), "revision": 1, "created_at": "2026-11-23T08:00:00.000000Z",
        "process_hash": "ab" * 32, "registry_version": version,
        "instances": [{**item, "registry_version": version} for item in instances],
        "edges": edges, "boundaries": [], "boundary_signature": "cd" * 32,
        "process_assumptions": {}, "method_selections": []}


def _coded(registry: MunicipalRegistry, payload: object, code: str, path: str) -> RegistryError:
    return _raises(partial(validate_design_revision, registry, payload), code, path)


def _accepted(registry: MunicipalRegistry, payload: Mapping[str, Any]) -> DesignRevision:
    """通过校验的口径：两次调用结果全等，且返回对象与其 JSON 往返全等（载荷进、模型出）。"""
    checked = validate_design_revision(registry, payload)
    assert validate_design_revision(registry, payload) == checked
    assert DesignRevision.model_validate_json(checked.model_dump_json()) == checked
    return checked


def test_same_type_instances_stay_independent(registry: MunicipalRegistry) -> None:
    payload = _payload([_instance(A, "aao_bioreactor", "AAO 一组", {"n": 2, "tag": "甲"}, count=2),
                        _instance(B, "aao_bioreactor", "AAO 二组", {"n": 3, "tag": "乙"}, count=3)],
                       [_edge(A, "out", B, "in")])
    checked = _accepted(registry, MappingProxyType(payload))  # 入参口径＝任意 Mapping（不限于 dict）
    assert [dict(item.parameters) for item in checked.instances] == [{"n": 2, "tag": "甲"}, {"n": 3, "tag": "乙"}]
    assert [dict(item.installation.counts) for item in checked.instances] == [{"n": 2}, {"n": 3}]
    assert [item["instance_id"] for item in payload["instances"]] == [A, B]  # 入参未被改写或合并


def test_identity_never_inferred_from_instance_id_or_label(registry: MunicipalRegistry) -> None:
    # 同 label、instance_id 仅末段不同：两条边分别只对各自声明类型合法
    _accepted(registry, _payload(
        [_instance(X1, "radial_flow_primary_clarifier", "池"), _instance(X2, "gravity_sludge_thickener", "池")],
        [_edge(X1, "sludge_out", X2, "in", "SLUDGE"), _edge(X2, "sup", X1, "in", "SLUDGE")]))
    # stream_type↔fluid 映射与边界匹配无契约：WP1 不得自创判定（端口存在且方向符即通过）
    _accepted(registry, _payload([_instance(A, "aao_bioreactor", "甲"), _instance(B, "uv_disinfection", "乙")],
                                 [_edge(A, "out", B, "in", "SLUDGE")]))


@pytest.mark.parametrize(("source_port", "target_port", "path"), [
    ("sup", "in", "edges/0/source_port"), ("out", "sup", "edges/0/target_port"),
    ("in", "in", "edges/0/source_port"), ("out", "out", "edges/0/target_port"),
])
def test_edge_port_mismatch_is_coded(registry: MunicipalRegistry, source_port: str,
                                     target_port: str, path: str) -> None:
    payload = _payload([_instance(A, "aao_bioreactor", "甲"), _instance(B, "aao_bioreactor", "乙")],
                       [_edge(A, source_port, B, target_port)])
    error = _coded(registry, payload, "instance_type_mismatch", path)
    assert source_port in error.message or target_port in error.message


def test_duplicate_instance_id_retype_and_unknown_are_coded(registry: MunicipalRegistry) -> None:
    first = _instance(A, "aao_bioreactor", "甲")
    duplicated = _payload([first, _instance(B, "radial_flow_primary_clarifier", "乙"), dict(first)], [_edge(A, "out", B, "in")])
    assert A in _coded(registry, duplicated, "duplicate_instance_id", "instances/2/instance_id").message  # 载荷带重复项
    instances = [_instance(A, "aao_bioreactor", "甲"), _instance(B, "sludge_blending", "乙")]
    edges = [_edge(A, "sludge_out", B, "in_bio", "SLUDGE")]
    original = _accepted(registry, _payload(instances, edges))
    retyped = _payload([_instance(A, "cass_bioreactor", "甲"), instances[1]], edges)
    assert original.instances[0].unit_type == "aao_bioreactor"  # 改类型形成新载荷，不是对原版本改名
    _coded(registry, retyped, "instance_type_mismatch", "edges/0/source_port")  # 须重新校验
    _accepted(registry, _payload([_instance(A, "sludge_recirculation_high_rate_clarifier", "甲"), instances[1]], edges))
    _coded(registry, _payload([_instance(A, "aao_tank", "甲")], []), "unknown_unit_type", "instances/0/unit_type")
    _coded(registry, _payload([_instance(A, "aao_bioreactor", "甲")], [], version="municipal-numeric-9.9"),
           "unknown_registry_version", "instances/0/registry_version")
    _coded(registry, _payload([_instance(A, "aao_tank", "甲"), _instance(B, "aao_bioreactor", "乙")], []),
           "unknown_unit_type", "instances/0/unit_type")  # 判定次序：类型按实例序
    _coded(registry, _payload([_instance(A, "aao_tank", "甲")], [], version="municipal-numeric-9.9"),
           "unknown_registry_version", "instances/0/registry_version")  # 版本先于类型


def test_payload_shape_errors_fall_to_model_not_coded(registry: MunicipalRegistry) -> None:
    good = _payload([_instance(A, "aao_bioreactor", "甲"), _instance(B, "uv_disinfection", "乙")],
                    [_edge(A, "out", B, "in")])
    first, second = good["instances"]
    for payload in (  # 形状不合规不在模型前扫描自判：一律自然落 L0 ValidationError
        [good], None, {key: value for key, value in good.items() if key != "process_hash"},
        {**good, "instances": [first, 5]},  # 非 Mapping 条目
        {**good, "instances": [{**first, "instance_id": 7}, {**second, "instance_id": 7}]},  # 非字符串 ID
        {**good, "instances": {"a": first}}, {**good, "edges": [_edge(X1, "out", A, "in")]},  # 非列表／端点悬空
    ):
        with pytest.raises(ValidationError):  # 端点悬空＝L0 拒绝，非本函数带码拒绝
            validate_design_revision(registry, payload)
    duplicated = _payload([first, second, dict(first)], [_edge(X1, "out", A, "in")])
    _coded(registry, duplicated, "duplicate_instance_id", "instances/2/instance_id")  # 前扫描先于形状校验


# ── REG 7：隔离与可重放 ───────────────────────────────────────────────
def test_registry_module_never_touches_old_registry() -> None:
    source = (REPO / "core" / "waterprint" / "registry" / "municipal.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    names |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    names |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    names |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    internal = {name for name in names if name.startswith("waterprint")}
    assert internal and all(name.startswith("waterprint.contracts") for name in internal)  # L1 只向下依赖 L0
    assert not names & {"discover_units", "UNIT_LINES", "MINE_PROJECTIONS", "units_lib", "quantity_policies"}
    script = (  # 运行期隔离：旧注册器与 quantity_policies 均不入 import 闭包
        "import json, sys; from pathlib import Path; from waterprint.registry.municipal import "
        "load_municipal_registry\n"
        f"load_municipal_registry(Path(sys.argv[1]), registry_version={VERSION!r})\n"
        "print(json.dumps([name for name in sys.argv[2:] if name in sys.modules]))")
    assert _in_core(script, str(MANIFEST), "waterprint.units_lib", "waterprint.app",
                    "waterprint.registry.quantity_policies") == []


def test_definition_hash_replays_in_process_and_across_processes(registry: MunicipalRegistry) -> None:
    for item in registry.list(registry_version=VERSION):
        definition = registry.get(item.unit_type, registry_version=VERSION)
        digest = hash_semantic(HashDomain("unit_definition"), build_unit_definition_preimage(definition))
        assert digest.value == item.unit_definition_hash == definition.unit_definition_hash
        assert digest.domain_label == DOMAIN_LABEL and digest.value not in ("0" * 64, "f" * 64)
    script = (
        "import json, sys; from pathlib import Path; from waterprint.registry.municipal import "
        "load_municipal_registry\n"
        f"registry = load_municipal_registry(Path(sys.argv[1]), registry_version={VERSION!r})\n"
        f"print(json.dumps([item.unit_definition_hash for item in registry.list(registry_version={VERSION!r})]))")
    assert _in_core(script, str(MANIFEST), seed="987654321") == [
        item.unit_definition_hash for item in registry.list(registry_version=VERSION)]
