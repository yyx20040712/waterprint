"""WP1 EngineeringQuantity 契约测试：量化、pint Decimal 换算、policy 与 DTO 边界。

覆盖:  hashing §3.1（规范形/未知值）、§3.2（policy）、§3.3（输入侧/换算）、
       §3.4（结果侧）、§11 Q01～Q12 向量（Q10～Q12 的手写期望 S4a2 补齐）；
       H-O04 value 文本长度上限；§12.1.1 八输入 DTO 与 QuantizationReport。
期望来源: 公开向量文件的手写期望（Q10／Q11 的规范字节与摘要由 WP1 S4a2 批工具
       gen_expected.py 独立生成，不入库：stdlib 序列化＋外部 sha256sum；Q12 为拒绝码），
       不取自产品代码。
"""

from __future__ import annotations

import json
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from waterprint.contracts.canonical_json import canonicalize_json
from waterprint.contracts.engineering_quantity import (
    EngineeringQuantity,
    EngineeringQuantityPolicy,
    EngineeringValueError,
    QuantityPolicyRef,
    QuantizationReport,
    RawQuantityInput,
    ResultQuantizationInput,
    quantize_result_quantity,
    quantize_user_quantity,
)

VECTOR_FILE = Path(__file__).parent / "vectors" / "hashing_v1.json"


def _vectors() -> dict[str, object]:
    return json.loads(VECTOR_FILE.read_text(encoding="utf-8"))


def _policy(
    scale: int, unit: str = "m", dimension: str = "length", **opts: object
) -> EngineeringQuantityPolicy:
    mode = str(opts.get("mode", "user_version_creation"))
    bounds = opts.get("bounds", (None, None))
    excess = "quantize_and_echo" if mode == "user_version_creation" else "reject"
    return EngineeringQuantityPolicy(
        policy_id="test.field",
        policy_version="1.0.0",
        definition_status="resolved",
        scale=scale,
        allowed_scales=[scale],
        unit=unit,
        dimension=dimension,
        rounding_mode="half_even",
        minimum_value=bounds[0],  # type: ignore[arg-type]
        maximum_value=bounds[1],  # type: ignore[arg-type]
        excess_precision=excess,
    )


def _quantize(decimal_text: str, scale: int, **opts: object) -> object:
    raw = RawQuantityInput(
        field_path="/x",
        input_decimal=decimal_text,
        unit=str(opts.get("input_unit", "m")),
    )
    policy = _policy(
        scale,
        unit=str(opts.get("policy_unit", "m")),
        dimension=str(opts.get("dimension", "length")),
        mode=opts.get("mode", "user_version_creation"),
        bounds=opts.get("bounds", (None, None)),
    )
    return quantize_user_quantity(raw, policy)


def _quantize_vector(vector_input: dict[str, object]) -> object:
    return _quantize(
        str(vector_input["decimal_text"]),
        int(vector_input["scale"]),
        input_unit=str(vector_input.get("unit", "m")),
        policy_unit=str(vector_input.get("unit", "m")),
        dimension=str(vector_input.get("dimension", "length")),
        mode=str(vector_input.get("mode", "user_version_creation")),
        bounds=(  # type: ignore[arg-type]
            vector_input.get("minimum_value"),
            vector_input.get("maximum_value"),
        ),
    )


# ── Q01～Q12 公开向量（hashing §11；Q10～Q12 为 a6 增补，S4a2 补入手写期望）──────
def _vector_quantity(vector: dict) -> EngineeringQuantity:
    """值对象边界向量（Q09／Q10／Q12）：input 即四字段。"""
    return EngineeringQuantity(
        value=vector["input"]["value"],  # type: ignore[arg-type]
        scale=int(vector["input"]["scale"]),
        unit=str(vector["input"]["unit"]),
        dimension=str(vector["input"]["dimension"]),
    )


def test_q_vectors_quantize_and_errors() -> None:
    for vector in _vectors()["engineering_quantity_vectors"]:
        vid = vector["id"]
        if vid == "Q06":
            continue  # 多输入同值向量单测覆盖（test_q06...)
        if "value" in vector["input"]:  # 值对象边界（Q09 非法整数串、Q10 unknown、Q12 超硬上限）
            if "expected_error" in vector:
                with pytest.raises(EngineeringValueError) as excinfo:
                    _vector_quantity(vector)
                assert excinfo.value.code == vector["expected_error"], vid
                continue
            quantity = _vector_quantity(vector)
        elif "expected_output" in vector:
            quantity, report = _quantize_vector(vector["input"])
            assert isinstance(report, QuantizationReport)
            for key, value in vector["expected_output"].items():
                assert getattr(quantity, key) == value, (vid, key)
        elif vid == "Q06":
            inputs = vector["input"]
            results = []
            for text in inputs["decimal_texts"]:
                entry = dict(inputs)
                entry["decimal_text"] = text
                quantity, report = _quantize(entry)
                results.append(quantity)
                assert report.changed is True, vid
            assert results[0] == results[1], vid
            assert vector["expected_output"]["quantized_values_equal"] is True
        else:
            with pytest.raises(EngineeringValueError) as excinfo:
                _quantize_vector(vector["input"])
            assert excinfo.value.code == vector["expected_error"], vid


