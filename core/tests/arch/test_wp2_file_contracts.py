"""WP2 登记与分册闭合 ARCH 镜像测试（municipal B2 基座＋W0 活态语义）。

输入:  真实登记源/主表/分册/REG3 生效行/scripts 门禁工具/tmp_path 隔离副本
输出:  断言结果——活态登记面与 norms 生效行路径/类别计数/五列渲染全等（B2 历史 11 条
       身份保留、演进行仅职责列演进）、渲染零漂与双 sync 幂等、WP1 三块零变、索引/
       注册器拒绝集（§2.1 精确准入）、PENDING 双口径、类别门语义
"""

# ══════════════════════════════════════════════════════════════════
# 规格：docs/norms/municipal-storage.md REG3（活态期望唯一登记处）＋
# municipal-assembly.md REG（通用不变量）＋ B2 设计 §3/§3.8/§6.2、
# WP2-B3 设计 §6.1。控制样本/期望读取＝wp2_registry_samples.py（不收集
# nodeid）；红绿纪律：负例在隔离副本/内存样本注入缺陷并断言具体文案。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pytest

pytestmark = pytest.mark.arch

REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS = REPO_ROOT / "scripts"
_DOCS = REPO_ROOT / "docs"
_MAIN_PATH = _DOCS / "file-contracts.md"
_VOLUME_PATH = _DOCS / "file-contracts-wp2.md"
_TOML_PATH = _SCRIPTS / "wp2_file_contracts.toml"
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录样本件（importlib 模式自挂）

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
from wp2_registry_samples import (  # noqa: E402
    ANNOTATION_PROBE_ROW,
    B2_EVOLVED_PATHS,
    B2_KIND_BLOCK,
    B2_KIND_COUNTS,
    B2_REGISTRY_PATHS,
    B2_SOURCE_ROW_MUNICIPAL,
    CLIENTS_ROW,
    CONFIG_PATH_CELL,
    DEPRECATION_PROBE_ROW,
    INDEX_BEGIN,
    MUNICIPAL_PATH,
    PENDING_RECORD,
    PROBE_MODULE,
    PY_DIR_POSITIVE_SAMPLE,
    SORT_SAMPLE,
    SOURCE_MARKER,
    WP1_BLOCK_SHA256,
    WP1_TOML_SHA256,
    b2_inventory_paths,
    b2_inventory_row_of,
    copy_full_root,
    copy_sync_root,
    digests,
    effective_kind_counts,
    effective_rows,
    expected_inventory_rows,
    registry_kind_counts,
    rendered_rows,
    row_by_path,
    run_script,
    sha256_of,
    wp1_block_sha256,
)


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


def _assert_b2_legacy(norm_rows) -> None:
    """B2 历史 11 条身份保留：全在场、类别零漂；未演进行字面在场；演进行仅职责列演进。"""
    assert set(B2_REGISTRY_PATHS) <= {row[0] for row in norm_rows}  # 旧 11 条全部在场（身份）
    assert Counter(row_by_path(norm_rows, p)[1] for p in B2_REGISTRY_PATHS) == B2_KIND_COUNTS
    registry = load_wp2_registry()
    assert all(b2_inventory_row_of(p) in rendered_rows(registry, "INVENTORY")
               for p in b2_inventory_paths() if p not in B2_EVOLVED_PATHS)  # 未演进行逐字在场
    municipal = next(entry for entry in registry if entry.path == MUNICIPAL_PATH)
    assert municipal.exports == ("MunicipalAssemblyError", "create_app")  # 导出面零演进
    config_path = "api-contracts/municipal-implemented.toml"
    pairs = (
        (B2_SOURCE_ROW_MUNICIPAL, next(line for line in rendered_rows(registry, "SOURCE")
                                       if MUNICIPAL_PATH in line)),
        (b2_inventory_row_of(config_path), next(line for line in expected_inventory_rows(norm_rows)
                                                if config_path in line)))
    for b2_line, live_line in pairs:  # 演进行仅职责列（第 4 数据列）演进
        cells = [[c.strip() for c in line.split("|")] for line in (b2_line, live_line)]
        assert len(cells[0]) == len(cells[1])
        assert all(b == r for i, (b, r) in enumerate(zip(*cells, strict=True)) if i != 4)
        assert cells[0][4] != cells[1][4]


