"""closure source 判定 openapi_v2_section 的 pytest 件：/api/v2 段冻结面复核。

输入:  scripts/check_municipal_closure.py（入口编排）＋真实仓入库件
       api-contracts/openapi.json（只读）＋tmp_path 下的篡改副本（夹具绝不向仓内写文件）
输出:  断言结果（真实仓经 CLI source 判定 pass；入库件缺失/不可解析 fail-closed；
       C-14 冻结面 8 处变异点逐只金丝雀：路径计数、操作计数、双通道拆分、驼峰
       operationId 重复、tag 越清单、信封摘除、base_hash 注入、latest 路径注入——
       变异副本直调判 fail，原件同函数 pass）
覆盖:  implementation-plan §5.3、§7.2；C-14；主控批复 Q4/Q5（2026-11-25）。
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
