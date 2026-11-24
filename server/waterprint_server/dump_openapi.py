"""OpenAPI 契约导出入口：反射面 ∪ 声明清单 → api-contracts/openapi.json。

输入:  无（模块级 app 经 create_app(get_settings()) 装配；合并函数延迟 import）
输出:  api-contracts/openapi.json（sort_keys+indent 确定性 JSON——只由
       本模块生成入库，禁手改；双跑 diff 稳定=生成物确定性探针）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（SERVER D5，Ruling ②：M2 收口=后端 API 完整+OpenAPI 导出就绪）
#
# 【公开接口】
#   python -m waterprint_server.dump_openapi [--out <path>]
#       默认输出 <仓库根>/api-contracts/openapi.json
#   dump(schema) -> str：确定性序列化（sort_keys+indent=2+ensure_ascii
#       False——与 core 确定性序列化纪律同款）
#
# 【行为规格】
#   R1 生成物只经本模块入库（README 规则：禁手改——orval 生成物的
#      单一事实源）；CI server job 常驻「重生成与入库件逐字节比对」
#      零漂移步（.github/workflows/ci.yml——S4b 勘正旧注记「不启用」）。
#   R2 确定性：同 app 双跑字节相同（dump 双跑 diff 探针实录）。
#   R3 【WP1-b1 S4b 2026-11-24；api-contract AC-3/AC-5】单一文档＝生产
#      app 反射面 ∪ 声明清单（services.openapi_schema.merge_openapi：
#      路径／operationId／组件三断言后并集，info.version 取契约常量
#      2.0.0）；运行期 /openapi.json 仍为纯反射面——合并落点在 dump
#      侧，不以 app.openapi 实例覆盖。摘要行报合并操作数／路径数及其
#      「反射＋清单」分解。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "api-contracts" / "openapi.json"


def dump(schema: dict[str, Any]) -> str:
    """确定性序列化（键排序+两空格缩进+UTF-8 保真+尾换行）。"""
    return json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    """导出入口（stdout 摘要；退出码 0=成功 2=写失败）。"""
    arguments = list(sys.argv[1:] if argv is None else argv)
    out = Path(arguments[arguments.index("--out") + 1]) if "--out" in arguments else DEFAULT_OUT
    from waterprint_server.main import app  # noqa: PLC0415  # 延迟装配（本模块导入零副作用）
    from waterprint_server.services.openapi_catalog_common import (  # noqa: PLC0415  # 同上
        EXPECTED_DECLARED_OPERATIONS,
    )
    from waterprint_server.services.openapi_schema import merge_openapi  # noqa: PLC0415  # 同上

    reflected = app.openapi()
    merged = merge_openapi(reflected)
    text = dump(merged)
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8", newline="\n")
    except OSError as exc:
        print(f"[FAIL] OpenAPI 导出写失败：{exc}")
        return 2
    reflected_operations = sum(len(methods) for methods in reflected["paths"].values())
    operations = sum(len(methods) for methods in merged["paths"].values())
    print(
        f"[OK] OpenAPI 导出：{out}（合并 {operations} 操作／{len(merged['paths'])} 路径"
        f"＝反射 {reflected_operations}＋清单 {EXPECTED_DECLARED_OPERATIONS} 操作）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