def test_declared_volumes_and_wp1_round_trip(tmp_path: Path) -> None:
    """登记渲染零漂＋双 sync 逐册字节不变＋WP1 零变（红证＝漏渲染一条已登记行）。"""
    registry = load_wp2_registry()
    rows = effective_rows()
    # 活态全等（期望=norms REG3 生效行，不从产品 TOML 自算）：路径/类别计数/五列渲染。
    assert [entry.path for entry in registry] == [row[0] for row in rows]
    assert registry_kind_counts(registry) == effective_kind_counts(rows)
    assert rendered_rows(registry, "INVENTORY") == expected_inventory_rows(rows)
    _assert_b2_legacy(rows)
    assert wp2_main_doc_problems(_MAIN_PATH.read_text(encoding="utf-8"), registry) == []
    assert wp2_volume_doc_problems(_VOLUME_PATH.read_text(encoding="utf-8"), registry) == []
    assert [table.role for table in load_contract_tables()] == ["main", "clients", "wp2"]
    assert sha256_of(_SCRIPTS / "wp1_file_contracts.toml") == WP1_TOML_SHA256
    main_text = _MAIN_PATH.read_text(encoding="utf-8")
    for group in ("CORE", "SERVER", "SCRIPTS"):
        assert wp1_block_sha256(main_text, group) == WP1_BLOCK_SHA256[group]
    # 隔离副本双 sync：主表与各分册逐文件字节不变；副本 WP1 面零漂。
    root = copy_sync_root(tmp_path / "round-trip")
    before = digests(root)
    assert run_script(root, "gen_contract_lines.py", "--sync-wp2").returncode == 0
    assert run_script(root, "gen_contract_lines.py", "--check-wp1").returncode == 0
    assert run_script(root, "gen_contract_lines.py", "--sync-wp2").returncode == 0
    assert digests(root) == before
    # 红证（副本注入漏渲染）：删一条已登记渲染行 → --check-wp2 退 1。
    volume = root / "docs" / "file-contracts-wp2.md"
    text = volume.read_text(encoding="utf-8")
    victim = expected_inventory_rows(rows)[2]
    assert victim in text
    volume.write_text(text.replace(victim, "", 1), encoding="utf-8")
    assert run_script(root, "gen_contract_lines.py", "--check-wp2").returncode == 1
    assert [entry.path for entry in load_wp2_registry(SORT_SAMPLE)] == [  # 乱序仍按 path 升序
        "scripts/wp2_contract_registry.py", "scripts/wp2_contract_volumes.py",
    ]


