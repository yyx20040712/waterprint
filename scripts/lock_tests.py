"""锁定测试文件：生成/刷新 test-lock.manifest.json 并设置只读属性。

输入:  core/tests 与 server/tests 全部文件（+ 可选命令行追加根）；
       prune 模式：--approved-deletions 批准清单 + 命令行显式全根清单
输出:  根目录 test-lock.manifest.json（sha256 清单）+ 文件只读属性
"""

# ══════════════════════════════════════════════════════════════════
# 规格（流程约定）：
#   本脚本在"显式修改/新增测试"之后批末执行，作为独立 commit
#   接受审查。变更测试 = 显式事件，不是顺手行为。
# 守卫（COST2 事故设防：裸跑曾挤掉 units_lib 包内 38 条 tests 条目）：
#   写出前比对现有 manifest 键集——既有条目将被删除且命令行未带
#   prune 协议时拒绝写出（return 2，manifest 字节不变）；无路径参数
#   裸跑时先打印防呆警示。
# prune 协议（M5，宪法收敛批 2026-12）：删除既有条目不再由裸
#   --prune 放行，改为——
#   python scripts/lock_tests.py --prune --approved-deletions <批准清单.json> <全根...>
#   ① 批准清单=主控持有的独立输入：UTF-8 JSON 非空字符串数组，
#     每项一个唯一、规范、仓相对 POSIX 旧文件键；拒空项/重复/
#     绝对路径/越界/目录/通配/非规范形。只给 --prune 或单给批准件、
#     文件缺失/不可解析/错形均拒写。
#   ② 全根前置：命令须显式列全根清单并按归一化路径身份比对——
#     四固定根（复用 scripts/check_readonly.py 的 LOCKED_ROOTS）+
#     units_lib（TESTS_SEGMENT_ROOTS）实树按 tests 段名独立发现的
#     包级 tests 根（含 _template，排除忽略目录；外层根已覆盖的
#     嵌套 tests 目录不再单列）+ 旧清单可识别的包级 tests 根（清单
#     键位于 TESTS_SEGMENT_ROOTS 基下且相对路径段含 tests → 取基至
#     最外层 tests 段；整根目录已删亦不脱离应检面——不能删掉目录
#     本身让应检根从视野消失）。缺根/多列/根不存在即拒（退出 2）；
#     派生根已列出但目录已不存在走「目录不存在」拒——整根退役在
#     prune 下两条路都拒，须另行报告。基线 4+33=37，按实树与旧清单
#     枚举，不硬编码数量。
#   ③ 写前独立算删除差集 D=旧键−新键：prune 仅在全根且 D⊆批准键集
#     时放行；批准多于实删列「未消费」，不因此主动删文件。旧清单
#     缺失/损坏/非对象时 prune 拒绝盲写（不可读清单不能借 --prune
#     重置）；首建清单走普通模式，不属 prune。
#   拒绝一律发生在写清单或 chmod 之前，manifest 原始字节与文件
#   属性不变；通过才沿既有序列化/哈希/只读流程写入。
# 用法：
#   python scripts/lock_tests.py                        锁定两默认测试根
#   python scripts/lock_tests.py <根...>                追加锁定（窄路径，
#                                                       键集只增不减）
#   python scripts/lock_tests.py --prune --approved-deletions <批准清单.json>
#                                                       <全根...>
#                                                      显式放行删除既有条目
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_readonly import (  # noqa: E402  (同目录信任根常量，单一来源)
    IGNORED_DIR_NAMES,
    IGNORED_SUFFIXES,
    LOCKED_ROOTS,
    TESTS_SEGMENT_ROOTS,
)

REPO = Path(__file__).resolve().parent.parent
MANIFEST = REPO / "test-lock.manifest.json"
DEFAULT_ROOTS = ("core/tests", "server/tests")


