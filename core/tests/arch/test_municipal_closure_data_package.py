"""closure source 判定 data_package 的 pytest 件：数据包清单完整性与禁入引用。

输入:  scripts/check_municipal_closure.py（入口编排）＋真实仓数据包与独立快照（只读）
       ＋tmp_path 下的数据包副本（向副本放入新文件并登记，或直接放入未登记文件）
输出:  断言结果（禁入令牌的键/字符串值/unit_kinds 条目、转义 JSON Pointer、不可解析、
       不可解码、文本扫描、未登记文件、符号链接目录、文本扫描范围）；夹具绝不向仓内
       写文件
覆盖:  test-plan §2.7～§2.8；registry-boundary §4.2～§4.3；主控裁定 C-11；拆分见
       C-13 第 7 条。
"""

from __future__ import annotations

import importlib.util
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
Edit = _FIXTURES.Edit
POLICIES = _FIXTURES.POLICIES
# 局部别名：沿用原私有名，使用例体保持拆分前的断言原文
_register = _FIXTURES.register
_judge = _FIXTURES.judge
_hit = _FIXTURES.hit
_cases = _FIXTURES.cases


@pytest.fixture()
def pkg(tmp_path: Path) -> Path:
    """数据包副本（仓外）：夹具只改副本。"""
    return _FIXTURES.copy_package(tmp_path)


_PACKAGE_CASES = (
    (
        "mine_key",
        lambda r: _register(r, "extra.json", b'{"mine_water_in": null}'),
        "/mine_water_in 键含禁入令牌",
    ),
    (
        "factor_key",
        lambda r: _register(r, "extra.json", b'{"factor.mine_a1": 1}'),
        "/factor.mine_a1 键含禁入令牌",
    ),
    (
        "removal_value",
        lambda r: _register(r, "extra.json", b'{"rows": [{"note": "see removal.mine_x"}]}'),
        "/rows/0/note 字符串值含禁入令牌",
    ),
    (
        "seed_value",
        lambda r: _register(r, "extra.json", b'{"project": "mine_43836"}'),
        "/project 字符串值含禁入令牌",
    ),
    (
        "unit_kinds",
        lambda r: _register(
            r, "extra.json", b'{"unit_kinds": ["municipal_aao", "mine_water_aao"]}'
        ),
        "/unit_kinds/1 unit_kinds 条目含矿井水标识",
    ),
    (
        "escaped_pointer",
        lambda r: _register(r, "extra.json", b'{"a~b/c": "MINE_WATER"}'),
        "/a~0b~1c 字符串值含禁入令牌",
    ),
    (
        "unparseable",
        lambda r: _register(r, "extra.json", b"{not json"),
        "JSON 不可解析",
    ),
    (
        "duplicate_key",
        lambda r: _register(r, "extra.json", b'{"note": "a", "note": "b"}'),
        "JSON 不可解析",
    ),
    (
        "not_utf8",
        lambda r: _register(r, "extra.bin", b"\xff\xfe\x00"),
        "UTF-8",
    ),
    (
        "text_token",
        lambda r: _register(r, "notes.md", b"notes about mine_water\n"),
        "文本扫描",
    ),
    (
        "unregistered",
        lambda r: (r / "dormant.json").write_text("{}", encoding="utf-8"),
        "未登记文件（休眠内容）：dormant.json",
    ),
    (
        "symlinked_dir",
        lambda r: (r / "loop").symlink_to(r.parent, target_is_directory=True),
        "未登记文件（休眠内容）：loop",
    ),
)


@pytest.mark.parametrize(("mutation", "expected"), **_cases(_PACKAGE_CASES))
def test_data_package_mutation_fails_closed(pkg: Path, mutation: Edit, expected: str) -> None:
    """未登记文件（休眠内容）/禁入令牌/unit_kinds 含 mine/不可解析/不可解码 → data_package 拒；注册目录比对不受影响。"""
    mutation(pkg)
    verdicts = _judge(pkg)
    _hit(verdicts["data_package"], expected)
    assert verdicts["registry_catalog"].status == "pass"


def test_clean_registered_text_file_passes_with_text_scan_scope(pkg: Path) -> None:
    """非 JSON 文本文件只做文本扫描，并在 detail 如实标注文本扫描范围。"""
    _register(pkg, "notes.md", "municipal 数据包说明\n".encode())
    verdict = _judge(pkg)["data_package"]
    assert verdict.status == "pass" and "文本扫描 1 个（notes.md）" in verdict.detail


def test_unreadable_registered_file_reports_system_reason(pkg: Path) -> None:
    """S5c 补（S7a 待处置清单闭合）：登记文件读取失败（权限拒）→ 命中含「文件不可读」＋非空系统原因文本。"""
    target = pkg / POLICIES
    target.chmod(0o000)  # 在场但读取抛 OSError——触发「文件不可读」分支（非「不在场」）
    try:
        verdict = _judge(pkg)["data_package"]
    finally:
        target.chmod(0o644)  # 还原权限，tmp_path 清理不受阻
    assert verdict.status == "fail"
    assert any(
        "文件不可读（" in hit and "文件不可读（）" not in hit and POLICIES in hit
        for hit in verdict.hits
    ), verdict.hits