def test_volume_index_rejects_missing_duplicate_and_outside(tmp_path: Path) -> None:
    """分册索引拒绝集逐例报具体失败；良好两册可读（坏索引不得当空/收编孤册）。"""
    assert [(t.role, t.path) for t in load_contract_tables()] == [
        ("main", "docs/file-contracts.md"), ("clients", "docs/file-contracts-clients.md"),
        ("wp2", "docs/file-contracts-wp2.md"),
    ]
    assert [t.role for t in load_contract_tables(copy_sync_root(tmp_path / "good"))] == ["main", "clients", "wp2"]

    def _symlinked(root: Path) -> None:
        outside = root / "outside.txt"
        outside.write_text("x", encoding="utf-8")
        (root / "docs" / "file-contracts-linked.md").symlink_to(outside)
        _edit_main(root, CLIENTS_ROW, "| [客户端职责](file-contracts-linked.md) | clients |\n")

    cases: tuple[tuple[str, Callable[[Path], None], str], ...] = (
        ("缺册", lambda root: (root / "docs" / "file-contracts-clients.md").unlink(), "不是普通文件"),
        ("缺索引", lambda r: _edit_main(r, "<!-- FILE-CONTRACT-VOLUMES", "<!-- GONE", count=2), "缺职责分册索引"),
        ("倒序锚", lambda r: _edit_main(r, INDEX_BEGIN, "<!-- FILE-CONTRACT-VOLUMES:END -->"), "标记损坏"),
        ("坏行", lambda r: _edit_main(r, CLIENTS_ROW, "| 客户端职责 | clients |\n"), "索引坏行"),
        ("角色重复", lambda r: _edit_main(r, CLIENTS_ROW, CLIENTS_ROW + "| [重复](file-contracts-wp2.md) | wp2 |\n"), "角色重复"),
        ("成员重复", lambda r: _edit_main(r, CLIENTS_ROW, "| [客户端职责](file-contracts-wp2.md) | clients |\n"), "成员重复"),
        ("未链接孤册", lambda r: (r / "docs" / "file-contracts-orphan.md").write_text("# 孤册\n", encoding="utf-8"), "未链接分册"),
        ("越根", lambda r: _edit_main(r, CLIENTS_ROW, "| [客户端职责](sub/file-contracts-clients.md) | clients |\n"), "链接目标非法"),
        ("符号链接", _symlinked, "不是普通文件"),
        ("缺必需角色", lambda r: _edit_main(r, CLIENTS_ROW, ""), "缺必需角色"),
    )
    real_main_before = _MAIN_PATH.read_bytes()
    for label, mutate, needle in cases:
        root = copy_sync_root(tmp_path / f"case-{label}")
        mutate(root)
        problems = _volume_problems(root)
        assert any(needle in problem for problem in problems), (label, problems)
    assert _MAIN_PATH.read_bytes() == real_main_before  # 绊线：探针变异只落在副本


