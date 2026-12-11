"""WP2 登记与分册闭合 ARCH 镜像测试（municipal B2——注册器/分册/门禁全消费方）。

输入:  scripts/wp2_file_contracts.toml 真实登记源、docs/file-contracts*.md 真实
       主表与分册、scripts/ 门禁工具（wp2_contract_registry、wp2_contract_volumes、
       gen_contract_lines、check_structure、check_file_budgets、
       check_deprecation_gate）、tmp_path 隔离副本（变异只施加于副本与内存样本）
输出:  断言结果——登记渲染零漂与双 sync 幂等、WP1 三块零变（设计 §3.8 基准）、
       分册索引拒绝集、注册器拒绝集（含跨通道）、导出面双向与伪 __all__、
       PENDING 过渡/严格双口径、预算/注记/弃用三消费方同源、类别门语义
"""

# ══════════════════════════════════════════════════════════════════
# 规格：docs/norms/municipal-assembly.md REG 摘录（期望唯一登记处）＋ B2 设计
# §3（登记/分册）、§3.8（WP1 零变四 SHA）、§6.2（本件七 nodeid 与红绿判据）。
# 红绿纪律：负例用例在隔离副本/内存样本注入对应缺陷并逐例断言具体失败文案；
# 正向用例以真实仓只读核对与副本幂等实跑承载。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

pytestmark = pytest.mark.arch

import check_structure  # noqa: E402
from gen_contract_lines import (  # noqa: E402
    wp2_cross_problems,
    wp2_main_doc_problems,
    wp2_volume_doc_problems,
)
from wp2_contract_registry import (  # noqa: E402
    KIND_BLOCK,
    KNOWN_KINDS,
    FileRegistration,
    RegistrationError,
    load_wp2_registry,
    render_wp2_rows,
)
from wp2_contract_volumes import ContractTableError, load_contract_tables  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS = REPO_ROOT / "scripts"
_DOCS = REPO_ROOT / "docs"
_MAIN_PATH = _DOCS / "file-contracts.md"
_VOLUME_PATH = _DOCS / "file-contracts-wp2.md"
_TOML_PATH = _SCRIPTS / "wp2_file_contracts.toml"
_CLIENTS_ROW = "| [客户端职责](file-contracts-clients.md) | clients |\n"
_INDEX_BEGIN = "<!-- FILE-CONTRACT-VOLUMES:BEGIN -->"
_SOURCE_MARKER = "<!-- WP2-FILE-CONTRACTS:SOURCE:BEGIN"
_CONFIG_PATH_CELL = 'path = "api-contracts/municipal-implemented.toml"'

