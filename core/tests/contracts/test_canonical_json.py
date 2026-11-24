"""WP1 canonical JSON 契约测试：公开向量、严格解析、域注册、资源上限与独立复核。

覆盖:  hashing §2（canonical v1 规范/拒绝规则）、§4.1（域标签注册表）、
       §11（V/R/D 向量组）；H-O04 资源上限（主控 2026-11-23 批准）；
       独立复核=外部 sha256sum 二进制（不 import 产品摘要路径）。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from waterprint.contracts.canonical_json import (
    CanonicalizationError,
    DigestResult,
    HashDomain,
    canonicalize_json,
    hash_semantic,
    parse_json_strict,
)

VECTOR_FILE = Path(__file__).parent / "vectors" / "hashing_v1.json"
SAFE_INT = 9007199254740991  # I-JSON 安全整数界（hashing §2.2）


def _vectors() -> dict[str, object]:
    return json.loads(VECTOR_FILE.read_text(encoding="utf-8"))


def _sha256sum(data: bytes) -> str:
    """独立摘要复核：外部 sha256sum 二进制，不经产品哈希路径（test-plan §2.1.2）。"""
    result = subprocess.run(
        ["sha256sum"], input=data, capture_output=True, check=True
    )
    return result.stdout.decode("ascii").split()[0]


def _expect_code(excinfo: pytest.ExceptionInfo[CanonicalizationError], code: str) -> None:
    assert excinfo.value.code == code, excinfo.value


# ── 向量文件自证：124 唯一 ID＋profile（test-plan §2.1.1；S1=101＋S2b 新增 20：
#    H14～H19/H21～H29/F02-COUNTEREXAMPLE/H20，TP-O02 编号分配与十二槽修订；
#    S4a2 新增 3：Q10～Q12 的手写期望补齐）──
def test_vector_file_profile_and_unique_count() -> None:
    data = _vectors()
    profile = data["canonical_profile"]
    assert profile["canonical_version"] == "jcs-rfc8785/v1"
    assert profile["hash_algorithm"] == "sha256"
    assert profile["profile"] == "jcs-rfc8785+sha256/v1"
    ids: list[str] = []
    for _key, value in data.items():
        if isinstance(value, list):
            ids += [item["id"] for item in value if isinstance(item, dict) and "id" in item]
        elif isinstance(value, dict) and "id" in value:
            ids.append(value["id"])
    assert len(ids) == len(set(ids)) == 124


def test_valid_vectors_canonical_bytes() -> None:
    for vector in _vectors()["canonical_valid_vectors"]:
        got = canonicalize_json(vector["input_json"])
        expected = bytes.fromhex(vector["expected_canonical_hex"])
        assert got == expected, (vector["id"], got)


def test_valid_vectors_raw_digest_no_domain() -> None:
    for vector in _vectors()["canonical_valid_vectors"]:
        got = canonicalize_json(vector["input_json"])
        assert _sha256sum(got) == vector["expected_sha256"], vector["id"]


def _domain_of(hash_name: str) -> HashDomain:
    """向量 hash_name（可含 .kind）→ 注册 HashDomain。"""
    purpose, _, kind = hash_name.partition(".")
    return HashDomain(purpose=purpose, kind=kind or None)


def test_semantic_vectors_domain_digest() -> None:
    for vector in _vectors()["semantic_hash_vectors"]:
        domain = _domain_of(vector["hash_name"])
        result = hash_semantic(domain, vector["input"])
        assert isinstance(result, DigestResult)
        assert result.value == vector["expected_sha256"], vector["id"]
        assert result.domain_label == vector["domain_label"], vector["id"]
        assert result.canonical_version == "jcs-rfc8785/v1"
        assert result.hash_algorithm == "sha256"
        assert canonicalize_json(vector["input"]) == bytes.fromhex(
            vector["expected_canonical_hex"]
        )


def test_semantic_vectors_independent_sha256sum() -> None:
    for vector in _vectors()["semantic_hash_vectors"]:
        payload = vector["domain_label"].encode("ascii") + b"\0" + bytes.fromhex(
            vector["expected_canonical_hex"]
        )
        assert _sha256sum(payload) == vector["expected_sha256"], vector["id"]


def test_domain_separation_d01_same_bytes_different_digest() -> None:
    data = _vectors()
    semantic = data["semantic_hash_vectors"]
    process = next(v for v in semantic if v["id"] == "D01-PROCESS")
    case = next(v for v in semantic if v["id"] == "D01-CASE")
    assert {process["id"], case["id"]} == {"D01-PROCESS", "D01-CASE"}
    assert process["expected_canonical_hex"] == case["expected_canonical_hex"]
    assert process["expected_sha256"] != case["expected_sha256"]


# ── 拒绝向量 R01～R12（hashing §2.5 稳定 code）─────────────────────────────
def test_rejection_vectors() -> None:
    domain = HashDomain(purpose="process_hash")
    cases: list[tuple[str, object, object]] = [
        ("R01", float("nan"), canonicalize_json),
        ("R02", float("inf"), canonicalize_json),
        ("R03", float("-inf"), canonicalize_json),
        ("R04", "\ud800", canonicalize_json),
        ("R05", {"\ud800": 1}, canonicalize_json),
        ("R06", 2**53 + 1, canonicalize_json),
        ("R07", 2**64 + 1, canonicalize_json),
        ("R08", 10**400, canonicalize_json),
        ("R09", 2**53, canonicalize_json),
        ("R10", 2**64, canonicalize_json),
        ("R11", {1: "x"}, canonicalize_json),
        ("R12", {"x": 1.0}, lambda v: hash_semantic(domain, v)),
    ]
    expected = {vector["id"]: vector["expected_error"]
                for vector in _vectors()["canonical_rejection_vectors"]}
    for vid, value, call in cases:
        with pytest.raises(CanonicalizationError) as excinfo:
            call(value)
        _expect_code(excinfo, expected[vid])


def test_rejection_before_any_digest() -> None:
    with pytest.raises(CanonicalizationError):
        hash_semantic(HashDomain(purpose="case_hash"), {"x": float("nan")})


# ── 严格原始 JSON 解析入口（hashing §2.2/§2.5）────────────────────────────
def test_parse_json_strict_duplicate_key() -> None:
    with pytest.raises(CanonicalizationError) as excinfo:
        parse_json_strict(b'{"a": 1, "a": 2}')
    _expect_code(excinfo, "canonical_duplicate_key")


def test_parse_json_strict_non_finite_literals() -> None:
    for raw in (b'{"x": NaN}', b'{"x": Infinity}', b"[1e999]"):
        with pytest.raises(CanonicalizationError) as excinfo:
            parse_json_strict(raw)
        _expect_code(excinfo, "canonical_non_finite_number")


def test_parse_json_strict_lone_surrogate_escape() -> None:
    for raw in (b'"\\ud800"', b'{"\\ud800": 1}'):
        with pytest.raises(CanonicalizationError) as excinfo:
            parse_json_strict(raw)
        _expect_code(excinfo, "canonical_lone_surrogate")


def test_parse_json_strict_roundtrip_value() -> None:
    assert parse_json_strict(b'{"b": [1, 2.5], "a": "x"}') == {
        "a": "x",
        "b": [1, 2.5],
    }


def test_parse_json_strict_safe_integer_boundary() -> None:
    assert parse_json_strict(str(SAFE_INT).encode("ascii")) == SAFE_INT
    with pytest.raises(CanonicalizationError) as excinfo:
        parse_json_strict(str(SAFE_INT + 1).encode("ascii"))
    _expect_code(excinfo, "canonical_integer_out_of_range")


def test_parse_json_strict_rejects_str_with_bom() -> None:
    with pytest.raises(CanonicalizationError):
        parse_json_strict('\ufeff{"a": 1}'.encode())


# ── parse 专属错误码 canonical_malformed_json（主控裁定 C-12，S4a 契约补齐）────
# 别名退役：此前「输入不是合法 UTF-8」与「不是合法 JSON 文档」两支以
# canonical_unsupported_type 承载（integration-notes §7.8 第 5 条）。
def test_parse_json_strict_malformed_json_code() -> None:
    """JSON 语法错误／BOM／非代理项的非法 UTF-8 → canonical_malformed_json（hashing §2.5）。"""
    syntax = (b'{"a": 1', b"[1,]", b"", b" ", b"nul", b'{"a": 1} x', b"01", b"'x'",
              '\ufeff{"a": 1}'.encode("utf-8"))
    utf8 = (b"\xff", b'"\xc3"', b"\xc3(", b"\x80", b"\xc0\xaf", b"\xf4\x90\x80\x80",
            b'"\xff\xed\xa0\x80"', b'"\xed\xa0"', b'"\xc3\xed\xa0\x80"')
    for raw in (*syntax, *utf8):
        with pytest.raises(CanonicalizationError) as excinfo:
            parse_json_strict(raw)
        _expect_code(excinfo, "canonical_malformed_json")
        assert excinfo.value.message, raw


def test_parse_json_strict_encoded_surrogate_bytes_are_lone_surrogate() -> None:
    """原始字节中的编码代理项（ED A0 80 等 CESU-8 形态）→ canonical_lone_surrogate（§2.5 第 2 行）。

    S1 以异常 reason 文本含 "surrogate" 判定，但 CPython 严格解码器对此给出
    "invalid continuation byte"，该分支从未触达；S4a 改为失败路径上
    errors="surrogatepass" 二次解码判定（主控授权）。
    """
    for raw in (b"\xed\xa0\x80", b'"\xed\xa0\x80"', b'{"\xed\xb0\x80": 1}',
                b"\xed\xa0\x80\xed\xb0\x80", b'"x\xed\xaf\xbf"', b'{"\xed\xa0\x80\x00": 1}'):
        with pytest.raises(CanonicalizationError) as excinfo:
            parse_json_strict(raw)
        _expect_code(excinfo, "canonical_lone_surrogate")


def test_parse_json_strict_unrelated_rejection_codes_unchanged() -> None:
    """别名退役后 canonical_unsupported_type 只表未显式转换类型；相邻码不串。"""
    with pytest.raises(CanonicalizationError) as excinfo:
        parse_json_strict("{}")  # 非字节输入＝未显式转换类型
    _expect_code(excinfo, "canonical_unsupported_type")
    with pytest.raises(CanonicalizationError) as excinfo:
        parse_json_strict(b'{"a": 1, "a": 2}')
    _expect_code(excinfo, "canonical_duplicate_key")
    with pytest.raises(CanonicalizationError) as excinfo:
        parse_json_strict(b"\xff" * (16 * 1024 * 1024 + 1))  # 资源上限先于解码
    _expect_code(excinfo, "canonical_resource_limit")


# ── 域标签注册表（hashing §4.1）───────────────────────────────────────────
def test_domain_registry_accepts_registered_purposes() -> None:
    assert HashDomain(purpose="process_hash").label.endswith("/jcs-rfc8785+sha256/v1")
    assert HashDomain(purpose="process_hash").label == (
        "waterprint/process_hash/jcs-rfc8785+sha256/v1"
    )
    assert HashDomain(purpose="evaluation_hash", kind="calculate").label == (
        "waterprint/evaluation_hash.calculate/jcs-rfc8785+sha256/v1"
    )
    assert HashDomain(purpose="versioned_spec", kind="condition_mapping").label == (
        "waterprint/versioned_spec.condition_mapping/jcs-rfc8785+sha256/v1"
    )
    assert HashDomain(purpose="result_source_set", kind="export").label == (
        "waterprint/result_source_set.export/jcs-rfc8785+sha256/v1"
    )


def test_domain_registry_rejects_unregistered() -> None:
    with pytest.raises(CanonicalizationError) as excinfo:
        HashDomain(purpose="not_registered")
    _expect_code(excinfo, "canonical_invalid_domain")
    with pytest.raises(CanonicalizationError):
        HashDomain(purpose="process_hash", kind="calculate")  # process_hash 无 kind 族
    with pytest.raises(CanonicalizationError):
        HashDomain(purpose="evaluation_hash", kind="export2")  # kind 枚举外
    with pytest.raises(CanonicalizationError):
        HashDomain(purpose="run_fingerprint")  # run_fingerprint 必须带 kind


def test_hash_semantic_rejects_non_object_preimage() -> None:
    with pytest.raises(CanonicalizationError) as excinfo:
        hash_semantic(HashDomain(purpose="process_hash"), ["x"])
    _expect_code(excinfo, "canonical_unsupported_type")


# ── H-O04 资源上限（主控 2026-11-23 批准；限内/等于/超限三态）───────────────
def test_resource_limit_depth() -> None:
    nested: object = 0
    for _ in range(64):
        nested = [nested]
    canonicalize_json(nested)  # 深度恰 64=限内
    for _ in range(1):
        nested = [nested]
    with pytest.raises(CanonicalizationError) as excinfo:
        canonicalize_json(nested)
    _expect_code(excinfo, "canonical_resource_limit")


def test_resource_limit_object_keys() -> None:
    canonicalize_json({f"k{i:04d}": 0 for i in range(4096)})  # 恰 4096=限内
    with pytest.raises(CanonicalizationError) as excinfo:
        canonicalize_json({f"k{i:04d}": 0 for i in range(4097)})
    _expect_code(excinfo, "canonical_resource_limit")


def test_resource_limit_input_bytes() -> None:
    big = b'["' + b"a" * (16 * 1024 * 1024 - 8) + b'"]'  # < 16 MiB
    assert len(big) < 16 * 1024 * 1024
    parse_json_strict(big)
    with pytest.raises(CanonicalizationError) as excinfo:
        parse_json_strict(b'["' + b"a" * (16 * 1024 * 1024) + b'"]')
    _expect_code(excinfo, "canonical_resource_limit")


def test_resource_limit_no_partial_digest() -> None:
    with pytest.raises(CanonicalizationError):
        hash_semantic(HashDomain(purpose="process_hash"), {"x": "y" * (17 * 1024 * 1024)})


# ── 键序/数字 canary（缺陷探针：错误键序、ES 数字格式）────────────────────
def test_canary_utf16_key_order_beats_codepoint_order() -> None:
    # U+FF21 码点小于 U+1F600，但 UTF-16 码元序 D83D<FF21 → 表情键在前（RFC 8785 §3.2.3）
    value = {"\uff21": 1, "\U0001f600": 2}
    expected_hex = "7b22f09f9880223a322c22efbca1223a317d"
    assert canonicalize_json(value).hex() == expected_hex


def test_canary_ecmascript_number_forms() -> None:
    cases = [
        (1.0, "1"),
        (-0.0, "0"),
        (0.0, "0"),
        (1e-6, "0.000001"),
        (1e-7, "1e-7"),
        (1.5e-7, "1.5e-7"),
        (1e20, "100000000000000000000"),
        (1e21, "1e+21"),
        (1.5e21, "1.5e+21"),
        (123.456, "123.456"),
        (5e-324, "5e-324"),
        (1.7976931348623157e308, "1.7976931348623157e+308"),
        (2.5, "2.5"),
        (-2.5e-8, "-2.5e-8"),
    ]
    for value, expected in cases:
        assert canonicalize_json(value).decode("ascii") == expected, value


def test_canary_bool_before_int_and_no_bool_as_int() -> None:
    assert canonicalize_json(True) == b"true"
    assert canonicalize_json(1) == b"1"
    # 语义前像（hash_semantic）拒绝未预处理 float（hashing §2.4）：
    with pytest.raises(CanonicalizationError) as excinfo:
        hash_semantic(HashDomain(purpose="layout_hash"), {"x": 1.5})
    _expect_code(excinfo, "canonical_unprocessed_float")


def test_string_escapes_per_rfc8785() -> None:
    assert canonicalize_json({"s": "a\"b\\c\nd\te\fg\r"}) == (
        b'{"s":"a\\"b\\\\c\\nd\\te\\fg\\r"}'
    )
    assert canonicalize_json({"s": "ﬀ"}) == b'{"s":"\xef\xac\x80"}'
    assert canonicalize_json({"s": "/"}) == b'{"s":"/"}'
    assert canonicalize_json({"s": "\u2028"}) == b'{"s":"\xe2\x80\xa8"}'
    assert canonicalize_json({"s": "\u0007"}) == b'{"s":"\\u0007"}'
    with pytest.raises(CanonicalizationError):
        canonicalize_json("\ud800")


def test_integers_within_safe_range() -> None:
    assert canonicalize_json(SAFE_INT) == b"9007199254740991"
    assert canonicalize_json(-SAFE_INT) == b"-9007199254740991"
    assert canonicalize_json(0) == b"0"
