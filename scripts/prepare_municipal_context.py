"""严格构建上下文生成器：按正允许清单把闭包与输入复制到新的空 --out。

输入:  --manifest deploy/municipal-release-manifest.json ＋ --out（不存在或
       为空的新目录；仓外）
输出:  --out 内按 manifest.entries 与 inputs 逐文件复制＋out/context-manifest.json
       （逐文件 SHA-256 清单）；stdout 摘要 JSON；拒绝时诊断可读、退出 1
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5a，2026-12-04；registry-boundary §4.1～§4.3、§7.1～§7.2
#   命令块第一段；U-5 严格口径）。纯标准库、系统 Python 直跑；不构建 wheel
#   （S5b）、不写主仓源码、不启动 server/UI。
#
# 【为什么复制而非收缩旧 Dockerfile】（§7.1）旧 server 运行链经 app/graph/
#   旧注册仍需含矿井水引用的文件，删除 COPY 子树会造成运行断裂；本生成器
#   从正允许清单构造全新空上下文，旧 Dockerfile/compose 只服务 legacy 制品。
#
# 【判定单源】清单合规模=wp1_closure_release_manifest.release_manifest_check
#   （与 source 门禁同一执法面）：schema/status/artifact/摘要槽空态/
#   entries≡闭包双向恰等/allowlist 包含/公开模块∈entries/包根 shim∈entries/
#   三输入槽 path＋sha256。判定不过即拒绝生成——骨架清单、被篡改摘要、
#   清单外路径在两个消费点都被拒。
#
# 【闭包复算】public_modules（16 入口点名）→ wp1_closure_sources.import_closure
#   复算闭包；unresolved/errors 非空即拒绝（不把残缺闭包当构建输入）；
#   entries≡closure.files 由判定面强制。
#
# 【--out 纪律】【M1 整改 2026-12-04】只写显式 --out：不存在或为空目录
#   （既存空目录按文档口径支持；非空不复用、不删除、不覆盖——§7.2「本次
#   构建专属」）；不得落在主仓内（仓内生成未登记文件即污染源码树）；
#   先查原始路径再 resolve——符号链接（含悬空）一律拒绝且不写解析目标。上下文内目录结构
#   保持仓库相对路径（core/…、server/…、api-contracts/…、data/…、
#   core/tests/…），包根 __init__ 随 entries 复制即最小包根 shim
#   （package_root_shims 五件均为惰性聚合包根，字节不变复制）。
#
# 【context-manifest.json】逐文件 SHA-256 清单（entries＋inputs 复制产物，
#   路径升序）：{"schema_version":1, "release_manifest": <清单路径>,
#   "status": "prepared", "files": [{path, sha256}…]}——S5b 据此登记
#   digests.context_manifest_sha256；本生成器不计算自身摘要。
#
# 【拒绝面】（每项诊断可读、退出 1）清单不可读/判定不过；闭包残缺；
#   out 已存在且非空；out 在主仓内；out 为符号链接；复制源为符号链接或
#   解析越出仓根；输入目录含符号链接（判定面目录摘要已拒，复制前再拒）。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_release_manifest →
#   wp1_closure_common＋wp1_closure_sources；全仓无循环 import、无函数内
#   import。公开面恰 1 名 main（TOML 登记；check_structure 双向校验）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_release_manifest import release_manifest_check  # noqa: E402
from wp1_closure_sources import import_closure  # noqa: E402

__all__ = ["main"]

_REPO = Path(__file__).resolve().parent.parent
_CONTEXT_MANIFEST = "context-manifest.json"


def _refuse(reason: str, hits: list[str] | tuple[str, ...]) -> int:
    """拒绝生成：诊断逐条可读，退出 1（不写 --out 任何内容）。"""
    print(json.dumps(
        {"status": "refused", "reason": reason, "hits": list(hits)},
        ensure_ascii=False, indent=2, sort_keys=True,
    ))
    return 1


def _copy_file(src: Path, dest: Path) -> str | None:
    """单文件复制（内容字节不变）；源为符号链接或逃逸=拒绝原因。"""
    if src.is_symlink():
        return f"复制源为符号链接：{src.name}"
    resolved = src.resolve()
    if not resolved.is_relative_to(_REPO):
        return f"复制源解析越出仓根（符号链接逃逸）：{src.name}"
    if not src.is_file():
        return f"复制源不是普通文件：{src.name}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    return None


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description="严格构建上下文生成器（正允许清单；只写显式 --out，不写主仓源码）"
    )
    parser.add_argument("--manifest", required=True, help="发布清单（deploy/municipal-release-manifest.json）")
    parser.add_argument("--out", required=True, help="上下文目标目录（不存在或为空的新目录；须在主仓外）")
    args = parser.parse_args(argv)
    manifest_path = Path(args.manifest)
    if not manifest_path.is_absolute():
        manifest_path = Path.cwd() / manifest_path
    manifest_path = manifest_path.resolve()
    # ① 清单读取（严格解析）与公开模块点名
    try:
        document = json.loads(manifest_path.read_bytes().decode("utf-8"))
    except (OSError, ValueError) as exc:
        return _refuse("发布清单不可读或不可解析", [str(exc)])
    if not isinstance(document, dict):
        return _refuse("发布清单顶层须为对象", [f"实际类型 {type(document).__name__}"])
    modules = document.get("public_modules")
    if not isinstance(modules, list) or not modules or not all(isinstance(m, str) for m in modules):
        return _refuse("public_modules 须为非空字符串数组（闭包复算起点）", [repr(modules)])
    # ② 闭包复算（残缺即拒绝）
    closure = import_closure(tuple(modules))
    if closure.unresolved or closure.errors:
        return _refuse("闭包复算残缺（unresolved/errors 非空，不把残缺闭包当构建输入）",
                       [*closure.unresolved, *closure.errors])
    # ③ 判定面（与 source 门禁同一执法面；单源）
    artifact = document.get("artifact")
    registry_version = artifact.get("registry_version", "") if isinstance(artifact, dict) else ""
    verdict = release_manifest_check(
        manifest_path, closure.files, registry_version=registry_version, repo=_REPO,
    )
    if verdict.status != "pass":
        return _refuse(f"发布清单判定不过（{verdict.name}={verdict.status}）",
                       [*verdict.hits, *verdict.not_run])
    # ④ --out 纪律（【M1 整改】先查原始路径再 resolve——悬空符号链接拒绝且
    #   不写解析目标；既存空目录按文档口径支持）
    out = Path(args.out)
    if not out.is_absolute():
        out = Path.cwd() / out
    if out.is_symlink() or (out.exists() and not out.is_dir()):
        return _refuse("--out 为符号链接或非目录（悬空链接一并拒——不写解析目标）", [str(out)])
    resolved = out.resolve()
    if resolved == _REPO or _REPO in resolved.parents:
        return _refuse("上下文目录不得落在主仓内（不写主仓源码）", [str(resolved)])
    if out.exists():
        if any(out.iterdir()):
            return _refuse("--out 已存在且非空（不复用、不删除、不覆盖已有目录——本次构建专属）",
                           [str(out)])
    else:
        out.mkdir(parents=True)
    # ⑤ 复制 entries＋inputs（保持仓库相对路径；逐文件复制前拒绝符号链接逃逸）
    copied: dict[str, str] = {}
    plan = dict.fromkeys(document["entries"])
    inputs = document.get("inputs")
    if isinstance(inputs, dict):
        for spec in inputs.values():
            if isinstance(spec, dict) and isinstance(spec.get("path"), str):
                path = spec["path"]
                root = _REPO.joinpath(*PurePosixPath(path).parts)
                if root.is_dir():
                    symlink = next((n for n in root.rglob("*") if n.is_symlink()), None)
                    if symlink is not None:
                        return _refuse("输入目录含符号链接（聚合摘要判定同拒）",
                                       [symlink.relative_to(_REPO).as_posix()])
                    plan.update(dict.fromkeys(
                        node.relative_to(_REPO).as_posix()
                        for node in root.rglob("*") if not node.is_dir()
                    ))
                else:
                    plan[path] = None
    for rel in sorted(plan):
        dest = out / rel
        if reason := _copy_file(_REPO / rel, dest):
            return _refuse(f"复制失败：{rel}", [reason])
        copied[rel] = hashlib.sha256(dest.read_bytes()).hexdigest()
    # ⑥ 逐文件 SHA-256 清单（S5b 据此登记 context_manifest_sha256）
    context = {
        "schema_version": 1,
        "release_manifest": str(manifest_path),
        "status": document.get("status"),
        "files": [
            {"path": rel, "sha256": digest} for rel, digest in sorted(copied.items())
        ],
    }
    (out / _CONTEXT_MANIFEST).write_text(
        json.dumps(context, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n",
    )
    print(json.dumps({
        "status": "ok",
        "out": str(out),
        "files": len(copied),
        "context_manifest": str(out / _CONTEXT_MANIFEST),
        "shims": len(document.get("package_root_shims", [])),
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
