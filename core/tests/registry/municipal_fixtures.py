"""municipal 注册边界测试的共用助手：数据包副本工厂、变异工厂、结构化拒绝断言、装载。

输入:  入库数据包 data/municipal（只读）＋tmp_path
输出:  常量与普通函数／工厂（不放 pytest fixture——各测试件保留薄夹具）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4a2 第二提交，2026-11-24；C-13 第 7 条；主控裁定 B）
#
# 【性质】非测试助手模块：无 test_／properties_ 前缀＝pytest 不收集（python_files
#   白名单外）。消费面＝test_municipal.py、test_municipal_package.py、
#   test_municipal_design_revision.py 三件，以 importlib 路径装载（先例
#   core/tests/units_lib/condition_mapping_facts.py）。
#
# 【内容】此前为凑行数内联在 test_municipal.py 的助手在此恢复为助手：
#   digest（原 _digest 助手内联三处）、make_package／patch_document／
#   expect_error／load（原 _package／_patch／_raises／_load，签名与挤压的
#   单行写法恢复为常规写法）。测试件经局部别名沿用原私有名，用例体保持原文。
#   助手名不带下划线：消费件以模块属性取用（ruff SLF001 不豁免测试件）。
#
# 【纪律】夹具绝不向仓内写文件：入库数据包只读，变异只施加于 tmp_path 副本。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from waterprint.registry.municipal import MunicipalRegistry, load_municipal_registry
from waterprint.registry.municipal_package import RegistryError

REPO = Path(__file__).resolve().parents[3]
DATA_DIR = REPO / "data" / "municipal"
MANIFEST = DATA_DIR / "manifest.json"
MANIFEST_NAME = "manifest.json"
STRUCTURE = "registry-structure-1.0.json"
POLICY = "quantity-policies-1.0.0.json"
VERSION = "municipal-structure-1.0"
SLOT_KINDS = (
    ("parameter", "parameter_spec_refs"),
    ("formula", "formula_spec_refs"),
    ("constraint", "constraint_spec_refs"),
    ("condition_mapping", "condition_mapping_spec_refs"),
)
Change = Callable[[dict[str, Any]], None]


def load(path: Path) -> MunicipalRegistry:
    """按缺省结构版本装载（显式版本口径由 VERSION 单一来源给出）。"""
    return load_municipal_registry(path, registry_version=VERSION)


def expect_error(
    call: Callable[[], object], code: str, path: str | None = None
) -> RegistryError:
    """断言结构化拒绝（稳定 code＋字段路径）；返回异常供后续断言。"""
    with pytest.raises(RegistryError) as excinfo:
        call()
    assert excinfo.value.code == code
    if path is not None:
        assert excinfo.value.path == path
    return excinfo.value


def digest(path: Path) -> str:
    """文件原始字节的 sha256（stdlib 独立口径，不经产品 canonicalizer）。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_package(
    tmp_path: Path,
    changes: dict[str, Change] | None = None,
    manifest_change: Change | None = None,
    *,
    fix_digest: bool = True,
) -> Path:
    """入库数据包复制到 tmp 并施加变异，返回 manifest 路径。"""
    for name in (STRUCTURE, POLICY, MANIFEST_NAME):
        shutil.copyfile(DATA_DIR / name, tmp_path / name)
    applied = dict(changes or {})
    if manifest_change:
        applied[MANIFEST_NAME] = manifest_change
    for name, change in applied.items():
        document = json.loads((tmp_path / name).read_text(encoding="utf-8"))
        change(document)
        (tmp_path / name).write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    if fix_digest:
        manifest = json.loads((tmp_path / MANIFEST_NAME).read_text(encoding="utf-8"))
        for entry in manifest["files"]:
            entry["sha256"] = digest(tmp_path / entry["path"])
        (tmp_path / MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    return tmp_path / MANIFEST_NAME


def patch_document(index: int | None = None, **fields: Any) -> Change:
    """变异工厂：index=None 改结构文档顶层键，否则改 definitions[index] 的键。"""

    def change(document: dict[str, Any]) -> None:
        target = document if index is None else document["definitions"][index]
        target.update(fields)

    return change