def test_registry_rejects_unknown_kind_namespace_and_duplicate(tmp_path: Path) -> None:
    """注册器拒绝集逐例报具体问题且不写目标（红证＝set 隐去重复/脚本标资产）。"""
    assert registry_kind_counts(load_wp2_registry()) == effective_kind_counts(effective_rows())
    text = _TOML_PATH.read_text(encoding="utf-8")
    duplicate_block = ('\n[[file]]\npath = "server/waterprint_server/municipal.py"\nkind = "py"\n'
                       'layer = "L5.main"\nduty = "重复登记探针"\nsource = "T3 探针"\nexports = ["create_app"]\n')
    # WP2-B3 §2.1 精确准入拒绝集：跨类冒充/任意 SQL/子目录/错后缀/同目录越界。
    mig = "server/waterprint_server/services/municipal_migrations"  # §2.1 精确准入拒绝集
    for label, sql_path in (("migration 跨类冒充", None), ("migration 任意 SQL", f"{mig}/003_rogue.sql"),
                            ("migration 子目录", f"{mig}/sub/001_root.sql"), ("migration 错后缀", f"{mig}/001_root.txt")):
        sample = text.replace('kind = "config"', 'kind = "migration"', 1)
        if sql_path is not None:
            sample = sample.replace(CONFIG_PATH_CELL, f'path = "{sql_path}"', 1)
        assert any("越出类别" in p for p in _registry_problems(sample)), label
    cases: tuple[tuple[str, str, str], ...] = (
        ("重复路径", text + duplicate_block, "path 重复登记"),
        ("未知类别", text.replace('kind = "config"', 'kind = "asset"', 1), "未知类别"),
        ("py 同目录准入子目录拒", text.replace(f'path = "{MUNICIPAL_PATH}"',
         'path = "server/waterprint_server/routers/municipal_x/sub.py"', 1), "越出类别"),
        ("py 同目录准入错前缀拒", text.replace(f'path = "{MUNICIPAL_PATH}"',
         'path = "server/waterprint_server/routers/rogue_probe.py"', 1), "越出类别"),
        ("工具越命名空间", text.replace('path = "scripts/wp2_contract_registry.py"', 'path = "scripts/rogue_probe.py"', 1), "越出类别"),
        ("产品越命名空间", text.replace(f'path = "{MUNICIPAL_PATH}"', 'path = "scripts/municipal.py"', 1), "越出类别"),
        ("清册冒充导出面", text.replace(CONFIG_PATH_CELL, CONFIG_PATH_CELL + '\nexports = ["Rogue"]', 1), "未知字段 'exports'"),
        ("册内重复导出名", text.replace('exports = ["MunicipalAssemblyError", "create_app"]', 'exports = ["create_app", "create_app", "MunicipalAssemblyError"]', 1), "导出名重复"),
        ("未知字段", text.replace(CONFIG_PATH_CELL, CONFIG_PATH_CELL + '\nnote = "x"', 1), "未知字段"),
        ("空登记面", "[meta]\nschema_version = 1\n", "缺记录或空清单"),
        ("单元格注入", text.replace('duty = "解析校验并渲染 WP2 登记记录"', 'duty = "解析校验并渲染 WP2 | 登记记录"', 1), "含禁入字符"),
        ("越界路径", text.replace(CONFIG_PATH_CELL, 'path = "api-contracts/../docs/x.toml"', 1), "非规范仓库相对 posix 路径"),
        ("点路径别名", text.replace(CONFIG_PATH_CELL,
         'path = "api-contracts/./municipal-implemented.toml"', 1), "非规范仓库相对 posix 路径"),
        ("版本不符", text.replace("schema_version = 1", "schema_version = 2", 1), "schema_version 须为 1"),
    )
    for label, sample, needle in cases:
        problems = _registry_problems(sample)
        assert any(needle in problem for problem in problems), (label, problems)
    baseline = {entry.path for entry in load_wp2_registry()}  # §2.1 精确准入正例对照基线
    # WP2-B3 W1 起两精确 SQL 已为真实登记——migration 正例由活态登记自身承载
    # （隔离副本再追加即 path 重复拒）；正例探针只剩仍非真实登记的同目录 py。
    real_sql = {
        entry.path
        for entry in load_wp2_registry()
        if entry.path.startswith("server/waterprint_server/services/municipal_migrations/")
    }
    assert real_sql == {
        "server/waterprint_server/services/municipal_migrations/001_root.sql",
        "server/waterprint_server/services/municipal_migrations/002_versions.sql",
        "server/waterprint_server/services/municipal_migrations/003_event_checkpoint.sql",
    }
    assert {entry.kind for entry in load_wp2_registry() if entry.path in real_sql} == {"migration"}
    admitted = load_wp2_registry(text + PY_DIR_POSITIVE_SAMPLE)
    assert {entry.path for entry in admitted} - baseline == {
        "server/waterprint_server/routers/municipal_wire_probe.py",
        "server/waterprint_server/services/municipal_runtime_probe.py",
    }
    # 跨通道：与 WP1 登记路径重叠必拒。
    overlap = FileRegistration(path="core/waterprint/contracts/artifact.py", kind="test", layer="ARCH",
                               duty="跨通道探针", source="T3 探针", exports=())
    problems = wp2_cross_problems(load_contract_tables(), [overlap])
    assert any("WP2 与 WP1 登记路径重叠" in problem for problem in problems)
    # 全组拒重（审核 M1 探针形态）：WP1 登记路径额外加入 clients 分册必红。
    root = copy_sync_root(tmp_path / "wp1-into-clients")
    clients = root / "docs" / "file-contracts-clients.md"
    injected = "| `core/waterprint/contracts/ai_approval.py` | 同路多行探针行（WP1 路径入分册） |\n"
    clients.write_text(clients.read_text(encoding="utf-8").replace(
        "| `agent/waterprint_agent/chat/__init__.py`",
        injected + "| `agent/waterprint_agent/chat/__init__.py`", 1), encoding="utf-8")
    problems = wp2_cross_problems(load_contract_tables(root), load_wp2_registry())
    assert any("在全组出现 2 次" in problem and "ai_approval.py" in problem for problem in problems)
    assert any("WP1 登记路径出现在职责分册" in problem for problem in problems)
    assert run_script(root, "gen_contract_lines.py", "--check-wp2").returncode == 1
    # 不写目标：登记损坏时 --sync-wp2 退 1 且副本其余文件字节不变。
    root = copy_sync_root(tmp_path / "no-write")
    (root / "scripts" / "wp2_file_contracts.toml").write_text(cases[0][1], encoding="utf-8")
    before = digests(root)  # 基线取自注入损坏之后（探针自写不计入零变比对）
    assert run_script(root, "gen_contract_lines.py", "--sync-wp2").returncode == 1
    assert digests(root) == before


