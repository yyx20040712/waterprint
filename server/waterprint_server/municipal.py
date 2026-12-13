"""municipal 隔离生产装配工厂：Settings 边界重验、运行清单驱动挂载与正式启动入口。

输入:  Settings（边界处取字段数据、用同一模型重验）；运行清单
       api-contracts/municipal-implemented.toml（schema_version=1＋显式
       [implemented] 表——现登记 16 操作全量在役）；契约目录
       api-contracts/openapi.json；静态业务 APIRouter 提供方元组
       （project_router＋version_router，覆盖 16 操作）
输出:  create_app(settings) -> FastAPI（四向核对通过才返回）；
       MunicipalAssemblyError（再导出，装配阻断领域异常）；main()（正式
       启动入口：uvicorn 监听重验通过的同一份 host/port）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（B2 W2/W4 2026-12-11；WP2-B3 W0 拆件：D/I/C/A 解析与核对原语
# 迁 municipal_assembly.py，本件保留工厂编排与启动边界——设计＝WP2-B3
# 设计 §2.2）
#
# 【公开接口】
#   create_app(settings: Settings) -> FastAPI   生产装配工厂（可测试）
#   main() -> None                              正式启动入口
#                                               （python -m waterprint_server.municipal）
#   MunicipalAssemblyError                      装配阻断领域异常（自拆件再导出）
#
# 【行为规格】（D/I/C/A 是一份规范、一份实现状态、一套真实对象——不是
#   两份 API；双向不等任一即拒，不静默）
#   R1 旧面隔离：不 import/调用 legacy create_app、merge_openapi、
#      build_declared_section；HTTP 不发布第二份规范——
#      FastAPI(openapi_url=None, docs_url=None, redoc_url=None)，内存
#      app.openapi() 仍是其自身真实反射；version/openapi_version 读
#      services.openapi_catalog_common 两版本常量（装配处属性设定，
#      main.py WP1-b1 先例）。无模块级 app；main() 为唯一启动入口。
#   R2 运行清单：每次新建工厂在装配前读一次 api-contracts/
#      municipal-implemented.toml（解析与形态守卫在 municipal_assembly.
#      inventory_ids）；路径=本模块解析位置定位的仓库 api-contracts/
#      （不依赖 CWD/环境任意路径）。缺文件/坏 TOML/未知版本/无效证据
#      定位/未知或 legacy ID 均阻断。
#   R3 四向核对编排：D=contract_index(_CONTRACT_PATH)、I=inventory_ids(
#      _INVENTORY_PATH)、C=provider_index(_BUSINESS_PROVIDERS)——要求
#      I⊆IDs(D) 且 IDs(C)==I 双向（不遍历后仅保留 id∈I 掩盖漏登）；挂载=
#      按清单序逐 ID 找提供方，每个合格 router 完整 include 恰一次（不按
#      ID 重复 include 同一对象）；A=verify_mounts(app, D, I)（成品恰等于
#      D[I] 投影）。I 为空也执行全部核对（空集不跳过）。
#   R4 Settings 边界重验（WP2-B3 设计 §2.2 沿承）：传入对象只当数据——
#      取字段值用同一 Settings 模型重新验证，保留重验返回值 validated
#      （B2 起丢弃结果的缺口收口；W1 起运行时资源只消费 validated 的
#      municipal 存储路径字段，不再读原对象/get_settings/环境）；
#      model_construct/model_copy(update=…) 造出的类型正确但字段非法
#      对象在装配前拒绝（ValidationError 转领域异常：只报字段名，
#      不回显输入值）。
#   R5 挂载边界：挂载面完全由运行清单驱动——现清单 16 操作全量在役
#      （提供方=project_router＋version_router 两静态 router）；不挂
#      501/health/握手，不使 40 条声明中未登记操作自动变为路由；空而
#      合法的清单仍正常构建（受控空清单实例＝parity/装配测试构造面）。
#   R6 启动入口：main() 只经 get_settings() 得到一次配置；create_app
#      四向核对全过才 uvicorn.run(app, host=重验值, port=重验值)
#      ——同一份已验证 host/port 传监听层，无独立 --host/UVICORN_* 绑定
#      覆盖通道，不支持 "module:app" 字符串形态（不触发二次装配）；非法
#      配置/清单在任何监听/目录/worker 副作用之前以配置或装配错误非零
#      退出，stderr 单行脱敏提示（不输出 ValidationError 原文、整个
#      settings、凭据、traceback 中的输入值）；W1 起 lifespan 在服务就绪
#      前开根/迁移（失败不提供服务——设计 §7 W1），不复制旧数据、不启
#      进程池；默认 127.0.0.1:8000（Settings 缺省）。
#
# 【测试要求】空清单 I/C/A 三份空集实测；临时坏清单（缺件/坏版本/
#   清单含 legacy ID/未知字段）逐例必红；非法 Settings 两形态必拒；
#   未登路由注入必被 A 核对拒。镜像=server/tests/wp2/
#   test_municipal_entry.py（已建；S 通道＝净化独立子进程真启动）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys
from pathlib import Path
from typing import Final, NoReturn

import uvicorn
from fastapi import APIRouter, FastAPI
from pydantic import ValidationError

from waterprint_server.municipal_assembly import (
    MunicipalAssemblyError,
    contract_index,
    inventory_ids,
    provider_index,
    verify_mounts,
)
from waterprint_server.routers.municipal_event_routes import event_router
from waterprint_server.routers.municipal_projects import project_router
from waterprint_server.routers.municipal_protocol import install_error_handlers
from waterprint_server.routers.municipal_versions import version_router
from waterprint_server.services.municipal_event_policy import load_storage_policy
from waterprint_server.services.municipal_runtime import MunicipalRuntime, StorageUnavailable
from waterprint_server.services.openapi_catalog_common import (
    API_VERSION,
    OPENAPI_VERSION,
)
from waterprint_server.settings import Settings, get_settings

__all__ = ["MunicipalAssemblyError", "create_app"]

# 运行布局定位（B2 设计 §4.1：路径由本模块解析位置定位——本件上溯两级=仓库根，
# 不依赖 CWD；将来安装/镜像布局变化须在其正允许清单内带入同一文件并验证）。
_API_CONTRACTS_DIR: Final[Path] = Path(__file__).resolve().parents[2] / "api-contracts"
_INVENTORY_PATH: Final[Path] = _API_CONTRACTS_DIR / "municipal-implemented.toml"
_CONTRACT_PATH: Final[Path] = _API_CONTRACTS_DIR / "openapi.json"
# 静态业务提供方（B2 设计 §4.1：工厂只列静态 import 的真正业务 APIRouter——
# B3 期 16 操作全族；WP2-B4 W4 起事件读路由挂 #28 pullEventLog，随清单同批）。
_BUSINESS_PROVIDERS: Final[tuple[APIRouter, ...]] = (project_router, version_router, event_router)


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


def _reject_overlapping_municipal_bases(validated: Settings) -> None:
    """municipal 侧基点重叠检查（WP2-B3 设计 §2.2；不改旧字段值/旧入口规则）。

    两 municipal 基点与 data/projects/exports 三旧基点按同一构造时 CWD 词法
    绝对化比较，相等或互含即 MunicipalAssemblyError（municipal 装配面拒绝；
    旧基点校验/建目录规则零变更）。
    """
    new_bases = (validated.municipal_store_root, validated.municipal_state_dir)
    legacy = tuple(
        raw if raw.is_absolute() else Path.cwd() / raw
        for raw in (validated.data_dir, validated.projects_dir, validated.exports_dir)
    )
    for base in new_bases:
        for old in legacy:
            if base.is_relative_to(old) or old.is_relative_to(base):
                raise MunicipalAssemblyError(
                    f"municipal 存储基点与旧基点重叠（相等或互含）：{base} ⊥ {old}"
                    "——装配拒绝（WP2-B3 设计 §2.2；不改旧字段值）"
                )


def create_app(settings: Settings) -> FastAPI:
    """生产装配工厂：配置重验→清单装载→四向核对→按清单挂载→成品核对。"""
    # R4 边界重验（脱敏拒绝在装配前）；W1 起重验返回值绑定移交运行时资源
    # 生命周期（runtime 只消费 validated 的 municipal 存储路径字段）。
    validated = _revalidated_settings(settings)
    _reject_overlapping_municipal_bases(validated)
    runtime = MunicipalRuntime(validated)  # 构造零磁盘副作用；open 只在 lifespan
    contract = contract_index(_CONTRACT_PATH)
    implemented = inventory_ids(_INVENTORY_PATH)
    unknown = sorted({op_id for op_id in implemented if op_id not in contract})
    if unknown:
        raise MunicipalAssemblyError(
            f"运行清单含未知或 legacy ID（不在入库 /api/v2 契约目录）：{'、'.join(unknown)}"
        )
    providers = provider_index(_BUSINESS_PROVIDERS)
    extra = sorted(set(providers) - set(implemented))
    missing = sorted(set(implemented) - set(providers))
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
        separate_input_output_schemas=False,  # 设计 §2.2：单 schema 面（W2 挂路由后承重）
        lifespan=runtime.lifespan,  # 仅真实启动执行（反射/app.openapi() 零副作用）
    )
    app.state.municipal_runtime = runtime
    install_error_handlers(app)  # W2：统一异常→ErrorEnvelope 翻译（D−I 404/405 不改判）
    # WP1-b1 先例：openapi_version 无构造参数，装配处属性设定（早于任何
    # app.openapi() 调用）——版本真源=openapi_catalog_common.OPENAPI_VERSION。
    app.openapi_version = OPENAPI_VERSION
    included: list[APIRouter] = []
    for operation_id in implemented:
        router = providers[operation_id]
        if router not in included:
            app.include_router(router)
            included.append(router)
    verify_mounts(app, contract, implemented)
    return app


def _reject_startup(reason: str) -> NoReturn:
    """脱敏拒绝出口：stderr 单行可操作提示＋CLI 非零退出（不回显输入值）。

    SystemExit 独立于异常链传播——不打印 traceback，输入值不进任何流
    （B2 设计 §5 脱敏失败路径；配置拒绝与装配拒绝共用同一出口形态）。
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
        # R6 重验绑定：监听层只消费重验通过的同一份 Settings 值（WP2-B3
        # 设计 §2.2——重验返回值不丢弃）。
        validated = _revalidated_settings(settings)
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
    # W3（WP2-B4 设计 §4.1.5/§2.3）：四向核对成功后为停机预算取同一受信面
    # （load_storage_policy 单源装载；uvicorn 接口为整秒——受信清单值为秒，
    # lifespan 侧 _stop_delivery 消费同一键的浮点值做任务收敛预算）。
    try:
        policy = load_storage_policy(validated.data_dir)
    except StorageUnavailable as exc:
        _reject_startup(str(exc))
    uvicorn.run(
        app, host=validated.host, port=validated.port,
        timeout_graceful_shutdown=int(policy.event_shutdown_seconds),
        access_log=False,  # W4（WP2-B4 设计 §5.1）：不记录原始 URI/query/token——脱敏日志面
    )


if __name__ == "__main__":
    main()
