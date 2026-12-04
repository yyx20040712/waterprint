"""closure source 判定 registry_catalog 的 pytest 件：manifest 形状与版本、登记文件、输入不可用。

输入:  scripts/check_municipal_closure.py（入口编排）＋真实仓数据包与独立快照（只读）
       ＋tmp_path 下的数据包副本（变异后按需同步摘要，使变异只命中被测判定）
输出:  断言结果（manifest 键集与角色规则、显式版本、登记文件摘要/在场/路径逃逸、
       manifest 与独立快照不可用、夹具自证）；夹具绝不向仓内写文件
覆盖:  test-plan §2.7～§2.8；registry-boundary §4.2～§4.3；主控裁定 C-11；拆分见
       C-13 第 7 条与再拆裁定。结构文件形状与独立快照全等段见
       test_municipal_closure_registry_structure.py。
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
DATA: Path = _FIXTURES.DATA
SNAPSHOT: Path = _FIXTURES.SNAPSHOT
MANIFEST = _FIXTURES.MANIFEST
STRUCTURE = _FIXTURES.STRUCTURE
POLICIES = _FIXTURES.POLICIES
Edit = _FIXTURES.Edit
# 局部别名：沿用原私有名，使用例体保持拆分前的断言原文
_edit = _FIXTURES.edit
_judge = _FIXTURES.judge
_hit = _FIXTURES.hit
_definition = _FIXTURES.definition
_cases = _FIXTURES.cases


@pytest.fixture()
def pkg(tmp_path: Path) -> Path:
    """数据包副本（仓外）：夹具只改副本。"""
    return _FIXTURES.copy_package(tmp_path)


# ═══ M 段：manifest 形状与版本、登记文件、输入不可用、夹具自证 ═══
_MANIFEST_CASES = (
    (
        "extra_key",
        lambda m: m.update(note="x"),
        "manifest.json: 键集须精确为",
    ),
    (
        "missing_key",
        lambda m: m.pop("schema_version"),
        "manifest.json: 键集须精确为",
    ),
    (
        "entry_extra_key",
        lambda m: m["files"][0].update(bytes=1),
        "files/0: 登记项键集须精确为",
    ),
    (
        "no_policies",
        lambda m: m["files"].pop(),
        "须至少登记一条 quantity_policies",
    ),
    (
        "two_definitions",
        lambda m: m["files"].append(dict(m["files"][0])),
        "unit_definitions 须恰登记一条",
    ),
    (
        "unknown_role",
        lambda m: m["files"][1].update(role="notes"),
        "files/1/role: 未知 role",
    ),
    (
        "entry_not_object",
        lambda m: m["files"].__setitem__(1, "x"),
        "files/1: 登记项须为对象",
    ),
)


@pytest.mark.parametrize(("mutation", "expected"), **_cases(_MANIFEST_CASES))
def test_manifest_shape_fail_closed(pkg: Path, mutation: Edit, expected: str) -> None:
    """manifest 键集/登记项键集/角色规则 → 拒，并如实登记未执行项。"""
    _edit(pkg, MANIFEST, mutation)
    verdict = _judge(pkg)["registry_catalog"]
    _hit(verdict, expected)
    assert verdict.not_run


def test_registry_version_must_match_explicit_argument(pkg: Path) -> None:
    """manifest 绑定版本 ≠ 显式 registry_version → 拒（不回退到其他版本）。"""
    verdicts = _judge(pkg, version="municipal-structure-0.9")
    _hit(verdicts["registry_catalog"], "manifest.json/registry_version", "municipal-structure-0.9")


def test_registered_digest_mismatch_fails(pkg: Path) -> None:
    """登记文件摘要不符（改文件不同步 manifest）→ 拒；只动策略文件故数据包判定不受影响。"""
    (pkg / POLICIES).write_bytes((pkg / POLICIES).read_bytes() + b"\n")
    verdicts = _judge(pkg)
    _hit(verdicts["registry_catalog"], "files/1/sha256", "摘要不符")
    assert verdicts["data_package"].status == "pass"


def test_registered_file_missing_fails(pkg: Path) -> None:
    """登记文件不在场 → 两项判定均拒。"""
    (pkg / POLICIES).unlink()
    verdicts = _judge(pkg)
    _hit(verdicts["registry_catalog"], "files/1", "不在场")
    _hit(verdicts["data_package"], "登记文件不在场")


def _escaped_policy(root: Path, kind: str) -> str:
    """策略文件移到越界位置并返回其登记路径；目标在场且字节不变（去掉路径约束即放行）。"""
    return _FIXTURES.escaped_policy(root, kind)


@pytest.mark.parametrize("kind", ["absolute", "dotdot", "backslash", "symlink"])
def test_registered_path_escape_fails_closed(pkg: Path, kind: str) -> None:
    """路径逃逸（绝对路径/../反斜杠/符号链接）→ registry_catalog 拒。"""
    _edit(pkg, MANIFEST, lambda m: m["files"][1].update(path=_escaped_policy(pkg, kind)))
    verdicts = _judge(pkg)
    _hit(verdicts["registry_catalog"], "files/1/path", "登记文件路径须为数据包内相对路径")
    # 符号链接名即未登记文件
    assert verdicts["data_package"].status == (
        "fail" if kind == "symlink" else "pass")


_MANIFEST_UNUSABLE = (
    ("missing", None),
    ("unparseable", b"{not json"),
    ("duplicate_key", b'{"a": 1, "a": 2}'),
    ("top_level_array", b"[]"),
    ("files_not_array", b'{"schema_version": "1.0.0", "files": {}}'),
)


@pytest.mark.parametrize(
    ("content",),
    [(item[1],) for item in _MANIFEST_UNUSABLE],
    ids=[item[0] for item in _MANIFEST_UNUSABLE],
)
def test_manifest_unusable_fails_closed_with_not_run(pkg: Path, content: bytes | None) -> None:
    """manifest 缺失/不可解析/重复键 → 两项判定 fail 且登记未执行项（绝不冒充通过）。"""
    if content is None:
        (pkg / MANIFEST).unlink()
    else:
        (pkg / MANIFEST).write_bytes(content)
    verdicts = _judge(pkg)
    assert all(v.status == "fail" and v.hits and v.not_run for v in verdicts.values())


_SNAPSHOT_UNUSABLE = (
    ("missing", None),
    ("unparseable", b"{not json"),
    ("bad_shape", b'{"definitions": "x"}'),
)


@pytest.mark.parametrize(
    ("content",),
    [(item[1],) for item in _SNAPSHOT_UNUSABLE],
    ids=[item[0] for item in _SNAPSHOT_UNUSABLE],
)
def test_snapshot_unusable_fails_closed(pkg: Path, tmp_path: Path, content: bytes | None) -> None:
    """独立快照缺失/不可解析/形状不合 → registry_catalog 拒；数据包判定不受影响。"""
    snapshot = tmp_path / "snapshot.json"
    if content is not None:
        snapshot.write_bytes(content)
    verdicts = _judge(pkg, snapshot)
    _hit(verdicts["registry_catalog"], "独立快照")
    assert verdicts["data_package"].status == "pass"


def test_pristine_copy_passes_both_judgments(pkg: Path) -> None:
    """夹具自证：未变异副本两项判定均 pass（否则负夹具的 fail 不具归因力）。"""
    verdicts = _judge(pkg)
    assert list(verdicts) == ["registry_catalog", "data_package"]
    assert all(v.status == "pass" and not v.hits and not v.not_run for v in verdicts.values())


def test_missing_manifest_reports_system_reason(pkg: Path) -> None:
    """S5c 补（S7a 待处置清单闭合）：manifest.json 缺失 → 命中含「不可读或不可解析」＋非空系统原因文本。"""
    (pkg / MANIFEST).unlink()
    catalog = _judge(pkg)["registry_catalog"]
    assert catalog.status == "fail"
    assert any(
        "manifest.json: 不可读或不可解析（" in hit
        and "不可读或不可解析（）" not in hit
        for hit in catalog.hits
    ), catalog.hits
