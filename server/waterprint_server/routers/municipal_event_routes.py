"""municipal 事件读路由（W4）：挂 #28 pullEventLog（W5 接 #27 getEventStream）。

输入:  EVENT_OPERATIONS 明确对象（openapi_catalog 事件切片）、request.state.wire
       （municipal_wire 事件输入接缝——解析/鉴权先于处理器）、
       app.state.municipal_runtime（授权服务/存储连接）
输出:  event_router（静态真实 APIRouter——route_metadata 渲染原语，D/I/C/A
       沿用原义；反射面与入库契约全等，由 L 通道 parity 承载）；#28 200 返
       回 L0 EventEnvelopePage（application/json 非 SSE 媒体）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP2-B4 设计 §5/§2.1——镜像测试 L/test_wp2_event_contracts.py 与
# S/test_event_replay.py；期望真源=norms PROTOCOL 生效段）
# 【挂载】本波只挂 #28（EVENT_OPERATIONS 显式 ID——不挂半个 #27、不预留半
#   件；清单变更与可用实现同一逻辑单元）；路由自带完整声明路径（/api/v2
#   前缀在路径内——工厂 include 不传前缀，成品有效路径与入库契约一致）。
# 【判定次序】鉴权（wire Bearer）→事件输入解析（municipal_queries——游标/
#   limit 文法 422 面）→单读事务授权读页（municipal_replay：404 不可见/
#   409 过期/422 越界）→EventEnvelopePage；域异常经 municipal_protocol
#   统一翻译（ErrorEnvelope 五字段 JSON；500/503 存储面走既有 handler）。
# 【组装】ReplayService 按请求构造（无状态读路径——同 ProjectRepository/
#   KeysetPager 每请求实例先例；构造零副作用）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from fastapi import APIRouter, Depends, Request
from waterprint.contracts.event_envelope import EventEnvelopePage

from waterprint_server.routers.municipal_protocol import route_metadata
from waterprint_server.routers.municipal_wire import (
    MunicipalRoute,
    WireInputs,
    municipal_bearer,
)
from waterprint_server.services.municipal_replay import ReplayService
from waterprint_server.services.municipal_runtime import MunicipalRuntime
from waterprint_server.services.openapi_catalog import EVENT_OPERATIONS
from waterprint_server.services.openapi_catalog_common import DeclaredOperation

__all__ = ["event_router"]

_OPS: Final[dict[str, DeclaredOperation]] = {op.operation_id: op for op in EVENT_OPERATIONS}
# W4 生效挂载集（§2.1/§8.1——W5 增 getEventStream；不预挂桩）。
_EVENT_EFFECTIVE: Final[tuple[str, ...]] = ("pullEventLog",)

event_router = APIRouter()


def _route(op: DeclaredOperation, endpoint: Callable[..., object]) -> MunicipalRoute:
    """按声明元数据构造包装路由（参数单报；反射与入库契约全等）。"""
    metadata = route_metadata(op)
    return MunicipalRoute(
        op.path,
        endpoint,
        methods=[op.method],
        operation_id=op.operation_id,
        summary=op.summary,
        tags=[op.tag],
        response_model=op.response_model,
        dependencies=[Depends(municipal_bearer)],
        responses=metadata["responses"],
        openapi_extra={"parameters": metadata["parameters"]},
        declared=op,
    )


async def pull_event_log(request: Request) -> EventEnvelopePage:
    # #28 持久事件拉取回放（单读事务授权读页——§5.2.1；无 docstring——反射
    # description 与入库契约全等，docstring 会被框架拾取为操作描述）。
    wire: WireInputs = request.state.wire
    events = wire.events
    assert events is not None  # 事件路由必经事件输入解析（wire 接缝 fail closed）
    runtime: MunicipalRuntime = request.app.state.municipal_runtime
    assert runtime.access is not None and runtime.connections is not None  # lifespan 已开
    return ReplayService(access=runtime.access, connections=runtime.connections).pull_page(
        principal=wire.principal,
        project_id=wire.path_params["project_id"],
        after_seq=events.after_seq,
        limit=events.limit,
    )


for _operation_id in _EVENT_EFFECTIVE:
    event_router.routes.append(_route(_OPS[_operation_id], pull_event_log))