def test_q05_negative_zero_changed_is_false() -> None:
    quantity, report = _quantize("-0.00", 2)
    assert quantity.value == "0"
    assert report.changed is False  # 值等于 0，仅文本形态不同


def test_q06_distinct_inputs_same_quantized_value() -> None:
    first, report_first = _quantize("1.00000000001", 10)
    second, report_second = _quantize("1.00000000002", 10)
    assert first == second == EngineeringQuantity(
        value="10000000000", scale=10, unit="m", dimension="length"
    )
    assert report_first.changed is True and report_second.changed is True


# ── Q10～Q12（a6 登记；S1 落为行为断言，公开向量期望 S4a2 补齐）────────────
def _sha256sum(data: bytes) -> str:
    """独立摘要复核：外部 sha256sum 二进制，不经产品哈希路径（test-plan §2.1.2）。"""
    result = subprocess.run(["sha256sum"], input=data, capture_output=True, check=True)
    return result.stdout.decode("ascii").split()[0]


def test_q10_q11_expected_output_canonical_bytes_and_digest() -> None:
    """hashing §11 a6 增补行：Q10 value=null 完整四字段 canonical；Q11 scale=24 接受。

    期望输出对象＝EngineeringQuantity 的 JSON 规范形（四字段）；手写期望取自向量文件
    （expected_canonical_utf8／expected_canonical_hex／expected_sha256，独立生成），用例内
    另以外部 sha256sum 对产品 canonical 字节复核一次；无域标签。
    """
    vectors = {vector["id"]: vector for vector in _vectors()["engineering_quantity_vectors"]}
    assert list(vectors) == [f"Q{n:02d}" for n in range(1, 13)]  # 公开向量全集恰 12 条
    outputs = {
        "Q10": _vector_quantity(vectors["Q10"]).model_dump(mode="json"),
        "Q11": _quantize_vector(vectors["Q11"]["input"])[0].model_dump(mode="json"),
    }
    for vid, output in outputs.items():
        vector = vectors[vid]
        assert output == vector["expected_output"], vid
        canonical = canonicalize_json(output)
        assert canonical == vector["expected_canonical_utf8"].encode("utf-8"), vid
        assert canonical == bytes.fromhex(vector["expected_canonical_hex"]), vid
        assert _sha256sum(canonical) == vector["expected_sha256"], vid
    assert outputs["Q10"]["value"] is None and outputs["Q11"]["scale"] == 24


def test_q12_scale_25_rejected_with_stable_code_and_no_output() -> None:
    """hashing §11 a6 增补行：Q12 scale=25 在任何幂/Decimal 计算前拒绝（拒绝向量只带 expected_error）。"""
    vector = next(v for v in _vectors()["engineering_quantity_vectors"] if v["id"] == "Q12")
    assert set(vector) == {"expected_error", "id", "independent_check", "input", "note"}
    with pytest.raises(EngineeringValueError) as excinfo:
        _vector_quantity(vector)
    assert excinfo.value.code == vector["expected_error"] == "canonical_resource_limit"
    assert excinfo.value.message  # 非空、面向人


def test_q10_null_value_canonical_form() -> None:
    quantity = EngineeringQuantity(
        value=None, scale=6, unit="m", dimension="length"
    )
    dumped = quantity.model_dump(mode="json")
    assert dumped["value"] is None
    assert dumped == {
        "value": None,
        "scale": 6,
        "unit": "m",
        "dimension": "length",
    }
    assert canonicalize_json(dumped) == (
        b'{"dimension":"length","scale":6,"unit":"m","value":null}'
    )


def test_q11_scale_24_accepted() -> None:
    quantity, _ = _quantize("0.000000000000000000000001", 24)
    assert quantity.value == "1"
    assert quantity.scale == 24


def test_q12_scale_25_rejected_before_any_scaling() -> None:
    with pytest.raises(EngineeringValueError) as excinfo:
        EngineeringQuantity(value="1", scale=25, unit="m", dimension="length")
    assert excinfo.value.code == "canonical_resource_limit"
    with pytest.raises(EngineeringValueError):
        _policy(25)


# ── H-O04：value 文本长度上限 256（主控批准 2026-11-23）────────────────────
def test_value_text_length_limit() -> None:
    digits = "9" * 256
    quantity = EngineeringQuantity(
        value=digits, scale=0, unit="m", dimension="length"
    )
    assert quantity.value == digits
    with pytest.raises(EngineeringValueError) as excinfo:
        EngineeringQuantity(value="9" * 257, scale=0, unit="m", dimension="length")
    assert excinfo.value.code == "canonical_resource_limit"


