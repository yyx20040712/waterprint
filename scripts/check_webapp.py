"""webapp 结构门禁：TS 契约头 + feature 切片依赖方向 + 直接网络调用边界报告。

输入:  webapp/src 下 .ts/.tsx 源文件 + 路径别名约定（@/ → webapp/src）
输出:  违规清单（退出码 1）或 OK 摘要（退出码 0）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明：AGENTS.md §2/file-contracts §5——前端结构从口头约定升级为机器检查：
#   a) 契约头：每个源文件首块 /** … */ 注释必含 "输入:" 与 "输出:"
#      （shared/api/generated 生成物豁免——禁手改区不做要求）；
#   b) 分层：features 之间禁止互相 import（跨 feature 编排只在 app 层）；
#      features 禁止 import app；shared 禁止 import features/app；
#      入口 main.tsx 只允许 import app/**；
#   c) import 解析：./ ../ 相对路径按文件位置归一化；"@/" 别名映射
#      webapp/src；裸模块（react/antd/…）视为外部依赖，不检查。
#   d) 直接网络调用（S4c 2026-11-25，AC-11 第三断言；S4c-R 2026-12-04 按
#      独审 R6/R7 及增补阻断重写）：fetch / new EventSource 只允许
#      NETWORK_ALLOWLIST 精确文件集（理由逐条随清单声明），白名单外命中报
#      文件:行、退出码 1（fail-closed）。词法识别（掩码＋记号定位，含 .tsx
#      的 JSX 语境）在 scripts/webapp_network_lexer.py（direct_network_calls
#      ——主控再拆裁定，R1 遍历件先例）：本件只做文件选择、白名单豁免与
#      违规报告，不重复实现源文本词法。
#
# 【生成子树排除（R7）】仅精确排除 shared/api/generated/ 子树（orval 禁手
#   改区）；不再按子串匹配——shared/api/generated-docs/ 等同前缀邻接目录
#   是普通源文件，照常接受契约头/分层/网络调用检查。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import posixpath
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "webapp" / "src"
#: 生成子树精确排除（R7）：仅此子树豁免；同前缀邻接目录照常检查
GENERATED_SUBTREE = "shared/api/generated/"
EXCLUDED_NAMES = {"vite-env.d.ts"}
SOURCE_SUFFIXES = {".ts", ".tsx"}
IMPORT_FROM = re.compile(r"""\bfrom\s*["']([^"']+)["']""")
IMPORT_DYNAMIC = re.compile(r"""import\s*\(\s*["']([^"']+)["']""")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from webapp_network_lexer import direct_network_calls  # noqa: E402

# 直接网络调用白名单（S4c 主控裁定 Q3，2026-11-25）：精确文件集（webapp/src
# 相对 posix 路径），单一归属点——收编现实存量、逐条理由如下；generated/
# 子树与 vite-env.d.ts 已被 iter_sources 排除（生成物天然豁免）。三处 fetch
# 站点的收敛重构归 WP2 移交（主控记录），本步 webapp 产品代码零改动。
NETWORK_ALLOWLIST = frozenset({
    # orval mutator 单点（file-contracts §5）：全部生成客户端的网络出口，
    # 请求基底/Bearer 注入/错误归一化唯一站点。
    "shared/api/http.ts",
    # SSE 生命周期单源 hook：EventSource 建连唯一站点（sseUrl.ts 只是 URL
    # 构造器——任务输入「SSE 单点=sseUrl.ts」与代码现实不符，裁定按现实收编）。
    "shared/api/useTaskEventSource.ts",
    # 远程握手连接探测（联机第六批）：无 token 可达性 probe，契约头注明手写理由。
    "app/remoteHandshake.ts",
    # 缩略图 PNG-first 降级链（viewer3d）：非 JSON 图像流不经 mutator 归一化，
    # 契约头注明降级链理由。
    "features/viewer3d/assemble/thumbSource.ts",
    # 导出 blob 下载薄壳（drawings）：orval POST hook 无 blob 面，契约头注明
    # 手写 fetch 理由。
    "features/drawings/api/useExportArtifact.ts",
})


def iter_sources() -> list[Path]:
    found: list[Path] = []
    for path in sorted(SRC.rglob("*")):
        if not path.is_file() or path.suffix not in SOURCE_SUFFIXES:
            continue
        rel = path.relative_to(SRC).as_posix()
        if path.name in EXCLUDED_NAMES:
            continue
        if rel.startswith(GENERATED_SUBTREE):
            continue
        found.append(path)
    return found


def header_problem(path: Path) -> str | None:
    """契约头检查：首个 /** */ 块必含 输入:/输出:；返回违规描述或 None。"""
    text = path.read_text(encoding="utf-8").lstrip("\ufeff \t\n")
    if not text.startswith("/**"):
        return "缺首块 /** … */ 契约头（职责/输入/输出）"
    end = text.find("*/")
    if end == -1:
        return "首块注释未闭合"
    block = text[:end]
    if "输入:" not in block:
        return "契约头缺 '输入:' 段"
    if "输出:" not in block:
        return "契约头缺 '输出:' 段"
    return None


def classify(rel: str) -> tuple[str, str]:
    """源文件归属：(层, feature 名)。rel 相对 webapp/src。"""
    parts = rel.split("/")
    if rel == "main.tsx":
        return ("entry", "")
    if parts[0] == "app":
        return ("app", "")
    if parts[0] == "features" and len(parts) > 1:
        return ("features", parts[1])
    if parts[0] == "shared":
        return ("shared", "")
    return ("other", "")


def resolve(spec: str, from_rel: str) -> str | None:
    """解析 import 说明符 → webapp/src 相对路径；外部模块返回 None。"""
    if spec.startswith("@/"):
        return posixpath.normpath(spec[2:])
    if spec.startswith("."):
        base = posixpath.dirname(from_rel)
        return posixpath.normpath(posixpath.join(base, spec))
    return None


def layer_problem(src_layer: str, src_feature: str, target: str) -> str | None:
    """分层规则（file-contracts §5）；target 为 src 相对路径（不含扩展名）。"""
    dst_layer, dst_feature = classify(target)
    if src_layer == "entry" and dst_layer != "app":
        return f"入口只允许 import app/**（实际 → {target}）"
    if src_layer == "features":
        if dst_layer == "features" and dst_feature != src_feature:
            return f"features 互相 import（{src_feature} → {dst_feature}）"
        if dst_layer == "app":
            return f"feature 禁止 import app 层（→ {target}）"
    if src_layer == "shared" and dst_layer in ("features", "app"):
        return f"shared 禁止 import {dst_layer} 层（→ {target}）"
    return None


def import_problems(path: Path) -> list[str]:
    rel = path.relative_to(SRC).as_posix()
    src_layer, src_feature = classify(rel)
    text = path.read_text(encoding="utf-8")
    specs = IMPORT_FROM.findall(text) + IMPORT_DYNAMIC.findall(text)
    problems = []
    for spec in specs:
        target = resolve(spec, rel)
        if target is None:
            continue
        problem = layer_problem(src_layer, src_feature, target)
        if problem:
            problems.append(f"{rel}: {problem}")
    return problems


def network_problems(path: Path) -> list[str]:
    """直接网络调用扫描（S4c/AC-11 第三断言）：白名单豁免后交词法件定位，
    报 文件:源行号——跨行调用、注释与字符串/模板文本/JSX 显示文本与单行
    同一规则（.tsx 的 JSX 语境见 webapp_network_lexer）。"""
    rel = path.relative_to(SRC).as_posix()
    if rel in NETWORK_ALLOWLIST:
        return []
    text = path.read_text(encoding="utf-8")
    return [
        f"{rel}:{line}: 白名单外直接网络调用（{' '.join(text[start:end].split())}）"
        for line, start, end in direct_network_calls(text, tsx=(path.suffix == ".tsx"))
    ]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    problems: list[str] = []
    sources = iter_sources()
    for path in sources:
        problem = header_problem(path)
        if problem:
            problems.append(f"{path.relative_to(SRC).as_posix()}: {problem}")
        problems.extend(import_problems(path))
        problems.extend(network_problems(path))
    if problems:
        print(f"[FAIL] webapp 结构违规 {len(problems)} 处：")
        for item in problems:
            print(f"  - {item}")
        return 1
    print(
        f"[OK] webapp 结构：{len(sources)} 个源文件契约头齐全；"
        f"import 分层合规（features 互不依赖/shared 不向上的 file-contracts §5 规则）；"
        f"直接网络调用仅 NETWORK_ALLOWLIST 单点（{len(NETWORK_ALLOWLIST)} 文件，词法识别）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