def sha256_of(path: Path) -> str:
    """哈希口径：文本内容 CRLF 归一为 LF 后哈希——对齐 .gitattributes
    eol=lf 的入库口径，本地 CRLF 检出（工具写入习惯）与 CI LF 检出同
    哈希；二进制（UTF-8 解码失败，如 .xlsx）保持原字节哈希。与
    scripts/check_readonly.py 同口径实现（校验端/锁定端一致）。"""
    data = path.read_bytes()
    with contextlib.suppress(UnicodeDecodeError):
        data = data.decode("utf-8").replace("\r\n", "\n").encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def collect(root: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if IGNORED_DIR_NAMES.intersection(path.relative_to(REPO).parts):
            continue
        if path.suffix in IGNORED_SUFFIXES:
            continue
        entries[path.relative_to(REPO).as_posix()] = sha256_of(path)
    return entries


def set_readonly(path: Path) -> None:
    os.chmod(path, stat.S_IREAD)


def discover_tests_segment_roots() -> list[Path]:
    """units_lib（TESTS_SEGMENT_ROOTS）实树按 tests 段名独立发现的包级
    tests 根（含 _template；排除忽略目录；外层根已覆盖的嵌套 tests
    目录不再单列——不把嵌套内容误作新根）。"""
    found: list[Path] = []
    for rel in TESTS_SEGMENT_ROOTS:
        base = REPO / rel
        if not base.is_dir():
            continue
        for dirpath, dirnames, _files in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIR_NAMES)
            for name in dirnames:
                if name == "tests":
                    found.append(Path(dirpath) / name)
    return sorted(r for r in found if not any(o != r and o in r.parents for o in found))


def manifest_derived_tests_roots() -> list[Path]:
    """旧 manifest 派生的包级 tests 根（B11 major 整改，2026-12）：对
    现有清单每个键，若位于 TESTS_SEGMENT_ROOTS 基之下且相对基的路径
    段含 tests，取「基＋至最外层 tests 段」为可识别根。整根目录已从
    实树删除的旧根由此留在应检面内——不能删掉目录本身让应检根从视
    野消失（design §5.1）。旧清单缺失/损坏返回空集；prune 通道随后
    会以「无法证明删除差集/拒绝盲写」拒写，不产生绕过。"""
    keys = existing_keys()
    if not keys:
        return []
    derived: set[Path] = set()
    for key in keys:
        for base_rel in TESTS_SEGMENT_ROOTS:
            prefix = base_rel + "/"
            if not key.startswith(prefix):
                continue
            parts = key[len(prefix):].split("/")
            if "tests" not in parts:
                continue
            root_rel = base_rel + "/" + "/".join(parts[:parts.index("tests") + 1])
            derived.add(REPO / root_rel)
    return sorted(derived)


def expected_full_roots() -> list[Path]:
    """prune 全根前置的应检根集合（三方并集）：四固定根（复用
    check_readonly.LOCKED_ROOTS）+ 实树独立发现的包级 tests 根 + 旧
    清单派生的包级 tests 根。基线 4+33=37，按实树与旧清单枚举，不
    硬编码数量。"""
    fixed = [(REPO / rel).resolve() for rel in LOCKED_ROOTS]
    return sorted({*fixed, *discover_tests_segment_roots(),
                   *manifest_derived_tests_roots()})


