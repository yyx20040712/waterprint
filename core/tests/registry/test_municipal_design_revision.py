"""WP1 municipal 注册边界契约测试：多实例身份与边端口（按注册表的 DesignRevision 载荷校验）。

输入:  入库数据包 data/municipal（只读）＋合成 DesignRevision JSON 载荷
输出:  断言结果（REG 5/6：同类型实例独立、身份不由 instance_id／label 推断、边端口
       缺失或方向不符带码、重复 instance_id、改类型须重新校验、版本／类型未知、
       形状不合规自然落模型校验）；夹具绝不向仓内写文件
覆盖:  test-plan §2.8 REG 5、6；registry-boundary §1.1.1/§1.2/§5.1/§5.2；
       主控裁定 C-10.10（载荷进、不可变模型出）；拆分见 C-13 第 7 条。
"""

from __future__ import annotations

import importlib.util
import uuid
from collections.abc import Mapping
from functools import partial
from pathlib import Path
from types import MappingProxyType, ModuleType
from typing import Any

import pytest
from pydantic import ValidationError

from waterprint.contracts.design_schema import DesignRevision
from waterprint.registry.municipal import MunicipalRegistry
from waterprint.registry.municipal_design_revision import validate_design_revision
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
MANIFEST: Path = _FIXTURES.MANIFEST
VERSION: str = _FIXTURES.VERSION
_load = _FIXTURES.load
_raises = _FIXTURES.expect_error


@pytest.fixture(scope="module")
def registry() -> MunicipalRegistry:
    return _load(MANIFEST)


A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"
X1 = "33333333-3333-4333-8333-333333333333"
X2 = "33333333-3333-4333-8333-444444444444"


def _instance(
    instance_id: str,
    unit_type: str,
    label: str,
    parameters: dict[str, object] | None = None,
    count: int = 2,
) -> dict[str, Any]:
    return {
        "instance_id": instance_id,
        "unit_type": unit_type,
        "registry_version": VERSION,
        "label_zh": label,
        "parameters": parameters or {},
        "installation": {
            "counts": {"n": count},
            "dimensions": {
                "depth": {"value": "5000", "scale": 3, "unit": "m", "dimension": "length"},
            },
        },
    }


def _edge(
    source: str, source_port: str, target: str, target_port: str, stream: str = "WATER"
) -> dict[str, Any]:
    return {
        "edge_id": str(uuid.uuid4()),
        "source_instance_id": source,
        "source_port": source_port,
        "target_instance_id": target,
        "target_port": target_port,
        "stream_type": stream,
    }


def _payload(
    instances: list[dict[str, Any]], edges: list[dict[str, Any]], version: str = VERSION
) -> dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "design_revision_id": str(uuid.uuid4()),
        "design_id": str(uuid.uuid4()),
        "project_id": str(uuid.uuid4()),
        "revision": 1,
        "created_at": "2026-11-23T08:00:00.000000Z",
        "process_hash": "ab" * 32,
        "registry_version": version,
        "instances": [{**item, "registry_version": version} for item in instances],
        "edges": edges,
        "boundaries": [],
        "boundary_signature": "cd" * 32,
        "process_assumptions": {},
        "method_selections": [],
    }


def _coded(registry: MunicipalRegistry, payload: object, code: str, path: str) -> RegistryError:
    return _raises(partial(validate_design_revision, registry, payload), code, path)


def _accepted(registry: MunicipalRegistry, payload: Mapping[str, Any]) -> DesignRevision:
    """通过校验的口径：两次调用结果全等，且返回对象与其 JSON 往返全等（载荷进、模型出）。"""
    checked = validate_design_revision(registry, payload)
    assert validate_design_revision(registry, payload) == checked
    assert DesignRevision.model_validate_json(checked.model_dump_json()) == checked
    return checked


def test_same_type_instances_stay_independent(registry: MunicipalRegistry) -> None:
    payload = _payload(
        [
            _instance(A, "aao_bioreactor", "AAO 一组", {"n": 2, "tag": "甲"}, count=2),
            _instance(B, "aao_bioreactor", "AAO 二组", {"n": 3, "tag": "乙"}, count=3),
        ],
        [_edge(A, "out", B, "in")],
    )
    checked = _accepted(registry, payload)
    assert [dict(item.parameters) for item in checked.instances] == [
        {"n": 2, "tag": "甲"}, {"n": 3, "tag": "乙"}]
    assert [dict(item.installation.counts) for item in checked.instances] == [{"n": 2}, {"n": 3}]
    assert [item["instance_id"] for item in payload["instances"]] == [A, B]  # 入参未被改写或合并


def test_accepts_any_mapping_payload(registry: MunicipalRegistry) -> None:
    payload = _payload(
        [
            _instance(A, "aao_bioreactor", "AAO 一组", {"n": 2, "tag": "甲"}, count=2),
            _instance(B, "aao_bioreactor", "AAO 二组", {"n": 3, "tag": "乙"}, count=3),
        ],
        [_edge(A, "out", B, "in")],
    )
    _accepted(registry, MappingProxyType(payload))  # 入参口径＝任意 Mapping（不限于 dict）


