"""municipal 存储运行假设单源：键闭集四向核对与不可变策略装载。

输入:  受信运行数据路径（工厂重验后的 Settings.data_dir）下
       assumptions/municipal-storage.toml（schema_version=1 清单；每条
       [[assumption]] 恰 key/default/unit/source/note/tuning_impact 六字段）
输出:  StoragePolicy（frozen；旧两写面键＋W2 事件域十一键的类型化只读投影）
       与 load_storage_policy(data_dir)——单次读取、四向核对（同名/未知/
       缺项、bool 冒整数、非有限、非正、类型或单位不符）任一不合规抛
       StorageUnavailable（文案只含路径与约束，不回显清单正文——脱敏）；
       由 municipal_runtime 在开根同一检查点消费（WP2-B4 设计 §2.3）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP2-B4 设计 §2.3——镜像测试 server/tests/wp2/test_event_migration.py
# ::test_event_policy_fail_closed）：
# 【单源】保留旧两写面键（write_admission_slots／write_wait_seconds）与
#   schema_version=1 清单格式；W2 增事件域十一键（event_hot_days、
#   event_hot_seq、event_batch_rows、event_idle_poll_seconds、
#   event_stream_slots、event_live_slots、event_send_timeout_seconds、
#   event_replay_hold_seconds、event_shutdown_seconds、event_segment_rows、
#   event_read_block_bytes）。初值只存于受信清单
#   data/assumptions/municipal-storage.toml——本模块零默认值，缺项即拒，
#   不取隐式宽松值（普通代码不写这些数字，§2.3 数值纪律）。
# 【四向核对】键集恰等（同名重复/未知键/缺键皆拒）；值域（计数键=正整数、
#   秒键=正有限实数；bool 冒整数、非有限、非正、类型不符皆拒）；单位
#   （unit 与键面登记单位逐字相等）；字段集（每条恰六字段——缺字段=
#   清单残缺拒）。除 D5（热区并集保留线）外初值均为待审运行初值，来源
#   注明本设计与 B10 复测项；调整任一键须复验相应行为边界。
# 【不可变】返回 frozen dataclass；同根只在开根检查点加载一次；测试缩窗
#   走隔离根的显式清单，不给生产加开关（设计 §2.3）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Final, NoReturn

from waterprint_server.services.municipal_runtime import StorageUnavailable

__all__ = ["StoragePolicy", "load_storage_policy"]

_ASSUMPTIONS_SUBDIR: Final[str] = "assumptions"
_ASSUMPTIONS_FILE: Final[str] = "municipal-storage.toml"
_ASSUMPTIONS_SCHEMA: Final[int] = 1  # 清单 schema 版本（代号；装载器只认现值）
_ENTRY_FIELDS: Final[frozenset[str]] = frozenset(
    {"key", "default", "unit", "source", "note", "tuning_impact"}
)


@dataclass(frozen=True)
class StoragePolicy:
    """存储运行策略（单次加载；数值域与出处＝受信清单逐条六字段）。"""

    write_admission_slots: int
    write_wait_seconds: float
    event_hot_days: int
    event_hot_seq: int
    event_batch_rows: int
    event_idle_poll_seconds: float
    event_stream_slots: int
    event_live_slots: int
    event_send_timeout_seconds: float
    event_replay_hold_seconds: float
    event_shutdown_seconds: float
    event_segment_rows: int
    event_read_block_bytes: int


# 键面登记：写入键对照 docs/norms/municipal-storage.md SQL/CAS，事件键对照
# docs/norms/municipal-events-delivery.md；键序无语义。"count"=正整数；"seconds"=
# 正有限实数。
_SPEC: Final[dict[str, tuple[str, str]]] = {
    "write_admission_slots": ("count", "名额"),
    "write_wait_seconds": ("seconds", "秒"),
    "event_hot_days": ("count", "天"),
    "event_hot_seq": ("count", "条"),
    "event_batch_rows": ("count", "行"),
    "event_idle_poll_seconds": ("seconds", "秒"),
    "event_stream_slots": ("count", "名额"),
    "event_live_slots": ("count", "条"),
    "event_send_timeout_seconds": ("seconds", "秒"),
    "event_replay_hold_seconds": ("seconds", "秒"),
    "event_shutdown_seconds": ("seconds", "秒"),
    "event_segment_rows": ("count", "行"),
    "event_read_block_bytes": ("count", "字节"),
}
_COUNT_KEYS: Final[frozenset[str]] = frozenset(
    key for key, (kind, _) in _SPEC.items() if kind == "count"
)
_SECONDS_KEYS: Final[frozenset[str]] = frozenset(
    key for key, (kind, _) in _SPEC.items() if kind == "seconds"
)


def _reject(path: Path, reason: str) -> NoReturn:
    """统一拒启出口（fail-closed；文案只含路径与约束——脱敏）。"""
    raise StorageUnavailable(f"存储运行假设非法：{path}（{reason}）")


def _validated(key: str, value: object, path: Path) -> int | float:
    """单键值域核对（bool 冒整数/非有限/非正/类型不符皆拒）。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _reject(path, f"{key} 类型不符（须数值）")
    if isinstance(value, float) and not math.isfinite(value):
        _reject(path, f"{key} 非有限")
    if value <= 0:
        _reject(path, f"{key} 非正（须 > 0）")
    if key in _COUNT_KEYS and not isinstance(value, int):
        _reject(path, f"{key} 须整数")
    return value


