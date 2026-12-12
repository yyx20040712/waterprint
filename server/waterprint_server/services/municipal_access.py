"""municipal 服务端主体与项目授权：单获配主体解析与按 ID 的 ACL 查询。

输入:  工厂重验后的 api_token 与存储根稳定主体 ID（root_id——runtime 在 open
       装配生产解析器；测试侧可接受控解析器，不增生产用户 API/故障开关）；
       打开的读/写 UnitOfWork（每次尝试重鉴权重查实际 ACL，含回放）
输出:  Principal（主体只读投影）；ProjectAccess（可见/写等级与授权代次查
       询）；DeploymentCredentials（生产凭据解析器：常时比较，空 token=无主
       体——回环空 token 可启动但不可匿名执行业务）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §4.1 身份段——镜像测试 server/tests/wp2/
# test_storage.py::test_auth_visibility_and_storage_failure 与 W2 幂等/分页
# 实发；服务端禁 import fastapi/routers）
# 【身份】固定部署只有一个获配主体：凭据=重验后的 api_token（常时比较
#   hmac.compare_digest，不泄露匹配长度差）；稳定主体 ID=存储根 root_id
#   （可信部署/本机绑定，不是 token 哈希、请求头自报 ID、IP 或 request_id）。
#   api_token 为空（回环缺省）→ resolve 恒 None：可安全启动、不可匿名执行
#   #1–16。同主体换发令牌（值变化）指纹不变——前像只含 auth_subject。
# 【ACL】可见=owner 或 project_access 行；写=owner 或 can_write=1。显式 ID
#   不可见→404、可见无写权 POST→403、#2 列表过滤不可见——判定由调用方
#   （routers 胶水）按操作承诺映射，本件只提供查询原语，每请求重查。
# 【授权代次】actor_acl_epoch(actor_id) 缺省读 0；仅既有可见资格变动推进
#   （#1 自动授权新生对象不推进，不得使翻页者 cursor 失效——§5.2）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hmac
from dataclasses import dataclass

from waterprint_server.services.municipal_uow import UnitOfWork

__all__ = ["DeploymentCredentials", "Principal", "ProjectAccess"]

_LEVEL_INVISIBLE = "invisible"
_LEVEL_READ = "read"
_LEVEL_WRITE = "write"


@dataclass(frozen=True)
class Principal:
    """已认证主体（稳定 actor_id——回执与 ACL 的作用域键）。"""

    actor_id: str


class DeploymentCredentials:
    """生产凭据解析器（单获配主体；常时比较；空配置=无主体）。"""

    def __init__(self, *, api_token: str, principal_id: str) -> None:
        self._api_token = api_token
        self._principal_id = principal_id

    def resolve(self, bearer_token: str) -> Principal | None:
        """凭据→主体（常时比较；空配置/空凭据/不匹配=None→401 面）。"""
        if not self._api_token or not bearer_token:
            return None
        if not hmac.compare_digest(
            self._api_token.encode("utf-8"), bearer_token.encode("utf-8")
        ):
            return None
        return Principal(actor_id=self._principal_id)


class ProjectAccess:
    """按 ID 的项目可见/写权限与授权代次查询（每次请求重查实际 ACL）。

    credentials 由 runtime 在 open 装配（生产=api_token/root_id 解析器）；
    测试侧可整槽替换为受控可信解析器（接同一权限服务，不增生产面）。
    """

    def __init__(self, credentials: DeploymentCredentials) -> None:
        self.credentials = credentials

    def authenticate(self, bearer_token: str) -> Principal | None:
        """凭据→主体（None=未认证——调用方按已声明 401 面拒绝）。"""
        return self.credentials.resolve(bearer_token)

    def level(self, uow: UnitOfWork, actor_id: str, project_id: str) -> str:
        """显式项目的可见等级（invisible/read/write；不存在=不可见不泄露）。"""
        row = uow.execute(
            "SELECT owner_id FROM projects WHERE project_id = ?", (project_id,)
        ).fetchone()
        if row is None:
            return _LEVEL_INVISIBLE
        if str(row[0]) == actor_id:
            return _LEVEL_WRITE
        access = uow.execute(
            "SELECT can_write FROM project_access WHERE actor_id = ? AND project_id = ?",
            (actor_id, project_id),
        ).fetchone()
        if access is None:
            return _LEVEL_INVISIBLE
        return _LEVEL_WRITE if int(access[0]) == 1 else _LEVEL_READ

    def acl_epoch(self, uow: UnitOfWork, actor_id: str) -> int:
        """既有可见资格代次（缺行读 0；翻页 cursor 绑定校验用——§5.2）。"""
        row = uow.execute(
            "SELECT generation FROM actor_acl_epoch WHERE actor_id = ?", (actor_id,)
        ).fetchone()
        return 0 if row is None else int(row[0])