def test_render_guard_and_bidirectional_exports(tmp_path: Path) -> None:
    """渲染守卫＋导出面双向恰等＋伪 __all__ 拒（红证＝仅单向校/仅查名字在场）。"""
    registry = load_wp2_registry()
    municipal = next(entry for entry in registry if entry.path.endswith("municipal.py"))
    assert check_structure.wp2_export_problems(municipal) == []
    assert check_structure.module_public_names(REPO_ROOT / municipal.path) == {"MunicipalAssemblyError", "create_app"}
    # 红证①（副本分册）：手改渲染块导出格 → 渲染比对定位 SOURCE 块漂移。
    volume = copy_sync_root(tmp_path / "hand-edited") / "docs" / "file-contracts-wp2.md"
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
    real = run_script(REPO_ROOT, "check_structure.py", "--require-wp1-complete", "--require-wp2-complete")
    assert real.returncode == 0, real.stdout + real.stderr
    assert "未创建 0" in real.stdout
    root = copy_full_root(tmp_path / "pending")
    toml = root / "scripts" / "wp2_file_contracts.toml"
    toml.write_text(toml.read_text(encoding="utf-8") + PENDING_RECORD, encoding="utf-8")
    assert run_script(root, "gen_contract_lines.py", "--sync-wp2").returncode == 0
    probe_path = "api-contracts/municipal_probe_future.toml"
    strict = run_script(root, "check_structure.py")
    assert strict.returncode == 1
    assert "WP2 预登记文件未创建" in strict.stdout and probe_path in strict.stdout
    transition = run_script(root, "check_structure.py", "--allow-wp2-pending")
    assert transition.returncode == 0
    assert "[PENDING]" in transition.stdout and probe_path in transition.stdout
    combined = run_script(root, "check_structure.py", "--allow-wp2-pending", "--require-wp2-complete")
    assert combined.returncode == 1  # 过渡旗标不越过批末口径（fail closed）
    # 补同一正确文件后归零（config 类别不触发导出面 AST 核）。
    (root / probe_path).write_text("# T5 探针清单（隔离副本）\n", encoding="utf-8")
    assert run_script(root, "check_structure.py").returncode == 0
    # 反向：未登记真实文件溜过即红；多文件仍红且逐个点名。
    for name in ("rogue_probe_a.py", "rogue_probe_b.py"):
        (root / "server" / "waterprint_server" / name).write_text(PROBE_MODULE, encoding="utf-8")
    stray = run_script(root, "check_structure.py")
    assert stray.returncode == 1
    assert "文件未登记职责表: server/waterprint_server/rogue_probe_a.py" in stray.stdout
    assert "文件未登记职责表: server/waterprint_server/rogue_probe_b.py" in stray.stdout


