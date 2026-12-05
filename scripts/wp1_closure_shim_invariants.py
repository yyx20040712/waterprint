"""shim 对账判定规则核：导出面是带来源的全映射（B5）。

输入:  作用域（public_modules＋package_roots）、rig/dev 类型化快照、已核
       闭包条目、dev 侧 origin 相对化仓根
输出:  稳定排序的漂移列表（逐项含哪一侧/面/名字）；Verdict 包装、dump 采集
       与 stdout/--out 归适配层 wp1_closure_shim_reconcile
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改第二波批 3，2026-12-04；设计 §3.5「导出是一个带来源
#   的全映射，不是成功枚举到多少算多少」）：领域核，纯标准库，无子进程、
#   不导入待检包。
#
# 【作用域】E＝合法非空无重 public_modules ∪ 五个登记包根（快照的 mode/
#   sys_prefix 是协议元数据不算面）。E、rig 面域、dev 面域三者双向恰等；
#   少面/多面分侧报告。
#
# 【面内四表互恰】每面先验 public_names 是合法无重名字序列、exports 是映
#   射，再验 set(rig.names)≡keys(rig.exports)≡keys(dev.exports)≡
#   set(dev.names)——少/多分哪一侧/面/名字。包根 __all__ 按原序全等；公开
#   模块按名集合（不用 dict 顺序制造漂移）。确为空的包根两边都可为空。
#   不可解析不是键缺席：必须有该名的显式 error 记录。
#
# 【交集逐名】成功记录必实际具备 module/kind/signature/origin 且值类型合
#   规（module/kind/origin 须字符串、signature 字符串或 null——dump 合同
#   逐字段验，双侧同坏也不得 NO_DRIFT）；不能让双边缺字段的 .get()==
#   None 相等。公开模块任一侧显式 error 皆漂移；可解析名比较 module/kind/
#   归一化 signature（内存地址归一化）。面文件核对 rig 的 site-packages 真
#   实路径边界——sys_prefix 非空＋路径组件包含（非字符串 startswith）。
#
# 【先验证后集合】（收尾波）名单/导出表形状完整验证通过才进入四表集合运
#   算——未验证名单（如 public_names=[[]]）绝不进 set(...)，形状失败即返
#   回定位 drift（DRIFT），不得 TypeError 逃逸。
#
# 【五包根唯一例外】名已在双方名单和双方 exports、rig 条目显式不可解析、
#   dev 定义文件可证（origin 按 repo 规范化，或 dev 包根 _AGGREGATE_MODULES
#   真源——模糊短后缀、空串、「目录外随便一个字符串」均非证据）且在已核
#   闭包之外，才不漂移。缺名/缺键不能用此豁免。双向差集先收齐，再检查逐
#   名差异。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import ast
import re
from pathlib import Path, PurePosixPath

__all__ = ["surface_drifts"]

_ADDR = re.compile(r"0x[0-9a-f]+")
_PROTOCOL_KEYS = frozenset({"mode", "sys_prefix"})
_RECORD_FIELDS = frozenset({"module", "kind", "signature", "origin"})


def _normalized(signature: object) -> object:
    """签名内存地址归一化（两侧同构可比）。"""
    return _ADDR.sub("0xADDR", signature) if isinstance(signature, str) else signature


def _contained(path: object, prefix: object) -> bool:
    """路径组件包含（非字符串 startswith）：path 须落在绝对 prefix 目录内。"""
    if not isinstance(path, str) or not isinstance(prefix, str) or not path or not prefix:
        return False
    base, face = PurePosixPath(prefix), PurePosixPath(path)
    if not base.is_absolute() or not face.is_absolute():
        return False
    return face.parts[:len(base.parts)] == base.parts


def _aggregate_source(init_path: str, name: str, repo: Path) -> str:
    """开发态包根 _AGGREGATE_MODULES 真源中的定义子模块（AST 字面解析；须在场）。

    坐标系＝给定 repo 仓库相对路径（包根目录相对 repo 展开——短后缀
    "contracts/x.py" 之类模糊形态非证据）；落不到 repo 内在场文件即无证据。
    """
    if not init_path:
        return ""
    init = Path(init_path)
    try:
        package_prefix = init.parent.relative_to(repo).as_posix()
    except ValueError:
        return ""  # 包根不在给定 repo 坐标系内——聚合真源不可落座
    try:
        tree = ast.parse(init.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return ""
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) \
                and node.target.id == "_AGGREGATE_MODULES" and node.value is not None:
            try:
                aggregate = ast.literal_eval(node.value)
            except ValueError:
                return ""
            for module, names in aggregate:
                if name in names:
                    rel = f"{package_prefix}/{module}.py"
                    return rel if (repo / rel).is_file() else ""
            return ""
    return ""


def _origin_evidence(dev_entry: dict, dev_face: dict, name: str, repo: Path) -> str:
    """dev 侧定义文件证据：origin 按 repo 规范化，回退 _AGGREGATE_MODULES 真源。"""
    origin = dev_entry.get("origin")
    if isinstance(origin, str) and origin:
        candidate = Path(origin)
        try:
            rel = candidate.resolve().relative_to(repo).as_posix()
        except (ValueError, OSError):
            rel = ""
        if rel and (repo / rel).is_file():
            return rel
        try:
            if candidate.resolve().is_file():
                return str(candidate.resolve())  # 仓外真实文件＝闭包外证据
        except OSError:
            pass
    return _aggregate_source(dev_face.get("file") or "", name, repo)


def _record_shape_drifts(label: str, side: str, entry: object) -> list[str]:
    """导出记录形状：error 记录，或恰 {module,kind,signature,origin} 且值类
    型合规的成功记录（dump 合同逐字段验——双侧同坏不相互抵消）。"""
    if not isinstance(entry, dict):
        return [f"{label}: {side} 导出记录须为对象（{type(entry).__name__}）"]
    if "error" in entry:
        return []
    if set(entry) != _RECORD_FIELDS:
        return [
            f"{label}: {side} 成功记录字段须恰 {sorted(_RECORD_FIELDS)}"
            "（缺字段不得以 .get()==None 相等充数）"
        ]
    drifts = [
        f"{label}: {side} 成功记录 {field} 须为字符串（dump 合同；实见 {entry.get(field)!r}）"
        for field in ("module", "kind", "origin")
        if not isinstance(entry.get(field), str)
    ]
    signature = entry.get("signature")
    if signature is not None and not isinstance(signature, str):
        drifts.append(
            f"{label}: {side} 成功记录 signature 须为字符串或 null（实见 {signature!r}）"
        )
    return drifts


def _names_valid(names: object) -> bool:
    """合法名字序列形状（非空字符串名、不含点；重复交由调用方按重数报告）。"""
    return isinstance(names, list) and all(
        isinstance(item, str) and item and "." not in item for item in names
    )


def _table_drifts(side: str, face: str, names: object, exports: object) -> list[str]:
    """单侧单面的名单/导出表形状核（合法无重名字序列＋映射）。"""
    drifts: list[str] = []
    if not _names_valid(names):
        drifts.append(f"{side} 面 {face}: public_names 须为合法非空名字序列")
    elif len(names) != len(set(names)):
        duplicated = sorted({item for item in names if names.count(item) > 1})
        drifts.append(f"{side} 面 {face}: public_names 含重复名 {duplicated}")
    if not isinstance(exports, dict):
        drifts.append(f"{side} 面 {face}: exports 须为映射（{type(exports).__name__}）")
    return drifts


def _face_domain_drifts(scope: set[str], rig: dict, dev: dict) -> list[str]:
    """作用域 E、rig 面域、dev 面域三者双向恰等（协议元数据不算面）。"""
    drifts: list[str] = []
    for side, snapshot in (("rig", rig), ("dev", dev)):
        faces = {key for key in snapshot if key not in _PROTOCOL_KEYS}
        drifts.extend(f"{side} 侧 dump 缺面：{face}" for face in sorted(scope - faces))
        drifts.extend(f"{side} 侧 dump 多面（作用域外）：{face}" for face in sorted(faces - scope))
    return drifts


def surface_drifts(
    public_modules: list[str],
    package_roots: tuple[str, ...],
    rig: dict,
    dev: dict,
    *,
    closure_entries: tuple[str, ...],
    repo: Path,
) -> list[str]:
    """给定作用域、以独立 dev 快照为准的导出面全映射比较（B5）。

    public_modules＝清单公开面点名（显式子集可传，live/预置 dump 同一比较
    器）；package_roots＝登记包根点名。漂移稳定排序返回（每项含侧/面/名）。
    """
    drifts: list[str] = []
    scope: list[str] = []
    if not public_modules or not all(isinstance(item, str) and item for item in public_modules) \
            or len(public_modules) != len(set(public_modules)):
        drifts.append(f"作用域 public_modules 须为合法非空无重点名：{public_modules!r}")
        return sorted(drifts)
    if len(package_roots) != len(set(package_roots)) or not all(
        isinstance(item, str) and item for item in package_roots
    ):  # 显式子集（含空）有意义——live/预置 dump 核同一比较器
        drifts.append(f"作用域 package_roots 须为合法无重点名：{package_roots!r}")
        return sorted(drifts)
    scope.extend(public_modules)
    scope.extend(package_roots)
    rig = rig if isinstance(rig, dict) else {}
    dev = dev if isinstance(dev, dict) else {}
    drifts.extend(_face_domain_drifts(set(scope), rig, dev))
    rig_prefix = rig.get("sys_prefix")
    for face in scope:
        drifts.extend(_face_drifts(
            face, face in set(package_roots), rig_prefix,
            rig.get(face), dev.get(face), closure_entries, repo,
        ))
    return sorted(drifts)


def _face_drifts(
    face: str, is_root: bool, rig_prefix: object,
    rig_face: object, dev_face: object,
    closure_entries: tuple[str, ...], repo: Path,
) -> list[str]:
    """单面全映射比较：形状→四表互恰→交集逐名→安装来源边界。"""
    drifts: list[str] = []
    label = f"{'包根' if is_root else '公开模块'} {face}"
    if not isinstance(rig_face, dict) or not isinstance(dev_face, dict):
        return drifts  # 缺面已由作用域恰等报告
    drifts.extend(_table_drifts("rig", face, rig_face.get("public_names"), rig_face.get("exports")))
    drifts.extend(_table_drifts("dev", face, dev_face.get("public_names"), dev_face.get("exports")))
    rig_names, dev_names = rig_face.get("public_names"), dev_face.get("public_names")
    rig_exports, dev_exports = rig_face.get("exports"), dev_face.get("exports")
    if not isinstance(rig_exports, dict) or not isinstance(dev_exports, dict) \
            or not _names_valid(rig_names) or not _names_valid(dev_names):
        return drifts  # 形状命中已报，未验证名单不进集合运算（禁止 TypeError 逃逸）
    tables = {
        "rig.names": set(rig_names), "rig.exports": set(rig_exports),
        "dev.exports": set(dev_exports), "dev.names": set(dev_names),
    }
    for left, right in (
        ("rig.names", "rig.exports"), ("rig.exports", "dev.exports"),
        ("dev.exports", "dev.names"), ("rig.names", "dev.names"),
    ):
        if tables[left] != tables[right]:
            drifts.append(
                f"{label}: {left} 与 {right} 名集不互恰 "
                f"少={sorted(tables[left] - tables[right])} 多={sorted(tables[right] - tables[left])}"
            )
    if is_root and rig_names != dev_names:  # 包根 __all__ 原序全等
        drifts.append(f"{label}: __all__ 清单漂移（原序）{rig_names!r}≠{dev_names!r}")
    if not _contained(rig_face.get("file"), rig_prefix):
        drifts.append(
            f"{label}: 安装来源不符（落点不在 rig site-packages 边界内）：{rig_face.get('file')!r}"
        )
    for name in sorted(tables["rig.exports"] & tables["dev.exports"]):
        drifts.extend(_name_drifts(
            label, is_root, name,
            rig_exports.get(name), dev_exports.get(name),
            dev_face, closure_entries, repo,
        ))
    return drifts


def _name_drifts(
    label: str, is_root: bool, name: str,
    rig_entry: object, dev_entry: object,
    dev_face: dict, closure_entries: tuple[str, ...], repo: Path,
) -> list[str]:
    """交集逐名：记录形状、显式 error、module/kind/签名、旧名来源证据。"""
    drifts: list[str] = []
    item = f"{label}.{name}"
    drifts.extend(_record_shape_drifts(item, "rig", rig_entry))
    drifts.extend(_record_shape_drifts(item, "dev", dev_entry))
    if not isinstance(rig_entry, dict) or not isinstance(dev_entry, dict):
        return drifts
    rig_error, dev_error = "error" in rig_entry, "error" in dev_entry
    if rig_error and not is_root:
        # 公开模块任一侧显式 error 皆漂移（措辞保留既有执法短语前缀）
        drifts.append(f"public_modules {label.split(' ', 1)[-1]}: 不可解析 {name}（{rig_entry.get('error')!r}）")
    elif rig_error:  # 包根旧名：dev 定义文件证据（dev error 亦走证据查找）
        evidence = _origin_evidence(dev_entry, dev_face, name, repo)
        if not evidence:
            drifts.append(
                f"{item}: 旧名来源不可证（无 __module__ 落点亦无 _AGGREGATE_MODULES 登记）"
            )
        elif evidence in closure_entries:
            drifts.append(f"{item}: 不可解析但其定义文件在发布闭包内 {evidence}")
    if dev_error and not rig_error:
        drifts.append(f"{item}: dev 侧不可解析（反向漂移，{dev_entry.get('error')!r}）")
    if not rig_error and not dev_error:
        for field in ("module", "kind"):
            if rig_entry.get(field) != dev_entry.get(field):
                drifts.append(f"{item}: {field} 漂移 {rig_entry.get(field)!r}≠{dev_entry.get(field)!r}")
        if _normalized(rig_entry.get("signature")) != _normalized(dev_entry.get("signature")):
            drifts.append(
                f"{item}: signature 漂移 {rig_entry.get('signature')!r}≠{dev_entry.get('signature')!r}"
            )
    return drifts
