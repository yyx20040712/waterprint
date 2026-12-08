"""魔法数字门禁：内核与服务代码数值字面量仅限真源区（ADR-009 附则）。

输入:  core/waterprint 与 server/waterprint_server 源码的 AST
输出:  违规清单（退出码 1）或 OK 摘要（退出码 0）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（docs/business-logic.md §9 / AGENTS.md §3 / ADR-009）：
#   a) 代码中的数值字面量（int/float）只允许 0/1/2/10（索引/计数/幂底）；
#      其余数值（24、0.5632、3000、0.85…）一律来自 registry 真源或
#      assumptions/coefficients 注入——工程默认值带出处是可复算前提；
#   b) 白名单区（数值允许出现）：core/waterprint/registry/**
#      （注册表真源）、core/waterprint/contracts/quantity.py（单位定义）、
#      core/waterprint/units_lib/**/manifest.py（单元默认值=带出处的
#      声明式真源，B-3 裁决方案①——按"前缀+文件名"双条件精确命中，
#      同前缀下 compute.py 等其余文件继续严管）；
#   c) 豁免路径：任意层级 tests/ 目录（golden 期望值走 norms 手算表，
#      由测试只读锁承担纪律）；
#   d) server 层同规：配置数值属 settings/env/数据包，不内联代码；
#   e) 骨架期文件为纯注释 = 零命中空转；M1 实现起即咬人（负向测试已证）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import ast
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCAN_ROOTS = (
    REPO / "core" / "waterprint",
    REPO / "server" / "waterprint_server",
)
ALLOWED_VALUES = {0, 1, 2, 10}
WHITELIST_PREFIXES = (
    "core/waterprint/registry/",
)
WHITELIST_EXACT = ("core/waterprint/contracts/quantity.py",)
# DRAFT 批声明面白名单（总控裁决放行 2026-08-26 问询）：drafting 的
# styles.py/sheets.py 是制图标准常量的声明面（幅面尺寸 A0~A4/图层颜色索引/
# GB/T 50001 图框参数），与 units_lib manifest.py"带出处的声明式真源"同款
# ——每条常量带标准出处注记；其余 drafting 文件（plan/section/dxf_writer）
# 继续严管（数值取自结果字段/registry/单位换算契约，零工程字面量）。
WHITELIST_DECLARATION = (
    # WP1-b1 S1 三声明面（2026-11-23；implementation-plan §4 既有文件修改表
    # check_magic_numbers 行：精确登记三个文件，不放宽其他文件）：
    # - canonical_json.py：H-O04 资源上限（输入 16 MiB/深度 64/键 4096，
    #   主控批准 2026-11-23，integration-notes §7.5）＋I-JSON 安全整数界
    #   ±(2^53-1)（hashing §2.2）＋RFC 8785 定点区间 [1e-6,1e21)（§3.2.2.3）
    #   ＋JSON 结构字节/控制符码点（RFC 8785 转义表；0x22 引号等）。
    # - engineering_quantity.py：scale 硬上限 24 与 value 文本 256（hashing
    #   §3.1 a6＋H-O04）＋换算因子连分数恢复分母上界（§3.3 受控十进制
    #   换算；白名单因子分母 ≤86400）＋UTF-16 代理项区码点。
    # - schema_common.py：UUIDv4/64 位 hex/RFC 3339 六位小数秒等标量
    #   模式中的计数（domain §2.1 通用标量表）＋注册身份注解长度边界
    #   128（registry §5.1 代码块；S2a 主控追认 2026-11-23）。
    "core/waterprint/contracts/canonical_json.py",
    "core/waterprint/contracts/engineering_quantity.py",
    "core/waterprint/contracts/schema_common.py",
    # WP1-b1 S2b（2026-11-23；implementation-plan §4 既有文件修改表
    # check_magic_numbers 行先例）：evaluation_specs.py 声明面——
    # MappingOperator 元数表（evaluation §4.3.2.1：add/multiply/min/max
    # ≥2、subtract/divide 恰 2、negate 恰 1、if 恰 3）唯一非白名单
    # 数值即 if 元数字面量 3，属契约结构常量非工程数值。
    "core/waterprint/contracts/evaluation_specs.py",
    "core/waterprint/drafting/styles.py",
    "core/waterprint/drafting/sheets.py",
    # WP1-b1 S6-R（2026-12-08；implementation-plan §4 既有文件修改表
    # check_magic_numbers 行先例同款）：source_set.py 声明面——来源图资源
    # 上限 10,000 节点/50,000 边（hashing §8.3；H-O04 已批准容量，S6-R M2
    # 整改落地；沿 canonical_json H-O04 16MiB/深度 64/键 4096 同族先例）。
    "core/waterprint/contracts/source_set.py",
    # B8 R3：SECS_PER_DAY 单源真源——收敛 13 份 manifest 重复定义；
    # _unit_compute 零数值字面量不在白名单。
    "core/waterprint/units_lib/_constants.py",
    # B12 裁定8（R 轮 G1-01 收敛）：ResultCache 容量默认值声明式真源
    # （512 条——§17.2 出处；落盘 512MB 语义载 cache.py 规格头，常量
    # 随落盘批实装；B8 _constants.py 同款先例）。
    "core/waterprint/graph/cache.py",
    # C2-3d V5：管廊工程常量声明面（断面 0.8m/净空 1.2m/缩进上限比例
    # 0.25——briefs/task-C2-3d-plan.md §二 V5 出处；
    # 渲染几何常量非业务假设——registry 面外声明式真源，cache.py 同款）。
    "core/waterprint/geometry/pipes.py",
    # 批3b 主控裁定 B-3b-2 案甲（b3b-blockers.md）：flows params_guard
    # 拆件 builtin 带声明面——q_avg_daily 硬界/提示带锚值（m³/d 声明
    # 5184000.0/1000000.0/10.0 经 quantity parse 因子换算 R3，零 m³/s
    # 裸字面量；数值权威=b3a-research.md §二 A 组+§七追认 2026-09-26
    # 用户「全部追认」，每常量带出处注记；cache.py/pipes.py 声明面先例）。
    "core/waterprint/flows/params_guard.py",
    # 门一回炉 k2-W3/d1-N1（2026-10-02）：project/migration.py 声明面——
    # _ROUND_DIGITS_M3D=6（v3→v4 迁移舍入定点 round(x,6) 位数）直写
    # 真源值（撤「2*2+2」伪装加法式——审查裁定伪装比字面量更害）；
    # 本文件唯一非白名单数值字面量即该常量，86400 换算经 quantity
    # parse 派生（_SECONDS_PER_DAY）保持严管口径（cache.py/pipes.py
    # 声明面先例）。
    "core/waterprint/project/migration.py",
    # WP1-b1 S4b（2026-11-24；主控裁定 C-14 追裁——偏差 1）：server 侧 OpenAPI 契约
    # 常量的唯一数值声明面，精确登记一件、不放宽其他 server 文件。四个常量逐一带
    # 出处（见该文件的常量注释）：PAGE_DEFAULT_LIMIT=100／PAGE_MAX_LIMIT=1000 取
    # H-O04/IP-O04 候选值（主控批准 2026-11-23，integration-notes §7.5）；
    # EXPECTED_DECLARED_OPERATIONS=37／EXPECTED_DECLARED_PATHS=32 取 api-contract
    # §4.2（36 编号、37 操作，#30 含两个 GET；32 条新路径）。其余九件清单/模型/
    # 合并模块与 main.py 不新增白名单外数值字面量，也不以乘积或和式伪装。
    "server/waterprint_server/services/openapi_catalog_common.py",
)
# units_lib 真源区只放行 manifest.py：前缀 + 文件名双条件，
# 直接加前缀会连带放行同目录 compute.py（B-3 裁决方案①明令禁止）。
WHITELIST_MANIFEST = ("core/waterprint/units_lib/", "/manifest.py")
EXCLUDED_PARTS = {"tests", "__pycache__"}


def is_whitelisted(rel: str) -> bool:
    prefix, suffix = WHITELIST_MANIFEST
    return (
        rel.startswith(WHITELIST_PREFIXES)
        or rel in WHITELIST_EXACT
        or rel in WHITELIST_DECLARATION
        or (rel.startswith(prefix) and rel.endswith(suffix))
    )


def is_excluded(path: Path) -> bool:
    return EXCLUDED_PARTS.intersection(path.relative_to(REPO).parts) != set()


def numeric_violations(path: Path) -> list[tuple[int, object]]:
    """返回 [(行号, 字面量值)]；仅统计代码 AST 常量（注释/文档串天然排除）。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[tuple[int, object]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant):
            continue
        value = node.value
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if value in ALLOWED_VALUES:
            continue
        found.append((getattr(node, "lineno", 0), value))
    return found


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    problems: list[str] = []
    scanned = 0
    for root in SCAN_ROOTS:
        for path in sorted(root.rglob("*.py")):
            if is_excluded(path):
                continue
            scanned += 1
            rel = path.relative_to(REPO).as_posix()
            if is_whitelisted(rel):
                continue
            for lineno, value in numeric_violations(path):
                problems.append(f"{rel}:{lineno} 魔法数字 {value}（真源区外）")
    if problems:
        print(f"[FAIL] 魔法数字违规 {len(problems)} 处（数值只许来自 registry/单元 manifest/假设清单/系数库）：")
        for item in problems:
            print(f"  - {item}")
        return 1
    print(
        f"[OK] 魔法数字：{scanned} 个源文件字面量合规"
        f"（白名单区 registry/quantity/units_lib manifest.py/drafting 声明面"
        f"（styles/sheets，DRAFT 批裁决）之外仅允许 {sorted(ALLOWED_VALUES)}）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