# 设计 §3.8 冻结基准（norms REG：WP1 三标记块与 wp1 TOML 字节零变）。
WP1_TOML_SHA256 = "6cafd634453c79e76287f2e3d09c1b03eb8b0d48c93982f4d21853b075ac6b32"
WP1_BLOCK_SHA256 = {
    "CORE": "ee220a78ec8f8a6733f400278283863264a9baa67b27d005f71077f0e0e64022",
    "SERVER": "152f3a6107d0ce9e0d0b672cce6b4c1836c46821e9fa2c96eb930e2a0a436406",
    "SCRIPTS": "b3030977b5c70c396e32e3e738cf36373c7210483b1e2454af924c4c04047323",
}
# 手排期望（norms REG 五列清册样态；与获批登记面九条记录逐字对应——W4/W5
# 波次 +2 test 记录后随批手排更新，非自注册器导出）。
EXPECTED_INVENTORY_ROWS = (
    '| `api-contracts/municipal-implemented.toml` | config | CONTRACT | municipal 运行清单：获准上线 v2 operationId 与 S 证据定位索引（B2 为显式空表，装配前读一次） | B2 设计 §4.1 |',
    '| `core/tests/arch/test_wp2_file_contracts.py` | test | ARCH | WP2 登记/分册闭合 ARCH 镜像测试（登记渲染零漂、分册索引、注册器拒绝集、类别门） | B2 设计 §3.6/§6.2 REG |',
    '| `core/tests/server_contracts/test_wp2_media_reflection.py` | test | L | municipal H5 媒体反射常驻对照（SSE 两条与 binary 两条的入库 200.content 正反对照） | B2 设计 §6.2 MEDIA/附录 A |',
    '| `core/tests/server_contracts/test_wp2_route_parity.py` | test | L | municipal 真实入口路由 parity 比较基座（L1/L2/L3 与非空证人，期望独立读入库契约与运行清单） | B2 设计 §4.3/§6.2 PAR |',
    '| `server/tests/wp2/test_municipal_entry.py` | test | S | municipal 正式启动屏障与回环 HTTP（真实模块入口、脱敏失败路径、D−I 负例矩阵） | B2 设计 §5/§6.2 START |',
)
EXPECTED_REGISTRY_PATHS = (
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
EXPECTED_KIND_COUNTS = {"py-tool": 5, "py": 1, "test": 4, "config": 1}
# 手排：Python 公开面类别字面（类别门单源语义，W2 修复口径）。
EXPECTED_KIND_BLOCK = {"py-tool": "TOOLS", "py": "SOURCE"}
# 乱序渲染样本：TOML 记录序 ≠ 渲染序（渲染恒按 path 升序）。
_SORT_SAMPLE = (
    '[meta]\nschema_version = 1\n\n[[file]]\npath = "scripts/wp2_contract_volumes.py"\n'
    'kind = "py-tool"\nlayer = "CI"\nduty = "由主表显式索引定位、读取并验证全部分册"\n'
    'source = "B2 设计 §3.5"\nexports = ["ContractTableError", "load_contract_tables"]\n\n'
    '[[file]]\npath = "scripts/wp2_contract_registry.py"\nkind = "py-tool"\nlayer = "CI"\n'
    'duty = "解析校验并渲染 WP2 登记记录"\nsource = "B2 设计 §3.4"\n'
    'exports = ["FileRegistration", "RegistrationError", "load_wp2_registry", "render_wp2_rows"]\n'
)
# T5 过渡态探针：登记记录（文件不建；config 类别命名空间合法）与补建件样本。
_PENDING_RECORD = ('\n[[file]]\npath = "api-contracts/municipal_probe_future.toml"\n'
                   'kind = "config"\nlayer = "CONTRACT"\n'
                   'duty = "T5 过渡态探针记录（隔离副本）"\nsource = "T5 探针"\n')
_PROBE_MODULE = '"""探针模块（隔离副本，不被导入执行）。\n\n输入: 无\n输出: 无\n"""\n'
# T6 探针行（注入 wp2 分册手写区——标记块外，不影响生成块零漂）。
_ANNOTATION_PROBE_ROW = "| `docs/annotation-probe.md` | doc | DOCS | T6 注记探针（注记 12 行） | T6 探针 |\n"
_DEPRECATION_PROBE_ROW = ("| `docs/deprecation-probe.md` | doc | DOCS | T6 弃用探针"
                          "(弃用: old_probe_key -> new_probe_key, 移除: 2026-01-01) | T6 探针 |\n")
_SYNC_SCRIPTS = ("gen_contract_lines.py", "check_file_budgets.py", "check_structure.py",
                 "check_deprecation_gate.py", "wp2_contract_registry.py",
                 "wp2_contract_volumes.py", "contract_lines_wp1_registry.py",
                 "wp2_contract_sync.py", "wp2_openapi_compare.py")
_SYNC_TOMLS = ("wp1_file_contracts.toml", "wp2_file_contracts.toml")
_SYNC_DOCS = ("file-contracts.md", "file-contracts-clients.md", "file-contracts-wp2.md")
_FULL_TREES = ("core/waterprint", "server/waterprint_server", "agent/waterprint_agent", "desktop/waterprint_desktop")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _wp1_block_sha256(text: str, group: str) -> str:
    """WP1 块原字节 SHA（BEGIN 行起至 END 行含末 LF——设计 §3.8 口径）。"""
    pattern = rf"^<!-- WP1-FILE-CONTRACTS:{group}:BEGIN.*$.*?^<!-- WP1-FILE-CONTRACTS:{group}:END -->\n"
    found = re.search(pattern, text, re.M | re.S)
    assert found is not None, group
    return hashlib.sha256(found.group(0).encode("utf-8")).hexdigest()


def _stdlib_python() -> str:
    base = getattr(sys, "_base_executable", "")
    return base if base and Path(base).is_file() else sys.executable


def _run_script(root: Path, script: str, *argv: str) -> subprocess.CompletedProcess[str]:
    """隔离副本内直跑 scripts/ 工具（-I 隔离；绝不触碰真实仓）。"""
    return subprocess.run([_stdlib_python(), "-I", str(root / "scripts" / script), *argv],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          cwd=root, check=False)


def _copy_sync_root(target: Path) -> Path:
    """sync/零漂链最小隔离副本（scripts 七件＋两 TOML＋docs 三册）。"""
    (target / "scripts").mkdir(parents=True)
    (target / "docs").mkdir()
    for name in _SYNC_SCRIPTS + _SYNC_TOMLS:
        shutil.copy2(_SCRIPTS / name, target / "scripts" / name)
    for name in _SYNC_DOCS:
        shutil.copy2(_DOCS / name, target / "docs" / name)
    return target


def _copy_full_root(target: Path) -> Path:
    """结构/预算/弃用口径副本：sync 副本＋四源码树＋全登记行路径逐件补齐。"""
    root = _copy_sync_root(target)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for rel in _FULL_TREES:
        shutil.copytree(REPO_ROOT / rel, root / rel, ignore=ignore)
    row = re.compile(r"^\|\s*`([^`]+)`")
    for name in _SYNC_DOCS:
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


def _digests(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): _sha256(p)
            for p in sorted(root.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}


def _registry_problems(text: str) -> tuple[str, ...]:
    with pytest.raises(RegistrationError) as exc_info:
        load_wp2_registry(text)
    return exc_info.value.problems


def _volume_problems(root: Path) -> tuple[str, ...]:
    with pytest.raises(ContractTableError) as exc_info:
        load_contract_tables(root)
    return exc_info.value.problems


def _edit_main(root: Path, old: str, new: str, count: int = 1) -> None:
    """改隔离副本的主表（root=副本根；绝不触碰真实仓的 docs/file-contracts.md）。"""
    path = root / "docs" / "file-contracts.md"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, count), encoding="utf-8")


