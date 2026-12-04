"""shim 对账工具：安装态包根/公开模块导出面 dump＋严格比对（verdict＋退出码）。

输入:  --repo（仓根）＋ --release-manifest（发布清单）＋ --rig-python（隔离环境
       解释器）＋ --cwd（rig 侧仓外空目录）＋可选 --rig-dump/--dev-dump（预置
       dump JSON——测试用，跳过子进程）
输出:  stdout 摘要 JSON＋ --out verdict 文件（conclusion/drift/roots/
       public_modules）；退出码 0=NO_DRIFT、1=DRIFT（B5：漂移必须退出非零）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5ab 整改 2026-12-04，B5＋主控裁定 4；C-11「闭包判定须落
#   新模块」先例）：S5b 的 shim 对账原为 .zcode 证据脚本（无退出码语义——
#   审核实证 NO_DRIFT 假绿、DRIFT 仍 exit 0），本件升 scripts/ 登记件：
#   dump（目标解释器内执行）与 compare（纯函数，可注入预置 dump 测试）分离。
#
# 【比对语义】（每个异常都必须成为 drift 项并使退出码非零）
#   公开模块（清单 public_modules 逐名）：rig 不可解析＝漂移；落点不在 rig
#   site-packages（安装来源不符/落回开发树）＝漂移；来源模块/签名/种类与
#   dev 不符＝漂移。
#   包根（五 shim）：__all__ 清单 rig↔dev 恒等；rig 不可解析名（wheel 闭包
#   宇宙外的旧面名）的 dev 侧定义来源必须可证（__module__ 的 origin 文件或
#   包根 _AGGREGATE_MODULES 真源）且在发布闭包之外——不可证或落在闭包内
#   ＝漂移（旧名来源不可证即拒）；可解析名来源/签名/种类恒等。
#
# 【dump 形态】{"mode", "sys_prefix", <面名>: {"file", "public_names",
#   "exports": {名: {"module","origin","signature","kind"} 或 {"error"}}}}
#   ——签名渲染内存地址归一化（0xADDR），两侧同构可比。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_common（严格解析）；子进程
#   仅标准库；全仓无循环 import、无函数内 import。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import _load_json  # noqa: E402

__all__ = ["dump_faces", "reconciliation_drifts", "main"]

_ADDR = re.compile(r"0x[0-9a-f]+")
_PACKAGE_ROOTS = (
    "waterprint", "waterprint.contracts", "waterprint.registry",
    "waterprint_server", "waterprint_server.services",
)


def _face(module, prefix: str) -> dict:
    """单模块导出面：公开名清单＋逐名 {来源模块, 定义文件落点, 签名, 种类}。"""
    import inspect

    names = getattr(module, "__all__", None)
    names = list(names) if isinstance(names, list) else sorted(
        n for n in vars(module) if not n.startswith("_")
    )
    exports: dict[str, dict] = {}
    for name in names:
        if name.startswith("_") or "." in name:
            continue
        try:
            obj = getattr(module, name)
        except Exception as exc:  # noqa: BLE001 —— 不可解析如实记录（对账即漂移）
            exports[name] = {"error": type(exc).__name__}
            continue
        try:
            signature = _ADDR.sub("0xADDR", str(inspect.signature(obj)))
        except (TypeError, ValueError):
            signature = None
        defining = getattr(obj, "__module__", None) or type(obj).__module__
        defining_module = sys.modules.get(defining)
        origin = getattr(defining_module, "__file__", None)
        exports[name] = {
            "module": defining, "origin": origin, "signature": signature,
            "kind": type(obj).__name__,
        }
    return {"file": module.__file__, "public_names": names, "exports": exports,
            "prefix": prefix}


def dump_faces(mode: str, repo: Path) -> None:
    """目标解释器内执行：stdout 打印导出面 JSON（dev 模式插入仓内源码树路径）。"""
    if mode == "dev":
        sys.path.insert(0, str(Path(repo) / "server"))
        sys.path.insert(0, str(Path(repo) / "core"))
    manifest = json.loads(
        (Path(repo) / "deploy/municipal-release-manifest.json").read_bytes()
    )
    dump: dict[str, object] = {"mode": mode, "sys_prefix": sys.prefix}
    for dotted in _PACKAGE_ROOTS:
        dump[dotted] = _face(__import__(dotted, fromlist=["__all__"]), "package_root")
    for dotted in manifest["public_modules"]:
        dump[dotted] = _face(__import__(dotted, fromlist=["*"]), "public_module")
    print(json.dumps(dump, ensure_ascii=False, indent=2, sort_keys=True))


def _aggregate_source(init_path: str, name: str) -> str:
    """开发态包根 _AGGREGATE_MODULES 真源中的定义子模块文件（AST 字面解析）。"""
    try:
        tree = ast.parse(Path(init_path).read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return ""
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) \
                and node.target.id == "_AGGREGATE_MODULES" and node.value is not None:
            try:
                aggregate = ast.literal_eval(node.value)
            except ValueError:
                return ""
            package = Path(init_path).parent.name
            for module, names in aggregate:
                if name in names:
                    return f"{package}/{module}.py"
            return ""
    return ""


def reconciliation_drifts(
    rig: dict, dev: dict, public_modules: list[str], closure_entries: tuple[str, ...],
    repo: Path,
) -> list[str]:
    """严格比对（纯函数）：逐异常即漂移项——公开模块/包根两族（B5 语义）。

    public_modules＝清单公开模块点名（main 自发布清单取；测试可注入子集）；
    repo＝dev 侧 origin 相对化的仓根（闭包条目为仓库相对路径）。
    """
    drifts: list[str] = []
    rig_prefix = rig.get("sys_prefix", "")
    for dotted in public_modules:
        face = rig.get(dotted)
        if face is None:
            drifts.append(f"public_modules {dotted}: rig 侧 dump 缺面")
            continue
        unresolvable = [n for n, e in face["exports"].items() if "error" in e]
        if unresolvable:
            drifts.append(f"public_modules {dotted}: 不可解析 {unresolvable}")
        # 安装态落点＝面级判据（face file 落在 rig site-packages；逐名
        # __module__ 对转发/泛型包装会指向 stdlib，不作落点判据——来源
        # 一致性由签名/来源模块/种类与 dev 恒等承担）
        face_file = face.get("file") or ""
        if not (face_file and face_file.startswith(rig_prefix)):
            drifts.append(f"public_modules {dotted}: 安装来源不符（{face_file or '无落点'}）")
        for name, entry in face["exports"].items():
            if "error" in entry:
                continue
            dev_entry = (dev.get(dotted) or {}).get("exports", {}).get(name)
            if dev_entry is None or "error" in (dev_entry or {}):
                drifts.append(f"public_modules {dotted}.{name}: dev 侧不可解析（反向漂移）")
                continue
            for field in ("module", "signature", "kind"):
                if entry.get(field) != dev_entry.get(field):
                    drifts.append(
                        f"public_modules {dotted}.{name}: {field} 漂移 "
                        f"{entry.get(field)!r}≠{dev_entry.get(field)!r}"
                    )
    for root_name in _PACKAGE_ROOTS:
        rig_face = rig.get(root_name)
        dev_face = dev.get(root_name)
        if rig_face is None or dev_face is None:
            drifts.append(f"package_root {root_name}: dump 缺面")
            continue
        if rig_face["public_names"] != dev_face["public_names"]:
            drifts.append(f"package_root {root_name}: __all__ 清单漂移")
        closure = set(closure_entries)
        face_file = rig_face.get("file") or ""
        if not (face_file and face_file.startswith(rig_prefix)):
            drifts.append(
                f"package_root {root_name}: 安装来源不符（{face_file or '无落点'}）"
            )
        for name, entry in rig_face["exports"].items():
            if "error" not in entry:
                dev_entry = dev_face["exports"].get(name) or {}
                for field in ("module", "signature", "kind"):
                    if entry.get(field) != dev_entry.get(field):
                        drifts.append(
                            f"package_root {root_name}.{name}: {field} 漂移"
                        )
                continue
            # 不可解析名（wheel 闭包宇宙外的旧面名）：dev 侧来源必须可证且在闭包外
            dev_entry = dev_face["exports"].get(name) or {}
            source = dev_entry.get("origin") or ""
            if source:  # 仓内绝对路径相对化；空串走聚合真源回退
                try:
                    source = Path(source).resolve().relative_to(repo).as_posix()
                except (ValueError, OSError):
                    pass  # 仓外绝对路径原样参与闭包比对（不入闭包）
            if not source:
                source = _aggregate_source(dev_face.get("file", ""), name)
            if not source:
                drifts.append(
                    f"package_root {root_name}.{name}: 旧名来源不可证（无 __module__ "
                    "落点亦无 _AGGREGATE_MODULES 登记）"
                )
            elif source in closure:
                drifts.append(
                    f"package_root {root_name}.{name}: 不可解析但其定义文件在发布闭包内 {source}"
                )
    return drifts


def main(argv: list[str] | None = None) -> int:
    """CLI：dump（无预置件时子进程执行）→ compare → verdict 文件＋退出码。"""
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description="shim 对账工具（B5：漂移必须退出非零；dump/compare 分离）"
    )
    parser.add_argument("--repo", required=True, help="仓根（检出）")
    parser.add_argument("--release-manifest", required=True, help="发布清单路径")
    parser.add_argument("--rig-python", default=None, help="隔离环境解释器（预置 dump 时可省）")
    parser.add_argument("--cwd", default=None, help="rig 侧仓外空目录（预置 dump 时可省）")
    parser.add_argument("--rig-dump", default=None, help="预置 rig dump JSON（测试用）")
    parser.add_argument("--dev-dump", default=None, help="预置 dev dump JSON（测试用）")
    parser.add_argument("--out", default=None, help="verdict JSON 输出路径")
    args = parser.parse_args(argv)
    repo = Path(args.repo).resolve()
    manifest = _load_json(Path(args.release_manifest).read_bytes())
    if not isinstance(manifest, dict):
        print(json.dumps({"conclusion": "MANIFEST_UNREADABLE"}))
        return 1

    def load_or_dump(kind: str, preset: str | None) -> dict | None:
        if preset:
            return json.loads(Path(preset).read_text(encoding="utf-8"))
        code = (
            "import sys; sys.path.insert(0, "
            f"{str(Path(__file__).resolve().parent)!r}); "
            f"from wp1_closure_shim_reconcile import dump_faces; "
            f"dump_faces({kind!r}, {str(repo)!r})"
        )
        result = subprocess.run(
            [args.rig_python, "-I", "-c", code], capture_output=True, text=True,
            cwd=args.cwd, check=False,
        )
        if result.returncode != 0:
            sys.stderr.write(result.stderr[-800:])
            return None
        return json.loads(result.stdout)

    rig = load_or_dump("rig", args.rig_dump)
    dev = load_or_dump("dev", args.dev_dump)
    if rig is None or dev is None:
        print(json.dumps({"conclusion": "DUMP_FAILED"}))
        return 1
    drifts = reconciliation_drifts(
        rig, dev, list(manifest.get("public_modules", [])),
        tuple(manifest.get("entries", [])), repo,
    )
    verdict = {
        "conclusion": "NO_DRIFT" if not drifts else "DRIFT",
        "drift": drifts,
        "public_modules": len(manifest.get("public_modules", [])),
        "package_roots": len(_PACKAGE_ROOTS),
    }
    if args.out:
        Path(args.out).write_text(
            json.dumps(verdict, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    print(json.dumps({"conclusion": verdict["conclusion"], "drifts": len(drifts)},
                     ensure_ascii=False))
    return 0 if not drifts else 1


if __name__ == "__main__":
    raise SystemExit(main())
