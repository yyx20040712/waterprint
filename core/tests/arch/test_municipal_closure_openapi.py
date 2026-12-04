"""closure source 判定 openapi_v2_section 的 pytest 件：/api/v2 段冻结面复核。

输入:  scripts/check_municipal_closure.py（入口编排）＋真实仓入库件
       api-contracts/openapi.json（只读）＋tmp_path 下的篡改副本（夹具绝不向仓内写文件）
输出:  断言结果（真实仓经 CLI source 判定 pass；入库件缺失/不可解析 fail-closed；
       C-14 冻结面 8 处变异点逐只金丝雀：路径计数、操作计数、双通道拆分、驼峰
       operationId 重复、tag 越清单、信封摘除、base_hash 注入、latest 路径注入——
       变异副本直调判 fail，原件同函数 pass；S4c-R 返工反例（独审 R1–R5）：
       路径迁相邻命名空间、operationId 归属对调、通道重复/未获准/空条目、
       错误 schema 改指与样例抵扣、非字符串标签并存另一面错误经 CLI 出 JSON；
       合法对照＝未改动副本与双通道两方案次序对调）
覆盖:  implementation-plan §5.3、§7.2、§8；C-14；主控批复 Q4/Q5（2026-11-25）；
       S4c 独立实现审核 R1–R5（2026-12-04）；S4c-R 残差补验（主控 2026-12-04）：
       邻接命名空间不单因存在判 fail（额外 /api/v20 路径仍 pass、其 v2 专属
       标签/禁键不进扫描面）、错误响应只校验 application/json 实际 schema
       （允许其他媒体与说明/注解）。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest


def _load_fixtures() -> ModuleType:
    """共用助手单一来源装载（importlib 路径加载——condition_mapping_facts.py 先例同款）。"""
    path = Path(__file__).resolve().parent / "municipal_closure_fixtures.py"
    spec = importlib.util.spec_from_file_location("municipal_closure_fixtures", path)
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_FIXTURES = _load_fixtures()
closure = _FIXTURES.closure
_hit = _FIXTURES.hit
_cases = _FIXTURES.cases
REPO_ROOT: Path = _FIXTURES.REPO_ROOT
SOURCE_ARGS = _FIXTURES.SOURCE_ARGS
_run = _FIXTURES.run
_checks = _FIXTURES.checks

# 真实仓入库件（只读；判定函数直调与 CLI source 共用此件）
_OPENAPI = REPO_ROOT / "api-contracts" / "openapi.json"
_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")


def _judge(path: Path):
    """判定经入口直调（仓外路径——registry 判定夹具先例同款）。"""
    return closure.openapi_v2_section_check(path)


def _v2_operations(document: dict) -> list[tuple[str, str, dict]]:
    """入库件（副本）的 v2 操作三元组（路径, 方法, 操作对象）。"""
    return [
        (path, method, operation)
        for path, item in document["paths"].items()
        if path.startswith("/api/v2") and isinstance(item, dict)
        for method, operation in item.items()
        if method in _METHODS and isinstance(operation, dict)
    ]


def _tampered(tmp_path: Path, mutation) -> Path:
    """入库件只读复制到 tmp_path 后施加一处变异（判定夹具纪律：不动入库件）。"""
    document = json.loads(_OPENAPI.read_text(encoding="utf-8"))
    mutation(document)
    copy = tmp_path / "openapi-tampered.json"
    copy.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return copy


def _split_double_channel(document: dict) -> None:
    """双通道操作摘除一条 scheme 条目（2 双通道 → 1）。"""
    operation = next(
        op for _, _, op in _v2_operations(document) if len(op.get("security", [])) == 2
    )
    operation["security"].pop()


def _duplicate_camel_operation_id(document: dict) -> None:
    """旧面操作 operationId 改名为某驼峰 id（全局唯一破坏，驼峰计数不变）。"""
    camel = next(
        op["operationId"]
        for _, _, op in _v2_operations(document)
        if any(char.isupper() for char in op.get("operationId", ""))
    )
    for path, item in document["paths"].items():
        if not path.startswith("/api/v2"):
            for operation in (
                entry for entry in item.values() if isinstance(entry, dict) and "operationId" in entry
            ):
                operation["operationId"] = camel
                return


def _rename_v2_tag(document: dict) -> None:
    """首个 v2 操作的 tag 改越冻结清单（集合 多 1 缺 0，计数面 10 ≠ 9）。"""
    operation = next(op for _, _, op in _v2_operations(document) if op.get("tags"))
    operation["tags"] = ["v2-meta-gate-probe"]


def _strip_error_envelope(document: dict) -> None:
    """首个带 422 的 v2 操作摘除响应 content（ErrorEnvelope 引用随之消失）。"""
    operation = next(
        op for _, _, op in _v2_operations(document) if "422" in op.get("responses", {})
    )
    del operation["responses"]["422"]["content"]


def test_real_repo_v2_section_passes() -> None:
    """真实仓（十四入口）经 CLI：openapi_v2_section=pass、仅剩 S5 一项 not_implemented、exit=2。"""
    result = _run(SOURCE_ARGS)
    assert result.stderr == "", result.stderr
    report = json.loads(result.stdout)
    checks = _checks(report)
    assert checks["openapi_v2_section"]["status"] == "pass", checks["openapi_v2_section"]
    assert {name for name, check in checks.items() if check["status"] == "not_implemented"} == {
        "release_manifest_rules"
    }
    assert report["summary"] == {"fail": 0, "not_implemented": 1, "pass": 10}
    assert (report["status"], report["exit_code"], result.returncode) == ("not_implemented", 2, 2)


@pytest.mark.parametrize(
    ("kind", "payload"), [("missing_file", None), ("invalid_bytes", b"{not json")]
)
def test_openapi_unusable_fails_closed(tmp_path: Path, kind: str, payload: bytes | None) -> None:
    """fail-closed：入库件缺失/非法字节 → fail＋not_run「逐面比对未执行」，绝不冒充通过。"""
    unusable = tmp_path / f"{kind}.json"
    if payload is not None:
        unusable.write_bytes(payload)
    verdict = _judge(unusable)
    assert (verdict.name, verdict.status) == ("openapi_v2_section", "fail")
    assert any("逐面比对未执行" in item for item in verdict.not_run), verdict.not_run
    assert any("扫描面限定 /api/v2" in item for item in verdict.excluded)  # 范围声明恒在


# C-14 冻结面金丝雀（6 只）：变异点 → 判定必含的命中片段
_FROZEN_FACE_CASES = (
    ("v2_path_added", lambda d: d["paths"].update({"/api/v2/gate-probe": {}}), "路径 33 ≠ 冻结值 32"),
    (
        "v2_operation_added",
        lambda d: d["paths"]["/api/v2/runs"].update(
            {"delete": {"operationId": "delete_runs_gate_probe", "responses": {}}}
        ),
        "操作 38 ≠ 冻结值 37",
    ),
    ("security_double_channel_split", _split_double_channel, "双通道 1≠2"),
    ("camel_operationId_duplicate", _duplicate_camel_operation_id, "operationId 重复："),
    ("v2_tag_renamed", _rename_v2_tag, "v2 tag 越冻结清单"),
    ("error_envelope_removed", _strip_error_envelope, "响应未引用 ErrorEnvelope"),
)


@pytest.mark.parametrize(("mutation", "expected"), **_cases(_FROZEN_FACE_CASES))
def test_frozen_face_tamper_fails(tmp_path: Path, mutation, expected: str) -> None:
    """金丝雀（红来源）：变异副本直调判 fail 且命中该面，原件同函数 pass。"""
    assert _judge(_OPENAPI).status == "pass"
    _hit(_judge(_tampered(tmp_path, mutation)), expected)


_SCAN_FACE_CASES = (
    (
        "base_hash_key",
        lambda d: d["paths"]["/api/v2/runs"]["get"].update({"base_hash": "0" * 64}),
        "v2 段出现禁用键 base_hash",
    ),
    (
        "latest_path",
        lambda d: d["paths"].update(
            {"/api/v2/runs/latest": {"get": {"operationId": "gate_probe_latest", "responses": {}}}}
        ),
        "路径段含 'latest'",
    ),
)


@pytest.mark.parametrize(("mutation", "expected"), **_cases(_SCAN_FACE_CASES))
def test_base_hash_or_latest_tamper_fails(tmp_path: Path, mutation, expected: str) -> None:
    """扫描面限定 /api/v2 段：段内 base_hash 键/latest 路径段注入即拒；原件同函数 pass。"""
    assert _judge(_OPENAPI).status == "pass"
    _hit(_judge(_tampered(tmp_path, mutation)), expected)


# ══ S4c-R 返工（2026-12-04，独审 R1–R5）：边界归属、通道合法性、精确引用、结构异常 ══
# 反例先在 ebf7249 基线脚本上实录红（s4c/rework/raw/），再随判定模块修正转绿。
# 残差补验（主控 2026-12-04）对残差修复前的工作树脚本实录红：邻接命名空间键
# 不再逐条报命中（fail 只因实际段计数减少，相关路径在计数命中内指明）、错误
# 响应只校验 application/json 实际 schema（其他媒体/说明/注解不违规）。
# 定位片段取静态指针（RFC 6901 转义）：选点写死在变异函数里，期望不随选点漂移。
# 面 5 冻结两种合法形状（主控 2026-12-04）：单通道＝仅 Bearer；双通道＝Bearer＋
# SSE 备选，次序不敏感——sseTokenQuery 是 SSE 备选通道，单独作单通道不是合法形状。

_RUNS = "/paths/~1api~1v2~1runs"
_STREAM = "/paths/~1api~1v2~1ai~1turns~1{turn_id}~1stream/get"


def _hits_all(verdict, *groups: tuple[str, ...]) -> None:
    """每组片段各须命中一条（_hit 逐组断言 fail 与片段并存于同一条命中）。"""
    for fragments in groups:
        _hit(verdict, *fragments)


def _openapi_args(copy: Path) -> list[str]:
    """SOURCE_ARGS 仅把 --openapi 指到仓外副本（绝对路径；其余输入仍取真实仓）。"""
    return [f"--openapi={copy}" if arg.startswith("--openapi=") else arg for arg in SOURCE_ARGS]


def _set_security(document: dict, path: str, security: list) -> None:
    """把指定路径 get 操作的 security 整体替换。"""
    document["paths"][path]["get"]["security"] = security


def _create_run_error_response(document: dict) -> dict:
    """createRun（POST /api/v2/runs）的 422 响应对象。"""
    return document["paths"]["/api/v2/runs"]["post"]["responses"]["422"]


def _move_v2_path_to_adjacent_namespace(document: dict) -> None:
    """R1：/api/v2/meta 整项迁到相邻命名空间 /api/v20/meta（宽松前缀计数仍 32，真 v2 路径 31）。"""
    document["paths"]["/api/v20/meta"] = document["paths"].pop("/api/v2/meta")


def _swap_v2_operation_id_with_legacy(document: dict) -> None:
    """R2：v2 listRuns 与旧面 list_projects_api_projects_get 的 operationId 对调。

    全文驼峰 operationId 总数仍 37、全文档 ID 仍唯一——只有归属错了。
    """
    v2_operation = document["paths"]["/api/v2/runs"]["get"]
    legacy_operation = document["paths"]["/api/projects"]["get"]
    v2_operation["operationId"], legacy_operation["operationId"] = (
        legacy_operation["operationId"],
        v2_operation["operationId"],
    )


def _retarget_error_schema_keep_name(document: dict) -> None:
    """R4：422 的实际 schema 改指 HTTPValidationError，仅描述保留 ErrorEnvelope 字样。"""
    response = _create_run_error_response(document)
    response["content"]["application/json"]["schema"]["$ref"] = "#/components/schemas/HTTPValidationError"
    response["description"] = f"ErrorEnvelope {response['description']}"


def _keep_error_example_only(document: dict) -> None:
    """R4：422 摘除 content，仅 examples 保留 ErrorEnvelope 样例。"""
    response = _create_run_error_response(document)
    del response["content"]
    response["examples"] = {"envelope": {"value": {"ErrorEnvelope": "name only"}}}


def _object_tag_and_base_hash(document: dict) -> None:
    """R5：getApiMeta 的 tags 追加对象标签（非字符串、不可哈希），同时在 listRuns 注入 base_hash 键。"""
    document["paths"]["/api/v2/meta"]["get"]["tags"].append({"name": "v2-runs"})
    document["paths"]["/api/v2/runs"]["get"]["base_hash"] = "0" * 64


def _single_channel_query_token_only(document: dict) -> None:
    """R3 反例：单通道改为仅 sseTokenQuery（长度仍 1，实为非冻结形状）。"""
    _set_security(document, "/api/v2/runs", [{"sseTokenQuery": []}])


def _double_channel_reversed_order(document: dict) -> None:
    """R3 合法对照：双通道两获准方案顺序对调（仍为两种获准且不同的方案）。"""
    _set_security(
        document, "/api/v2/ai/turns/{turn_id}/stream", [{"sseTokenQuery": []}, {"httpBearer": []}]
    )


def test_adjacent_namespace_path_is_not_v2_anywhere(tmp_path: Path) -> None:
    """R1：迁到 /api/v20 的原 v2 路径不再计为 v2——fail 只因实际段计数减少
    （31≠32，相关路径在计数命中内指明）；该路径下的操作不进遍历/扫描面
    （其下 get 无 security/tag/信封类命中），邻接路径本身无独立命中。"""
    verdict = _judge(_tampered(tmp_path, _move_v2_path_to_adjacent_namespace))
    _hits_all(
        verdict,
        ("/paths: /api/v2 路径 31 ≠ 冻结值 32", "/paths/~1api~1v20~1meta", "疑为 v2 路径错分"),
    )
    assert not any("/paths/~1api~1v20~1meta/get" in hit for hit in verdict.hits), verdict.hits
    assert not any("不属完整 /api/v2 路径段" in hit for hit in verdict.hits), verdict.hits


def test_adjacent_namespace_extra_path_alone_still_passes(tmp_path: Path) -> None:
    """R1 残差：真实 v2 段完整时，额外相邻命名空间路径不判 fail——不因邻接命名
    空间存在而失败，其 v2 专属标签/latest 路径段/禁用键均不在扫描面（段边界＝
    完整 /api/v2 路径段）。"""
    def mutation(document: dict) -> None:
        document["paths"]["/api/v20/latest_calc"] = {
            "get": {
                "operationId": "gate_probe_v20",
                "tags": ["v2-runs"],
                "base_hash": "0" * 64,
                "responses": {
                    "422": {"content": {"application/json": {"schema": {"type": "object"}}}}
                },
            }
        }

    verdict = _judge(_tampered(tmp_path, mutation))
    assert (verdict.status, verdict.hits) == ("pass", ()), (verdict.detail, verdict.hits)


@pytest.mark.parametrize("extension", ["API metadata only", {"get": {"operationId": "listRuns"}}])
def test_paths_extension_is_not_a_path_item(tmp_path: Path, extension: object) -> None:
    """Paths Object 的 x-* 扩展可以是任意 JSON，不是 Path Item 或操作。"""
    def mutation(document: dict) -> None:
        document["paths"]["x-note"] = extension

    verdict = _judge(_tampered(tmp_path, mutation))
    assert (verdict.status, verdict.hits) == ("pass", ())


def test_malformed_path_item_keeps_its_pointer(tmp_path: Path) -> None:
    def mutation(document: dict) -> None:
        document["paths"]["/api/v2/runs"] = "not a path item"

    verdict = _judge(_tampered(tmp_path, mutation))
    assert verdict.status == "fail"
    assert any(hit.startswith("/paths/~1api~1v2~1runs: path item") for hit in verdict.hits)


def test_error_response_extra_media_and_annotations_allowed(tmp_path: Path) -> None:
    """R4 残差：4xx 校验只针对 application/json 的实际 schema 引用——application/json
    的说明/注解字段与附加的其他媒体类型（schema 任意）不构成违规。"""
    def mutation(document: dict) -> None:
        content = _create_run_error_response(document)["content"]
        content["application/json"]["schema"]["description"] = "附在引用旁的合法说明"
        content["application/json"]["x-gate-note"] = {"envelope": "ErrorEnvelope"}
        content["text/plain"] = {"schema": {"type": "string"}, "description": "非引用媒体"}

    verdict = _judge(_tampered(tmp_path, mutation))
    assert (verdict.status, verdict.hits) == ("pass", ()), (verdict.detail, verdict.hits)


_REWORK_CASES = (
    (
        "v2_operation_id_swapped_with_legacy",
        _swap_v2_operation_id_with_legacy,
        ((f"{_RUNS}/get/operationId", "驼峰"),),
    ),
    (
        "security_double_channel_duplicated",
        lambda d: _set_security(
            d, "/api/v2/ai/turns/{turn_id}/stream", [{"httpBearer": []}, {"httpBearer": []}]
        ),
        ((f"{_STREAM}/security/1", "两种获准且不同的方案"),),
    ),
    (
        "security_single_channel_undeclared_scheme",
        lambda d: _set_security(d, "/api/v2/runs", [{"gateProbeScheme": []}]),
        ((f"{_RUNS}/get/security/0", "未获准 scheme"),),
    ),
    (
        "security_single_channel_empty_requirement",
        lambda d: _set_security(d, "/api/v2/runs", [{}]),
        ((f"{_RUNS}/get/security/0", "恰含一个 scheme"),),
    ),
    (
        "security_single_channel_query_token_only",
        _single_channel_query_token_only,
        ((f"{_RUNS}/get/security", "单通道须为 'httpBearer'"),),
    ),
    (
        "error_schema_retargeted_name_kept_in_description",
        _retarget_error_schema_keep_name,
        ((f"{_RUNS}/post/responses/422", "响应未引用 ErrorEnvelope"),),
    ),
    (
        "error_envelope_kept_in_example_only",
        _keep_error_example_only,
        ((f"{_RUNS}/post/responses/422", "响应未引用 ErrorEnvelope"),),
    ),
)


@pytest.mark.parametrize(("mutation", "expected"), **_cases(_REWORK_CASES))
def test_rework_counterexample_fails(
    tmp_path: Path, mutation, expected: tuple[tuple[str, ...], ...]
) -> None:
    """R2–R4 反例：归属对调/通道伪双/未获准/空条目/引用改指/样例抵扣的副本判 fail 并定位。"""
    assert _judge(_OPENAPI).status == "pass"
    _hits_all(_judge(_tampered(tmp_path, mutation)), *expected)


_LEGAL_CASES = (
    ("untampered_copy", lambda document: None),
    ("double_channel_reversed_order", _double_channel_reversed_order),
)


@pytest.mark.parametrize(("mutation",), **_cases(_LEGAL_CASES))
def test_legal_declaration_still_passes(tmp_path: Path, mutation) -> None:
    """合法对照：未改动副本/双通道两方案次序对调——判 pass 且零命中。"""
    verdict = _judge(_tampered(tmp_path, mutation))
    assert (verdict.status, verdict.hits) == ("pass", ()), (verdict.detail, verdict.hits)


def test_structural_anomaly_keeps_checking_other_faces(tmp_path: Path) -> None:
    """R5（直调）：非字符串对象标签不再以 TypeError 代替报告——标签指针与另一面
    （base_hash）命中并存于同一 Verdict。"""
    verdict = _judge(_tampered(tmp_path, _object_tag_and_base_hash))
    _hits_all(
        verdict,
        ("/paths/~1api~1v2~1meta/get/tags/1", "非字符串"),
        (f"{_RUNS}/get/base_hash", "禁用键 base_hash"),
    )


def test_structural_anomaly_cli_emits_json_with_exit_fail(tmp_path: Path) -> None:
    """R5（CLI）：同一副本经 source 子命令——stdout 为 JSON 报告、stderr 无 traceback、exit 1。"""
    result = _run(_openapi_args(_tampered(tmp_path, _object_tag_and_base_hash)))
    assert result.stderr == "", result.stderr
    report = json.loads(result.stdout)
    check = _checks(report)["openapi_v2_section"]
    assert (report["status"], report["exit_code"], result.returncode) == ("fail", 1, 1)
    assert check["status"] == "fail"
    assert any("/tags/1" in hit and "非字符串" in hit for hit in check["hits"]), check["hits"]
    assert any("禁用键 base_hash" in hit for hit in check["hits"]), check["hits"]