def _kind_counts(registry: list[FileRegistration]) -> dict[str, int]:
    counts = dict.fromkeys(EXPECTED_KIND_COUNTS, 0)
    for entry in registry:
        counts[entry.kind] += 1
    return counts


def test_declared_volumes_and_wp1_round_trip(tmp_path: Path) -> None:
    """登记渲染零漂＋双 sync 逐册字节不变＋WP1 零变（红证＝漏渲染一条已登记行）。"""
    registry = load_wp2_registry()
    assert [entry.path for entry in registry] == list(EXPECTED_REGISTRY_PATHS)
    assert _kind_counts(registry) == EXPECTED_KIND_COUNTS
    rows = tuple(line for line in render_wp2_rows(registry)["INVENTORY"].split("\n") if line.startswith("| `"))
    assert rows == EXPECTED_INVENTORY_ROWS
    assert wp2_main_doc_problems(_MAIN_PATH.read_text(encoding="utf-8"), registry) == []
    assert wp2_volume_doc_problems(_VOLUME_PATH.read_text(encoding="utf-8"), registry) == []
    assert [table.role for table in load_contract_tables()] == ["main", "clients", "wp2"]
    assert _sha256(_SCRIPTS / "wp1_file_contracts.toml") == WP1_TOML_SHA256
    main_text = _MAIN_PATH.read_text(encoding="utf-8")
    for group in ("CORE", "SERVER", "SCRIPTS"):
        assert _wp1_block_sha256(main_text, group) == WP1_BLOCK_SHA256[group]
    # 隔离副本双 sync：主表与各分册逐文件字节不变；副本 WP1 面零漂。
    root = _copy_sync_root(tmp_path / "round-trip")
    before = _digests(root)
    assert _run_script(root, "gen_contract_lines.py", "--sync-wp2").returncode == 0
    assert _run_script(root, "gen_contract_lines.py", "--check-wp1").returncode == 0
    assert _run_script(root, "gen_contract_lines.py", "--sync-wp2").returncode == 0
    assert _digests(root) == before
    # 红证（副本注入漏渲染）：删一条已登记渲染行 → --check-wp2 退 1。
    volume = root / "docs" / "file-contracts-wp2.md"
    text = volume.read_text(encoding="utf-8")
    victim = EXPECTED_INVENTORY_ROWS[2]
    assert victim in text
    volume.write_text(text.replace(victim, "", 1), encoding="utf-8")
    assert _run_script(root, "gen_contract_lines.py", "--check-wp2").returncode == 1
    # 渲染顺序：TOML 记录乱序仍按 path 升序（二跑不改变顺序）。
    assert [entry.path for entry in load_wp2_registry(_SORT_SAMPLE)] == [
        "scripts/wp2_contract_registry.py", "scripts/wp2_contract_volumes.py",
    ]


