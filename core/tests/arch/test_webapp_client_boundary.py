"""webapp 直接网络调用边界门禁的 pytest 件：check_webapp 的词法扫描与生成树排除。

输入:  scripts/check_webapp.py＋webapp/src 真实源树（只读）＋tmp_path 下的合成
       .ts/.tsx 源树（夹具绝不向仓内写文件；SRC 以 monkeypatch 指向 tmp_path）。
       被测脚本只取本检出；旧实现的红证在单独的临时副本中重放。
输出:  断言结果（跨行 fetch/new EventSource 按同一规则命中并报源行号；注释/
       普通字符串/模板文本不算代码；模板 ${} 插值内实际代码仍查；.tsx 的
       JSX 正文与嵌套文本不算代码（英文撇号不开字符串、文案 fetch(url) 不
       误报），标签内/子级大括号表达式仍查；< 比较与 TS 泛型不误判为文案；
       生成子树仅精确排除 shared/api/generated/，同前缀邻接目录仍入检查；
       白名单恒为既定 5 文件不扩大；真实仓 webapp 树经 CLI 全绿）
覆盖:  implementation-plan §5.3（AC-11 第三断言）、§8 S4c-R；S4c 独立实现审核
       R6/R7（2026-12-04）及 R6 增补阻断（.tsx JSX 语境，原独审新增范围内）。
       反例先在旧实现 temp 副本上实录红（s4c/rework/raw/r6-tsx-red.*），再随
       实现转绿。
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.arch


def _load_check_webapp() -> ModuleType:
    """装载本检出的门禁；直接调用与 CLI 验证取同一份实现。"""
    path = REPO_ROOT / "scripts" / "check_webapp.py"
    spec = importlib.util.spec_from_file_location("check_webapp_gate", path)
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


REPO_ROOT: Path = Path(__file__).resolve().parents[3]
check = _load_check_webapp()


def _stdlib_python() -> str:
    """基座解释器（venv 外的系统 Python）；取不到时退回当前解释器。"""
    base = getattr(sys, "_base_executable", "")
    return base if base and Path(base).is_file() else sys.executable


def _write_source(src: Path, rel: str, text: str) -> Path:
    """合成源文件（tmp_path 树内）。"""
    path = src / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _scan_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """把门禁的 SRC 指向 tmp_path 合成树（自动复原，不触真实仓）。"""
    src = tmp_path / "src"
    src.mkdir()
    monkeypatch.setattr(check, "SRC", src)
    return src


def cases(table: tuple) -> dict:
    """变异表（首列＝例名）→ parametrize 实参字典（municipal_closure_fixtures 同款）。"""
    return {"argvalues": [row[1:] for row in table], "ids": [row[0] for row in table]}


# ══ R6 反例 1：跨行直接调用与单行同一规则（旧逐行正则漏报）══
_CROSS_LINE_CASES = (
    (
        "new_eventsource_name_split",
        "features/task/useLiveFeed.ts",
        "export const subscribe = (url: string): void => {\n"
        "  const source = new\n"
        "    EventSource(url);\n"
        "  source.close();\n"
        "};\n",
        2,
    ),
    (
        "fetch_call_paren_split",
        "features/task/refresh.ts",
        "export const load = async (): Promise<Response> =>\n"
        "  fetch\n"
        "    (\"/api/v1/tasks\");\n",
        2,
    ),
)


@pytest.mark.parametrize(("rel", "text", "line"), **cases(_CROSS_LINE_CASES))
def test_cross_line_call_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rel: str, text: str, line: int
) -> None:
    """跨行 fetch / new EventSource 按同一规则命中，保留文件与源行号。"""
    src = _scan_root(tmp_path, monkeypatch)
    hits = check.network_problems(_write_source(src, rel, text))
    assert len(hits) == 1, hits
    assert hits[0].startswith(f"{rel}:{line}:"), hits[0]
    assert "白名单外直接网络调用" in hits[0], hits[0]


# ══ R6 反例 2：注释与普通字符串不算代码（旧逐行正则误报）══
_NON_CODE_CASES = (
    ("line_comment", "// 参考：fetch(url) 的重试收敛在 http.ts\nexport const x = 1;\n"),
    ("block_comment", "/* 首选 fetch(url)，降级链见 thumbSource */\nexport const x = 1;\n"),
    ("double_quoted", 'export const hint = "先 fetch(url) 再 decode";\n'),
    ("single_quoted", "export const hint = '先 fetch(url) 再 decode';\n"),
)


@pytest.mark.parametrize(("kind", "text"), _NON_CODE_CASES, ids=[row[0] for row in _NON_CODE_CASES])
def test_comment_and_plain_string_not_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str, text: str
) -> None:
    """注释/字符串里的 fetch( 字样不构成违规（旧实现逐行误报为命中）。"""
    src = _scan_root(tmp_path, monkeypatch)
    rel = f"features/task/{kind}.ts"
    hits = check.network_problems(_write_source(src, rel, text))
    assert hits == [], hits


def test_template_text_masked_and_interpolation_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """模板字面量文本不算代码，${} 插值内实际代码仍查，转义 \\${ 仍是文本——
    恰一条命中且行号为插值所在源行（第 3 行）。"""
    src = _scan_root(tmp_path, monkeypatch)
    text = (
        "export const describe = (id: string, apiUrl: string): string =>\n"
        "  `示例文本 fetch(${id}) 与\n"
        "  真实调用 ${fetch(apiUrl)} 与\n"
        "  尾部 \\${不是插值 fetch(x)}`;\n"
    )
    hits = check.network_problems(_write_source(src, "features/task/notice.ts", text))
    assert len(hits) == 1, hits
    assert hits[0].startswith("features/task/notice.ts:3:"), hits[0]


def test_nested_template_interpolation_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """嵌套模板：外层文本与内层文本都排除，内层 ${} 插值内的真实调用命中。"""
    src = _scan_root(tmp_path, monkeypatch)
    text = (
        "export const wrap = (a: string): string =>\n"
        "  `外层文本 fetch(yes) ${`内层文本 ${fetch(a)}`} 外层`;\n"
    )
    hits = check.network_problems(_write_source(src, "features/task/wrap.ts", text))
    assert len(hits) == 1, hits
    assert hits[0].startswith("features/task/wrap.ts:2:"), hits[0]


def test_same_line_call_still_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """既有单行行为保持：白名单外单行直接调用报 文件:行号。"""
    src = _scan_root(tmp_path, monkeypatch)
    text = "export const probe = (): void => {\n  void fetch('/api/health');\n};\n"
    hits = check.network_problems(_write_source(src, "features/ping/probe.ts", text))
    assert len(hits) == 1, hits
    assert hits[0].startswith("features/ping/probe.ts:2:"), hits[0]


def test_allowlist_file_exempt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """白名单精确文件豁免保持（不扩大、不缩小）：NETWORK_ALLOWLIST 内站点不报。"""
    assert sorted(check.NETWORK_ALLOWLIST) == [
        "app/remoteHandshake.ts",
        "features/drawings/api/useExportArtifact.ts",
        "features/viewer3d/assemble/thumbSource.ts",
        "shared/api/http.ts",
        "shared/api/useTaskEventSource.ts",
    ]
    src = _scan_root(tmp_path, monkeypatch)
    text = "export const get = (): Promise<unknown> => fetch(url);\n"
    assert check.network_problems(_write_source(src, "shared/api/http.ts", text)) == []


# ══ R7 反例：生成子树仅精确排除 shared/api/generated/ ══
def test_generated_subtree_excluded_exactly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """生成目录排除；同前缀邻接目录 generated-docs 不排除且其直接调用照常报告
    （旧实现按子串匹配把邻接目录当成生成树，普通源文件漏检）。"""
    src = _scan_root(tmp_path, monkeypatch)
    text = "export const call = (): unknown => fetch(url);\n"
    _write_source(src, "shared/api/generated/client.ts", text)
    _write_source(src, "shared/api/generated-docs/manual.ts", text)
    rels = {p.relative_to(src).as_posix() for p in check.iter_sources()}
    assert "shared/api/generated/client.ts" not in rels, rels
    assert "shared/api/generated-docs/manual.ts" in rels, rels
    hits = check.network_problems(src / "shared/api/generated-docs/manual.ts")
    assert len(hits) == 1, hits
    assert hits[0].startswith("shared/api/generated-docs/manual.ts:1:"), hits[0]


def test_real_tree_generated_subtree_excluded_and_allowlist_present() -> None:
    """真实仓 webapp/src：生成子树不入源集；白名单 5 文件全部在场（防漂移）。"""
    rels = {p.relative_to(check.SRC).as_posix() for p in check.iter_sources()}
    assert rels, "webapp/src 应有源文件"
    assert not any(rel.startswith("shared/api/generated/") for rel in rels), sorted(rels)[:8]
    for name in check.NETWORK_ALLOWLIST:
        assert (check.SRC / name).is_file(), name


def test_real_webapp_tree_passes() -> None:
    """真实仓 webapp 树经 CLI 门禁全绿（退出 0、无违规清单）。"""
    result = subprocess.run(
        [_stdlib_python(), "-I", str(REPO_ROOT / "scripts" / "check_webapp.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=REPO_ROOT,
        check=False,
    )
    assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
    assert "FAIL" not in result.stdout, result.stdout


# ══ R6 增补阻断（原独审新增范围内）：.tsx 的 JSX 语境 ══
# 正文（含英文撇号）不开字符串、不吞后续真实调用；纯文案 fetch(url) 不误报；
# 标签内/子级大括号表达式仍是实际代码；< 比较与 TS 泛型不当文案。
# 夹具＝实际源码形态，命中断言真实源行号。

def test_jsx_text_apostrophe_does_not_swallow_next_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """JSX 正文英文撇号（Don't）不得开启 JS 字符串吞掉下一行真实 fetch——
    恰一条命中且落在真实调用的源行（第 10 行）。"""
    src = _scan_root(tmp_path, monkeypatch)
    text = (
        "export function NoticeBar(): React.ReactElement {\n"  # 1
        "  return (\n"                                          # 2
        "    <p>\n"                                             # 3
        "      Don't worry\n"                                   # 4
        "    </p>\n"                                            # 5
        "  );\n"                                                # 6
        "}\n"                                                   # 7
        "\n"                                                    # 8
        "export async function load(): Promise<void> {\n"       # 9
        "  await fetch(\"/api/health\");\n"                     # 10
        "}\n"                                                   # 11
        "\n"                                                    # 12
        "export function Again(): React.ReactElement {\n"       # 13
        "  return <span>It's fine</span>;\n"                    # 14
        "}\n"                                                   # 15
    )
    rel = "features/notice/NoticeBar.tsx"
    hits = check.network_problems(_write_source(src, rel, text))
    assert len(hits) == 1, hits
    assert hits[0].startswith(f"{rel}:10:"), hits[0]


_JSX_TEXT_NOT_CODE_CASES = (
    (
        "simple_element_text",
        "features/doc/DocPane.tsx",
        "export function DocPane(): React.ReactElement {\n"
        "  return <p>示例：fetch(url) 返回 Promise，见 docs。</p>;\n"
        "}\n",
    ),
    (
        "fragment_nested_text",
        "features/doc/StepList.tsx",
        "export function StepList(): React.ReactElement {\n"
        "  return (\n"
        "    <>\n"
        "      <li>调用 fetch(url) 前先鉴权</li>\n"
        "      <li>It's retry-safe</li>\n"
        "    </>\n"
        "  );\n"
        "}\n",
    ),
    (
        "fragment_followed_by_display_text",
        "features/doc/Help.tsx",
        "export const Help = () => <p><>Intro</>Example: fetch(url)</p>;\n",
    ),
    (
        "attribute_string_value",
        "features/doc/DocLink.tsx",
        "export function DocLink(): React.ReactElement {\n"
        "  return <a href=\"/docs\" title=\"示例 fetch(url) 请求\">文档</a>;\n"
        "}\n",
    ),
)


@pytest.mark.parametrize(("kind", "rel", "text"), _JSX_TEXT_NOT_CODE_CASES, ids=[row[0] for row in _JSX_TEXT_NOT_CODE_CASES])
def test_jsx_text_is_not_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str, rel: str, text: str
) -> None:
    """纯 JSX 文本（含嵌套片段与英文撇号）不是代码——文案 fetch(url) 不误报。"""
    src = _scan_root(tmp_path, monkeypatch)
    hits = check.network_problems(_write_source(src, rel, text))
    assert hits == [], hits


_JSX_BRACED_CASES = (
    (
        "fragment_followed_by_expression",
        "features/live/Value.tsx",
        "export const Value = () => <p><>Intro</>\n{fetch(url)}</p>;\n",
        2,
    ),
    (
        "attribute_expression",
        "features/live/RefreshButton.tsx",
        "export function RefreshButton(): React.ReactElement {\n"
        "  const url = \"/api/live\";\n"
        "  return <button onClick={() => fetch(url)}>刷新</button>;\n",
        3,
    ),
    (
        "child_expression",
        "features/live/LiveValue.tsx",
        "export function LiveValue(): React.ReactElement {\n"
        "  const url = \"/api/live\";\n"
        "  return (\n"
        "    <p>\n"
        "      {fetch(url)}\n"
        "    </p>\n"
        "  );\n"
        "}\n",
        5,
    ),
)


@pytest.mark.parametrize("spec", [row[1:] for row in _JSX_BRACED_CASES], ids=[row[0] for row in _JSX_BRACED_CASES])
def test_jsx_braced_expression_still_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, spec: tuple[str, str, str, int]
) -> None:
    """属性/子级大括号表达式内是实际代码——照常命中并报真实源行号。"""
    rel, text, line = spec
    src = _scan_root(tmp_path, monkeypatch)
    hits = check.network_problems(_write_source(src, rel, text))
    assert len(hits) == 1, hits
    assert hits[0].startswith(f"{rel}:{line}:"), hits[0]


_NON_JSX_ANGLE_CASES = (
    (
        "comparison",
        "features/cmp/compare.tsx",
        "export const isBefore = (a: number, b: number): boolean => a < b;\n"
        "export const probe = (): void => {\n"
        "  void fetch(\"/api/head\");\n"
        "}\n",
        3,
    ),
    (
        "generic_signature",
        "features/cmp/head.tsx",
        "export function head<T>(items: T[]): T {\n"
        "  return items[0];\n"
        "}\n"
        "export const probe = (): void => {\n"
        "  void fetch(\"/api/head\");\n"
        "}\n",
        5,
    ),
    (
        "generic_arrow",
        "features/cmp/firstOf.tsx",
        "export const firstOf = <T,>(items: T[]): T => items[0];\n"
        "export const probe = (): void => {\n"
        "  void fetch(\"/api/head\");\n"
        "}\n",
        3,
    ),
)


@pytest.mark.parametrize("spec", [row[1:] for row in _NON_JSX_ANGLE_CASES], ids=[row[0] for row in _NON_JSX_ANGLE_CASES])
def test_non_jsx_angle_brackets_still_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, spec: tuple[str, str, str, int]
) -> None:
    """< 比较、函数签名/前导泛型不当 JSX 文案——其后的真实调用仍按行号命中。"""
    rel, text, line = spec
    src = _scan_root(tmp_path, monkeypatch)
    hits = check.network_problems(_write_source(src, rel, text))
    assert len(hits) == 1, hits
    assert hits[0].startswith(f"{rel}:{line}:"), hits[0]
