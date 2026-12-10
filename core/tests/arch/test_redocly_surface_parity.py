"""架构门禁镜像：Redocly 契约门 R8 对账——实际规则/指针面与批准面精确相等。

输入:  api-contracts/redocly.yaml＋api-contracts/.redocly.lint-ignore.yaml
       （被对账实际面，只读）＋api-contracts/redocly-approved-surface.json
       （R8 批准面唯一维护处）＋tmp_path 篡改副本（反例，不动仓内文件）
输出:  断言结果（正例三向精确相等；反例：少一项规则加严、同数错指针均红）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5c，2026-12-04；implementation-plan §8 S5c 行 R8；
#   C-15＝integration-notes §7.18 与 api-contracts/README.md 登记面）：
#   R8 判定面＝**精确相等**——实际配置的规则集（含每条 severity 形态）与
#   指针豁免清单必须逐条等于批准面；少一项（加严静默丢失）、同数错指针
#   （改一条指针位置冒充同数）、多一项（未经批准的放宽/豁免）均红。
#
#   批准面唯一维护处＝api-contracts/redocly-approved-surface.json（机器可
#   读登记；规则/指针变更先改它——一处维护一处引用；redocly.yaml 与
#   .redocly.lint-ignore.yaml 是被对账对象，README 登记段为散文载体）。
#   C-15 人审记录（integration-notes §7.18）为批准依据，不在仓内复制。
#
#   实际面解析用 pyyaml（core 显式依赖 pyyaml>=6.0，非隐式传递）；比较逻辑
#   fail-closed：实际面文件缺失/畸形/键形态不符即红（不冒充相等）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.arch

REPO_ROOT = Path(__file__).resolve().parents[3]
APPROVED = REPO_ROOT / "api-contracts" / "redocly-approved-surface.json"
CONFIG = REPO_ROOT / "api-contracts" / "redocly.yaml"
IGNORE = REPO_ROOT / "api-contracts" / ".redocly.lint-ignore.yaml"
ENTRY = "openapi.json"  # 指针清单条目键＝入口件路径相对配置目录


def actual_surface(config: Path, ignore: Path) -> dict:
    """实际面归一：extends 列表＋rules（name→标量或对象原样）＋指针清单。"""
    document = yaml.safe_load(config.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or not isinstance(document.get("rules"), dict):
        raise AssertionError(f"redocly.yaml 顶层/rules 须为映射：{type(document)}")
    rules: dict[str, object] = {}
    for name, raw_severity in document["rules"].items():
        severity: object = raw_severity
        if severity is False:
            severity = "off"  # YAML 1.1：off/no/false 同义（Redocly 语义 off＝布尔 false）
        rules[str(name)] = severity if isinstance(severity, (str, dict)) else f"<非标量/对象：{severity!r}>"
    listing = yaml.safe_load(ignore.read_text(encoding="utf-8"))
    if not isinstance(listing, dict) or not isinstance(listing.get(ENTRY), dict):
        raise AssertionError(f"ignore 清单须含 {ENTRY} 映射：{type(listing)}")
    pointers: dict[str, set[str]] = {}
    for rule_name, entries in listing[ENTRY].items():
        if not isinstance(entries, list) or not all(isinstance(p, str) for p in entries):
            raise AssertionError(f"ignore[{rule_name}] 须为字符串指针列表")
        pointers[str(rule_name)] = set(entries)
    return {
        "extends": [str(item) for item in document.get("extends", [])],
        "rules": rules,
        "ignored_pointers": pointers,
    }


def approved_surface(path: Path) -> dict:
    """批准面读取（唯一维护处）：JSON；指针列表转集合比对（顺序无语义）。"""
    document = json.loads(path.read_text(encoding="utf-8"))
    pointers = {
        str(rule): set(entries)
        for rule, entries in document.get("ignored_pointers", {}).get(ENTRY, {}).items()
    }
    return {
        "extends": [str(item) for item in document.get("extends", [])],
        "rules": document.get("rules", {}),
        "ignored_pointers": pointers,
    }


def assert_parity(actual: dict, approved: dict) -> None:
    """三向精确相等断言（任一方向不等即 AssertionError，逐方向报差异）。"""
    assert actual["extends"] == approved["extends"], (
        f"extends 不等：实际={actual['extends']} 批准={approved['extends']}")
    assert actual["rules"] == approved["rules"], (
        f"规则面不等（精确相等）：实际键={sorted(actual['rules'])} "
        f"批准键={sorted(approved['rules'])} 差异="
        f"{ {k: (actual['rules'].get(k), approved['rules'].get(k)) for k in set(actual['rules']) | set(approved['rules']) if actual['rules'].get(k) != approved['rules'].get(k)} }")
    assert actual["ignored_pointers"] == approved["ignored_pointers"], (
        f"指针面不等（精确相等）：实际={ {k: sorted(v) for k, v in actual['ignored_pointers'].items()} } "
        f"批准={ {k: sorted(v) for k, v in approved['ignored_pointers'].items()} }")


def test_real_repo_matches_approved_surface() -> None:
    """正例：真实仓实际面 ≡ 批准面（R8 精确相等）。"""
    assert_parity(actual_surface(CONFIG, IGNORE), approved_surface(APPROVED))


def test_approved_surface_shape() -> None:
    """批准面形状：9 规则＋8 指针（全为 operation-4xx-response——WP2-b1 迁 3.2 后
    itemSchema 在 3.2 合法，原 2 条 struct 豁免删除，红线＝删除后 lint 实跑 exit 0）。"""
    approved = approved_surface(APPROVED)
    assert len(approved["rules"]) == 9
    assert approved["rules"]["operation-4xx-response"] == {"severity": "error"}
    assert approved["rules"]["no-empty-servers"] == "off"
    assert approved["rules"]["no-unused-components"] == "warn"
    pointers = approved["ignored_pointers"]
    assert sorted(pointers) == ["operation-4xx-response"]
    assert len(pointers["operation-4xx-response"]) == 8
    assert "struct" not in pointers
    assert all(p.startswith("#/paths/") for entries in pointers.values() for p in entries)


def _drop_one_rule(tmp_path: Path) -> tuple[Path, Path, Path]:
    """反例工厂①：实际面少一项规则加严（删 security-defined）。"""
    config = tmp_path / "redocly.yaml"
    ignore = tmp_path / "ignore.yaml"
    document = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    del document["rules"]["security-defined"]
    config.write_text(yaml.safe_dump(document, allow_unicode=True), encoding="utf-8")
    ignore.write_text(IGNORE.read_text(encoding="utf-8"), encoding="utf-8")
    return APPROVED, config, ignore


def _misplace_pointer(tmp_path: Path) -> tuple[Path, Path, Path]:
    """反例工厂②：同数错指针——一条 operation-4xx-response 指针改挂实际面
    私设的 struct 组（WP2-b1 起批准面已无 struct 组：总数不变、集合不等）。"""
    config = tmp_path / "redocly.yaml"
    ignore = tmp_path / "ignore.yaml"
    config.write_text(CONFIG.read_text(encoding="utf-8"), encoding="utf-8")
    listing = yaml.safe_load(IGNORE.read_text(encoding="utf-8"))
    entry = listing[ENTRY]
    stolen = entry["operation-4xx-response"].pop()
    entry["struct"] = [stolen]  # 总数不变、分组不等（同数错指针）
    ignore.write_text(yaml.safe_dump(listing, allow_unicode=True), encoding="utf-8")
    return APPROVED, config, ignore


@pytest.mark.parametrize("factory", [_drop_one_rule, _misplace_pointer], ids=["missing_rule", "misplaced_pointer"])
def test_drifted_surfaces_fail(factory, tmp_path: Path) -> None:
    """反例：少一项规则加严／同数错指针 → 对账红（精确相等不成立）。"""
    approved, config, ignore = factory(tmp_path)
    with pytest.raises(AssertionError):
        assert_parity(actual_surface(config, ignore), approved_surface(approved))


def test_extra_pointer_fails(tmp_path: Path) -> None:
    """反例③：未经批准新增一条豁免指针（放宽静默进仓）→ 对账红。"""
    listing = yaml.safe_load(IGNORE.read_text(encoding="utf-8"))
    listing[ENTRY]["operation-4xx-response"].append("#/paths/~1api~1v2~1probe/get/responses/200")
    ignore = tmp_path / "ignore.yaml"
    ignore.write_text(yaml.safe_dump(listing, allow_unicode=True), encoding="utf-8")
    with pytest.raises(AssertionError):
        assert_parity(actual_surface(CONFIG, ignore), approved_surface(APPROVED))