def test_volume_index_rejects_missing_duplicate_and_outside(tmp_path: Path) -> None:
    """分册索引拒绝集逐例报具体失败；良好两册可读（坏索引不得当空/收编孤册）。"""
    assert [(t.role, t.path) for t in load_contract_tables()] == [
        ("main", "docs/file-contracts.md"), ("clients", "docs/file-contracts-clients.md"),
        ("wp2", "docs/file-contracts-wp2.md"),
    ]
    assert [t.role for t in load_contract_tables(_copy_sync_root(tmp_path / "good"))] == ["main", "clients", "wp2"]

    def _symlinked(root: Path) -> None:
        outside = root / "outside.txt"
        outside.write_text("x", encoding="utf-8")
        (root / "docs" / "file-contracts-linked.md").symlink_to(outside)
        _edit_main(root, _CLIENTS_ROW, "| [客户端职责](file-contracts-linked.md) | clients |\n")

    cases: tuple[tuple[str, Callable[[Path], None], str], ...] = (
        ("缺册", lambda root: (root / "docs" / "file-contracts-clients.md").unlink(), "不是普通文件"),
        ("缺索引", lambda r: _edit_main(r, "<!-- FILE-CONTRACT-VOLUMES", "<!-- GONE", count=2), "缺职责分册索引"),
        ("倒序锚", lambda r: _edit_main(r, _INDEX_BEGIN, "<!-- FILE-CONTRACT-VOLUMES:END -->"), "标记损坏"),
        ("坏行", lambda r: _edit_main(r, _CLIENTS_ROW, "| 客户端职责 | clients |\n"), "索引坏行"),
        ("角色重复", lambda r: _edit_main(r, _CLIENTS_ROW, _CLIENTS_ROW + "| [重复](file-contracts-wp2.md) | wp2 |\n"), "角色重复"),
        ("成员重复", lambda r: _edit_main(r, _CLIENTS_ROW, "| [客户端职责](file-contracts-wp2.md) | clients |\n"), "成员重复"),
        ("未链接孤册", lambda r: (r / "docs" / "file-contracts-orphan.md").write_text("# 孤册\n", encoding="utf-8"), "未链接分册"),
        ("越根", lambda r: _edit_main(r, _CLIENTS_ROW, "| [客户端职责](sub/file-contracts-clients.md) | clients |\n"), "链接目标非法"),
        ("符号链接", _symlinked, "不是普通文件"),
        ("缺必需角色", lambda r: _edit_main(r, _CLIENTS_ROW, ""), "缺必需角色"),
    )
    real_main_before = _MAIN_PATH.read_bytes()
    for label, mutate, needle in cases:
        root = _copy_sync_root(tmp_path / f"case-{label}")
        mutate(root)
        problems = _volume_problems(root)
        assert any(needle in problem for problem in problems), (label, problems)
    assert _MAIN_PATH.read_bytes() == real_main_before  # 绊线：探针变异只落在副本


