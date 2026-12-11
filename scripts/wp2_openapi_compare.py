"""municipal 路由 parity 的 L3 组件闭包比较助手（仅供测试消费——产品模块禁 import）。

输入:  OpenAPI operation 对象与两侧完整文档（反射面/入库面）；期望值不入本件——
       逐 operation 字段值读唯一入库 api-contracts/openapi.json，判定关系登记于
       docs/norms/municipal-assembly.md PAR 摘录（比较器实现，非期望来源）
输出:  security_scheme_names（operation security 方案名集）、schema_ref_closure
       （自种子递归展开 components.schemas 的（闭包集, 断链集））、
       l3_operation_findings（单操作 L3 诊断：断链/闭包恰等/同名组件与安全方案
       同形）、fallback_provider_fixture（B2 工厂探针夹具：合法提供方＋frontend
       fallback＋运行清单——输入侧构造，断言留在 parity 测试件）
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter

from waterprint_server.services.openapi_normalize import (
    normalize_components,
    referenced_schema_names,
)

__all__ = [
    "fallback_provider_fixture",
    "l3_operation_findings",
    "schema_ref_closure",
    "security_scheme_names",
]

_SCHEMA_REF_PREFIX = "#/components/schemas/"


def security_scheme_names(operation: dict[str, Any]) -> set[str]:
    """operation.security 引用的安全方案名集（空 security=空集）。

    同一 Security Requirement Object 的全部方案键均计入（AND 语义），
    不取首键丢弃其余（审核整改复验 minor）。
    """
    return {name for requirement in operation.get("security", []) if requirement for name in requirement}


def schema_ref_closure(document: dict[str, Any], seeds: set[str]) -> tuple[set[str], set[str]]:
    """自种子组件名递归展开 components.schemas 内 $ref 闭包；返回（闭包集, 断链集）。

    遍历中查断链：闭包内任一名字在 components.schemas 无定义即入断链集
    （审核 B1：组件引用名取引用路径末段——本契约组件名不含斜杠）。断链名
    保留在闭包集内（断链诊断与闭包恰等比较分别承载，互不遮蔽）。
    """
    schemas = document.get("components", {}).get("schemas", {})
    closure: set[str] = set(seeds)
    while True:
        grown = closure | {
            name
            for known in closure
            if known in schemas
            for name in referenced_schema_names(schemas[known])
        }
        if grown == closure:
            break
        closure = grown
    return closure, {name for name in closure if name not in schemas}


def l3_operation_findings(
    operation_id: str, document: dict[str, Any], stored: dict[str, Any], method: str, path: str
) -> tuple[list[str], set[str], set[str]]:
    """单操作 L3 段：断链/可达闭包恰等/同名组件与安全方案同形。

    返回 (findings, 闭包名并集, 可达安全方案并集)；两侧（反射/入库）各自
    自 operation 直接 $ref 出发递归闭包，比较名称集合与交并同名同形。
    """
    findings: list[str] = []
    actual = document["paths"][path][method.lower()]
    want = stored["paths"][path][method.lower()]
    actual_schemes = security_scheme_names(actual)
    want_schemes = security_scheme_names(want)
    sides = (("反射", document, referenced_schema_names(actual), actual_schemes),
             ("入库", stored, referenced_schema_names(want), want_schemes))
    closures: dict[str, set[str]] = {}
    for label, side, direct, schemes in sides:
        registered = side.get("components", {}).get("securitySchemes", {})
        closure, broken = schema_ref_closure(side, direct)
        closures[label] = closure
        findings.extend(
            f"L3 断链（{label}侧组件缺失）：{operation_id} → {name}" for name in sorted(broken))
        findings.extend(f"L3 断链（{label}侧安全方案缺失）：{operation_id} → {name}"
                        for name in sorted(schemes) if name not in registered)
    if closures["反射"] != closures["入库"]:
        findings.append(f"L3 可达组件闭包不等：{operation_id} 实际 {sorted(closures['反射'])}"
                        f" ≠ 声明 {sorted(closures['入库'])}")
    mine = normalize_components(document.get("components", {}))
    theirs = normalize_components(stored.get("components", {}))
    for name in sorted(closures["反射"] & closures["入库"]):
        if mine.get("schemas", {}).get(name) != theirs.get("schemas", {}).get(name):
            findings.append(f"L3 同名组件不同形：{operation_id} → {name}")
    for name in sorted(actual_schemes & want_schemes):
        if mine.get("securitySchemes", {}).get(name) != theirs.get("securitySchemes", {}).get(name):
            findings.append(f"L3 同名安全方案不同形：{operation_id} → {name}")
    return findings, closures["反射"] | closures["入库"], actual_schemes | want_schemes


def fallback_provider_fixture(layout: Path, anchor: str) -> tuple[APIRouter, Path]:
    """B2 工厂探针夹具（审核探针形态输入侧）：合法 getApiMeta 提供方＋frontend fallback。

    构造业务 APIRouter（显式 operationId=getApiMeta 的 APIRoute＋低优先级
    frontend fallback 路由）与合法运行清单（getApiMeta→仓根相对 S nodeid 证据）；
    断言（工厂必须抛 MunicipalAssemblyError、不返回 app）留在 parity 测试件。
    """
    static_dir = layout / "ui"
    static_dir.mkdir(parents=True, exist_ok=True)
    (static_dir / "index.html").write_text("<html></html>", encoding="utf-8")
    inventory = layout / "implemented.toml"
    inventory.write_text(
        f'schema_version = 1\n\n[implemented]\ngetApiMeta = "{anchor}"\n', encoding="utf-8"
    )

    def _meta_probe() -> None:
        """探针端点（装配核对只看路由对象，不执行）。"""

    router = APIRouter()
    router.add_api_route("/api/v2/meta", _meta_probe, operation_id="getApiMeta", methods=["GET"])
    router.frontend("/ui", directory=str(static_dir))
    return router, inventory