def load_approved_deletions(path: Path) -> tuple[bool, str, set[str]]:
    """批准清单：UTF-8 JSON 非空字符串数组；每项一个唯一、规范、仓相
    对 POSIX 旧文件键。拒空项/重复/绝对路径/越界/目录/通配/非规范形。"""
    if not path.is_file():
        return False, f"批准清单文件不存在: {path}", set()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return False, f"批准清单不可读/不可解析: {path}（{exc}）", set()
    if not isinstance(raw, list) or not raw:
        return False, "批准清单错形：须为非空 JSON 字符串数组", set()
    if not all(isinstance(item, str) for item in raw):
        return False, "批准清单错形：数组元素必须全为字符串", set()
    keys: set[str] = set()
    for item in raw:
        if item == "":
            return False, "批准清单错形：含空字符串项", set()
        if "\\" in item or any(ch in item for ch in "*?["):
            return False, f"批准清单键含反斜杠或通配字符: {item}", set()
        if Path(item).is_absolute() or item.startswith("/"):
            return False, f"批准清单键为绝对路径: {item}", set()
        if Path(item).as_posix() != item:
            return False, f"批准清单键非规范仓相对 POSIX 形（含 ./、//、尾 / 等）: {item}", set()
        if ".." in Path(item).parts:
            return False, f"批准清单键含上跳段: {item}", set()
        candidate = REPO / item
        try:
            resolved = candidate.resolve()
        except OSError:
            return False, f"批准清单键路径不可解析: {item}", set()
        if resolved != REPO and REPO not in resolved.parents:
            return False, f"批准清单键越出仓库边界: {item}", set()
        if candidate.is_dir():
            return False, f"批准清单键是目录而非旧文件键: {item}", set()
        if item in keys:
            return False, f"批准清单键重复: {item}", set()
        keys.add(item)
    return True, "", keys


