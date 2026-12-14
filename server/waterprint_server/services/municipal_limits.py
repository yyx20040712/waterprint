"""municipal 存储声明数值：正文、分页游标与事件序号上限（§4.3 在册声明面）。

输入:  无（模块级声明常量；纯声明件——零逻辑、零 I/O、零运行期状态）
输出:  MUNICIPAL_READ_LIMIT_BYTES 供读流与文件分块；MUNICIPAL_CURSOR_MAX_CHARS
       供 municipal_keyset 限制签名分页游标；MUNICIPAL_EVENT_CURSOR_MAX_DIGITS
       供 municipal_queries 限制传入整数转换的事件序号有效位数。
"""

# ══════════════════════════════════════════════════════════════════
# 真源链（b3 整改 m4 迁址 2026-12-13，主控裁决＝release 在册件字节零变：
# openapi_catalog_common.py 已还原 3bffb56 字节，两声明数值不经制品链迁
# 至本新件）：docs/architecture.md §4.3「单位制与数值」——municipal 存储
# 声明数值在册于其精确声明文件表引言行（原地改指本件）；数值调整须随该
# 登记面同步复核。允许集依据＝§4.3 声明文件（本件在册后其内字面量为
# 登记声明值，不受 [0,1,2,10] 普通代码限制）。
# ══════════════════════════════════════════════════════════════════

from typing import Final

__all__ = [
    "MUNICIPAL_CURSOR_MAX_CHARS", "MUNICIPAL_EVENT_CURSOR_MAX_DIGITS", "MUNICIPAL_READ_LIMIT_BYTES",
]

#: municipal 原始线正文读流累计上限（＝settings.max_upload_mb 缺省 10 的 MiB
#: 口径；实际读取累计核对，非先验缓冲承诺——消费面 municipal_wire）
MUNICIPAL_READ_LIMIT_BYTES: Final[int] = 10 * 2**20
#: municipal 游标负载有界解码上限（负载＋MAC 的远上限——防长串资源耗尽；
#: 消费面 municipal_keyset）
MUNICIPAL_CURSOR_MAX_CHARS: Final[int] = 2**2 * 10**3
#: event_clock.high 为 SQLite 有符号 64 位整数。先去前导零，超出十进制位数
#: 必然越界；其余值仍对本次读事务水位判定（municipal-events-stream §PROTOCOL-S）。
MUNICIPAL_EVENT_CURSOR_MAX_DIGITS: Final[int] = 19
