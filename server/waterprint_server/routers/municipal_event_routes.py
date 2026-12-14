"""municipal 事件读路由（W4 #28＋W5 #27）：pullEventLog 与 getEventStream 生效入口。

输入:  EVENT_OPERATIONS 明确对象（openapi_catalog 事件切片）、request.state.wire
       （municipal_wire 事件输入接缝——解析/鉴权先于处理器）、
       app.state.municipal_runtime（授权服务/存储连接/订阅器/策略——lifespan
       装配面交接，§5.2）
输出:  event_router（静态真实 APIRouter——route_metadata 渲染原语，D/I/C/A
       沿用原义；反射面与入库契约全等，由 L 通道 parity 承载）；#28 200 返
       回 L0 EventEnvelopePage（application/json 非 SSE 媒体）；#27 200 为真
       async generator 逐条 yield L0 EventEnvelope（发送边界见 municipal_sse）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP2-B4 设计 §5/§2.1——镜像测试 L/test_wp2_event_contracts.py 与
# S/test_event_replay.py、test_event_stream_limits.py；期望真源=norms
# PROTOCOL 生效段＋分册 municipal-events-stream.md PROTOCOL-S）
# 【挂载】生效集＝#28＋#27（EVENT_OPERATIONS 显式 ID——清单变更与可用实现
#   同一逻辑单元）；路由自带完整声明路径（/api/v2 前缀在路径内——工厂
#   include 不传前缀，成品有效路径与入库契约一致）。
# 【判定次序】鉴权（wire Bearer 或 #27 双通道）→事件输入解析（municipal_
#   queries——游标/重连头/limit 文法 422 面）→#28 单读事务授权读页
#   （municipal_replay）／#27 开流预检（登记→定位：授权/C/W/双游标合并后
#   判定）→域异常经 municipal_protocol 统一翻译（ErrorEnvelope 五字段
#   JSON；500/503 存储面走既有 handler）。
# 【声明面】#28 沿 W4 形（response_model=EventEnvelopePage）；#27 用
#   JsonErrorsSSE 标记（类 media_type=application/json 只作附加错误媒体）、
#   responses 只传错误条目（200 由 is_sse_stream 生成 itemSchema）、不传
#   response_model（AsyncIterator[EventEnvelope] 推断帧面——不遮蔽）、双
#   安全依赖按入库 securitySchemes 名称/描述/顺序声明 OR（auto_error=False
#   不是放行——真正核验在 wire 原始线）。
# 【预检】Depends request 范围异步生成依赖：先占读取名额（无名额/停机＝503
#   面）→ 双游标合并（判定在过期判定之前）→ 定位读事务（授权/C/W/判定，
#   409/404/422 在 200 前裁定——不写在流生成器首行）→首次 yield 会话前
#   try/finally 保护注销（响应结束/异常/取消都注销）。
# 【组装】ReplayService 按请求构造（无状态读路径——每请求实例先例）；会话
#   经 request.state 交 MunicipalSseRoute 发送边界（帧适配/有界关闭）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Final, cast

from fastapi import APIRouter, Depends, Request
from fastapi.security import APIKeyQuery, HTTPBearer
from waterprint.contracts.event_envelope import EventEnvelope, EventEnvelopePage

from waterprint_server.routers.municipal_protocol import route_metadata
from waterprint_server.routers.municipal_queries import merge_event_cursor
from waterprint_server.routers.municipal_sse import (
    JsonErrorsSSE,
    MunicipalSseRoute,
    StreamSession,
)
from waterprint_server.routers.municipal_wire import (
    MunicipalRoute,
    WireInputs,
    municipal_bearer,
)
from waterprint_server.services.municipal_replay import ReplayService
from waterprint_server.services.municipal_runtime import MunicipalRuntime
from waterprint_server.services.municipal_subscription_slot import (
    StreamSlotsUnavailable,
    SubscriptionTerminated,
)
from waterprint_server.services.openapi_catalog import EVENT_OPERATIONS
from waterprint_server.services.openapi_catalog_common import DeclaredOperation

__all__ = ["event_router"]

_OPS: Final[dict[str, DeclaredOperation]] = {op.operation_id: op for op in EVENT_OPERATIONS}
# 生效挂载集（§2.1/§8.1——W4 挂 #28，W5 恰增 #27；清单变更与实现同一逻辑单元）。
_EVENT_EFFECTIVE: Final[tuple[str, ...]] = ("getEventStream", "pullEventLog")

# #27 声明专用安全依赖（§5.1 OR——名称/描述/顺序与入库 securitySchemes 逐字；
# auto_error=False 不是放行：真正凭据核验在 wire 原始线共用 authenticate）。
municipal_bearer_sse: Final = HTTPBearer(
    scheme_name="httpBearer",
    description="受保端点静态 token（Authorization: Bearer <token>）",
    auto_error=False,
)
sse_token_query: Final = APIKeyQuery(
    name="token",
    scheme_name="sseTokenQuery",
    description="events SSE 端点专用 ？token= 查询通道（其余端点无效）",
    auto_error=False,
)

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


def _sse_route(op: DeclaredOperation, endpoint: Callable[..., object]) -> MunicipalSseRoute:
    """按声明元数据构造 SSE 包装路由（§5.2.2——只传错误 responses＋参数）。"""
    metadata = route_metadata(op)
    declared_responses = cast("dict[object, object]", metadata["responses"])
    success_status = op.success_status.value
    responses = {
        status: entry
        for status, entry in declared_responses.items()
        if int(str(status)) != success_status
    }  # 200 由 is_sse_stream 生成 itemSchema（不把同一 200 再合入）
    return MunicipalSseRoute(
        op.path,
        endpoint,
        methods=[op.method],
        operation_id=op.operation_id,
        summary=op.summary,
        tags=[op.tag],
        response_class=JsonErrorsSSE,  # 不传 response_model——帧面由返回注解推断
        dependencies=[Depends(municipal_bearer_sse), Depends(sse_token_query)],
        responses=responses,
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


async def _stream_session(request: Request) -> AsyncIterator[StreamSession]:
    # #27 开流预检（§5.2.3；无 docstring 形参面——依赖不进反射操作描述）。
    # 登记占名额（无名额/停机＝StreamSlotsUnavailable→503，200 前裁定）→
    # 双游标合并（判定在过期判定之前）→定位读事务（授权/C/W/游标判定——
    # 409/404/422 在 200 前裁定，不写在流生成器首行）→交会话；首次 yield 前
    # try/finally 保护注销（响应结束/异常/取消都注销——函数级依赖退出不释
    # 放队列面，request 栈在流式响应完成后才收口）。
    wire: WireInputs = request.state.wire
    events = wire.events
    assert events is not None  # 事件路由必经事件输入解析（wire 接缝 fail closed）
    runtime: MunicipalRuntime = request.app.state.municipal_runtime
    assert (
        runtime.access is not None
        and runtime.connections is not None
        and runtime.hub is not None
        and runtime.policy is not None
    )  # lifespan 已开（装配面交接——§5.2）
    hub = runtime.hub
    subscription = await hub.register(wire.principal, project_id=wire.path_params["project_id"])
    try:
        cursor = merge_event_cursor(
            events.after_seq, events.last_event_id, wire.request_id
        )
        try:
            await hub.locate(subscription, cursor_seq=cursor)
        except SubscriptionTerminated as exc:
            # 定位等待期间被注销＝200 前读取资源不可用，不得进入无限流后空收尾。
            raise StreamSlotsUnavailable("开流预检期间订阅已终止（读取资源不可用）") from exc
        session = StreamSession(
            hub=hub,
            subscription=subscription,
            send_timeout=runtime.policy.event_send_timeout_seconds,
        )
        request.state.sse_session = session  # 发送边界交接（municipal_sse 消费）
        yield session
    finally:
        hub.unregister(subscription)  # 幂等注销（预检溢出/响应结束/异常/取消）


async def get_event_stream(
    session: StreamSession = Depends(_stream_session),  # noqa: B008  # FastAPI 依赖注入惯形
) -> AsyncIterator[EventEnvelope]:
    # #27 持久事件流（补发→live；无 docstring——反射 description 与入库契约
    # 全等，docstring 会被框架拾取为操作描述）。
    hub = session.hub
    subscription = session.subscription
    try:
        while True:  # 补发：固定 W₀ 分块短快照（每块重验 ACL/代次/保护/水位）
            rows = await hub.replay_block(subscription)
            if not rows:
                break  # 空块＝补发完成切 live（本项目无条目即完成至 W₀）
            for row in rows:
                session.expected.append((row.seq, row.envelope.type, row.envelope_sha256))
                yield row.envelope
        while True:  # live：逐通知精确复读（每帧交付前重核 ACL/代次/摘要）
            try:
                notice = await subscription.receive()
            except SubscriptionTerminated:
                return  # 终止即断开——空流收尾（不发业务帧、不塞 error 事件）
            row = await hub.read_envelope(subscription, notice)
            session.expected.append((row.seq, row.envelope.type, row.envelope_sha256))
            yield row.envelope
    except SubscriptionTerminated:
        return  # 补发/复读面终止（超时/撤权/异内容）——注销走预检 finally


for _operation_id in _EVENT_EFFECTIVE:
    if _operation_id == "getEventStream":
        event_router.routes.append(_sse_route(_OPS[_operation_id], get_event_stream))
    else:
        event_router.routes.append(_route(_OPS[_operation_id], pull_event_log))
