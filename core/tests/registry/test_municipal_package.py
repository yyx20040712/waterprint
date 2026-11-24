"""WP1 municipal 注册边界契约测试：数据包装载完整性 fail closed。

输入:  入库数据包 data/municipal（只读）复制到 tmp_path 后变异（按需重算摘要，
       使变异只命中被测判定）
输出:  断言结果（REG 3 装载完整性 fail closed：必需角色、摘要、路径逃逸、不可读、
       不可解析、业务线显式声明、unit_type 唯一、版本混装、空槽、引用形状、
       自带摘要、结构版本原地改写）；夹具绝不向仓内写文件
覆盖:  test-plan §2.8 REG 3（及 REG 2 的原地改写拒绝）；registry-boundary
       §1.1.1/§1.2/§5.1/§5.2；主控预裁 C-10（2026-11-23）；拆分见 C-13 第 7 条。
"""

from __future__ import annotations

import importlib.util
import json
import shutil
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from pydantic import ValidationError

from waterprint.contracts.canonical_json import CanonicalizationError
from waterprint.registry.municipal import MunicipalRegistry, load_municipal_registry
from waterprint.registry.municipal_package import RegistryError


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
DATA_DIR: Path = _FIXTURES.DATA_DIR
MANIFEST: Path = _FIXTURES.MANIFEST
STRUCTURE: str = _FIXTURES.STRUCTURE
POLICY: str = _FIXTURES.POLICY
VERSION: str = _FIXTURES.VERSION
SLOT_KINDS = _FIXTURES.SLOT_KINDS
Change = _FIXTURES.Change
_load = _FIXTURES.load
_raises = _FIXTURES.expect_error
_digest = _FIXTURES.digest
_package = _FIXTURES.make_package
_patch = _FIXTURES.patch_document


def _rejects_load(
    tmp_path: Path, code: str, path: str, change: Change, name: str = STRUCTURE
) -> RegistryError:
    """变异数据包后装载必须以 (code, path) 拒绝（摘要重算，使变异只命中被测判定）。"""
    return _raises(partial(_load, _package(tmp_path, {name: change})), code, path)


_STRUCTURE_TEXT = (DATA_DIR / STRUCTURE).read_text(encoding="utf-8")
# 不可解析的登记文件两种：JSON 语法残缺、重复键（严格解析拒）
UNPARSEABLE_FILES = (
    (
        "malformed_json",
        '{"schema_version": "1.0.0", ',
        "canonical_malformed_json",
    ),
    (
        "duplicate_key",
        _STRUCTURE_TEXT.replace(
            '"ref_kind": "PendingSpecRef"',
            '"ref_kind": "PendingSpecRef", "ref_kind": "PendingSpecRef"',
            1,
        ),
        "canonical_duplicate_key",
    ),
)


# ── REG 2：结构版本不得原地改写 ──────────────────────────────────────
def test_structure_version_rejects_in_place_resolved_rewrite(tmp_path: Path) -> None:
    versioned = [{"spec_key": "x", "version": "1.0.0", "spec_hash": "ab" * 32}]
    rewrite = _patch(
        5,
        definition_status="resolved",  # 原地数值改写：四类规格槽全部换为 resolved
        **dict.fromkeys([field for _, field in SLOT_KINDS], versioned),
    )
    _rejects_load(tmp_path, "validation_failed", "definitions/5/definition_status", rewrite)
    with pytest.raises(ValidationError):  # 同版本 pending/resolved 混装
        _load(_package(tmp_path, {STRUCTURE: _patch(5, formula_spec_refs=versioned)}))


# ── REG 3：装载完整性 fail closed ─────────────────────────────────────
def test_business_line_is_checked_not_inferred_from_prefix(tmp_path: Path) -> None:
    # 第 13 行＝sludge_blending（无 municipal 前缀）配非 municipal 业务线：不得用前缀代替业务线校验
    error = _rejects_load(tmp_path, "validation_failed", "definitions/13/business_line",
                          _patch(13, unit_type="blending_station", business_line="mine_water"))
    assert "mine_water" in error.message and "/home/" not in error.message  # 面向人、不含本地路径


def test_business_line_is_not_inferred_from_municipal_prefix(tmp_path: Path) -> None:
    _rejects_load(tmp_path, "validation_failed", "definitions/13/business_line",  # 前缀像 municipal
                  _patch(13, unit_type="municipal_blending", business_line="conveyance"))


def test_business_line_must_be_explicitly_declared(tmp_path: Path) -> None:
    # 业务线必须显式声明
    _rejects_load(tmp_path, "validation_failed", "definitions/13/business_line",
                  lambda document: document["definitions"][13].pop("business_line"))


def test_rejects_duplicate_unit_type(tmp_path: Path) -> None:
    _rejects_load(tmp_path, "validation_failed", "definitions/24/unit_type",
                  lambda document: document["definitions"].append(dict(document["definitions"][0])))