def existing_keys() -> set[str] | None:
    """读现有 manifest 键集（守卫比对用）；不可读/损坏/非对象返回 None。"""
    try:
        raw = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return set(raw) if isinstance(raw, dict) else None


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    prune = False
    approved_path: str | None = None
    extra_paths: list[str] = []
    tokens = argv[1:]
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token == "--prune":
            prune = True
        elif token == "--approved-deletions" or token.startswith("--approved-deletions="):
            if approved_path is not None:
                print("[FAIL] --approved-deletions 重复给出")
                return 2
            if token.startswith("--approved-deletions="):
                approved_path = token.split("=", 1)[1]
            elif i + 1 < len(tokens):
                i += 1
                approved_path = tokens[i]
            else:
                print("[FAIL] --approved-deletions 缺少参数（批准清单.json 路径）")
                return 2
        elif token.startswith("-"):
            print(f"[FAIL] 未知参数: {token}（仅支持 --prune 与 "
                  "--approved-deletions <批准清单.json>；路径参数不以 - 开头）")
            return 2
        else:
            extra_paths.append(token)
        i += 1

    if prune != (approved_path is not None):
        # M5：只给 --prune 或单给批准件均拒写（删除必须显式成对授权）
        if prune:
            print("[FAIL] --prune 必须同时显式给出批准清单："
                  "--prune --approved-deletions <批准清单.json> <全根...>")
        else:
            print("[FAIL] --approved-deletions 只能与 --prune 成对使用")
        return 2

    approved_keys: set[str] = set()
    if prune:
        ok, message, approved_keys = load_approved_deletions(Path(approved_path))
        if not ok:
            print(f"[FAIL] {message}")
            return 2

    print("本操作将（重新）生成测试锁定清单并设置只读属性——")
    print("用于显式测试变更后的批末重锁（独立 commit，首行带 [TEST-LOCK]）。")
    if not prune and not extra_paths:
        print("[警示] 裸跑两默认根将不含 agent/desktop 与 units_lib 包内"
              " tests 条目——若既有条目被挤出将由守卫拦截")

    if prune:
        # 全根前置：命令显式列全，按归一化路径身份比对（M5）
        given: set[Path] = set()
        for extra in extra_paths:
            target = (REPO / extra).resolve()
            if REPO not in target.parents:
                print(f"[FAIL] 拒绝仓库外路径: {extra}")
                return 2
            given.add(target)
        expected = set(expected_full_roots())
        missing = sorted(p.relative_to(REPO).as_posix() for p in expected - given)
        extra_listed = sorted(
            (p.relative_to(REPO).as_posix() if REPO in p.parents else str(p))
            for p in given - expected
        )
        if missing or extra_listed:
            for rel in missing:
                print(f"[FAIL] prune 拒绝：全根清单缺根（应检根必须显式列全）: {rel}")
            for rel in extra_listed:
                print(f"[FAIL] prune 拒绝：全根清单含非应检根"
                      "（不得以祖先/子目录/推测根替代）: " + rel)
            print("全根=四固定根（core/tests、server/tests、agent/tests、"
                  "desktop/tests）+ units_lib 实树发现的全部包级 tests 根"
                  "（含 _template）+ 旧清单可识别的包级 tests 根"
                  "（整根退役须另行报告，不因旧键全批而隐式消失）。")
            return 2
        roots: list[Path] = sorted(given)
        print(f"[prune] 全根校验通过：{len(roots)} 根；批准删除键 "
              f"{len(approved_keys)} 项。")
    else:
        roots = [REPO / rel for rel in DEFAULT_ROOTS]
        for extra in extra_paths:
            target = (REPO / extra).resolve()
            if REPO not in target.parents:
                print(f"[FAIL] 拒绝仓库外路径: {extra}")
                return 2
            roots.append(target)

    entries: dict[str, str] = {}
    for root in roots:
        if not root.is_dir():
            print(f"[FAIL] 目录不存在: {root.relative_to(REPO)}")
            return 2
        entries.update(collect(root))

    if MANIFEST.exists():
        existing = existing_keys()
        if existing is None:
            # M5：不可读旧清单不能借 --prune 重置——两条通道都拒绝盲写
            print("[FAIL] 现有 manifest 不可读/损坏——拒绝盲写（普通与 "
                  "prune 通道都无法验证既有键集；请从可信副本恢复后重锁）")
            return 2
        dropped = sorted(existing - set(entries))
        if prune:
            unapproved = [key for key in dropped if key not in approved_keys]
            if unapproved:
                print(f"[FAIL] prune 拒绝：{len(unapproved)} 个删除键未列入"
                      "批准清单：")
                for key in unapproved[:10]:
                    print(f"  - {key}")
                if len(unapproved) > 10:
                    print(f"  …（余 {len(unapproved) - 10} 条略）")
                return 2
            unconsumed = sorted(approved_keys - set(dropped))
            if dropped:
                print(f"[prune] 放行删除 {len(dropped)} 个既有条目"
                      "（全部在批准清单内）：")
                for key in dropped[:20]:
                    print(f"  - {key}")
                if len(dropped) > 20:
                    print(f"  …（余 {len(dropped) - 20} 条略）")
            else:
                print("[prune] 本次无实际删除差集")
            if unconsumed:
                print(f"[提示] 批准清单中 {len(unconsumed)} 键本次未实际删除"
                      "（未消费，不主动删文件）：")
                for key in unconsumed[:10]:
                    print(f"  - {key}")
                if len(unconsumed) > 10:
                    print(f"  …（余 {len(unconsumed) - 10} 条略）")
        elif dropped:
            print(f"[FAIL] 拒绝写出：将删除 {len(dropped)} 个既有锁定条目"
                  "（键集只增不减）：")
            for key in dropped[:5]:
                print(f"  - {key}")
            if len(dropped) > 5:
                print(f"  …（余 {len(dropped) - 5} 条略）")
            print("正确姿势：显式携带覆盖旧条目的完整根清单重跑"
                  "（四固定根 + units_lib 包内 tests 路径）；")
            print("确属有意删除条目：用 prune 协议——--prune "
                  "--approved-deletions <批准清单.json> <全根...>"
                  "（用法见 scripts/README.md）。")
            return 2
    elif prune:
        print("[FAIL] prune 拒绝：不存在既有清单（无删除差集可验证）；"
              "首建清单请用普通模式")
        return 2

    payload = json.dumps(entries, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    MANIFEST.write_text(payload, encoding="utf-8", newline="\n")
    for rel in entries:
        set_readonly(REPO / rel)
    print(f"[OK] 已锁定 {len(entries)} 个测试文件 → {MANIFEST.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