# ── 规范形与 registry 一致性（hashing §3.1/§3.2.2）─────────────────────────
@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("0", True),
        ("123456789", True),
        ("-42", True),
        ("001", False),
        ("+1", False),
        ("-0", False),
        ("1.5", False),
        ("1e3", False),
        (" 1", False),
    ],
)
def test_value_grammar(value: str, ok: bool) -> None:
    if ok:
        EngineeringQuantity(value=value, scale=3, unit="m", dimension="length")
    else:
        with pytest.raises(EngineeringValueError) as excinfo:
            EngineeringQuantity(value=value, scale=3, unit="m", dimension="length")
        assert excinfo.value.code == "engineering_quantity_noncanonical_integer"


def test_unit_dimension_registry_consistency() -> None:
    EngineeringQuantity(value="1", scale=3, unit="deg", dimension="plane_angle")
    EngineeringQuantity(value="1", scale=3, unit="", dimension="dimensionless")
    with pytest.raises(EngineeringValueError) as excinfo:
        EngineeringQuantity(value="1", scale=3, unit="m", dimension="flow")
    assert excinfo.value.code == "engineering_policy_mismatch"
    with pytest.raises(EngineeringValueError):
        EngineeringQuantity(value="1", scale=3, unit="kW", dimension="length")
    with pytest.raises(EngineeringValueError):
        EngineeringQuantity(value="1", scale=3, unit="m", dimension="lengthess")


def test_scale_must_be_strict_int() -> None:
    with pytest.raises(EngineeringValueError) as excinfo:
        EngineeringQuantity(value="1", scale=True, unit="m", dimension="length")
    assert excinfo.value.code == "engineering_policy_mismatch"
    with pytest.raises(Exception):
        EngineeringQuantity(value="1", scale="3", unit="m", dimension="length")


def test_quantity_frozen_and_forbids_extra() -> None:
    quantity = EngineeringQuantity(value="1", scale=3, unit="m", dimension="length")
    with pytest.raises(Exception):
        quantity.value = "2"  # type: ignore[misc]
    with pytest.raises(Exception):
        EngineeringQuantity(
            value="1", scale=3, unit="m", dimension="length", extra="x"
        )


# ─§3.3 pint Decimal 换算（实验在案；精确有理量化）─────────────────────────
def test_unit_conversion_mm_to_m_exact() -> None:
    quantity, report = _quantize("1000", 3, input_unit="mm")
    assert (quantity.value, quantity.unit) == ("1000", "m")  # 1.000 m
    assert report.changed is False  # 等价单位换算不置 changed


def test_unit_conversion_m3_per_d_exact_rational() -> None:
    quantity, report = _quantize(
        "86400", 0, input_unit="m3/d", policy_unit="m3/s", dimension="flow"
    )
    assert quantity.value == "1"
    assert report.changed is False
    quantity2, report2 = _quantize(
        "1", 6, input_unit="m3/d", policy_unit="m3/s", dimension="flow"
    )
    assert quantity2.value == "12"  # 0.0000115740… half-even → 0.000012
    assert report2.changed is True


def test_unit_conversion_repeating_tie_half_even_canary() -> None:
    # 129600/86400 = 1.5 恰在 scale 0 的 half-even 决胜位——被截断的 pint
    # 近似因子会把 1.4999… 量化成 1；精确有理路径必须得到 2（缺陷探针）。
    quantity, _ = _quantize(
        "129600", 0, input_unit="m3/d", policy_unit="m3/s", dimension="flow"
    )
    assert quantity.value == "2"
    down, _ = _quantize(
        "43200", 0, input_unit="m3/d", policy_unit="m3/s", dimension="flow"
    )
    assert down.value == "0"  # 0.5 → 决胜到偶数 0


def test_unit_conversion_g_per_m3_identity() -> None:
    quantity, report = _quantize(
        "3", 3, input_unit="g/m3", policy_unit="mg/L", dimension="concentration"
    )
    assert (quantity.value, quantity.unit, report.changed) == ("3000", "mg/L", False)


def test_input_unit_must_be_in_dimension_whitelist() -> None:
    with pytest.raises(EngineeringValueError) as excinfo:
        _quantize("1", 3, input_unit="kW")
    assert excinfo.value.code == "engineering_policy_mismatch"
    with pytest.raises(EngineeringValueError):
        _quantize("1", 3, input_unit="m3/d")  # m 的白名单不含 m3/d


