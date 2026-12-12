"""WP2 登记 ARCH 控制样本、期望读取与隔离副本夹具件（不收集 nodeid）。

输入:  docs/norms/municipal-storage.md REG3 生效行标记段（活态期望唯一登记处）、
       真实仓 scripts/ 门禁工具与 docs/ 三册（只读）
输出:  B2 手排历史样本、REG3 生效行读取、WP2-B3 §2.1 精确准入正例样本、
       登记/同步/注记/弃用探针控制样本、WP1 零变冻结基准、sync/结构隔离
       副本夹具与 scripts 工具直跑/摘要助手；仅供
       core/tests/arch/test_wp2_file_contracts.py 消费
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

from wp2_contract_registry import render_wp2_rows

REPO_ROOT = Path(__file__).resolve().parents[3]
_NORMS_PATH = REPO_ROOT / "docs" / "norms" / "municipal-storage.md"
_REG3_BEGIN = "<!-- REG3:EFFECTIVE:BEGIN"
_REG3_END = "-- REG3:EFFECTIVE:END -->"

# ── B2 手排历史样本（2026-12-11 冻结快照；与 B2 获批登记面逐字对应——
#    W0 起作「旧条身份/类别/渲染」的历史锚，不再作活态全等期望）。

B2_REGISTRY_PATHS = (
    "api-contracts/municipal-implemented.toml",
    "core/tests/arch/test_wp2_file_contracts.py",
    "core/tests/server_contracts/test_wp2_media_reflection.py",
    "core/tests/server_contracts/test_wp2_route_parity.py",
    "scripts/contract_lines_wp1_registry.py",
    "scripts/wp2_contract_registry.py",
    "scripts/wp2_contract_sync.py",
    "scripts/wp2_contract_volumes.py",
    "scripts/wp2_openapi_compare.py",
    "server/tests/wp2/test_municipal_entry.py",
    "server/waterprint_server/municipal.py",
)
B2_KIND_COUNTS = {"py-tool": 5, "py": 1, "test": 4, "config": 1}
# 手排：Python 公开面类别字面（类别门单源语义）。
B2_KIND_BLOCK = {"py-tool": "TOOLS", "py": "SOURCE"}
# B2 五列清册行历史字面（INVENTORY 块；config 行职责在 W0 定向演进）。
B2_INVENTORY_ROWS = (
    '| `api-contracts/municipal-implemented.toml` | config | CONTRACT | municipal 运行清单：获准上线 v2 operationId 与 S 证据定位索引（B2 为显式空表，装配前读一次） | B2 设计 §4.1 |',
    '| `core/tests/arch/test_wp2_file_contracts.py` | test | ARCH | WP2 登记/分册闭合 ARCH 镜像测试（登记渲染零漂、分册索引、注册器拒绝集、类别门） | B2 设计 §3.6/§6.2 REG |',
    '| `core/tests/server_contracts/test_wp2_media_reflection.py` | test | L | municipal H5 媒体反射常驻对照（SSE 两条与 binary 两条的入库 200.content 正反对照） | B2 设计 §6.2 MEDIA/附录 A |',
    '| `core/tests/server_contracts/test_wp2_route_parity.py` | test | L | municipal 真实入口路由 parity 比较基座（L1/L2/L3 与非空证人，期望独立读入库契约与运行清单） | B2 设计 §4.3/§6.2 PAR |',
    '| `server/tests/wp2/test_municipal_entry.py` | test | S | municipal 正式启动屏障与回环 HTTP（真实模块入口、脱敏失败路径、D−I 负例矩阵） | B2 设计 §5/§6.2 START |',
)
# B2 六列 SOURCE 行历史字面（municipal.py 拆件前职责——W0 定向演进留档）。
B2_SOURCE_ROW_MUNICIPAL = (
    "| `server/waterprint_server/municipal.py` | py | L5.main | "
    "municipal 隔离生产装配工厂：运行清单驱动挂载与 D/I/C/A 四向装配核对"
    " | B2 设计 §4.1 | MunicipalAssemblyError、create_app |"
)
# §2.1 声明允许职责定向演进的旧条（其余旧条职责演进即红）。
B2_EVOLVED_PATHS = frozenset({
    "api-contracts/municipal-implemented.toml",
    "server/waterprint_server/municipal.py",
})

# ── WP2-B3 §2.1 精确准入控制样本（注册器正例探针——migration 恰两精确
#    SQL＋routers/services 同目录 py；拒绝变体由消费方在真实 TOML 上定向变异）。

MIGRATION_POSITIVE_SAMPLE = (
    '\n[[file]]\npath = "server/waterprint_server/services/municipal_migrations/001_root.sql"\n'
    'kind = "migration"\nlayer = "STORE"\nduty = "migration 精确准入正例探针"\nsource = "WP2-B3 设计 §2.1"\n'
    '\n[[file]]\npath = "server/waterprint_server/services/municipal_migrations/002_versions.sql"\n'
    'kind = "migration"\nlayer = "STORE"\nduty = "migration 精确准入正例探针"\nsource = "WP2-B3 设计 §2.1"\n'
)
PY_DIR_POSITIVE_SAMPLE = (
    '\n[[file]]\npath = "server/waterprint_server/routers/municipal_wire_probe.py"\n'
    'kind = "py"\nlayer = "L5.routers"\nduty = "同目录 py 准入正例探针"\nsource = "WP2-B3 设计 §2.1"\n'
    'exports = ["probe_public"]\n'
    '\n[[file]]\npath = "server/waterprint_server/services/municipal_runtime_probe.py"\n'
    'kind = "py"\nlayer = "L5.services"\nduty = "同目录 py 准入正例探针"\nsource = "WP2-B3 设计 §2.1"\n'
    'exports = ["probe_public"]\n'
)

# ── 登记/同步/注记/弃用探针控制样本（消费方注入隔离副本；字面冻结）。

SORT_SAMPLE = (
    '[meta]\nschema_version = 1\n\n[[file]]\npath = "scripts/wp2_contract_volumes.py"\n'
    'kind = "py-tool"\nlayer = "CI"\nduty = "由主表显式索引定位、读取并验证全部分册"\n'
    'source = "B2 设计 §3.5"\nexports = ["ContractTableError", "load_contract_tables"]\n\n'
    '[[file]]\npath = "scripts/wp2_contract_registry.py"\nkind = "py-tool"\nlayer = "CI"\n'
    'duty = "解析校验并渲染 WP2 登记记录"\nsource = "B2 设计 §3.4"\n'
    'exports = ["FileRegistration", "RegistrationError", "load_wp2_registry", "render_wp2_rows"]\n'
)
# T5 过渡态探针：登记记录（文件不建；config 类别命名空间合法）。
PENDING_RECORD = ('\n[[file]]\npath = "api-contracts/municipal_probe_future.toml"\n'
                  'kind = "config"\nlayer = "CONTRACT"\n'
                  'duty = "T5 过渡态探针记录（隔离副本）"\nsource = "T5 探针"\n')
PROBE_MODULE = '"""探针模块（隔离副本，不被导入执行）。\n\n输入: 无\n输出: 无\n"""\n'
# T6 探针行（注入 wp2 分册手写区——标记块外，不影响生成块零漂）。
ANNOTATION_PROBE_ROW = "| `docs/annotation-probe.md` | doc | DOCS | T6 注记探针（注记 12 行） | T6 探针 |\n"
DEPRECATION_PROBE_ROW = ("| `docs/deprecation-probe.md` | doc | DOCS | T6 弃用探针"
                         "(弃用: old_probe_key -> new_probe_key, 移除: 2026-01-01) | T6 探针 |\n")

# ── 分册索引/主表锚字面与 sync/零漂链最小副本清单（冻结基准）。

CLIENTS_ROW = "| [客户端职责](file-contracts-clients.md) | clients |\n"
INDEX_BEGIN = "<!-- FILE-CONTRACT-VOLUMES:BEGIN -->"
SOURCE_MARKER = "<!-- WP2-FILE-CONTRACTS:SOURCE:BEGIN"
CONFIG_PATH_CELL = 'path = "api-contracts/municipal-implemented.toml"'
MUNICIPAL_PATH = "server/waterprint_server/municipal.py"
# 设计 §3.8 冻结基准（norms REG：WP1 三标记块与 wp1 TOML 字节零变）。
WP1_TOML_SHA256 = "6cafd634453c79e76287f2e3d09c1b03eb8b0d48c93982f4d21853b075ac6b32"
WP1_BLOCK_SHA256 = {
    "CORE": "ee220a78ec8f8a6733f400278283863264a9baa67b27d005f71077f0e0e64022",
    "SERVER": "152f3a6107d0ce9e0d0b672cce6b4c1836c46821e9fa2c96eb930e2a0a436406",
    "SCRIPTS": "b3030977b5c70c396e32e3e738cf36373c7210483b1e2454af924c4c04047323",
}
SYNC_SCRIPTS = ("gen_contract_lines.py", "check_file_budgets.py", "check_structure.py",
                "check_deprecation_gate.py", "wp2_contract_registry.py",
                "wp2_contract_volumes.py", "contract_lines_wp1_registry.py",
                "wp2_contract_sync.py", "wp2_openapi_compare.py")
SYNC_TOMLS = ("wp1_file_contracts.toml", "wp2_file_contracts.toml")
SYNC_DOCS = ("file-contracts.md", "file-contracts-clients.md", "file-contracts-wp2.md")
FULL_TREES = ("core/waterprint", "server/waterprint_server", "agent/waterprint_agent", "desktop/waterprint_desktop")

Row = tuple[str, str, str, str, str]


def row_cells(line: str) -> Row:
    """五列清册行字面 → 元组（路径列去反引号；列数不符显式失败）。"""
    cells = [cell.strip() for cell in line.split("|")]
    if len(cells) != 7:  # 空首尾串＋五列
        raise ValueError(f"登记行非五列：{line!r}")
    return (cells[1].strip("`"), cells[2], cells[3], cells[4], cells[5])


def effective_rows() -> tuple[Row, ...]:
    """读 norms REG3 生效行标记段（手排五列；期望不从产品 TOML 自算）。"""
    text = _NORMS_PATH.read_text(encoding="utf-8")
    start = text.index(_REG3_BEGIN)
    end = text.index(_REG3_END, start)
    rows: list[Row] = []
    for line in text[start:end].split("\n"):
        if not line.startswith("| `"):
            continue
        row = row_cells(line)
        if row[1] != "路径":
            rows.append(row)
    if not rows:
        raise ValueError("REG3 生效行标记段为空（期望登记处不得为空）")
    return tuple(rows)


def effective_kind_counts(rows: tuple[Row, ...]) -> dict[str, int]:
    """生效行类别计数（自手排行累计，非产品 TOML 导出）。"""
    counts: dict[str, int] = {}
    for row in rows:
        counts[row[1]] = counts.get(row[1], 0) + 1
    return counts


def registry_kind_counts(registry) -> dict[str, int]:
    """登记记录类别计数（消费方传入 load_wp2_registry() 结果）。"""
    counts: dict[str, int] = {}
    for entry in registry:
        counts[entry.kind] = counts.get(entry.kind, 0) + 1
    return counts


def rendered_rows(registry, block: str) -> tuple[str, ...]:
    """指定生成块（TOOLS/SOURCE/INVENTORY）的数据行元组。"""
    return tuple(line for line in render_wp2_rows(registry)[block].split("\n")
                 if line.startswith("| `"))


def b2_inventory_paths() -> tuple[str, ...]:
    """B2 清册行路径元组（INVENTORY 块＝非 Python 类别行）。"""
    return tuple(line.split("|")[1].strip().strip("`") for line in B2_INVENTORY_ROWS)


def sha256_of(path: Path) -> str:
    """文件 SHA-256（消费方传绝对路径）。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wp1_block_sha256(text: str, group: str) -> str:
    """WP1 块原字节 SHA（BEGIN 行起至 END 行含末 LF——设计 §3.8 口径）。"""
    pattern = rf"^<!-- WP1-FILE-CONTRACTS:{group}:BEGIN.*$.*?^<!-- WP1-FILE-CONTRACTS:{group}:END -->\n"
    found = re.search(pattern, text, re.M | re.S)
    if found is None:
        raise ValueError(f"WP1 标记块缺失或损坏：{group}")
    return hashlib.sha256(found.group(0).encode("utf-8")).hexdigest()