def test_registry_rejects_unknown_kind_namespace_and_duplicate(tmp_path: Path) -> None:
    """注册器拒绝集逐例报具体问题且不写目标（红证＝set 隐去重复/脚本标资产）。"""
    assert _kind_counts(load_wp2_registry()) == EXPECTED_KIND_COUNTS
    text = _TOML_PATH.read_text(encoding="utf-8")
    duplicate_block = ('\n[[file]]\npath = "server/waterprint_server/municipal.py"\nkind = "py"\n'
                       'layer = "L5.main"\nduty = "重复登记探针"\nsource = "T3 探针"\nexports = ["create_app"]\n')
    cases: tuple[tuple[str, str, str], ...] = (
        ("重复路径", text + duplicate_block, "path 重复登记"),
        ("未知类别", text.replace('kind = "config"', 'kind = "asset"', 1), "未知类别"),
        ("未核定命名空间", text.replace('kind = "config"', 'kind = "migration"', 1), "尚未核定命名空间"),
        ("工具越命名空间", text.replace('path = "scripts/wp2_contract_registry.py"', 'path = "scripts/rogue_probe.py"', 1), "越出类别"),
        ("产品越命名空间", text.replace('path = "server/waterprint_server/municipal.py"', 'path = "scripts/municipal.py"', 1), "越出类别"),
        ("清册冒充导出面", text.replace(_CONFIG_PATH_CELL, _CONFIG_PATH_CELL + '\nexports = ["Rogue"]', 1), "未知字段 'exports'"),
        ("册内重复导出名", text.replace('exports = ["MunicipalAssemblyError", "create_app"]', 'exports = ["create_app", "create_app", "MunicipalAssemblyError"]', 1), "导出名重复"),
        ("未知字段", text.replace(_CONFIG_PATH_CELL, _CONFIG_PATH_CELL + '\nnote = "x"', 1), "未知字段"),
        ("空登记面", "[meta]\nschema_version = 1\n", "缺记录或空清单"),
        ("单元格注入", text.replace('duty = "解析校验并渲染 WP2 登记记录"', 'duty = "解析校验并渲染 WP2 | 登记记录"', 1), "含禁入字符"),
        ("越界路径", text.replace(_CONFIG_PATH_CELL, 'path = "api-contracts/../docs/x.toml"', 1), "非规范仓库相对 posix 路径"),
        ("点路径别名", text.replace(_CONFIG_PATH_CELL,
         'path = "api-contracts/./municipal-implemented.toml"', 1), "非规范仓库相对 posix 路径"),
        ("版本不符", text.replace("schema_version = 1", "schema_version = 2", 1), "schema_version 须为 1"),
    )
    for label, sample, needle in cases:
        problems = _registry_problems(sample)
        assert any(needle in problem for problem in problems), (label, problems)
    # 跨通道：与 WP1 登记路径重叠必拒。
    overlap = FileRegistration(path="core/waterprint/contracts/artifact.py", kind="test", layer="ARCH",
                               duty="跨通道探针", source="T3 探针", exports=())
    problems = wp2_cross_problems(load_contract_tables(), [overlap])
    assert any("WP2 与 WP1 登记路径重叠" in problem for problem in problems)
    # 全组拒重（审核 M1 探针形态）：WP1 登记路径额外加入 clients 分册必红。
    root = _copy_sync_root(tmp_path / "wp1-into-clients")
    clients = root / "docs" / "file-contracts-clients.md"
    injected = "| `core/waterprint/contracts/ai_approval.py` | 同路多行探针行（WP1 路径入分册） |\n"
    clients.write_text(clients.read_text(encoding="utf-8").replace(
        "| `agent/waterprint_agent/chat/__init__.py`",
        injected + "| `agent/waterprint_agent/chat/__init__.py`", 1), encoding="utf-8")
    problems = wp2_cross_problems(load_contract_tables(root), load_wp2_registry())
    assert any("在全组出现 2 次" in problem and "ai_approval.py" in problem for problem in problems)
    assert any("WP1 登记路径出现在职责分册" in problem for problem in problems)
    assert _run_script(root, "gen_contract_lines.py", "--check-wp2").returncode == 1
    # 不写目标：登记损坏时 --sync-wp2 退 1 且副本其余文件字节不变。
    root = _copy_sync_root(tmp_path / "no-write")
    (root / "scripts" / "wp2_file_contracts.toml").write_text(cases[0][1], encoding="utf-8")
    before = _digests(root)  # 基线取自注入损坏之后（探针自写不计入零变比对）
    assert _run_script(root, "gen_contract_lines.py", "--sync-wp2").returncode == 1
    assert _digests(root) == before


