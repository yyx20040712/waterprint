"""municipal SSE 路由（W5）：JsonErrorsSSE 错误媒体标记与 MunicipalSseRoute 发送边界。

输入:  EVENT_OPERATIONS #27 声明（success_media=text/event-stream、双通道安全档）、
       真实 MunicipalRoute 处理结果（StreamingResponse）、发送边界会话
       StreamSession（订阅/待发对照/策略截止——预检依赖经 request.state 交接）
输出:  JsonErrorsSSE（EventSourceResponse 子类——类 media_type=application/json，
       仅影响附加错误模型默认媒体；成功流仍由锁版 is_sse_stream 以
       StreamingResponse(text/event-stream) 实发）；MunicipalSseRoute（ASGI
       响应发送边界帧适配＋逐次发送截止＋终止信号有界收束——WP2-B4 设计 §5.2）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP2-B4 设计 §5.2——镜像测试 server/tests/wp2/test_event_replay.py
# ::test_get_event_stream 与 test_event_stream_limits.py；期望真源=norms 分册
# docs/norms/municipal-events-stream.md PROTOCOL-S/对照八）
# 【标记】JsonErrorsSSE 只把类 media_type 设 application/json——六个附加错误
#   响应保持 JSON 信封；200 由 is_sse_stream 生成 itemSchema（responses 不传
#   200——单操作组件闭合由错误 responses＋model=ErrorEnvelope 承载）。
# 【边界】只包装 #27 真实 MunicipalRoute 处理结果；在 ASGI 响应发送边界处理
#   框架交来的完整 body 消息（不以 TCP 分片划帧）：非空业务消息严格验形（恰
#   一 data 行、空行终结、无其他字段）→EventEnvelope.model_validate_json→
#   canonical UTF-8→与已校验待发 (seq,type,digest) 逐项核对→
#   fastapi.sse.format_sse_event(id,event,data_str) 实发（完整 data 不二次
#   JSON 字符串化）；`: ping` 注释透传（不带 id/event/data）；每个非空帧
#   在实际交付前重核 ACL 与代次，覆盖预读到框架中的业务帧；终止空 body 原样；
#   未知 framing/额外帧/同号异内容 fail closed。
# 【有界】以实际调用 ASGI send 为界：start 未交出时终止经 StreamSlotsUnavailable
#   注册处理器发 503 ErrorEnvelope JSON（含 stop_wait 直送分支，不补 200）；start
#   已交出则不改状态、丢弃缓冲非空帧，正常可写时仅发一次有界终止空 body；最终
#   body 已交出后不再补发。响应与队列外终止信号并行等待，每次发送（含心跳）受
#   event_send_timeout_seconds 限制；发送悬挂/满队/撤权/取消→停止消费、取消并等待
#   在途发送；传输不可写让服务器结束连接——不发业务帧、不回第二个状态、不塞
#   error 事件；client disconnect 遵循 Starlette ASGI 版本分支（委托内部响
#   应，不增竞争读 receive 的第二监听器）；关闭途中的取消不得吞掉。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any, cast

from fastapi import Request, Response
from fastapi.responses import EventSourceResponse
from fastapi.sse import format_sse_event
from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send
from waterprint.contracts.canonical_json import canonicalize_json
from waterprint.contracts.event_envelope import EventEnvelope

from waterprint_server.routers.municipal_wire import MunicipalRoute
from waterprint_server.services.municipal_subscription_slot import (
    StreamSlotsUnavailable,
    Subscription,
    SubscriptionTerminated,
)
from waterprint_server.services.municipal_subscriptions import SubscriptionHub

__all__ = ["JsonErrorsSSE", "MunicipalSseRoute", "StreamSession"]

_KEEPALIVE_PREFIX = b":"  # 注释行首字节（原生 `: ping` 心跳——§5.2.4）


class JsonErrorsSSE(EventSourceResponse):
    """锁版原生 SSE 标记子类：附加错误模型默认媒体=application/json。"""

    media_type = "application/json"


@dataclass
class StreamSession:
    """发送边界会话（预检依赖交端点——§5.2.3：登记/定位完成后的持流面）。

    expected：端点逐条 append 已校验 (seq,type,digest)，发送边界逐业务帧弹出
    核对——顺序由框架两级容量 1 内存通道 FIFO 背压保证（在途有界，不无界增
    长）；termination_signal＝订阅队列外终止事件（满队列也能唤醒——§4.2）。
    """

    hub: SubscriptionHub
    subscription: Subscription
    send_timeout: float
    expected: deque[tuple[int, Any, str]] = field(default_factory=deque)

    @property
    def termination_signal(self) -> asyncio.Event:
        """独立终止信号（发送边界受控任务与内部响应同窗等待）。"""
        return self.subscription.termination_signal

    async def require_authorized(self) -> None:
        """闲置/交付边界重核 ACL/代次（变更即幂等注销并抛终止——§5.1）。"""
        await self.hub.require_authorized(self.subscription)


class _FrameFault(RuntimeError):  # noqa: N818  # 完整性域态（StoreIntegrityError 先例）
    """发送边界完整性故障（未知 framing/额外帧/同号异内容——fail closed）。"""


def _is_comment_frame(body: bytes) -> bool:
    """注释帧判定（恰若干 `:` 行＋空行终结——原生 `: ping` 透传面）。"""
    if not body.endswith(b"\n\n"):
        return False
    return all(line.startswith(_KEEPALIVE_PREFIX) for line in body[:-2].split(b"\n"))


class _SseBoundary:
    """ASGI 发送边界（§5.2.4/§5.2.5）：帧适配＋逐次发送截止＋终止信号收束。"""

    def __init__(
        self, inner: StreamingResponse, session: StreamSession, request: Request
    ) -> None:
        self._inner = inner
        self._session = session
        self._request = request
        self._started = False
        self._ended = False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        send_boundary = self._boundary_send(send)
        inner_task = asyncio.ensure_future(self._inner(scope, receive, send_boundary))
        stop_wait = asyncio.ensure_future(self._session.termination_signal.wait())
        try:
            done, _pending = await asyncio.wait(
                {inner_task, stop_wait}, return_when=asyncio.FIRST_COMPLETED
            )
            if inner_task in done:
                stop_wait.cancel()
                await asyncio.gather(stop_wait, return_exceptions=True)
                error = None if inner_task.cancelled() else inner_task.exception()
                if isinstance(error, (SubscriptionTerminated, TimeoutError, OSError)):
                    await self._send_terminal(send_boundary)  # 撤权/悬挂断开——尽力收尾
                    return
                if error is not None:
                    raise error
                return
            stop_wait.result()  # 终止信号先到（等待异常原样传播——不吞取消）
            inner_task.cancel()  # 停止消费（不发已排队后续、不塞 error 事件）
            await asyncio.gather(inner_task, return_exceptions=True)  # 取消并等在途发送
            await self._send_terminal(send_boundary)
        except StreamSlotsUnavailable as exc:
            # FastAPI SSE producer 的 TaskGroup 会包装直抛异常；在未提交 start 的
            # 边界内调用同一注册处理器，避免 ExceptionGroup 绕过 503 域映射。
            inner_task.cancel()
            await asyncio.gather(inner_task, return_exceptions=True)
            stop_wait.cancel()
            await asyncio.gather(stop_wait, return_exceptions=True)
            await self._send_unavailable(exc, scope, receive, send)
        except BaseException:
            inner_task.cancel()  # 关闭途中的取消不得吞掉（清理后原样传播）
            await asyncio.gather(inner_task, return_exceptions=True)
            stop_wait.cancel()
            await asyncio.gather(stop_wait, return_exceptions=True)
            raise

    def _boundary_send(self, send: Send) -> Send:
        """逐消息边界（完整 body 消息适配；逐次 send 截止——含心跳）。"""
        session = self._session

        async def adapted(message: Any) -> None:
            terminated = session.termination_signal.is_set()
            if terminated and not self._started:
                # 框架已拿到 start/帧不等于已交网络：实际 start 前终止仍走预检 503。
                raise StreamSlotsUnavailable("响应头提交前订阅已终止（读取资源不可用）")
            if message["type"] == "http.response.body":
                body = bytes(message.get("body") or b"")
                if body:
                    if terminated:
                        # start 已提交则不改状态；丢弃框架缓冲区中的非空帧。
                        raise SubscriptionTerminated("订阅已终止（发送边界丢弃非空帧）")
                    if not _is_comment_frame(body):
                        body = self._adapt_business_frame(body)
                    await session.require_authorized()  # 预读时有权，不代表交付时仍有权。
                message = {**message, "body": body}
                if not message.get("more_body", False):
                    self._ended = True  # 实际交出最终 body 后不再补第二个终止帧
            if message["type"] == "http.response.start":
                self._started = True  # 从此刻起状态已交给 ASGI send，不得再改发 503
            await asyncio.wait_for(send(message), session.send_timeout)

        return cast(Send, adapted)

    def _adapt_business_frame(self, body: bytes) -> bytes:
        """帧适配（§5.2.4）：严格验形→校验→canonical→对照→三字段重排。"""
        if not body.endswith(b"\n\n"):
            raise _FrameFault("SSE 帧未按空行终结（未知 framing）")
        lines = body[:-2].split(b"\n")
        if len(lines) != 1 or not lines[0].startswith(b"data: "):
            raise _FrameFault("SSE 业务帧非单行 data:（额外帧或未知字段）")
        if not self._session.expected:
            raise _FrameFault("SSE 发送边界收到未登记业务帧（额外帧）")
        seq, event_type, digest = self._session.expected.popleft()
        envelope = EventEnvelope.model_validate_json(lines[0][len(b"data: "):])
        canonical = canonicalize_json(envelope.model_dump(mode="json"))
        if (
            envelope.seq != seq
            or envelope.type != event_type
            or sha256(canonical).hexdigest() != digest
        ):
            raise _FrameFault(f"同号异内容 {seq}（发送边界对照不符）")
        return format_sse_event(
            id=str(seq), event=event_type.value, data_str=canonical.decode("utf-8")
        )

    async def _send_unavailable(
        self,
        exc: StreamSlotsUnavailable,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        """经应用既有 StreamSlotsUnavailable 处理器发送 503 ErrorEnvelope JSON。"""
        handler = cast(
            "Callable[[Request, StreamSlotsUnavailable], Coroutine[Any, Any, Response]]",
            self._request.app.exception_handlers[StreamSlotsUnavailable],
        )
        response = await handler(self._request, exc)

        async def timed_send(message: Any) -> None:
            # 独立截止包装：不经过会拒绝首个 503 start 的终止 gate，也不补第二状态。
            await asyncio.wait_for(send(message), self._session.send_timeout)

        await response(scope, receive, timed_send)

    async def _send_terminal(self, send: Send) -> None:
        """尽力有界发终止空 body（未开始且未终止才补原状态；未 start 终止=503）。"""
        if self._ended:
            return  # 已结束：不再发任何消息
        if not self._started and self._session.termination_signal.is_set():
            # 包含 stop_wait 直送分支：交现有异常映射产 503 JSON，绝不补 200。
            raise StreamSlotsUnavailable("响应头提交前订阅已终止（读取资源不可用）")
        try:
            if not self._started:
                await asyncio.wait_for(
                    send(
                        {
                            "type": "http.response.start",
                            "status": self._inner.status_code,
                            "headers": self._inner.raw_headers,
                        }
                    ),
                    self._session.send_timeout,
                )
                self._started = True
            await asyncio.wait_for(
                send({"type": "http.response.body", "body": b"", "more_body": False}),
                self._session.send_timeout,
            )
        except (TimeoutError, OSError):
            pass  # 传输不可写——让服务器结束该连接（不发终止帧面之外任何帧）


class MunicipalSseRoute(MunicipalRoute):
    """#27 SSE 路由：只包装真实 MunicipalRoute 处理结果（发送边界帧适配/有界关闭）。

    APIRoute.__init__ 会先以基类处理器建 self.app；declared 绑定后重建——
    最终 app 恒为包装处理器（基类形态只在构造瞬间存在，不可达）。
    """

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        inner = super().get_route_handler()
        declared = self.declared
        if declared is None:  # 构造期占位（super().__init__ 内调用；随即重建）
            return inner

        async def sse_wire(request: Request) -> Response:
            response = await inner(request)
            if isinstance(response, StreamingResponse):
                session = getattr(request.state, "sse_session", None)
                assert isinstance(session, StreamSession)  # 预检必已交会话（fail closed）
                # 边界为 Response 形对象（仅 __call__ 承载——请求栈只 await 它）。
                return cast(Response, _SseBoundary(response, session, request))
            return response

        return sse_wire
