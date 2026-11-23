"""WP1 request_fingerprint 契约测试：请求规范化前像与幂等指纹（S4a，C-12）。

覆盖:  events §6.4（request_fingerprint 七键前像与请求规范化细则）、§6.3
       （与 run_fingerprint 分离）；hashing §4.1（request_fingerprint 域标签）、
       §11 H21（前像级向量）。请求不可规范化的拒绝面另见
       test_request_fingerprint_rejection.py。
期望来源: 规范化层独立向量由 tools/gen_expected.py（系统 python3 -I，stdlib
       序列化＋外部 sha256sum）生成，拼入本件 _VECTORS 后再经 verify_table.py
       独立核验；期望不取自产品构造器或产品 canonicalizer。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from waterprint.contracts.canonical_json import (
    CanonicalizationError,
    HashDomain,
    canonicalize_json,
    hash_semantic,
)
from waterprint.contracts.schema_common import FrozenMapping

VECTOR_FILE = Path(__file__).parent / "vectors" / "hashing_v1.json"

_REQUEST_DOMAIN = "waterprint/request_fingerprint/jcs-rfc8785+sha256/v1"
# events §6.4 headers 行的白名单三头
_WHITELIST = {"content-type", "idempotency-key", "if-match"}
# 前像根 7 键去掉 body_digest 的 6 键
_H21_KEYS = {"schema_version", "method", "path", "query", "headers", "auth_subject"}
# 不携带任何头与正文的最小请求（各行为用例在此之上覆盖单字段）
_BARE = {
    "method": "POST",
    "path": "/x",
    "query": "",
    "headers": {},
    "auth_subject": "actor-1",
    "body": None,
}


def _sha256sum(data: bytes) -> str:
    """独立摘要复核：外部 sha256sum 二进制，不经产品哈希路径。"""
    result = subprocess.run(["sha256sum"], input=data, capture_output=True, check=True)
    return result.stdout.decode("ascii").split()[0]


def _stdlib_json(value: object) -> str:
    """stdlib 规范序列化（独立于产品 canonicalizer）。

    sort_keys＝码点序、紧凑分隔符、非 ASCII 原样；本件所用字符域（ASCII 键、
    字符串与整数值）上与 RFC 8785 同字节。
    """
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _request_api():
    """延迟取用 S4a 公开名：缺位时报断言失败（不以 ImportError 充红）。"""
    from waterprint.contracts import request_fingerprint as module
    names = ("RequestFingerprintInput", "build_request_preimage", "compute_request_fingerprint")
    missing = [name for name in names if not hasattr(module, name)]
    assert not missing, f"request_fingerprint 构造器缺位：{missing}"
    return module


def _preimage(fields: dict) -> dict:
    module = _request_api()
    return module.build_request_preimage(module.RequestFingerprintInput(**fields))


def _fingerprint(fields: dict):
    module = _request_api()
    return module.compute_request_fingerprint(module.RequestFingerprintInput(**fields))


def _public_vector(vid: str) -> dict:
    """公开向量文件 hashing_v1.json 的 semantic_hash_vectors 条目。"""
    data = json.loads(VECTOR_FILE.read_text(encoding="utf-8"))
    return next(v for v in data["semantic_hash_vectors"] if v["id"] == vid)


def _vector_item(vid: str) -> tuple:
    return next(item for item in _VECTORS if item[0] == vid)


def _with(vid: str, **override) -> dict:
    return {**_vector_item(vid)[1], **override}


# 期望由 tools/gen_expected.py（系统 python3 -I：stdlib 序列化＋外部 sha256sum）生成后拼入，
# 不取自产品代码；手写部分＝请求字段与期望前像（不含 body_digest），
# canonical UTF-8 与 sha256 为工具输出（tools/verify_table.py 另行独立核验拼入结果）。
# (id, 请求字段, 期望前像, 期望 canonical UTF-8, 期望 sha256)
_VECTORS = [
    (
        'M1',
        {'method': 'get', 'path': '/api/v2/meta', 'query': '', 'headers': {}, 'auth_subject': 'actor-1', 'body': None},
        {'schema_version': 'request_preimage/v1', 'method': 'GET', 'path': '/api/v2/meta', 'query': {}, 'headers': {}, 'auth_subject': 'actor-1', 'body_digest': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'},
        '{"auth_subject":"actor-1","body_digest":"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855","headers":{},"method":"GET","path":"/api/v2/meta","query":{},"schema_version":"request_preimage/v1"}',
        '49e9e15da230ac60a398c97559f4b5681d573ee2d250ce7895914143dd3d1d27',
    ),
    (
        'P1',
        {'method': 'POST', 'path': '/API/v2/%70rojects/%7ETeam/a%2fb/%7cx/%E4%B8%AD/./x/../y/', 'query': '', 'headers': {}, 'auth_subject': 'actor-1', 'body': None},
        {'schema_version': 'request_preimage/v1', 'method': 'POST', 'path': '/API/v2/projects/~Team/a%2Fb/%7Cx/%E4%B8%AD/./x/../y/', 'query': {}, 'headers': {}, 'auth_subject': 'actor-1', 'body_digest': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'},
        '{"auth_subject":"actor-1","body_digest":"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855","headers":{},"method":"POST","path":"/API/v2/projects/~Team/a%2Fb/%7Cx/%E4%B8%AD/./x/../y/","query":{},"schema_version":"request_preimage/v1"}',
        '6cf4226638fb292754e23392d969f6c7bbb62922c89f5a81383814588269e636',
    ),
    (
        'Q1',
        {'method': 'GET', 'path': '/api/v2/items', 'query': 'b=%E4%B8%AD&a=2&c=1&a=%2B10&a=', 'headers': {}, 'auth_subject': 'actor-1', 'body': None},
        {'schema_version': 'request_preimage/v1', 'method': 'GET', 'path': '/api/v2/items', 'query': {'a': ['2', '+10', ''], 'b': '中', 'c': '1'}, 'headers': {}, 'auth_subject': 'actor-1', 'body_digest': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'},
        '{"auth_subject":"actor-1","body_digest":"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855","headers":{},"method":"GET","path":"/api/v2/items","query":{"a":["2","+10",""],"b":"中","c":"1"},"schema_version":"request_preimage/v1"}',
        '20d12c567a191262770e2145a174de1202f003806145b59a3ea13770a2d84c6a',
    ),
    (
        'H1',
        {'method': 'POST', 'path': '/api/v2/projects/33333333-3333-4333-8333-333333333333/runs', 'query': '', 'headers': {'Content-Type': 'Application/JSON; Charset=UTF-8; BOUNDARY=x', 'Idempotency-Key': '  0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a\t', 'If-Match': '"etag-1"', 'Authorization': 'Bearer token-1', 'X-Request-ID': 'req-9', 'User-Agent': 'curl/8.5.0'}, 'auth_subject': 'actor-1', 'body': b'{"b": [1.5, "x"], "a": 2}'},
        {'schema_version': 'request_preimage/v1', 'method': 'POST', 'path': '/api/v2/projects/33333333-3333-4333-8333-333333333333/runs', 'query': {}, 'headers': {'content-type': 'application/json; boundary=x; charset=UTF-8', 'idempotency-key': '0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a', 'if-match': '"etag-1"'}, 'auth_subject': 'actor-1', 'body_digest': 'cfc1bf93338a0a13dfedf2ad4e2cf357bb4d5a677abe7a286568a828dc329aae'},
        '{"auth_subject":"actor-1","body_digest":"cfc1bf93338a0a13dfedf2ad4e2cf357bb4d5a677abe7a286568a828dc329aae","headers":{"content-type":"application/json; boundary=x; charset=UTF-8","idempotency-key":"0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a","if-match":"\\"etag-1\\""},"method":"POST","path":"/api/v2/projects/33333333-3333-4333-8333-333333333333/runs","query":{},"schema_version":"request_preimage/v1"}',
        '78b8789a034e99e37c194bfa7179d3d855c2d945897abaf31623a04c564e4215',
    ),
    (
        'B1',
        {'method': 'PUT', 'path': '/api/v2/projects/p1/design-revisions/v1', 'query': '', 'headers': {'Content-Type': 'text/plain; charset=utf-8', 'Idempotency-Key': '0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a', 'If-Match': '"etag-2"'}, 'auth_subject': 'actor-2', 'body': b'{ "b": 1, "a": 2 }  '},
        {'schema_version': 'request_preimage/v1', 'method': 'PUT', 'path': '/api/v2/projects/p1/design-revisions/v1', 'query': {}, 'headers': {'content-type': 'text/plain; charset=utf-8', 'idempotency-key': '0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a', 'if-match': '"etag-2"'}, 'auth_subject': 'actor-2', 'body_digest': '1f46cc940a9383f16590658eaf62ed2c47bb11a62a0ef524dabd179aa4118696'},
        '{"auth_subject":"actor-2","body_digest":"1f46cc940a9383f16590658eaf62ed2c47bb11a62a0ef524dabd179aa4118696","headers":{"content-type":"text/plain; charset=utf-8","idempotency-key":"0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a","if-match":"\\"etag-2\\""},"method":"PUT","path":"/api/v2/projects/p1/design-revisions/v1","query":{},"schema_version":"request_preimage/v1"}',
        'dab55e793a891acd3b983c672be16b27dde8c88cf6e7ec10321ef85b4f735c2a',
    ),
    (
        'B2',
        {'method': 'PATCH', 'path': '/api/v2/projects/p1/draft-content', 'query': '', 'headers': {'content-type': 'application/merge-patch+json'}, 'auth_subject': 'actor-3', 'body': b'{"a": 1, "b": [true, null]}'},
        {'schema_version': 'request_preimage/v1', 'method': 'PATCH', 'path': '/api/v2/projects/p1/draft-content', 'query': {}, 'headers': {'content-type': 'application/merge-patch+json'}, 'auth_subject': 'actor-3', 'body_digest': '1cc69c7fa23616ca2ec3ee70d24390a6225c8832db8a4c814c7e0e7f942f8668'},
        '{"auth_subject":"actor-3","body_digest":"1cc69c7fa23616ca2ec3ee70d24390a6225c8832db8a4c814c7e0e7f942f8668","headers":{"content-type":"application/merge-patch+json"},"method":"PATCH","path":"/api/v2/projects/p1/draft-content","query":{},"schema_version":"request_preimage/v1"}',
        'c379407b9ae2959f38c398ddaaae694445bb830065b146c1703d832efde48305',
    ),
    (
        'H21-NOBODY',
        {'method': 'post', 'path': '/api/v2/%70rojects/33333333-3333-4333-8333-333333333333/run%73', 'query': '', 'headers': {'Idempotency-Key': '0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a', 'Authorization': 'Bearer token-1'}, 'auth_subject': 'actor-1', 'body': None},
        {'schema_version': 'request_preimage/v1', 'method': 'POST', 'path': '/api/v2/projects/33333333-3333-4333-8333-333333333333/runs', 'query': {}, 'headers': {'idempotency-key': '0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a'}, 'auth_subject': 'actor-1', 'body_digest': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'},
        '{"auth_subject":"actor-1","body_digest":"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855","headers":{"idempotency-key":"0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a"},"method":"POST","path":"/api/v2/projects/33333333-3333-4333-8333-333333333333/runs","query":{},"schema_version":"request_preimage/v1"}',
        'c9594c4bfc329c8c1324e399a5e23451d039c8d3acaf3ec1e53e1378232d6b7d',
    ),
    (
        'H21-RAWBODY',
        {'method': 'post', 'path': '/api/v2/%70rojects/33333333-3333-4333-8333-333333333333/run%73', 'query': '', 'headers': {'Idempotency-Key': '0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a', 'Authorization': 'Bearer token-1'}, 'auth_subject': 'actor-1', 'body': b'{"kind": "calculate", "note": "a b"}'},
        {'schema_version': 'request_preimage/v1', 'method': 'POST', 'path': '/api/v2/projects/33333333-3333-4333-8333-333333333333/runs', 'query': {}, 'headers': {'idempotency-key': '0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a'}, 'auth_subject': 'actor-1', 'body_digest': 'd4ee0a8f770146d581a41d8a39d34e061976819d2fc6697b086697f10288c0cb'},
        '{"auth_subject":"actor-1","body_digest":"d4ee0a8f770146d581a41d8a39d34e061976819d2fc6697b086697f10288c0cb","headers":{"idempotency-key":"0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a"},"method":"POST","path":"/api/v2/projects/33333333-3333-4333-8333-333333333333/runs","query":{},"schema_version":"request_preimage/v1"}',
        'dbfada26ab52f55f148a0325df0ec303dbd9b2b75967155e988faa4fdc9a6aa8',
    ),
    (
        'H21-JSONBODY',
        {'method': 'post', 'path': '/api/v2/%70rojects/33333333-3333-4333-8333-333333333333/run%73', 'query': '', 'headers': {'Idempotency-Key': '0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a', 'Content-Type': 'Application/JSON; Charset=UTF-8', 'Authorization': 'Bearer token-1'}, 'auth_subject': 'actor-1', 'body': b'{"kind": "calculate", "note": "a b"}'},
        {'schema_version': 'request_preimage/v1', 'method': 'POST', 'path': '/api/v2/projects/33333333-3333-4333-8333-333333333333/runs', 'query': {}, 'headers': {'content-type': 'application/json; charset=UTF-8', 'idempotency-key': '0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a'}, 'auth_subject': 'actor-1', 'body_digest': '715e6ce59ac841f25b38cd2522c9765068877b86b43cc96d0628592728c59616'},
        '{"auth_subject":"actor-1","body_digest":"715e6ce59ac841f25b38cd2522c9765068877b86b43cc96d0628592728c59616","headers":{"content-type":"application/json; charset=UTF-8","idempotency-key":"0f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a"},"method":"POST","path":"/api/v2/projects/33333333-3333-4333-8333-333333333333/runs","query":{},"schema_version":"request_preimage/v1"}',
        'bf0222115817e26fe8516a8105a7c9494b87ce9be96b3f9ad43325202edc6afc',
    ),
]


@pytest.mark.parametrize("vid", [item[0] for item in _VECTORS])
def test_request_fingerprint_matches_independent_vectors(vid) -> None:
    """规范化层独立向量：产品前像＝手写前像；canonical＝stdlib 序列化；摘要＝外部 sha256sum。"""
    _vid, fields, expected, canonical, sha = _vector_item(vid)
    preimage = _preimage(fields)
    assert preimage == expected, vid
    assert canonicalize_json(preimage).decode("utf-8") == canonical == _stdlib_json(expected), vid
    assert _sha256sum(_REQUEST_DOMAIN.encode("ascii") + b"\0" + canonical.encode("utf-8")) == sha
    got = _fingerprint(fields)
    assert got.value == sha, vid
    assert (got.domain_label, got.preimage_schema_version) == (_REQUEST_DOMAIN, "request_preimage/v1")
    assert (got.canonical_version, got.hash_algorithm) == ("jcs-rfc8785/v1", "sha256")
    assert set(preimage) == _H21_KEYS | {"body_digest"}


def test_request_fingerprint_domain_is_separate_from_run_fingerprint() -> None:
    """幂等指纹与 run_fingerprint 分离（hashing §6.3）：域标签各自独立，同一前像字节不同摘要。"""
    fields = _with("M1")
    preimage = _preimage(fields)
    assert HashDomain("request_fingerprint").label == _REQUEST_DOMAIN
    assert _fingerprint(fields).value == hash_semantic(HashDomain("request_fingerprint"), preimage).value
    assert _fingerprint(fields).value != hash_semantic(
        HashDomain("run_fingerprint", "export"), preimage).value


def test_h21_preimage_level_vector_digests_through_product() -> None:
    """H21 的 input 本身是已规范化前像：经产品语义摘要＝期望（域标签只在前像层加一次）。"""
    vector = _public_vector("H21")
    assert set(vector["input"]) == _H21_KEYS | {"body_digest"}
    got = hash_semantic(HashDomain("request_fingerprint"), vector["input"])
    assert got.value == vector["expected_sha256"]
    assert got.domain_label == vector["domain_label"] == _REQUEST_DOMAIN
    assert _sha256sum(_REQUEST_DOMAIN.encode("ascii") + b"\0" + bytes.fromhex(
        vector["expected_canonical_hex"])) == vector["expected_sha256"]


@pytest.mark.parametrize("state", ["NOBODY", "RAWBODY", "JSONBODY"])
def test_h21_three_body_states_pair_with_public_vector(state) -> None:
    """H21 是前像级向量，其 body_digest 为 "9f"×32 占位串（无正文可使其成立）。

    对拍口径（主控裁定）：无正文/非 JSON 两态＝其余 6 键与向量逐字节相等；JSON 态受
    C-12.4（由 content-type 判定）制约＝5 键相等、headers 多 content-type 一键；
    三态 body_digest＝所喂正文的独立摘要（stdlib＋外部 sha256sum）。
    """
    vector = _public_vector("H21")
    _vid, fields, expected, _canonical, _sha = _vector_item(f"H21-{state}")
    preimage = _preimage(fields)
    body = fields["body"] or b""
    if state == "JSONBODY":
        body = _stdlib_json(json.loads(body)).encode("utf-8")
    assert preimage == expected
    assert preimage["body_digest"] == _sha256sum(body) != vector["input"]["body_digest"]
    assert vector["input"]["body_digest"] == "9f" * 32
    paired = _H21_KEYS - {"headers"} if state == "JSONBODY" else _H21_KEYS
    assert {key: preimage[key] for key in paired} == {key: vector["input"][key] for key in paired}
    extra = {"content-type": "application/json; charset=UTF-8"} if state == "JSONBODY" else {}
    assert preimage["headers"] == {**vector["input"]["headers"], **extra}
    # 向量占位 body_digest 代入后 canonical 字节＝向量 hex（JSON 态另扣除 C-12.4 带入的 content-type）
    patched = {**preimage, "body_digest": vector["input"]["body_digest"],
               "headers": vector["input"]["headers"]}
    assert canonicalize_json(patched).hex() == vector["expected_canonical_hex"]


@pytest.mark.parametrize("headers", [
    {"Authorization": "Bearer other-token"},
    {"Authorization": ""},
    {"X-Request-ID": "req-10"},
    {"User-Agent": "python-requests/2"},
    {"Date": "Tue, 24 Nov 2026 00:00:00 GMT"},
    {"Cookie": "session=1"},
    {"X-Trace-Id": "abc"},
])
def test_headers_outside_whitelist_never_change_fingerprint(headers) -> None:
    """Authorization/追踪头/时间头/UA 等白名单外头不进前像、不改指纹（events §6.4 排除项）。"""
    _vid, base, expected, _canonical, sha = _vector_item("H1")
    fields = {**base, "headers": {**base["headers"], **headers}}
    preimage = _preimage(fields)
    assert preimage == expected
    assert set(preimage["headers"]) == _WHITELIST
    assert _fingerprint(fields).value == sha


def test_token_rotation_keeps_fingerprint_but_auth_subject_changes_it() -> None:
    """指纹层的 ID-T07：同主体换令牌→指纹不变；auth_subject 变→指纹变（令牌值不入前像）。"""
    _vid, base, _expected, _canonical, sha = _vector_item("H1")
    rotated = {**base, "headers": {**base["headers"], "Authorization": "Bearer rotated"}}
    without = {**base, "headers": {k: v for k, v in base["headers"].items() if k != "Authorization"}}
    assert _fingerprint(rotated).value == _fingerprint(without).value == sha
    other = _with("H1", auth_subject="actor-2")
    assert _fingerprint(other).value != sha
    assert _preimage(other)["auth_subject"] == "actor-2"


@pytest.mark.parametrize("header,value", [
    ("Idempotency-Key", "1f0e0d0c-0b0a-4909-8908-0f0e0d0c0b0a"),
    ("If-Match", '"etag-9"'),
    ("Content-Type", "application/json"),
])
def test_whitelisted_header_values_enter_preimage(header, value) -> None:
    """idempotency-key / if-match / content-type 三头取值变化即指纹变化，取值入前像。"""
    _vid, base, _expected, _canonical, sha = _vector_item("H1")
    fields = _with("H1", headers={**base["headers"], header: value})
    assert _fingerprint(fields).value != sha
    assert _preimage(fields)["headers"][header.lower()] == value


@pytest.mark.parametrize("raw,expected", [
    ("/a/%41%42%63", "/a/ABc"),  # unreserved 字符的 %XX 解码
    ("/a/%2f%2F/%7c/%e4%b8%ad/%25", "/a/%2F%2F/%7C/%E4%B8%AD/%25"),  # 其余 %XX hex 大写；%2F 不解码
    ("/A/b/%7e", "/A/b/~"),  # 不折叠大小写
    ("/a/b/", "/a/b/"),  # 不去尾斜杠
    ("/a/./b/../c/.;@k=v,!'()*", "/a/./b/../c/.;@k=v,!'()*"),  # 不合并点段；pchar 原样
    ("/%7E/%2E/%2D/%5F", "/~/./-/_"),
    # 语法基线不解码非 unreserved 八位组，故不校验其 UTF-8 合法性（query 一侧则须解码，另见拒绝面）
    ("/a/%ff%fe/%e4%b8", "/a/%FF%FE/%E4%B8"),
])
def test_path_syntax_baseline_normalization(raw, expected) -> None:
    """RFC 3986 §6.2.2 语法基线：只解码 unreserved、hex 大写；其余形态原样（等价写法同指纹）。"""
    fields = {**_BARE, "path": raw}
    assert _preimage(fields)["path"] == expected
    assert _fingerprint(fields).value == _fingerprint({**_BARE, "path": expected}).value


def test_path_case_trailing_slash_and_dot_segments_are_distinct() -> None:
    """大小写/尾斜杠/点段各有指纹差异（不做折叠）；未编码与编码的 unreserved 无差异。"""
    seen = {
        _fingerprint({**_BARE, "path": path}).value
        for path in ("/A/b", "/a/b", "/a/b/", "/a/./b", "/a/c/../b", "/a/%62")
    }
    assert len(seen) == 5  # /a/b 与 /a/%62 同指纹，其余互不相同


@pytest.mark.parametrize("raw,expected", [
    ("", {}),  # 无查询参数为 {}
    ("b=2&a=1", {"a": "1", "b": "2"}),  # 按参数名排序
    ("a=1&a=2&a=1", {"a": ["1", "2", "1"]}),  # 同名多值保持请求相对顺序
    ("k=%E4%B8%AD&k%20ey=a%2Bb%3Dc", {"k": "中", "k ey": "a+b=c"}),  # 名称与值百分号解码
    ("q=a+b&empty=", {"empty": "", "q": "a+b"}),  # 字面 "+" 原样（不作空格）；空值允许
    ("=1&flag=&a=1?b=2", {"": "1", "flag": "", "a": "1?b=2"}),
    ("a=1&%61=2", {"a": ["1", "2"]}),  # 名称解码后同名→按同名多值合并，保持请求相对顺序
])
def test_query_normalization(raw, expected) -> None:
    preimage = _preimage({**_BARE, "query": raw})
    assert preimage["query"] == expected
    assert list(preimage["query"]) == sorted(expected)  # 构造器按参数名码点序产出


def test_query_value_order_is_semantic() -> None:
    first = _fingerprint({**_BARE, "query": "a=1&a=2"}).value
    assert _fingerprint({**_BARE, "query": "a=2&a=1"}).value != first
    assert _fingerprint({**_BARE, "query": "a=2&b=1"}).value == _fingerprint(
        {**_BARE, "query": "b=1&a=2"}).value  # 参数名序无关，值序有关


@pytest.mark.parametrize("raw,expected", [
    ("Application/JSON", "application/json"),
    ("application/json; Charset=UTF-8; format=flowed", "application/json; charset=UTF-8; format=flowed"),
    ("text/plain; b=2; a=1", "text/plain; a=1; b=2"),
    ('text/html; boundary="a;b"', 'text/html; boundary="a;b"'),
    ("  application/vnd.x+json  ;  P =q  ", "application/vnd.x+json; p=q"),
])
def test_content_type_normalization(raw, expected) -> None:
    """媒体类型与参数名小写、参数按名排序；参数值原样（只去首尾空白）。"""
    # 夹具带 JSON 正文：声明 JSON 的媒体类型而无正文会按 C-12.4 自然抛出，非本用例对象
    json_body = b'{"a": 1}'
    fields = {**_BARE, "body": json_body, "headers": {"Content-Type": raw}}
    assert _preimage(fields)["headers"] == {"content-type": expected}
    assert _fingerprint(fields).value == _fingerprint(
        {**_BARE, "body": json_body, "headers": {"content-type": expected}}).value


def test_body_three_states_and_json_declaration() -> None:
    """正文三态（C-12.4）：声明 JSON＝canonical 字节摘要；否则原始字节；无正文＝零字节。"""
    body = b'{"b": [1.5, "x"], "a": 2}'
    canonical = _stdlib_json(json.loads(body)).encode("utf-8")

    def body_digest(**override) -> str:
        return _preimage({**_BARE, "body": body, **override})["body_digest"]

    json_type = {"headers": {"content-type": "application/json"}}
    assert body_digest(**json_type) == _sha256sum(canonical) == body_digest(
        **json_type, body=b'{ "b" : [ 1.5 , "x" ] , "a" : 2 }')
    assert body_digest(headers={"content-type": "application/merge-patch+json"}) == _sha256sum(canonical)
    assert body_digest() == _sha256sum(body) != _sha256sum(canonical)  # 未声明 JSON 的 JSON 文本按原始字节
    assert body_digest(headers={"content-type": "text/plain"}) == _sha256sum(body)
    assert body_digest(body=None) == body_digest(body=b"") == _sha256sum(b"")


def test_request_input_model_is_strict_and_frozen() -> None:
    """RequestFingerprintInput：extra=forbid＋strict＋frozen；可空不等于可省略；headers 深不可变。"""
    module = _request_api()
    base = _with("M1")
    request = module.RequestFingerprintInput(**base)
    with pytest.raises(Exception):  # extra=forbid：未知字段拒绝
        module.RequestFingerprintInput(**{**base, "url": "http://h/x"})
    with pytest.raises(Exception):  # 可空不等于可省略
        module.RequestFingerprintInput(**{key: value for key, value in base.items() if key != "body"})
    for override in (
        {"body": "{}"},  # strict：str 不隐式转 bytes
        {"query": None},
        {"method": 1},
        {"auth_subject": b"a"},
        {"headers": {"A": 1}},
    ):
        with pytest.raises(Exception):
            module.RequestFingerprintInput(**{**base, **override})
    with pytest.raises(Exception):  # frozen
        request.method = "PUT"
    assert isinstance(request.headers, FrozenMapping)
    with pytest.raises(TypeError):
        request.headers["x"] = "y"


def test_auth_subject_lone_surrogate_rejected_at_digest_time() -> None:
    """auth_subject 不在构造期校验：含 lone surrogate 时由语义摘要以稳定码拒绝，零摘要返回。"""
    fields = _with("M1", auth_subject="actor-\ud800")
    with pytest.raises(CanonicalizationError) as excinfo:
        _fingerprint(fields)
    assert excinfo.value.code == "canonical_lone_surrogate"


def test_request_fingerprint_replays_across_processes() -> None:
    """跨进程重放：另一解释器（另一哈希种子）的摘要＝独立向量期望。"""
    _vid, fields, _expected, _canonical, sha = _vector_item("H1")
    wire = json.dumps({
        key: value.hex() if isinstance(value, bytes) else value for key, value in fields.items()
    })
    code = (
        "import json, sys\n"
        "from waterprint.contracts.request_fingerprint import (\n"
        "    RequestFingerprintInput,\n"
        "    compute_request_fingerprint,\n"
        ")\n"
        "fields = json.loads(sys.argv[1])\n"
        "fields['body'] = bytes.fromhex(fields['body'])\n"
        "print(compute_request_fingerprint(RequestFingerprintInput(**fields)).value)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code, wire],
        capture_output=True,
        check=True,
        env={**os.environ, "PYTHONHASHSEED": "987654321"},
    )
    assert result.stdout.decode("ascii").strip() == sha