def test_identity_never_inferred_from_instance_id_or_label(registry: MunicipalRegistry) -> None:
    # 同 label、instance_id 仅末段不同：两条边分别只对各自声明类型合法
    _accepted(registry, _payload(
        [
            _instance(X1, "radial_flow_primary_clarifier", "池"),
            _instance(X2, "gravity_sludge_thickener", "池"),
        ],
        [_edge(X1, "sludge_out", X2, "in", "SLUDGE"), _edge(X2, "sup", X1, "in", "SLUDGE")]))
    # stream_type↔fluid 映射与边界匹配无契约：WP1 不得自创判定（端口存在且方向符即通过）
    _accepted(registry, _payload(
        [_instance(A, "aao_bioreactor", "甲"), _instance(B, "uv_disinfection", "乙")],
        [_edge(A, "out", B, "in", "SLUDGE")]))


@pytest.mark.parametrize(("source_port", "target_port", "path"), [
    ("sup", "in", "edges/0/source_port"),
    ("out", "sup", "edges/0/target_port"),
    ("in", "in", "edges/0/source_port"),
    ("out", "out", "edges/0/target_port"),
])
def test_edge_port_mismatch_is_coded(
    registry: MunicipalRegistry, source_port: str, target_port: str, path: str
) -> None:
    payload = _payload([_instance(A, "aao_bioreactor", "甲"), _instance(B, "aao_bioreactor", "乙")],
                       [_edge(A, source_port, B, target_port)])
    error = _coded(registry, payload, "instance_type_mismatch", path)
    assert source_port in error.message or target_port in error.message


def test_duplicate_instance_id_and_retype_are_coded(registry: MunicipalRegistry) -> None:
    first = _instance(A, "aao_bioreactor", "甲")
    duplicated = _payload([first, _instance(B, "radial_flow_primary_clarifier", "乙"), dict(first)],
                          [_edge(A, "out", B, "in")])
    # 载荷带重复项
    assert A in _coded(
        registry, duplicated, "duplicate_instance_id", "instances/2/instance_id"
    ).message
    instances = [_instance(A, "aao_bioreactor", "甲"), _instance(B, "sludge_blending", "乙")]
    edges = [_edge(A, "sludge_out", B, "in_bio", "SLUDGE")]
    original = _accepted(registry, _payload(instances, edges))
    retyped = _payload([_instance(A, "cass_bioreactor", "甲"), instances[1]], edges)
    assert original.instances[0].unit_type == "aao_bioreactor"  # 改类型形成新载荷，不是对原版本改名
    _coded(registry, retyped, "instance_type_mismatch", "edges/0/source_port")  # 须重新校验
    _accepted(registry, _payload(
        [_instance(A, "sludge_recirculation_high_rate_clarifier", "甲"), instances[1]], edges))


def test_unknown_version_or_type_is_coded(registry: MunicipalRegistry) -> None:
    _coded(registry, _payload([_instance(A, "aao_tank", "甲")], []),
           "unknown_unit_type", "instances/0/unit_type")
    _coded(registry,
           _payload([_instance(A, "aao_bioreactor", "甲")], [], version="municipal-numeric-9.9"),
           "unknown_registry_version", "instances/0/registry_version")
    _coded(registry,
           _payload([_instance(A, "aao_tank", "甲"), _instance(B, "aao_bioreactor", "乙")], []),
           "unknown_unit_type", "instances/0/unit_type")  # 判定次序：类型按实例序
    _coded(registry,
           _payload([_instance(A, "aao_tank", "甲")], [], version="municipal-numeric-9.9"),
           "unknown_registry_version", "instances/0/registry_version")  # 版本先于类型


def test_payload_shape_errors_fall_to_model_not_coded(registry: MunicipalRegistry) -> None:
    good = _payload([_instance(A, "aao_bioreactor", "甲"), _instance(B, "uv_disinfection", "乙")],
                    [_edge(A, "out", B, "in")])
    first, second = good["instances"]
    shapes = (  # 形状不合规不在模型前扫描自判：一律自然落 L0 ValidationError
        [good],
        None,
        {key: value for key, value in good.items() if key != "process_hash"},
        {**good, "instances": [first, 5]},  # 非 Mapping 条目
        # 非字符串 ID
        {
            **good,
            "instances": [{**first, "instance_id": 7}, {**second, "instance_id": 7}],
        },
        {**good, "instances": {"a": first}},  # 非列表
        {**good, "edges": [_edge(X1, "out", A, "in")]},  # 端点悬空
    )
    for payload in shapes:
        with pytest.raises(ValidationError):  # 端点悬空＝L0 拒绝，非本函数带码拒绝
            validate_design_revision(registry, payload)
    duplicated = _payload([first, second, dict(first)], [_edge(X1, "out", A, "in")])
    _coded(
        registry, duplicated, "duplicate_instance_id", "instances/2/instance_id"
    )  # 前扫描先于形状校验
