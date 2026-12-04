"""closure image 子命令判定规则核：完整层事件流的路径类型史判定（B3）。

输入:  各层物理头事件流（层序/层摘要＋逐头：头序、原名、类型、链接目标、
       大小、此头自己的字节）＋布局顶目录（布局常量单源自适配层传入，本件
       不反向 import archive）
输出:  LayerInventory（逐事件、路径违规、类型史命中、whiteout 独立登记、
       无歧义普通文件视图 path→bytes、不可投影路径）——image_layers 给前后
       层/类型/路径，whiteout 归 image_whiteouts，presence/文本/摘要从同一
       账本取数；判定 Verdict 包装归适配层
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改第二波批 1，2026-12-04；设计 §3.3「完整路径类型史
#   先于任一文件视图」）：领域核，纯标准库，无同目录兄弟依赖。
#
# 【观察单位】每个物理头＝(层序/层摘要, 头序, 原名, 规范相对路径, 类型,
#   链接目标, 大小, 此头自己的字节)，含目录、链接、设备/FIFO。先登记头/
#   路径与隐式父目录，再按类型分派——绝不在 file 分支、解码成功后或
#   continue 后才登记。不解压到文件系统。
#
# 【路径纪律】禁绝对路径、`..`、反斜杠、路径段 `.`、空路径；目录尾 `/`、
#   重复 `/` 等价表示归一为同一身份后核对（非法别名不留第二条身份）。
#
# 【路径 p 的史只有两种允许形状】① 恰一普通文件且无子路径冲突；② 始终是
#   目录且是冻结布局/合法成员所需的目录。不同层的同一普通目录脚手架可
#   重复（真品 artifacts/ 每层一个显式头）；区分隐式与显式父目录；同层
#   重复物理文件头决不合并。file→file（字节相同也拒）、file↔dir、已有
#   文件作父/已有子路径再变文件全拒；符号链接/硬链接/设备/FIFO 无论前后
#   位置都拒（非法类型不借目录/文件集合隐身）。
#
# 【whiteout】任意层/类型的 .wh.* 成员（含不透明目录标记）独立登记；
#   其作为普通文件的物理成员身份照常入账本（presence 照常可见）。
#
# 【投影】只有无歧义普通文件（恰一头、无冲突）才进 path→bytes；冲突路径
#   列 ambiguous、绝不投影——不可用路径不能由后层字典胜出，不可信并集
#   不签发 presence/摘要通过证明。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath

__all__ = ["PathEvent", "LayerInventory", "inventory_layers"]

_FILE, _DIR = "file", "dir"


@dataclass(frozen=True)
class PathEvent:
    """单物理头事件（B3 观察单位；explicit=False 为隐式父目录派生）。"""

    layer_index: int
    layer_hex: str
    header_index: int
    name: str            # 原名（归一前）
    path: str            # 规范相对路径（目录尾 / 与重复 / 已归一）
    kind: str            # file | dir | symlink | other
    linkname: str
    size: int
    data: bytes | None   # 普通文件此头自己的字节
    explicit: bool


@dataclass(frozen=True)
class LayerInventory:
    """完整层事件流的类型史判定结果（判定面消费的同一账本）。"""

    events: tuple[PathEvent, ...]
    path_violations: tuple[str, ...]
    history_hits: tuple[str, ...]
    whiteouts: tuple[PathEvent, ...]
    files: dict[str, bytes]
    ambiguous: tuple[str, ...]

    @property
    def trusted(self) -> bool:
        """账本可信（零违规零冲突）——不可信并集不得签发通过证明。"""
        return not self.path_violations and not self.history_hits


def _canon(name: str) -> tuple[str | None, str]:
    """原名 →（规范相对路径, 违规说明）；合规时说明为空串。"""
    if "\\" in name:
        return None, "含反斜杠"
    if name.startswith("/"):
        return None, "绝对路径"
    parts = [part for part in name.split("/") if part != ""]
    if not parts:
        return None, "空路径"
    for part in parts:
        if part == "..":
            return None, "含 .."
        if part == ".":
            return None, "含路径段 ."
    return "/".join(parts), ""


def _tag(event: PathEvent) -> str:
    return f"层{event.layer_index}({event.layer_hex[:12]})"


def _parents(path: str) -> list[str]:
    """路径的隐式父目录链（不含自身）。"""
    parts = path.split("/")
    return ["/".join(parts[:depth]) for depth in range(1, len(parts))]


def inventory_layers(layers, *, layout_top: str) -> LayerInventory:
    """对完整层事件流作类型史判定。

    layers＝可迭代的（层序, 层摘要, 逐头事件），逐头事件＝
    (头序, 原名, 类型, 链接目标, 大小, 字节或 None)。布局顶目录由适配层
    传入（真品目录脚手架的「所需目录」判定基准）。
    """
    events: list[PathEvent] = []
    violations: list[str] = []
    whiteouts: list[PathEvent] = []
    for layer_index, layer_hex, heads in layers:
        for header_index, name, kind, linkname, size, data in heads:
            path, violation = _canon(name)
            if violation:
                violations.append(
                    f"层{layer_index}({layer_hex[:12]}) 头{header_index} 路径违规（{violation}）：{name}"
                )
                continue
            events.append(PathEvent(
                layer_index, layer_hex, header_index, name, path, kind,
                linkname, size, data if kind == _FILE else None, True,
            ))
            if PurePosixPath(path).name.startswith(".wh."):
                whiteouts.append(events[-1])
            for parent in _parents(path):  # 先登记隐式父目录，再按类型分派
                events.append(PathEvent(
                    layer_index, layer_hex, header_index, parent, parent,
                    _DIR, "", 0, None, False,
                ))
    ledger = _by_path(tuple(events))
    return LayerInventory(
        events=tuple(events),
        path_violations=tuple(violations),
        history_hits=_history_hits(ledger, layout_top=layout_top),
        whiteouts=tuple(whiteouts),
        files=_project_files(ledger),
        ambiguous=_ambiguous_paths(ledger),
    )


def _by_path(events: tuple[PathEvent, ...]) -> dict[str, list[PathEvent]]:
    ledger: dict[str, list[PathEvent]] = {}
    for event in events:
        ledger.setdefault(event.path, []).append(event)
    return ledger


def _history_hits(ledger: dict[str, list[PathEvent]], *, layout_top: str) -> tuple[str, ...]:
    """路径类型史命中（file→file／file↔dir／文件作父／非法类型／目录非所需）。"""
    hits: list[str] = []
    for path in sorted(ledger):
        heads = [item for item in ledger[path] if item.explicit]
        files = [item for item in heads if item.kind == _FILE]
        dirs = [item for item in heads if item.kind == _DIR]
        for item in (h for h in heads if h.kind not in (_FILE, _DIR)):
            hits.append(  # 符号链接/硬链接/设备 FIFO——无论前后位置都拒
                f"路径 {path} 含冻结面之外类型（{item.kind}，不借目录/文件集合隐身）："
                f"{_tag(item)} 头{item.header_index}"
            )
        if len(files) > 1:
            first, second = files[0], files[1]
            phrase = "同层重复物理文件头（决不合并）" if first.layer_index == second.layer_index \
                else "跨层文件重名（配方未授权覆盖，后层遮蔽先层）"
            hits.append(
                f"路径 {path} {phrase}：{_tag(first)} 头{first.header_index} file "
                f"→ {_tag(second)} 头{second.header_index} file（字节相同也拒）"
            )
        if files and dirs:
            hits.append(
                f"路径 {path} 类型史冲突 file↔dir：{_tag(files[0])} 头{files[0].header_index} file "
                f"→ {_tag(dirs[0])} 头{dirs[0].header_index} dir（配方未授权覆盖）"
            )
        if files:  # 已有文件作父/已有子路径——两种位置都属文件型身份被破坏
            for child in sorted(other for other in ledger if other != path and other.startswith(f"{path}/")):
                child_head = ledger[child][0]
                hits.append(
                    f"路径 {path} 已是普通文件又作 {child} 的父路径："
                    f"{_tag(files[0])} 头{files[0].header_index} file "
                    f"→ {_tag(child_head)} 头{child_head.header_index}"
                )
        if dirs and not files and path != layout_top and not any(
            other.startswith(f"{path}/") for other in ledger if other != path
        ):
            hits.append(
                f"目录 {path} 始终是目录但非冻结布局/合法成员所需（无成员 beneath）："
                f"{_tag(dirs[0])} 头{dirs[0].header_index}"
            )
    return tuple(hits)


def _conflict_free(ledger: dict[str, list[PathEvent]]) -> set[str]:
    """无冲突路径集（恰一显式普通文件头、不作他路径之父、路径纪律合规）。"""
    trusted: set[str] = set()
    for path, heads in ledger.items():
        explicit = [item for item in heads if item.explicit]
        files = [item for item in explicit if item.kind == _FILE]
        if len(explicit) == len(files) == 1 and not any(
            other != path and other.startswith(f"{path}/") for other in ledger
        ):
            trusted.add(path)
    return trusted


def _project_files(ledger: dict[str, list[PathEvent]]) -> dict[str, bytes]:
    """无歧义普通文件投影（恰一头、无冲突；冲突路径绝不投影）。"""
    trusted = _conflict_free(ledger)
    return {
        event.path: event.data
        for path in sorted(trusted)
        for event in ledger[path]
        if event.explicit and event.kind == _FILE
    }


def _ambiguous_paths(ledger: dict[str, list[PathEvent]]) -> tuple[str, ...]:
    """不可投影路径（有显式头但冲突/类型史不明的路径）。"""
    trusted = _conflict_free(ledger)
    return tuple(sorted(
        path for path, heads in ledger.items()
        if any(item.explicit for item in heads) and path not in trusted
    ))