def test_render_guard_and_bidirectional_exports(tmp_path: Path) -> None:
    """渲染守卫＋导出面双向恰等＋伪 __all__ 拒（红证＝仅单向校/仅查名字在场）。"""
    registry = load_wp2_registry()
    municipal = next(entry for entry in registry if entry.path.endswith("municipal.py"))
    assert check_structure.wp2_export_problems(municipal) == []
    assert check_structure.module_public_names(REPO_ROOT / municipal.path) == {"MunicipalAssemblyError", "create_app"}
    # 红证①（副本分册）：手改渲染块导出格 → 渲染比对定位 SOURCE 块漂移。
    volume = _copy_sync_root(tmp_path / "hand-edited") / "docs" / "file-contracts-wp2.md"
    text = volume.read_text(encoding="utf-8")
    edited = text.replace(" | MunicipalAssemblyError、create_app |", " | MunicipalAssemblyError、create_app、Settings |", 1)
    assert edited != text
    assert any("SOURCE" in problem for problem in wp2_volume_doc_problems(edited, registry))
    # 红证②③（内存样本）：少导出（源码有、登记无）/多导出（登记有、源码无）双向定位。
    fewer = FileRegistration(path=municipal.path, kind="py", layer=municipal.layer,
                             duty="少导出探针", source="T4 探针", exports=("create_app",))
    assert any("未登记公开名" in p and "MunicipalAssemblyError" in p
               for p in check_structure.wp2_export_problems(fewer))
    extra = FileRegistration(path=municipal.path, kind="py", layer=municipal.layer, duty="多导出探针",
                             source="T4 探针", exports=("create_app", "MunicipalAssemblyError", "ghost_export_probe"))
    assert any("缺导出" in p and "ghost_export_probe" in p
               for p in check_structure.wp2_export_problems(extra))
    # 红证④（隔离样本）：伪导出/重复 __all__ 逐名定位；合法再导出通过。
    sample_root = tmp_path / "samples"
    sample_root.mkdir()
    (sample_root / "pseudo_probe.py").write_text(
        '"""样本模块：伪 __all__ 探针。\n\n输入: 无\n输出: 无\n"""\n'
        '__all__ = ["ghost", "ghost", "alias_import"]\n\nfrom decimal import Decimal as alias_import\n',
        encoding="utf-8")
    pseudo = FileRegistration(path="pseudo_probe.py", kind="py", layer="CI",
                              duty="伪导出探针", source="T4 探针", exports=("ghost", "alias_import"))
    original_repo = check_structure.REPO
    check_structure.REPO = sample_root
    try:
        problems = check_structure.wp2_export_problems(pseudo)
        assert any("无顶层定义/绑定" in p and "ghost" in p for p in problems)
        assert any("__all__ 名重复" in p and "ghost" in p for p in problems)
        (sample_root / "reexport_probe.py").write_text(
            '"""样本模块：合法再导出探针。\n\n输入: 无\n输出: 无\n"""\n'
            '__all__ = ["PublicAlias"]\n\nfrom decimal import Decimal as PublicAlias\n', encoding="utf-8")
        reexport = FileRegistration(path="reexport_probe.py", kind="py", layer="CI",
                                    duty="再导出探针", source="T4 探针", exports=("PublicAlias",))
        assert check_structure.wp2_export_problems(reexport) == []
    finally:
        check_structure.REPO = original_repo