def test_rejects_version_mix(tmp_path: Path) -> None:
    _rejects_load(tmp_path, "validation_failed", "files/0/registry_version",
                  _patch(registry_version="municipal-structure-0.9"))
    _rejects_load(tmp_path, "validation_failed", "definitions/0/registry_version",
                  _patch(0, registry_version="municipal-structure-0.9"))
    _rejects_load(tmp_path, "validation_failed", "files/1/registry_version",  # policy 文件自述版本
                  _patch(registry_version="municipal-structure-0.9"), POLICY)


def test_rejects_empty_ports_or_parameter_slots(tmp_path: Path) -> None:
    _rejects_load(tmp_path, "validation_failed", "definitions/2/ports", _patch(2, ports=[]))
    _rejects_load(tmp_path, "validation_failed", "definitions/2/parameter_spec_refs",
                  _patch(2, parameter_spec_refs=[]))


def test_rejects_incomplete_reference_shape(tmp_path: Path) -> None:
    broken_shapes = (  # 槽缺失／PendingSpecRef 缺键＝形状非法，自然落 pydantic
        lambda d: d["definitions"][2].pop("ports"),
        lambda d: d["definitions"][0]["parameter_spec_refs"][0].pop("since"),
    )
    for broken in broken_shapes:
        with pytest.raises(ValidationError):
            _load(_package(tmp_path, {STRUCTURE: broken}))


def test_rejects_definition_carries_own_hash(tmp_path: Path) -> None:
    # 不得自带摘要
    _rejects_load(tmp_path, "validation_failed", "definitions/0/unit_definition_hash",
                  _patch(0, unit_definition_hash="0" * 64))


@pytest.mark.parametrize("role", ["unit_definitions", "quantity_policies"])
def test_rejects_manifest_missing_required_file(tmp_path: Path, role: str) -> None:
    def drop(manifest: dict[str, Any]) -> None:
        manifest["files"] = [entry for entry in manifest["files"] if entry["role"] != role]

    _raises(partial(_load, _package(tmp_path, manifest_change=drop)), "validation_failed", "files")


@pytest.mark.parametrize(("name", "change", "path"), [
    (STRUCTURE, _patch(0, label_zh="改名"), "files/0/sha256"),
    (POLICY, lambda d: d.update(draft_note="改"), "files/1/sha256"),
], ids=["structure", "policy"])
def test_rejects_digest_mismatch(tmp_path: Path, name: str, change: Change, path: str) -> None:
    _raises(
        partial(_load, _package(tmp_path, {name: change}, fix_digest=False)),
        "validation_failed",
        path,
    )


@pytest.mark.parametrize("escape", ["dotdot", "absolute", "symlink"])
def test_rejects_path_escape(tmp_path: Path, escape: str) -> None:
    outside = tmp_path.parent / f"outside-{escape}.json"
    shutil.copyfile(DATA_DIR / STRUCTURE, outside)
    if escape == "symlink":
        (tmp_path / "link.json").symlink_to(outside)
    target = {
        "dotdot": f"../{outside.name}",
        "absolute": str(outside),
        "symlink": "link.json",
    }[escape]
    escape_manifest = _package(
        tmp_path,
        manifest_change=lambda m: m["files"][0].update(path=target),
        fix_digest=False,
    )
    # 逃逸判定先于读取
    error = _raises(partial(_load, escape_manifest), "validation_failed", "files/0/path")
    assert str(outside) not in error.message  # 不泄露本地路径


def test_rejects_unreadable_package(tmp_path: Path) -> None:
    absent = _package(
        tmp_path,
        manifest_change=lambda m: m["files"][1].update(path="absent.json"),
        fix_digest=False,
    )
    error = _raises(partial(_load, absent), "resource_not_found", "files/1")
    assert str(tmp_path) not in error.message  # 不泄露本地路径
    _raises(
        partial(
            load_municipal_registry,
            tmp_path / "absent-manifest.json",
            registry_version=VERSION,
        ),
        "resource_not_found",
        "manifest",
    )


@pytest.mark.parametrize(
    ("broken", "code"),
    [row[1:] for row in UNPARSEABLE_FILES],
    ids=[row[0] for row in UNPARSEABLE_FILES],
)
def test_rejects_unparseable_registered_file(tmp_path: Path, broken: str, code: str) -> None:
    _package(tmp_path)
    (tmp_path / STRUCTURE).write_text(broken, encoding="utf-8")
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    manifest["files"][0]["sha256"] = _digest(tmp_path / STRUCTURE)  # 摘要相符后才到解析
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    # 不可解析自然落 CanonicalizationError，不改包
    with pytest.raises(CanonicalizationError) as excinfo:
        _load(tmp_path / "manifest.json")
    assert excinfo.value.code == code
