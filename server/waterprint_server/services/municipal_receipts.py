"""municipal 幂等回执仓储：四元组精确查找、L0 记录投影与原回执读写。

输入:  UnitOfWork（读=查找快路径，写=同事务落回执）；L0 IdempotencyScope
       四元组；StoredResponse（原响应字节/媒体/白名单响应头）
输出:  ReceiptRepository（find/write/raw_response）；StoredResponse（不可
       变投影）。四元组=actor/operation/project_scope/key 精确匹配——不按
       (key)、(key,fingerprint) 或 original_request_id 单独查（§4.2.2）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §4.2.2——镜像测试随 W2 幂等纵切实发）
# 【表形】receipts 复合主键=前四列 NOT NULL（项目外操作以显式 'global' 占
#   位，不用 NULL；#1 响应产生的项目 ID 不进本次作用域）；receipt_id 为
#   服务端内部索引（uuid4 hex，非业务 ID）。本批原响应体小包装以不可变
#   BLOB + 白名单响应头（canonical JSON 文本）保存在 SQL；不存原始请求、
#   凭据、可比密钥摘要或任意头；暂不清理。
# 【投影】find 适配 L0 IdempotencyRecord（scope+指纹+原 request_id+原状态
#   +结果引用），供写事务内 decide_idempotency 判 replay/conflict；原回执
#   读取走 raw_response（重放原状态/体/头）。
# 【一致性】write 只接受打开的写 UoW——回执与版本/头/事件/outbox 同事务
#   提交；回滚不留半行（§3.1.4/§4.2.4）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from http import HTTPStatus
from types import MappingProxyType
from typing import Final

from waterprint.contracts.canonical_json import canonicalize_json
from waterprint.contracts.idempotency_conditional_save import IdempotencyRecord, IdempotencyScope

from waterprint_server.services.municipal_uow import UnitOfWork

__all__ = ["ReceiptRepository", "StoredResponse"]

_GLOBAL_SCOPE: Final[str] = "global"  # 项目外操作的作用域占位（非 NULL——§4.2.2）


@dataclass(frozen=True)
class StoredResponse:
    """原回执材料（重放面：状态/体/头原样回；内容不可变）。"""

    request_fingerprint: str
    original_request_id: str
    original_status: HTTPStatus
    stored_result_ref: str
    media_type: str
    response_bytes: bytes
    response_headers: Mapping[str, str]  # 白名单头（canonical JSON 落盘；只读视图语义）
    receipt_id: str = ""  # 写入路径由仓储签发；读路径回填实际行值


class ReceiptRepository:
    """回执仓储（四元组精查/L0 投影/原回执读写；无按指纹重用结果的索引）。"""

    def find(self, uow: UnitOfWork, scope: IdempotencyScope) -> IdempotencyRecord | None:
        """四元组精确查找并投影 L0 记录（短读可提前取；写事务内必须再查）。"""
        row = self._fetch(uow, scope)
        if row is None:
            return None
        (
            request_fingerprint,
            original_request_id,
            original_status,
            stored_result_ref,
        ) = row
        return IdempotencyRecord(
            scope=scope,
            request_fingerprint=request_fingerprint,
            original_request_id=original_request_id,
            original_status=HTTPStatus(original_status),
            stored_result_ref=stored_result_ref,
        )

    def write(
        self, uow: UnitOfWork, scope: IdempotencyScope, response: StoredResponse,
        *, receipt_id: str | None = None,
    ) -> str:
        """同事务落回执（不可变 BLOB+白名单头 canonical JSON）；返回 receipt_id。

        receipt_id 缺省由仓储签发；显式传入用于终局拒绝的自引用
        （§4.2.4：stored_result_ref 指自己的错误回执——两值必须同源）。
        """
        if not uow.is_active or uow.mode != "write":
            raise ValueError("ReceiptRepository.write 只接受打开的写 UoW（设计 §4.2.2）")
        receipt_id = receipt_id if receipt_id is not None else uuid.uuid4().hex
        uow.execute(
            "INSERT INTO receipts (actor_id, operation_id, project_scope, idempotency_key,"
            " request_fingerprint, original_request_id, original_status, stored_result_ref,"
            " media_type, response_bytes, response_headers, receipt_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                scope.actor_id,
                scope.operation_id,
                scope.project_scope,
                scope.idempotency_key,
                response.request_fingerprint,
                response.original_request_id,
                int(response.original_status),
                response.stored_result_ref,
                response.media_type,
                response.response_bytes,
                canonicalize_json(dict(response.response_headers)).decode("utf-8"),
                receipt_id,
            ),
        )
        return receipt_id

    def raw_response(self, uow: UnitOfWork, scope: IdempotencyScope) -> StoredResponse | None:
        """原回执读取（重放原状态/体/头；四元组同 find）。"""
        row = self._fetch_full(uow, scope)
        if row is None:
            return None
        (
            request_fingerprint,
            original_request_id,
            original_status,
            stored_result_ref,
            media_type,
            response_bytes,
            response_headers,
            receipt_id,
        ) = row
        return StoredResponse(
            request_fingerprint=request_fingerprint,
            original_request_id=original_request_id,
            original_status=HTTPStatus(original_status),
            stored_result_ref=stored_result_ref,
            media_type=media_type,
            response_bytes=response_bytes,
            response_headers=MappingProxyType(dict(json.loads(response_headers))),
            receipt_id=receipt_id,
        )

    # ── 内部 ─────────────────────────────────────────────────────
    def _scope_values(self, scope: IdempotencyScope) -> tuple[str, str, str, str]:
        return (
            scope.actor_id,
            scope.operation_id,
            scope.project_scope,
            scope.idempotency_key,
        )

    def _fetch(self, uow: UnitOfWork, scope: IdempotencyScope) -> tuple[str, str, int, str] | None:
        row = uow.execute(
            "SELECT request_fingerprint, original_request_id, original_status,"
            " stored_result_ref FROM receipts"
            " WHERE actor_id = ? AND operation_id = ? AND project_scope = ?"
            " AND idempotency_key = ?",
            self._scope_values(scope),
        ).fetchone()
        return None if row is None else (
            str(row[0]), str(row[1]), int(row[2]), str(row[3])
        )

    def _fetch_full(
        self, uow: UnitOfWork, scope: IdempotencyScope
    ) -> tuple[str, str, int, str, str, bytes, str, str] | None:
        row = uow.execute(
            "SELECT request_fingerprint, original_request_id, original_status,"
            " stored_result_ref, media_type, response_bytes, response_headers, receipt_id"
            " FROM receipts WHERE actor_id = ? AND operation_id = ? AND project_scope = ?"
            " AND idempotency_key = ?",
            self._scope_values(scope),
        ).fetchone()
        return None if row is None else (
            str(row[0]), str(row[1]), int(row[2]), str(row[3]), str(row[4]),
            bytes(row[5]), str(row[6]), str(row[7]),
        )