def test_all_consumers_observe_the_same_volume(tmp_path: Path) -> None:
    """分册行同源被预算/注记/弃用三消费方发现；刷新只改该册数字（红证＝只扫主表）。"""
    root = copy_full_root(tmp_path / "consumers")
    assert run_script(root, "check_file_budgets.py").returncode == 0
    assert run_script(root, "check_deprecation_gate.py").returncode == 0
    assert run_script(root, "gen_contract_lines.py").returncode == 0  # 注记刷新幂等零 diff
    baseline = digests(root)
    assert run_script(root, "gen_contract_lines.py").returncode == 0
    assert digests(root) == baseline
    volume = root / "docs" / "file-contracts-wp2.md"
    # 红证①：分册中的陈旧注记 → 预算门注记一致性点名该册。
    (root / "docs" / "annotation-probe.md").write_text("一行\n两行\n三行\n", encoding="utf-8")
    text = volume.read_text(encoding="utf-8")
    volume.write_text(text.replace(SOURCE_MARKER, ANNOTATION_PROBE_ROW + SOURCE_MARKER, 1), encoding="utf-8")
    stale = run_script(root, "check_file_budgets.py")
    assert stale.returncode == 1
    assert "docs/file-contracts-wp2.md: docs/annotation-probe.md 注记 12 行 ≠ 实体 3 行" in stale.stdout
    baseline = digests(root)  # 注入后、刷新前的基线（探针文件计入零变比对）
    assert run_script(root, "gen_contract_lines.py").returncode == 0  # 刷新只改该册数字
    refreshed = digests(root)
    assert {name for name in set(refreshed) | set(baseline)
            if refreshed.get(name) != baseline.get(name)} == {"docs/file-contracts-wp2.md"}
    assert run_script(root, "check_file_budgets.py").returncode == 0
    # 红证②：分册中的逾期弃用登记 → 弃用门发现；显式单件样本独立核。
    text = volume.read_text(encoding="utf-8")
    volume.write_text(text.replace(SOURCE_MARKER, DEPRECATION_PROBE_ROW + SOURCE_MARKER, 1), encoding="utf-8")
    expired = run_script(root, "check_deprecation_gate.py")
    assert expired.returncode == 1
    assert "old_probe_key" in expired.stdout and "已到期" in expired.stdout
    single = run_script(root, "check_deprecation_gate.py", "docs/file-contracts-wp2.md")
    assert single.returncode == 1 and "old_probe_key" in single.stdout
    text = volume.read_text(encoding="utf-8")
    volume.write_text(text.replace("移除: 2026-01-01", "移除: 2999-12-31", 1), encoding="utf-8")
    future = run_script(root, "check_deprecation_gate.py")
    assert future.returncode == 0 and "0 逾期" in future.stdout
    # 红证③：超限实体仍被预算门发现（分册/树内不豁免）。
    (root / "docs" / "oversize-probe.md").write_text("行\n" * 501, encoding="utf-8")
    over = run_script(root, "check_file_budgets.py")
    assert over.returncode == 1 and "docs/oversize-probe.md: 501 行 > 500" in over.stdout


def test_non_python_inventory_uses_declared_kind(tmp_path: Path) -> None:
    """类别门字面语义：仅 py/py-tool 走 AST 公开面；清册行无导出名格；未核定类别显式失败。"""
    assert dict(KIND_BLOCK) == B2_KIND_BLOCK
    assert "test" in KNOWN_KINDS and "config" in KNOWN_KINDS and "ts" not in KNOWN_KINDS
    # 未开放类别（packaging）显式拒；migration 精确准入后跨类冒充越准入面拒（WP2-B3 §2.1）。
    assert any("尚未核定命名空间" in p for p in _registry_problems(
        _TOML_PATH.read_text(encoding="utf-8").replace('kind = "config"', 'kind = "packaging"', 1)))
    assert any("未知字段 'exports'" in p for p in _registry_problems(
        _TOML_PATH.read_text(encoding="utf-8").replace(
            CONFIG_PATH_CELL, CONFIG_PATH_CELL + '\nexports = ["Rogue"]', 1)))
    # 隔离副本：test 类别有公开 def 不触发导出核；py 类别同树形必核（类别门生效）。
    root = copy_full_root(tmp_path / "kind-gate")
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
    assert run_script(root, "gen_contract_lines.py", "--sync-wp2").returncode == 0
    assert run_script(root, "check_structure.py").returncode == 0  # test 类别不要求导出面
    # py 类别登记漂移即被 AST 导出核定位（同一树形，仅登记差）。
    toml.write_text(toml.read_text(encoding="utf-8").replace(
        'exports = ["public_probe"]', 'exports = ["declared_elsewhere"]', 1), encoding="utf-8")
    assert run_script(root, "gen_contract_lines.py", "--sync-wp2").returncode == 0
    drifted = run_script(root, "check_structure.py")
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