def test_pending_is_explicit_and_strict_gate_rejects_it(tmp_path: Path) -> None:
    """PENDING 逐项显式、默认严格退 1；未登记真实文件溜过即红（真实仓 PENDING=0）。"""
    real = _run_script(REPO_ROOT, "check_structure.py", "--require-wp1-complete", "--require-wp2-complete")
    assert real.returncode == 0, real.stdout + real.stderr
    assert "未创建 0" in real.stdout
    root = _copy_full_root(tmp_path / "pending")
    toml = root / "scripts" / "wp2_file_contracts.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + _PENDING_RECORD, encoding="utf-8")
    assert _run_script(root, "gen_contract_lines.py", "--sync-wp2").returncode == 0
    probe_path = "api-contracts/municipal_probe_future.toml"
    strict = _run_script(root, "check_structure.py")
    assert strict.returncode == 1
    assert "WP2 预登记文件未创建" in strict.stdout and probe_path in strict.stdout
    transition = _run_script(root, "check_structure.py", "--allow-wp2-pending")
    assert transition.returncode == 0
    assert "[PENDING]" in transition.stdout and probe_path in transition.stdout
    combined = _run_script(root, "check_structure.py", "--allow-wp2-pending", "--require-wp2-complete")
    assert combined.returncode == 1  # 过渡旗标不越过批末口径（fail closed）
    # 补同一正确文件后归零（config 类别不触发导出面 AST 核）。
    (root / probe_path).write_text("# T5 探针清单（隔离副本）\n", encoding="utf-8")
    assert _run_script(root, "check_structure.py").returncode == 0
    # 反向：未登记真实文件溜过即红；多文件仍红且逐个点名。
    for name in ("rogue_probe_a.py", "rogue_probe_b.py"):
        (root / "server" / "waterprint_server" / name).write_text(_PROBE_MODULE, encoding="utf-8")
    stray = _run_script(root, "check_structure.py")
    assert stray.returncode == 1
    assert "文件未登记职责表: server/waterprint_server/rogue_probe_a.py" in stray.stdout
    assert "文件未登记职责表: server/waterprint_server/rogue_probe_b.py" in stray.stdout


def test_all_consumers_observe_the_same_volume(tmp_path: Path) -> None:
    """分册行同源被预算/注记/弃用三消费方发现；刷新只改该册数字（红证＝只扫主表）。"""
    root = _copy_full_root(tmp_path / "consumers")
    assert _run_script(root, "check_file_budgets.py").returncode == 0
    assert _run_script(root, "check_deprecation_gate.py").returncode == 0
    assert _run_script(root, "gen_contract_lines.py").returncode == 0  # 注记刷新幂等零 diff
    baseline = _digests(root)
    assert _run_script(root, "gen_contract_lines.py").returncode == 0
    assert _digests(root) == baseline
    volume = root / "docs" / "file-contracts-wp2.md"
    # 红证①：分册中的陈旧注记 → 预算门注记一致性点名该册。
    (root / "docs" / "annotation-probe.md").write_text("一行\n两行\n三行\n", encoding="utf-8")
    text = volume.read_text(encoding="utf-8")
    volume.write_text(text.replace(_SOURCE_MARKER, _ANNOTATION_PROBE_ROW + _SOURCE_MARKER, 1), encoding="utf-8")
    stale = _run_script(root, "check_file_budgets.py")
    assert stale.returncode == 1
    assert "docs/file-contracts-wp2.md: docs/annotation-probe.md 注记 12 行 ≠ 实体 3 行" in stale.stdout
    baseline = _digests(root)  # 注入后、刷新前的基线（探针文件计入零变比对）
    assert _run_script(root, "gen_contract_lines.py").returncode == 0  # 刷新只改该册数字
    refreshed = _digests(root)
    assert {name for name in set(refreshed) | set(baseline)
            if refreshed.get(name) != baseline.get(name)} == {"docs/file-contracts-wp2.md"}
    assert _run_script(root, "check_file_budgets.py").returncode == 0
    # 红证②：分册中的逾期弃用登记 → 弃用门发现；显式单件样本独立核。
    text = volume.read_text(encoding="utf-8")
    volume.write_text(text.replace(_SOURCE_MARKER, _DEPRECATION_PROBE_ROW + _SOURCE_MARKER, 1), encoding="utf-8")
    expired = _run_script(root, "check_deprecation_gate.py")
    assert expired.returncode == 1
    assert "old_probe_key" in expired.stdout and "已到期" in expired.stdout
    single = _run_script(root, "check_deprecation_gate.py", "docs/file-contracts-wp2.md")
    assert single.returncode == 1 and "old_probe_key" in single.stdout
    text = volume.read_text(encoding="utf-8")
    volume.write_text(text.replace("移除: 2026-01-01", "移除: 2999-12-31", 1), encoding="utf-8")
    future = _run_script(root, "check_deprecation_gate.py")
    assert future.returncode == 0 and "0 逾期" in future.stdout
    # 红证③：超限实体仍被预算门发现（分册/树内不豁免）。
    (root / "docs" / "oversize-probe.md").write_text("行\n" * 501, encoding="utf-8")
    over = _run_script(root, "check_file_budgets.py")
    assert over.returncode == 1 and "docs/oversize-probe.md: 501 行 > 500" in over.stdout