# ── §3.4 结果侧量化 ───────────────────────────────────────────────────────
def test_quantize_result_float_exact_binary_value() -> None:
    policy = _policy(3)
    quantity = quantize_result_quantity(
        ResultQuantizationInput(field_path="/r", value=0.1), policy
    )
    assert quantity.value == "100"  # Decimal.from_float(0.1)=0.1000…精确二进制值


def test_quantize_result_decimal_and_tie() -> None:
    assert (
        quantize_result_quantity(
            ResultQuantizationInput(field_path="/r", value=Decimal("2.5")), _policy(0)
        ).value
        == "2"
    )
    assert (
        quantize_result_quantity(
            ResultQuantizationInput(field_path="/r", value=Decimal("3.5")), _policy(0)
        ).value
        == "4"
    )


def test_quantize_result_rejects_nonfinite_and_range() -> None:
    with pytest.raises(EngineeringValueError) as excinfo:
        quantize_result_quantity(
            ResultQuantizationInput(field_path="/r", value=float("nan")), _policy(3)
        )
    assert excinfo.value.code == "engineering_result_contract_violation"
    with pytest.raises(EngineeringValueError) as excinfo2:
        quantize_result_quantity(
            ResultQuantizationInput(field_path="/r", value=Decimal("99")),
            _policy(1, bounds=(None, "12")),
        )
    assert excinfo2.value.code == "engineering_result_contract_violation"


# ── §3.3 超精度策略与范围检查 ─────────────────────────────────────────────
def test_registry_reject_mode_and_user_echo_mode() -> None:
    with pytest.raises(EngineeringValueError) as excinfo:
        _quantize("1.25", 1, mode="registry_default")
    assert excinfo.value.code == "engineering_registry_precision_exceeded"
    quantity, report = _quantize("1.25", 1)
    assert (quantity.value, report.changed) == ("12", True)


def test_quantize_then_range_check_inclusive() -> None:
    quantity, _ = _quantize("1.2", 1, bounds=(None, "12"))
    assert quantity.value == "12"
    with pytest.raises(EngineeringValueError) as excinfo:
        _quantize("1.26", 1, bounds=(None, "12"))
    assert excinfo.value.code == "engineering_value_out_of_range"


# ── §12.1.1 输入 DTO 与 QuantizationReport ────────────────────────────────
def test_raw_quantity_input_grammar() -> None:
    RawQuantityInput(field_path="/x", input_decimal="-0.5", unit="m")
    for bad in ("+1", "1e5", " 1", "1.", ".5", "NaN", "Infinity", "1.2.3", "01"):
        with pytest.raises(Exception):
            RawQuantityInput(field_path="/x", input_decimal=bad, unit="m")


def test_report_six_fields_exactly() -> None:
    quantity, report = _quantize("1.25", 1)
    assert set(report.model_dump(mode="json")) == {
        "field_path",
        "policy_id",
        "policy_version",
        "input_decimal",
        "quantized_value",
        "changed",
    }
    assert report.field_path == "/x"
    assert report.policy_id == "test.field"
    assert report.policy_version == "1.0.0"
    assert report.input_decimal == "1.25"
    assert report.quantized_value == quantity


def test_policy_ref_and_pending_status_rules() -> None:
    QuantityPolicyRef(policy_id="layout.point2.x", policy_version="1.0.0")
    with pytest.raises(Exception):
        QuantityPolicyRef(policy_id="parameter.<spec_key>.input", policy_version="1.0.0")
    with pytest.raises(Exception):
        EngineeringQuantityPolicy(
            policy_id="p", policy_version="1.0", definition_status="resolved",
            scale=3, allowed_scales=[3], unit="m", dimension="length",
            rounding_mode="half_up", minimum_value=None, maximum_value=None,
            excess_precision="quantize_and_echo",
        )
    with pytest.raises(Exception):
        EngineeringQuantityPolicy(
            policy_id="p", policy_version="1.0.0", definition_status="resolved",
            scale=3, allowed_scales=[2, 3], unit="m", dimension="length",
            rounding_mode="half_even", minimum_value=None, maximum_value=None,
            excess_precision="quantize_and_echo",
        )


# ── §12.4.2 深冻结（S6-R B1 整改）：allowed_scales 不可变序列 ─────────────
def test_policy_allowed_scales_immutable_sequence() -> None:
    policy = EngineeringQuantityPolicy(
        policy_id="layout.point2.x", policy_version="1.0.0",
        definition_status="resolved", scale=3, allowed_scales=[3], unit="m",
        dimension="length", rounding_mode="half_even", minimum_value=None,
        maximum_value=None, excess_precision="quantize_and_echo")
    assert policy.allowed_scales == (3,)  # list 输入照常装载，存储 tuple
    with pytest.raises((TypeError, AttributeError)):
        policy.allowed_scales.append(4)  # 预审 B1 反例：原地追加必须拒绝
    assert policy.model_dump(mode="json")["allowed_scales"] == [3]
