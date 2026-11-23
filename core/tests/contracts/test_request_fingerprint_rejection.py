"""WP1 request_fingerprint 契约测试：请求不可规范化的拒绝面（S4a，C-12）。

覆盖:  events §5.2 400 行 malformed_request（JSON 语法、媒体类型或帧格式无法
       解析）在请求规范化层的落地——C-12.5 请求不可规范化（非法或不完整的
       百分号编码、路径含非 ASCII/控制字符/非 RFC 3986 字符、method 非 HTTP
       令牌、content-type 不可解析、白名单头歧义或值非法、query 段不可解析）；
       C-12.4 声明 JSON 而正文不能严格解析（CanonicalizationError 不改包）。
分工:  test_request_fingerprint.py 载规范化层独立向量与正向行为；本件只载
       拒绝面，自备最小请求夹具（不依赖向量表）。
"""

from __future__ import annotations

import pytest

from waterprint.contracts.canonical_json import CanonicalizationError
from waterprint.contracts.error_catalog import ErrorCode

# 最小合法请求（各拒绝用例在此之上覆盖单字段）
_BASE = {
    "method": "get",
    "path": "/api/v2/meta",
    "query": "",
    "headers": {},
    "auth_subject": "actor-1",
    "body": None,
}


def _request_api():
    """延迟取用 S4a 公开名：缺位时报断言失败（不以 ImportError 充红）。"""
    from waterprint.contracts import request_fingerprint as module
    names = ("RequestFingerprintInput", "build_request_preimage", "compute_request_fingerprint")
    missing = [name for name in names if not hasattr(module, name)]
    assert not missing, f"request_fingerprint 构造器缺位：{missing}"
    return module


def _fingerprint(fields: dict):
    module = _request_api()
    return module.compute_request_fingerprint(module.RequestFingerprintInput(**fields))


@pytest.mark.parametrize("body,code", [
    (b'{"a": 1,', "canonical_malformed_json"),
    (b'{"a": 1, "a": 2}', "canonical_duplicate_key"),
    (b'"\\ud800"', "canonical_lone_surrogate"),
    (b"[1e999]", "canonical_non_finite_number"),
    (b'{"a": 9007199254740992}', "canonical_integer_out_of_range"),
    (b"", "canonical_malformed_json"),
])
def test_declared_json_body_must_parse_strictly(body, code) -> None:
    """声明 JSON 而正文不能严格解析：CanonicalizationError 不改包自然抛出（C-12.4）。"""
    with pytest.raises(CanonicalizationError) as excinfo:
        _fingerprint({**_BASE, "headers": {"content-type": "application/json"}, "body": body})
    assert excinfo.value.code == code


# 请求不可规范化的用例（字段, 覆盖值列表）：逐项须落 malformed_request 且 path 定位到该字段
_UNNORMALIZABLE = [
    ("method", [
        {"method": ""},
        {"method": "GET POST"},
        {"method": "G\u00e8T"},
        {"method": "G\tET"},
        {"method": "G=ET"},
        {"method": "/"},
    ]),
    ("path", [
        {"path": ""},
        {"path": "api/v2"},
        {"path": "/a b"},
        {"path": "/a?b=1"},
        {"path": "/a#f"},
        {"path": "/a%zz"},
        {"path": "/a%2"},
        {"path": "/a%"},
        {"path": "/a\x00"},
        {"path": "/a\x7f"},
        {"path": "/pr\u00f6ject"},
        {"path": "/a\\b"},
        {"path": "/a|b"},
        {"path": "/a[b]"},
    ]),
    # 说明：query 须解码为字符串，故百分号编码字节还须是合法 UTF-8；path 只做
    # 语法基线规范化（RFC 3986 §6.2.2），不解码非 unreserved 八位组、不校验 UTF-8。
    ("query", [
        {"query": "a=%zz"},
        {"query": "a=1&&b=2"},
        {"query": "a=1&"},
        {"query": "&a=1"},
        {"query": "flag"},
        {"query": "a=%FF"},
        {"query": "a=1#f"},
        {"query": "a=\nb"},
        {"query": "a=%E4%B8"},
    ]),
    ("headers", [
        {"headers": {"Content-Type": "text"}},
        {"headers": {"Content-Type": "application/json; charset"}},
        {"headers": {"Content-Type": "application/json; charset=utf-8; charset=ascii"}},
        {"headers": {"Content-Type": "application/json; charset="}},
        {"headers": {"Content-Type": ""}},
        {"headers": {"Content-Type": "application//json"}},
        {"headers": {"Content-Type": "application/json; a b=1"}},
        {"headers": {"Content-Type": 'text/html; boundary="unterminated'}},
        {"headers": {"Content-Type": "application/json;\u00e9=1"}},
        {"headers": {"IDEMPOTENCY-KEY": "a", "Idempotency-Key": "b"}},
        {"headers": {"Idempotency-Key": "a\r\nb"}},
        {"headers": {"Idempotency-Key": "v\u00e4l"}},
        {"headers": {"Bad Name": "x"}},
        {"headers": {"": "x"}},
    ]),
]


@pytest.mark.parametrize("field,cases", _UNNORMALIZABLE)
def test_unnormalizable_request_rejected_as_malformed_request(field, cases) -> None:
    """请求不可规范化 → CanonicalizationError(malformed_request)（events §5.2 400 行；C-12.5），零摘要。"""
    for override in cases:
        with pytest.raises(CanonicalizationError) as excinfo:
            _fingerprint({**_BASE, **override})
        error = excinfo.value
        assert error.code == ErrorCode.MALFORMED_REQUEST.value == "malformed_request", (field, override)
        assert error.message and error.path.startswith(field), (field, override)