def test_non_python_inventory_uses_declared_kind(tmp_path: Path) -> None:
    """类别门字面语义：仅 py/py-tool 走 AST 公开面；清册行无导出名格；未核定类别显式失败。"""
    assert dict(KIND_BLOCK) == EXPECTED_KIND_BLOCK
    assert "test" in KNOWN_KINDS and "config" in KNOWN_KINDS and "ts" not in KNOWN_KINDS
    assert any("尚未核定命名空间" in p for p in _registry_problems(
        _TOML_PATH.read_text(encoding="utf-8").replace('kind = "config"', 'kind = "migration"', 1)))
    assert any("未知字段 'exports'" in p for p in _registry_problems(
        _TOML_PATH.read_text(encoding="utf-8").replace(
            _CONFIG_PATH_CELL, _CONFIG_PATH_CELL + '\nexports = ["Rogue"]', 1)))
    # 隔离副本：test 类别有公开 def 不触发导出核；py 类别同树形必核（类别门生效）。
    root = _copy_full_root(tmp_path / "kind-gate")
    body = ('"""探针模块（隔离副本，不被导入执行）。\n\n输入: 无\n输出: 无\n"""\n'
            '\n\ndef public_probe() -> None:\n    """探针函数（返回空）。"""\n    return None\n')
    test_probe_dir = root / "server" / "tests" / "wp2"
    # exist_ok：登记面含本目录真实行（W4 起）时副本经登记行补齐已建目录。
    test_probe_dir.mkdir(parents=True, exist_ok=True)
    (test_probe_dir / "kind_probe_test.py").write_text(body, encoding="utf-8")
    (root / "server" / "waterprint_server" / "municipal_kind_probe.py").write_text(body, encoding="utf-8")
    toml = root / "scripts" / "wp2_file_contracts.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + (
        '\n[[file]]\npath = "server/tests/wp2/kind_probe_test.py"\nkind = "test"\nlayer = "L"\n'
        'duty = "T7 类别门探针（test 类别，无 exports）"\nsource = "T7 探针"\n'
        '\n[[file]]\npath = "server/waterprint_server/municipal_kind_probe.py"\nkind = "py"\n'
        'layer = "L5.main"\nduty = "T7 类别门探针（py 类别，登记恰等公开面）"\nsource = "T7 探针"\n'
        'exports = ["public_probe"]\n'), encoding="utf-8")
    assert _run_script(root, "gen_contract_lines.py", "--sync-wp2").returncode == 0
    assert _run_script(root, "check_structure.py").returncode == 0  # test 类别不要求导出面
    # py 类别登记漂移即被 AST 导出核定位（同一树形，仅登记差）。
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        'exports = ["public_probe"]', 'exports = ["declared_elsewhere"]', 1), encoding="utf-8")
    assert _run_script(root, "gen_contract_lines.py", "--sync-wp2").returncode == 0
    drifted = _run_script(root, "check_structure.py")
    assert drifted.returncode == 1
    assert "缺导出（登记有、源码无）" in drifted.stdout and "declared_elsewhere" in drifted.stdout
    assert "未登记公开名（源码有、登记无）" in drifted.stdout
    assert "municipal_kind_probe.py → public_probe" in drifted.stdout
    # 清册渲染无导出名格（不冒报导出完整）。
    inventory = render_wp2_rows(load_wp2_registry())["INVENTORY"]
    assert "计划导出名" not in inventory
    for line in inventory.split("\n"):
        if line.startswith("| `"):
            assert len(line.split("|")) == 7  # 首尾空串＋五列（无导出名列）
