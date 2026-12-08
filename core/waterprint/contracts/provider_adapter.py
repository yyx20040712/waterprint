"""ProviderAdapter Protocol、请求、取消、能力与五类规范事件（WP1 S2b）。

输入:  ai-contracts §2.1（签名与请求边界）、§2.2（规范 ProviderEvent）、
       §2.3（重试分类——消费面）、§2.4（取消/中断/usage）、§2.5（FakeProvider）
输出:  ProviderAdapter Protocol 与请求/取消/能力模型；五类规范事件判别
       联合；FakeProvider 内存 stub（不装 SDK、不发云请求）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S2b，2026-11-23；ai §2；AI-C-03/C-04；R-07）
#
# 【公开接口】10 名（TOML 登记；check_structure 双向校验）
#   ProviderAdapter Protocol（§2.1 签名逐字）：stream（单尝试异步事件流，
#     不执行 Harness 重试/工具/审批）/probe（显式连接测试，不发送
#     Project 内容）/capabilities（声明或已探测能力，未知必须 unknown）。
#   ProviderStreamRequest：request_id/context_hash/model/脱敏 messages/
#     静态 tools/max_output_tokens（可选正整数）/timeout/attempt_index
#     （非负 int）——context_hash 前像纳入 model/messages/tools/
#     max_output_tokens，排除 request_id/context_hash/timeout/attempt_index
#     （排除执行归 derived_preimages.build_ai_context_preimage）。
#   TimeoutPolicy：connect/read/write/pool/total_budget 毫秒非负 int 分离
#     （具体数值与资源上限归 WP7；超时不是无限等待的默认许可）。
#   CancellationToken：本地取消令牌（task cancellation 触发面归 WP7 实装）。
#   ProviderEvent 五类判别联合（§2.2）：text_delta/tool_call_delta（index
#     定位分片）/usage（只在实际携带时发出，不合成 0）/completed（一次，
#     finish_reason 原值只作审计）/error（category 十分类＋脱敏 message）。
#     一次 stream 至多一个终止事件。
#   ProviderCapabilities：protocol＋流式/tool_call/usage 三态
#     （supported/unsupported/unknown）＋server_cancellation_confirmation
#     （无服务端确认接口不得写 supported）。
#   FakeProvider：内存 stub——与真实 Adapter 完全同签名同事件类型，
#     脚本化分片/usage/分类错误/取消；不通过网络发任何请求；全矩阵
#     通过只证明本地逻辑（ai §2.5）。
#
# 【行为规格】
#   R1 全模型 extra=forbid＋frozen＋strict；kind/category 判别必填禁
#      default；SDK chunk/HTTP Response/API key/原始 headers 不得越过
#      Adapter 边界（结构面=本模块值对象封闭集）。
#   R2 本域计数（token/attempt/毫秒）为非负 int（ai §0.2 第 6 条）。
#   R3 不安装 SDK、不读密钥、不发云请求（IP-D 边界；云实装归 WP7）。
#
# 【测试要求】tests/contracts/test_provider_adapter.py（镜像件；五类事件
#   判别/FakeProvider 脚本/取消停止/能力三态）。
# 【参照】ai §2；hashing §5.7（两域前像消费面）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Annotated, Literal, Protocol

from pydantic import Field, StringConstraints, model_validator

from waterprint.contracts.schema_common import (
    FrozenJsonValue,
    FrozenMapping,
    HashHex,
    Id,
    StrictFrozenModel,
)

__all__ = [
    "CancellationToken",
    "FakeProvider",
    "ProviderAdapter",
    "ProviderCapabilities",
    "ProviderEvent",
    "ProviderProbeRequest",
    "ProviderProbeResult",
    "ProviderStreamRequest",
    "TimeoutPolicy",
]

_NonEmpty = Annotated[str, StringConstraints(min_length=1)]
_NonNegative = Annotated[int, Field(ge=0)]
_Positive = Annotated[int, Field(ge=1)]


class TimeoutPolicy(StrictFrozenModel):
    """细分超时（ai §2.1 第 4 条）：毫秒非负 int；数值与上限归 WP7。"""

    connect_ms: _NonNegative
    read_ms: _NonNegative
    write_ms: _NonNegative
    pool_ms: _NonNegative
    total_budget_ms: _NonNegative


class ProviderMessage(StrictFrozenModel):
    """脱敏消息（ai §2.1）：不含密钥/本地路径/未脱敏云内容。"""

    role: Literal["system", "user", "assistant", "tool"]
    content: str
    name: str | None
    tool_call_id: str | None


class ProviderToolDecl(StrictFrozenModel):
    """静态工具声明（ai §2.1）：运行时不由模型或项目文本动态注册。"""

    name: _NonEmpty
    description: str | None
    # S6-R B1（§12.4.2）：值域深冻结（配方②）
    input_schema: FrozenMapping[str, FrozenJsonValue]


class ProviderStreamRequest(StrictFrozenModel):
    """单次 Provider 请求（ai §2.1）：Provider/base_url/密钥来自受控设置。"""

    request_id: Id
    context_hash: HashHex
    model: _NonEmpty
    messages: tuple[ProviderMessage, ...]
    tools: tuple[ProviderToolDecl, ...]
    max_output_tokens: _Positive | None
    timeout: TimeoutPolicy
    attempt_index: _NonNegative

    @model_validator(mode="after")
    def _check_messages(self) -> ProviderStreamRequest:
        if not self.messages:
            raise ValueError("messages 为非空数组（ai §2.1）")
        return self


class ProviderProbeRequest(StrictFrozenModel):
    """连接测试请求（ai §2.1 第 5 条）：不发送 Project 内容。"""

    request_id: Id
    model: _NonEmpty


class ProviderProbeResult(StrictFrozenModel):
    """连接测试结果：不以成功 probe 推断流式/工具/usage 已验收。"""

    reachable: bool
    detail: str | None


class TokenUsage(StrictFrozenModel):
    """结构化用量（ai §2.2 usage 行）：token 计数归本结构；缺失不补零。"""

    input_tokens: _NonNegative
    output_tokens: _NonNegative
    total_tokens: _NonNegative


class TextDelta(StrictFrozenModel):
    """文本增量（ai §2.2）：空心跳不生成文本事件。"""

    kind: Literal["text_delta"]
    text: str


class ToolCallDelta(StrictFrozenModel):
    """工具调用分片（ai §2.2）：按请求内 index 拼接；分片无执行权限。"""

    kind: Literal["tool_call_delta"]
    index: _NonNegative
    tool_call_id: str | None
    name_delta: str | None
    arguments_delta: str | None


class UsageEvent(StrictFrozenModel):
    """用量事件（ai §2.2）：只在响应实际携带 usage 时发出。"""

    kind: Literal["usage"]
    usage: TokenUsage


class CompletedEvent(StrictFrozenModel):
    """干净结束（ai §2.2）：一次 stream 至多一个终止事件。"""

    kind: Literal["completed"]
    finish_reason: str


class ProviderErrorEvent(StrictFrozenModel):
    """分类错误（ai §2.2）：是否重试由 Harness 决策，不由本事件表达。"""

    kind: Literal["error"]
    category: Literal[
        "rate_limited",
        "network",
        "server",
        "authentication",
        "invalid_request",
        "context_length",
        "timeout",
        "cancelled",
        "protocol",
        "cloud_blocked",
    ]
    http_status: int | None
    provider_code: str | None
    message: _NonEmpty
    retry_after_ms: _NonNegative | None


ProviderEvent = Annotated[
    TextDelta | ToolCallDelta | UsageEvent | CompletedEvent | ProviderErrorEvent,
    Field(discriminator="kind"),
]

_Support = Literal["supported", "unsupported", "unknown"]


class ProviderCapabilities(StrictFrozenModel):
    """能力声明（ai §2.1 第 6 条）：未知必须 unknown，不得暗中发起云请求。"""

    protocol: _NonEmpty
    streaming: _Support
    tool_call: _Support
    usage: _Support
    server_cancellation_confirmation: _Support


class CancellationToken:
    """本地取消令牌（ai §2.4）：协调取消的纯本地信号；task 接线归 WP7。"""

    __slots__ = ("_cancelled",)

    def __init__(self) -> None:
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    @property
    def cancelled(self) -> bool:
        return self._cancelled


class ProviderAdapter(Protocol):
    """Provider 适配器接口（ai §2.1 签名逐字）。"""

    def stream(
        self,
        request: ProviderStreamRequest,
        *,
        cancellation: CancellationToken,
    ) -> AsyncIterator[ProviderEvent]: ...

    async def probe(
        self,
        request: ProviderProbeRequest,
        *,
        cancellation: CancellationToken,
    ) -> ProviderProbeResult: ...

    async def capabilities(self) -> ProviderCapabilities: ...


class FakeProvider:
    """内存 stub（ai §2.5）：同签名/同事件类型；零网络请求。

    脚本事件按序产出；cancellation 取消后立即停止且不再产出后续事件；
    可选终止错误。全矩阵通过只证明本地逻辑，不等于真实云服务已验收。
    """

    def __init__(
        self,
        events: Sequence[ProviderEvent] = (),
        *,
        capabilities: ProviderCapabilities | None = None,
        probe_result: ProviderProbeResult | None = None,
    ) -> None:
        self._events = tuple(events)
        self._capabilities = capabilities
        self._probe_result = probe_result
        self.stream_requests: list[ProviderStreamRequest] = []
        self.probe_requests: list[ProviderProbeRequest] = []

    async def stream(
        self,
        request: ProviderStreamRequest,
        *,
        cancellation: CancellationToken,
    ) -> AsyncIterator[ProviderEvent]:
        self.stream_requests.append(request)
        for event in self._events:
            if cancellation.cancelled:
                return
            yield event

    async def probe(
        self,
        request: ProviderProbeRequest,
        *,
        cancellation: CancellationToken,
    ) -> ProviderProbeResult:
        self.probe_requests.append(request)
        if self._probe_result is not None:
            return self._probe_result
        return ProviderProbeResult(reachable=False, detail="fake provider 未配置 probe 结果")

    async def capabilities(self) -> ProviderCapabilities:
        if self._capabilities is not None:
            return self._capabilities
        return ProviderCapabilities(
            protocol="fake-local",
            streaming="supported",
            tool_call="supported",
            usage="supported",
            server_cancellation_confirmation="unsupported",
        )
