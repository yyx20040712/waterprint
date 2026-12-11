"""municipal 隔离生产装配工厂：运行清单驱动挂载、D/I/C/A 四向装配核对与安全启动入口。

输入:  Settings（边界处取字段数据、用同一模型重验）；运行清单
       api-contracts/municipal-implemented.toml（schema_version=1＋显式
       [implemented] 表）；契约目录 api-contracts/openapi.json 的 /api/v2
       段；静态业务 APIRouter 提供方元组（本波=空元组）
输出:  create_app(settings) -> FastAPI（openapi/docs/redoc 响出面关闭，
       四向核对通过才返回）；MunicipalAssemblyError（装配阻断领域异常）；
       main()（正式启动入口：uvicorn 监听重验通过的同一份 host/port）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（B2 W2/W4 2026-12-11；设计＝P/wp2/b3-design/design.md §4/§5）
#
# 【公开接口】
#   create_app(settings: Settings) -> FastAPI   生产装配工厂（可测试）
#   main() -> None                              正式启动入口
#                                               （python -m waterprint_server.municipal）
#   MunicipalAssemblyError                      装配阻断领域异常
#
# 【行为规格】（设计 §4.1 表：D/I/C/A 是一份规范、一份实现状态、一套
#   真实对象——不是两份 API；三向不相等任一即拒，不静默）
#   R1 旧面隔离：不 import/调用 legacy create_app、merge_openapi、
#      build_declared_section；HTTP 不发布第二份规范——
#      FastAPI(openapi_url=None, docs_url=None, redoc_url=None)，内存
#      app.openapi() 仍是其自身真实反射；version/openapi_version 读
#      services.openapi_catalog_common 两版本常量（装配处属性设定，
#      main.py WP1-b1 先例）。无模块级 app；main() 为唯一启动入口。
#   R2 运行清单：每次新建工厂在装配前读一次 api-contracts/
#      municipal-implemented.toml——路径=本模块解析位置定位的仓库
#      api-contracts/（不依赖 CWD/环境任意路径）；顶层键集恰
#      {schema_version, implemented}、版本恰为 1、[implemented] 须显式
#      存在（文件缺省的空表不成立）；值=至少一个仓根相对 S nodeid
#      字符串（只作数据，不导入或运行测试）。缺文件/坏 TOML（含重复
#      键）/未知版本/未知字段/无效证据定位/未知或 legacy ID 均阻断。
#   R3 四向核对：D=入库 openapi.json 的 /api/v2 段 ID→(method,path) 只读
#      索引（拒重复/歧义/空段）；I=清单键集，要求 I⊆IDs(D)；C=静态
#      业务 APIRouter 提供方的显式 operationId 索引（提供方不写第二张
#      ID 表；无显式 ID=未登、跨提供方重复=拒），要求 IDs(C)==I 双向
#      （不遍历后仅保留 id∈I 掩盖漏登）；挂载=按清单序逐 ID 找提供方，
#      每个合格 router 完整 include 恰一次（不按 ID 重复 include 同一
#      对象）；A=成品 app 有效路由（iter_route_contexts 展开 include
#      有效前缀）先查重再成集合，恰等于 D[I] 投影——多/少/换方法/
#      换路径/隐藏(include_in_schema=False)/缺显式 operationId/非
#      APIRoute 面均拒。I 为空也执行全部核对（空集不跳过）。锁版框架低
#      优先级 fallback 面（_iter_low_priority_routes，含嵌套 include）接口
#      缺失或非空均拒——框架升级接口变更即失败复核（设计 §4.3）。
#   R4 Settings 边界重验（设计 §5 折入条款）：传入对象只当数据——取
#      字段值用同一 Settings 模型重新验证，只使用重验通过的配置值；
#      model_construct/model_copy(update=…) 造出的类型正确但字段非法
#      对象在装配前拒绝（ValidationError 转领域异常：只报字段名，
#      不回显输入值）。
#   R5 本波边界：不挂任何业务路由/501/health/握手；B2 业务挂载为零
#      ——空而合法的清单正常构建，不使 40 条声明自动变为路由。
#   R6 启动入口（W4，设计 §5）：main() 只经 get_settings() 得到一次配置；
#      create_app 四向核对全过才 uvicorn.run(app, host=重验值, port=重验值)
#      ——同一份已验证 host/port 传监听层，无独立 --host/UVICORN_* 绑定
#      覆盖通道，不支持 "module:app" 字符串形态（不触发二次装配）；非法
#      配置/清单在任何监听/目录/worker 副作用之前以配置或装配错误非零
#      退出，stderr 单行脱敏提示（不输出 ValidationError 原文、整个
#      settings、凭据、traceback 中的输入值）；正常启动不建 DB、不复制
#      旧数据、不启进程池；默认 127.0.0.1:8000（Settings 缺省）。
#
# 【测试要求】空清单 I/C/A 三份空集实测；临时坏清单（缺件/坏版本/
#   清单含 legacy ID/未知字段）逐例必红；非法 Settings 两形态必拒；
#   未登路由注入必被 A 核对拒。镜像=server/tests/wp2/
#   test_municipal_entry.py（W4 已建；S 通道＝净化独立子进程真启动）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path
from typing import Final, NoReturn

import uvicorn
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute, iter_route_contexts
from pydantic import ValidationError

from waterprint_server.services.openapi_catalog_common import (
    API_VERSION,
    OPENAPI_VERSION,
    V2_PATH_PREFIX,
)
from waterprint_server.settings import Settings, get_settings

__all__ = ["MunicipalAssemblyError", "create_app"]

# 运行布局定位（设计 §4.1：路径由本模块解析位置定位——本件上溯两级=仓库根，
# 不依赖 CWD；将来安装/镜像布局变化须在其正允许清单内带入同一文件并验证）。
_API_CONTRACTS_DIR: Final[Path] = Path(__file__).resolve().parents[2] / "api-contracts"
_INVENTORY_PATH: Final[Path] = _API_CONTRACTS_DIR / "municipal-implemented.toml"
_CONTRACT_PATH: Final[Path] = _API_CONTRACTS_DIR / "openapi.json"
_INVENTORY_SCHEMA_VERSION: Final[int] = 1
_INVENTORY_TOP_KEYS: Final[frozenset[str]] = frozenset({"schema_version", "implemented"})
# OpenAPI Path Item 的 HTTP 方法键全集（非方法键 summary/parameters/$ref 等跳过）。
_HTTP_METHOD_KEYS: Final[frozenset[str]] = frozenset(
    {"delete", "get", "head", "options", "patch", "post", "put", "trace"}
)
# 静态业务提供方（设计 §4.1：工厂只列静态 import 的真正业务 APIRouter——
# B2 无业务 router；首个业务 router 在其实现批随清单行同批加入此元组）。
_BUSINESS_PROVIDERS: Final[tuple[APIRouter, ...]] = ()


class MunicipalAssemblyError(RuntimeError):
    """municipal 装配阻断（清单/契约目录/提供方/挂载核对/配置重验任一不过）。"""


def _validation_field_names(exc: ValidationError) -> str:
    """ValidationError 脱敏投影：只取字段名（loc 首段），不回显输入值。"""
    return "、".join(
        sorted({str(error["loc"][0]) if error["loc"] else "(model)" for error in exc.errors()})
    )


def _revalidated_settings(settings: Settings) -> Settings:
    """R4 边界重验：字段数据经同一 Settings 模型再校验（非法对象装配前拒）。"""
    try:
        return Settings(**settings.model_dump())
    except ValidationError as exc:
        raise MunicipalAssemblyError(
            f"Settings 边界重验未通过（字段：{_validation_field_names(exc)}）"
            "——非法配置在装配前拒绝（同模型字段重验；绑定红线见 docs/architecture.md §4.1）"
        ) from exc


def _contract_operation_index() -> dict[str, tuple[str, str]]:
    """R3-D：入库契约 /api/v2 段 ID→(method,path) 只读索引（重复/歧义/空段拒）。"""
    try:
        document: dict[str, object] = json.loads(_CONTRACT_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MunicipalAssemblyError(
            f"契约目录不可读或不可解析：{_CONTRACT_PATH.name}（装配阻断，不静默）"
        ) from exc
    paths = document.get("paths")
    if not isinstance(paths, dict):
        raise MunicipalAssemblyError("契约目录缺 paths 表（装配阻断）")
    index: dict[str, tuple[str, str]] = {}
    for path, item in paths.items():
        if not isinstance(path, str) or not path.startswith(V2_PATH_PREFIX):
            continue
        if not isinstance(item, dict):
            raise MunicipalAssemblyError(f"契约目录 path item 非法：{path}")
        for method, operation in item.items():
            if method not in _HTTP_METHOD_KEYS:
                continue
            operation_id = operation.get("operationId") if isinstance(operation, dict) else None
            if not isinstance(operation_id, str) or not operation_id:
                raise MunicipalAssemblyError(
                    f"契约目录 {method.upper()} {path} 缺显式 operationId（装配阻断）"
                )
            if operation_id in index:
                raise MunicipalAssemblyError(
                    f"契约目录 operationId 重复/歧义：{operation_id}"
                    f"（{index[operation_id]} 与 {(method.upper(), path)}）"
                )
            index[operation_id] = (method.upper(), path)
    if not index:
        raise MunicipalAssemblyError("契约目录 /api/v2 段为空——无有效契约证据（装配阻断）")
    return index


def _load_runtime_inventory() -> tuple[str, ...]:
    """R2：装配前读一次运行清单（显式 [implemented] 表；坏形态阻断装配）。"""
    try:
        data: dict[str, object] = tomllib.loads(_INVENTORY_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise MunicipalAssemblyError(
            f"运行清单不可读或不可解析（TOML 重复键亦拒）：{_INVENTORY_PATH.name}（装配阻断）"
        ) from exc
    if set(data) != set(_INVENTORY_TOP_KEYS):
        raise MunicipalAssemblyError(
            f"运行清单顶层键集须恰 {sorted(_INVENTORY_TOP_KEYS)}"
            f"（未知字段/缺表即拒）：{sorted(data)}"
        )
    if data["schema_version"] != _INVENTORY_SCHEMA_VERSION:
        raise MunicipalAssemblyError(
            f"运行清单 schema_version 未知（须恰 {_INVENTORY_SCHEMA_VERSION}，装配阻断）"
        )
    implemented = data["implemented"]
    if not isinstance(implemented, dict):
        raise MunicipalAssemblyError("运行清单 [implemented] 须为显式存在的表（装配阻断）")
    for operation_id, evidence in implemented.items():
        _require_evidence_anchor(str(operation_id), evidence)
    return tuple(str(key) for key in implemented)


def _require_evidence_anchor(operation_id: str, evidence: object) -> None:
    """清单值形态守卫：至少一个仓根相对 S nodeid 字符串（只作数据不执行）。"""
    anchors = [evidence] if isinstance(evidence, str) else evidence
    if not isinstance(anchors, list) or not anchors:
        raise MunicipalAssemblyError(
            f"运行清单 {operation_id} 缺有效证据定位（值=至少一个仓根相对 S nodeid 字符串）"
        )
    invalid = [
        anchor
        for anchor in anchors
        if not isinstance(anchor, str)
        or not anchor
        or anchor.strip() != anchor
        or "::" not in anchor
        or anchor.startswith("/")
    ]
    if invalid:
        raise MunicipalAssemblyError(
            f"运行清单 {operation_id} 证据定位无效（须仓根相对、含 :: 的非空 nodeid 字符串）"
        )


def _provider_operation_index() -> dict[str, APIRouter]:
    """R3-C：静态业务提供方的显式 operationId 索引（无 ID=未登；重复=拒）。"""
    index: dict[str, APIRouter] = {}
    for router in _BUSINESS_PROVIDERS:
        for route in router.routes:
            if not isinstance(route, APIRoute):
                raise MunicipalAssemblyError(
                    f"业务提供方含非 APIRoute 路由对象：{type(route).__name__}"
                )
            if not route.operation_id:
                raise MunicipalAssemblyError(
                    f"业务提供方路由缺显式 operationId（未登）：{route.path}"
                )
            if route.operation_id in index:
                raise MunicipalAssemblyError(f"业务提供方 operationId 重复：{route.operation_id}")
            index[route.operation_id] = router
    return index


def _verify_effective_mounts(
    app: FastAPI, contract_index: dict[str, tuple[str, str]], inventory_ids: tuple[str, ...]
) -> None:
    """R3-A：成品 app 有效路由先查重再成集合，恰等于 D[I] 投影（空集也核对）。"""
    expected = {
        (contract_index[operation_id][0], contract_index[operation_id][1], operation_id)
        for operation_id in inventory_ids
    }
    mounted: list[tuple[str, str, str]] = []
    for context in iter_route_contexts(app.routes):
        route = context.route
        if not isinstance(route, APIRoute):
            raise MunicipalAssemblyError(
                f"成品路由含非业务面（非 APIRoute）：{type(route).__name__}"
            )
        # include 后有效前缀只在路由上下文上（route 自身仍是无前缀声明路径）。
        path_format = context.path_format
        if not isinstance(path_format, str) or not path_format:
            raise MunicipalAssemblyError("成品路由缺有效路径形态（装配阻断）")
        if not route.include_in_schema:
            raise MunicipalAssemblyError(f"成品路由含隐藏路由：{path_format}（装配阻断）")
        if not route.operation_id:
            raise MunicipalAssemblyError(
                f"成品业务路由缺显式 operationId（未登）：{path_format}"
            )
        if not route.methods:
            raise MunicipalAssemblyError(f"成品业务路由无有效方法集：{path_format}")
        for method in route.methods:
            mounted.append((method, path_format, route.operation_id))
    if len(set(mounted)) != len(mounted):
        raise MunicipalAssemblyError("成品路由重复挂载（同 method/path/ID 多次出现，装配阻断）")
    extra = sorted(set(mounted) - expected)
    absent = sorted(expected - set(mounted))
    if extra or absent:
        raise MunicipalAssemblyError(
            f"成品挂载与契约目录投影不等（多挂 {extra or '无'}；缺挂 {absent or '无'}）"
        )
    # 低优先级 fallback 面（含嵌套 include）fail-closed：接口缺失或面非空均拒
    # （设计 §4.3「框架升级接口变更即失败复核」——业务提供方携带 fallback 时
    # 不得返回带额外 HTTP 面的 app；审核 B2 探针形态）。
    enumerator = getattr(app.router, "_iter_low_priority_routes", None)
    if enumerator is None:
        raise MunicipalAssemblyError(
            "锁版框架低优先级路由接口缺失（_iter_low_priority_routes）——须复核装配门封装"
        )
    surfaces = list(enumerator())
    if surfaces:
        raise MunicipalAssemblyError(
            f"成品 app 低优先级 fallback 面非空（{len(surfaces)} 项，含嵌套 include）——装配阻断"
        )


def create_app(settings: Settings) -> FastAPI:
    """生产装配工厂：配置重验→清单装载→四向核对→按清单挂载→成品核对。"""
    _revalidated_settings(settings)
    contract_index = _contract_operation_index()
    inventory_ids = _load_runtime_inventory()
    unknown = sorted({op_id for op_id in inventory_ids if op_id not in contract_index})
    if unknown:
        raise MunicipalAssemblyError(
            f"运行清单含未知或 legacy ID（不在入库 /api/v2 契约目录）：{'、'.join(unknown)}"
        )
    providers = _provider_operation_index()
    extra = sorted(set(providers) - set(inventory_ids))
    missing = sorted(set(inventory_ids) - set(providers))
    if extra or missing:
        raise MunicipalAssemblyError(
            f"提供方与清单双向不等（多实现 {'、'.join(extra) or '无'}；"
            f"漏实现 {'、'.join(missing) or '无'}）"
        )
    app = FastAPI(
        title="WaterPrint municipal 服务层",
        version=API_VERSION,
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
    )
    # WP1-b1 先例：openapi_version 无构造参数，装配处属性设定（早于任何
    # app.openapi() 调用）——版本真源=openapi_catalog_common.OPENAPI_VERSION。
    app.openapi_version = OPENAPI_VERSION
    included: list[APIRouter] = []
    for operation_id in inventory_ids:
        router = providers[operation_id]
        if router not in included:
            app.include_router(router)
            included.append(router)
    _verify_effective_mounts(app, contract_index, inventory_ids)
    return app


def _reject_startup(reason: str) -> NoReturn:
    """脱敏拒绝出口：stderr 单行可操作提示＋CLI 非零退出（不回显输入值）。

    SystemExit 独立于异常链传播——不打印 traceback，输入值不进任何流
    （设计 §5 脱敏失败路径；配置拒绝与装配拒绝共用同一出口形态）。
    """
    print(f"municipal 启动拒绝：{reason}", file=sys.stderr)
    raise SystemExit(1)


def main() -> None:
    """正式启动入口（R6）：一次配置→装配四向核对→uvicorn 监听重验 host/port。

    配置与监听同源：uvicorn 收到的 host/port 就是 create_app 边界重验通过
    的同一份 Settings 值；非法配置/清单在监听副作用之前经 _reject_startup
    非零退出（stderr 脱敏），装配拒绝文案由 MunicipalAssemblyError 携带
    （只含字段名/ID/路径，不含凭据）。无目录/进程池副作用。
    """
    try:
        settings = get_settings()
    except ValidationError as exc:
        _reject_startup(
            f"配置非法（字段：{_validation_field_names(exc)}）——非法配置在任何"
            "监听副作用前终止；修正 WATERPRINT_* 配置后重试（输入值不回显；"
            "绑定红线见 docs/architecture.md §4.1）"
        )
    try:
        app = create_app(settings)
    except MunicipalAssemblyError as exc:
        _reject_startup(str(exc))
    uvicorn.run(app, host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