def load_storage_policy(data_dir: Path) -> StoragePolicy:
    """读受信运行数据路径下的存储假设并四向核对（键/值/单位/字段集）。"""
    path = data_dir / _ASSUMPTIONS_SUBDIR / _ASSUMPTIONS_FILE
    try:
        with path.open("rb") as handle:
            payload = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise StorageUnavailable(f"存储运行假设不可读/不可解析：{path}（{exc}）") from exc
    if payload.get("schema_version") != _ASSUMPTIONS_SCHEMA:
        _reject(path, f"schema_version 不符：{payload.get('schema_version')!r}")
    if set(payload) != {"schema_version", "assumption"}:
        _reject(path, f"顶层键集须恰 {{schema_version, assumption}}：{sorted(payload)}")
    entries = payload["assumption"]
    if not isinstance(entries, list) or not entries:
        _reject(path, "assumption 缺记录或空清单")
    values: dict[str, int | float] = {}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or set(entry) != _ENTRY_FIELDS:
            _reject(path, f"[[assumption]][{index}] 字段集须恰六字段")
        key = entry["key"]
        if not isinstance(key, str) or key not in _SPEC or key in values:
            _reject(path, f"[[assumption]][{index}] 键未知/重复/非字符串")
        unit = entry["unit"]
        if not isinstance(unit, str) or unit != _SPEC[key][1]:
            _reject(path, f"{key} 单位不符（须 {_SPEC[key][1]}）")
        values[key] = _validated(key, entry["default"], path)
    missing = sorted(set(_SPEC) - set(values))
    if missing:
        _reject(path, f"缺键：{'、'.join(missing)}")
    return StoragePolicy(
        write_admission_slots=int(values["write_admission_slots"]),
        write_wait_seconds=float(values["write_wait_seconds"]),
        event_hot_days=int(values["event_hot_days"]),
        event_hot_seq=int(values["event_hot_seq"]),
        event_batch_rows=int(values["event_batch_rows"]),
        event_idle_poll_seconds=float(values["event_idle_poll_seconds"]),
        event_stream_slots=int(values["event_stream_slots"]),
        event_live_slots=int(values["event_live_slots"]),
        event_send_timeout_seconds=float(values["event_send_timeout_seconds"]),
        event_replay_hold_seconds=float(values["event_replay_hold_seconds"]),
        event_shutdown_seconds=float(values["event_shutdown_seconds"]),
        event_segment_rows=int(values["event_segment_rows"]),
        event_read_block_bytes=int(values["event_read_block_bytes"]),
    )