def digests(root: Path) -> dict[str, str]:
    """副本内逐文件 SHA 账（零变比对口径；排除 __pycache__）。"""
    return {p.relative_to(root).as_posix(): sha256_of(p)
            for p in sorted(root.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}


def _stdlib_python() -> str:
    base = getattr(sys, "_base_executable", "")
    return base if base and Path(base).is_file() else sys.executable


def run_script(root: Path, script: str, *argv: str) -> subprocess.CompletedProcess[str]:
    """隔离副本内直跑 scripts/ 工具（-I 隔离；绝不触碰真实仓）。"""
    return subprocess.run([_stdlib_python(), "-I", str(root / "scripts" / script), *argv],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          cwd=root, check=False)


def copy_sync_root(target: Path) -> Path:
    """sync/零漂链最小隔离副本（scripts 七件＋两 TOML＋docs 三册）。"""
    (target / "scripts").mkdir(parents=True)
    (target / "docs").mkdir()
    for name in SYNC_SCRIPTS + SYNC_TOMLS:
        shutil.copy2(REPO_ROOT / "scripts" / name, target / "scripts" / name)
    for name in SYNC_DOCS:
        shutil.copy2(REPO_ROOT / "docs" / name, target / "docs" / name)
    return target


def copy_full_root(target: Path) -> Path:
    """结构/预算/弃用口径副本：sync 副本＋四源码树＋全登记行路径逐件补齐。"""
    root = copy_sync_root(target)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for rel in FULL_TREES:
        shutil.copytree(REPO_ROOT / rel, root / rel, ignore=ignore)
    row = re.compile(r"^\|\s*`([^`]+)`")
    for name in SYNC_DOCS:
        for line in (REPO_ROOT / "docs" / name).read_text(encoding="utf-8").split("\n"):
            matched = row.match(line)
            if not matched or matched.group(1).endswith("/"):
                continue
            source = REPO_ROOT / matched.group(1)
            destination = root / matched.group(1)
            if not source.is_file() or destination.exists():
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    return root


def expected_inventory_rows(rows: tuple[Row, ...]) -> tuple[str, ...]:
    """非 Python 类别生效行的五列渲染期望（渲染样态=norms REG 摘录字面）。"""
    return tuple(
        f"| `{row[0]}` | {row[1]} | {row[2]} | {row[3]} | {row[4]} |"
        for row in rows
        if row[1] not in B2_KIND_BLOCK
    )


def row_by_path(rows: tuple[Row, ...], path: str) -> Row:
    """按路径取单条生效行（缺失即 KeyError 显式失败）。"""
    for row in rows:
        if row[0] == path:
            return row
    raise KeyError(path)


def b2_inventory_row_of(path: str) -> str:
    """B2 历史清册行字面（按路径取；缺失即 KeyError 显式失败）。"""
    for line in B2_INVENTORY_ROWS:
        if line.split("|")[1].strip().strip("`") == path:
            return line
    raise KeyError(path)
