"""municipal 版本仓储：版本引用/版本头读写、条件 SQL 与授权内容读取。

输入:  打开的读/写 UnitOfWork（同一实例）；已装载 CAS 面（BlobStore——只验
       不改）；候选版本投影（PreparedVersion）；受理观察值
输出:  ObservedHead（短读同快照观察头投影与 L0 VersionHead 适配）；
       VersionRepository（聚合父定位/观察头/版本行/blob_refs 与边界目录登
       记与精确查/签名与来源条件连接/恰一行条件头推进/已提交字节核验）；
       同版本已承诺字节不符＝介质损坏（StoreIntegrityError 隔离），不是
       content_changed
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §3.2/§4.3——镜像测试 V 族与 I::f2_cut 版本侧断点）
# 【观察头】短读同快照记 ObservedHead(root,project,kind,aggregate,
#   version_id 或 None)＋头版本行投影（token/edit_digest/updated_by/
#   updated_at/winning_request_id/revision——L0 VersionHead 十字段来源）；
#   头只进不退，聚合行与头版本行同读事务一致。
# 【条件 SQL】写事务内恰一行头推进：UPDATE aggregates SET head=… WHERE
#   project/kind/aggregate 匹配 AND（head_version_id IS NULL 或 ＝观察值）
#   ——rowcount≠1 即守卫不符（调用方先回滚再归类，本件不吞）；版本插入
#   先于头更新（复合外键 references versions(aggregate_id,revision)）；
#   versions 仅插入、不 UPDATE/REPLACE 历史；token UNIQUE 碰撞＝提交失败，
#   不得改签另一版。
# 【授权内容读取】已提交 ref 链＝versions.blob_digest ↔ blob_refs 行（SQL
#   登记）→ CAS 实字节（重验摘要）→ 长度与 versions 行一致；拒绝路径不
#   打开不泄露字节（鉴权归调用方，本件只在授权后核验）；同版本已承诺字节
#   不符＝介质损坏（隔离根），不是 content_changed。
# 【边界目录】#6 随版本冻结已验证接口的 canonical 结构（设计 §3.2）：同签
#   名须同接口字节（boundary_signature 即其摘要——不同接口字节＝损坏隔离）。
# ══════════════════════════════════════════════════════════════════

from dataclasses import dataclass
from typing import Any, Literal, cast

from waterprint.contracts.canonical_json import hash_evidence_bytes
from waterprint.contracts.idempotency_conditional_save import VersionHead

from waterprint_server.services.municipal_blob import BlobStore
from waterprint_server.services.municipal_revision_data import PreparedVersion
from waterprint_server.services.municipal_runtime import StoreIntegrityError
from waterprint_server.services.municipal_uow import UnitOfWork

__all__ = ["ObservedHead", "VersionRepository"]


@dataclass(frozen=True)
class ObservedHead:
    """受理读同快照观察头（§4.3；version_id=None＝目标尚无任何版本）。"""

    root_id: str
    project_id: str
    kind: str
    aggregate_id: str
    version_id: str | None
    revision: int | None = None
    token: str | None = None
    content_hash: str | None = None
    updated_by: str | None = None
    updated_at: str | None = None
    winning_request_id: str | None = None

    def to_l0_head(self) -> VersionHead | None:
        """L0 判定输入投影（无头=None；十字段来源——events §7.3）。"""
        if self.version_id is None:
            return None
        if (
            self.kind is None or self.token is None or self.content_hash is None
            or self.updated_by is None or self.updated_at is None
            or self.winning_request_id is None or self.revision is None
        ):  # pragma: no cover  # 头版本行投影完整性（存储损坏面）
            raise StoreIntegrityError("观察头版本行投影残缺——存储根异常（设计 §3.2）")
        return VersionHead(
            resource_type=cast(Literal["ProcessDesign", "Case", "SiteLayout"], self.kind),
            resource_id=self.aggregate_id,
            base_version_token=self.token,
            version_id=self.version_id,
            content_hash=self.content_hash,
            updated_by=self.updated_by,
            updated_at=self.updated_at,
            winning_request_id=self.winning_request_id,
        )


@dataclass(frozen=True)
class _VersionRow:
    """versions 行投影（#7/12/16 读面与 no-op 复用面共用）。"""

    version_id: str
    project_id: str
    kind: str
    aggregate_id: str
    revision: int
    prior_id: str | None
    blob_digest: str
    byte_length: int
    edit_digest: str
    domain_hash: str
    token: str
    actor_id: str
    created_at: str
    winning_request_id: str
    boundary_signature: str | None
    source_design_version_id: str | None
    geometry_fingerprint: str | None


_HEAD_COLUMNS = (
    "v.version_id, v.revision, v.token, v.edit_digest, v.actor_id, v.created_at,"
    " v.winning_request_id"
)
_VERSION_COLUMNS = (
    "version_id, project_id, kind, aggregate_id, revision, prior_id, blob_digest,"
    " byte_length, edit_digest, domain_hash, token, actor_id, created_at,"
    " winning_request_id, boundary_signature, source_design_version_id,"
    " geometry_fingerprint"
)


class VersionRepository:
    """版本引用/版本头仓储（行级操作+条件守卫+授权字节核验；无状态）。"""

    # ── 读面 ─────────────────────────────────────────────────────
    def aggregate_project(self, tx: UnitOfWork, aggregate_id: str, kind: str) -> str | None:
        """聚合父项目定位（kind 过滤；不存在/异种类=None——404 不泄露）。"""
        row = tx.execute(
            "SELECT project_id FROM aggregates WHERE aggregate_id = ? AND kind = ?",
            (aggregate_id, kind),
        ).fetchone()
        return None if row is None else str(row[0])

    def read_head(
        self, tx: UnitOfWork, *, root_id: str, project_id: str, kind: str, aggregate_id: str
    ) -> ObservedHead:
        """同快照观察头（LEFT JOIN 头版本行；聚合行缺失＝调用方门序错误）。"""
        row = tx.execute(
            f"SELECT {_HEAD_COLUMNS} FROM aggregates a"
            " LEFT JOIN versions v ON v.version_id = a.head_version_id"
            " WHERE a.project_id = ? AND a.kind = ? AND a.aggregate_id = ?",
            (project_id, kind, aggregate_id),
        ).fetchone()
        if row is None:  # pragma: no cover  # 门序前置（aggregate_project 已核）
            raise LookupError("观察目标聚合不存在（读门先于观察头）")
        if row[0] is None:
            return ObservedHead(
                root_id=root_id, project_id=project_id, kind=kind, aggregate_id=aggregate_id,
                version_id=None,
            )
        return ObservedHead(
            root_id=root_id, project_id=project_id, kind=kind, aggregate_id=aggregate_id,
            version_id=str(row[0]), revision=int(row[1]), token=str(row[2]),
            content_hash=str(row[3]), updated_by=str(row[4]), updated_at=str(row[5]),
            winning_request_id=str(row[6]),
        )

    def version_row(self, tx: UnitOfWork, version_id: str) -> _VersionRow | None:
        """按显式版本 ID 读不可变行（#7/#12/#16 授权链起点；不在场=None）。"""
        row = tx.execute(
            f"SELECT {_VERSION_COLUMNS} FROM versions WHERE version_id = ?", (version_id,)
        ).fetchone()
        return None if row is None else self._version_row(row)

    def boundary_interface_digest(
        self, tx: UnitOfWork, *, project_id: str, signature: str
    ) -> str | None:
        """按项目＋确切签名精查边界目录（#11；不在场=None——不按名称/最新猜）。"""
        row = tx.execute(
            "SELECT interface_digest FROM boundary_catalog"
            " WHERE project_id = ? AND signature = ?",
            (project_id, signature),
        ).fetchone()
        return None if row is None else str(row[0])

    def design_version_by_signature(
        self, tx: UnitOfWork, *, project_id: str, signature: str
    ) -> _VersionRow | None:
        """按签名条件连接恢复接口定义来源行（最早修订；同签名必同接口字节）。"""
        row = tx.execute(
            f"SELECT {_VERSION_COLUMNS} FROM versions"
            " WHERE project_id = ? AND kind = 'ProcessDesign' AND boundary_signature = ?"
            " ORDER BY revision LIMIT 1",
            (project_id, signature),
        ).fetchone()
        return None if row is None else self._version_row(row)

    def source_design_row(  # noqa: PLR0913  # #15 来源 ref 四字段条件连接（同项目）
        self, tx: UnitOfWork, *, project_id: str, design_revision_id: str, design_id: str,
        revision: int, process_hash: str,
    ) -> _VersionRow | None:
        """四字段全匹配的已提交设计版本行（任何一格不符=None——伪造 ref 拒绝）。"""
        row = tx.execute(
            f"SELECT {_VERSION_COLUMNS} FROM versions WHERE version_id = ?"
            " AND project_id = ? AND kind = 'ProcessDesign' AND aggregate_id = ?"
            " AND revision = ? AND domain_hash = ?",
            (design_revision_id, project_id, design_id, revision, process_hash),
        ).fetchone()
        return None if row is None else self._version_row(row)

    # ── 写面（同一写事务；rowcount 契约归调用方裁决）────────────────
    def register_blob(self, tx: UnitOfWork, *, digest: str, byte_length: int) -> None:
        """blob_refs 登记（已耐久发布后的 SQL 引用；同摘要长度不符＝损坏）。"""
        row = tx.execute(
            "SELECT byte_length FROM blob_refs WHERE digest = ?", (digest,)
        ).fetchone()
        if row is None:
            tx.execute(
                "INSERT INTO blob_refs (digest, byte_length) VALUES (?, ?)",
                (digest, byte_length),
            )
        elif int(row[0]) != byte_length:
            raise StoreIntegrityError(f"blob_refs 登记长度与本次字节不符：{digest}")

    def insert_version(  # noqa: PLR0913  # §3.2 冻结行面（tx＋候选＋归属五参）
        self, tx: UnitOfWork, prepared: PreparedVersion, *, project_id: str, kind: str,
        aggregate_id: str, actor_id: str, winning_request_id: str,
    ) -> None:
        """不可变版本行插入（仅插入；token UNIQUE 碰撞=IntegrityError 不改签）。"""
        tx.execute(
            f"INSERT INTO versions ({_VERSION_COLUMNS}) VALUES"
            " (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                prepared.version_id, project_id, kind, aggregate_id, prepared.revision,
                prepared.prior_id, prepared.blob_digest, prepared.byte_length,
                prepared.edit_digest, prepared.domain_hash, prepared.token, actor_id,
                prepared.created_at, winning_request_id, prepared.boundary_signature,
                prepared.source_design_version_id, prepared.geometry_fingerprint,
            ),
        )

    def advance_head(
        self, tx: UnitOfWork, *, observed: ObservedHead, new_version_id: str,
        new_revision: int, updated_at: str,
    ) -> int:
        """条件头推进（恰一行守卫：head IS NULL 或 ＝观察值；返回 rowcount）。"""
        if observed.version_id is None:
            cursor = tx.execute(
                "UPDATE aggregates SET head_version_id = ?, head_revision = ?, updated_at = ?"
                " WHERE project_id = ? AND kind = ? AND aggregate_id = ?"
                " AND head_version_id IS NULL",
                (new_version_id, new_revision, updated_at, observed.project_id,
                 observed.kind, observed.aggregate_id),
            )
        else:
            cursor = tx.execute(
                "UPDATE aggregates SET head_version_id = ?, head_revision = ?, updated_at = ?"
                " WHERE project_id = ? AND kind = ? AND aggregate_id = ?"
                " AND head_version_id = ?",
                (new_version_id, new_revision, updated_at, observed.project_id,
                 observed.kind, observed.aggregate_id, observed.version_id),
            )
        return int(cursor.rowcount)

    def register_boundary_interface(
        self, tx: UnitOfWork, *, project_id: str, signature: str,
        interface_digest: str, occurred_at: str,
    ) -> None:
        """边界目录登记（同签名不同接口字节＝损坏隔离；同接口去重跳过）。"""
        row = tx.execute(
            "SELECT interface_digest FROM boundary_catalog"
            " WHERE project_id = ? AND signature = ?",
            (project_id, signature),
        ).fetchone()
        if row is None:
            tx.execute(
                "INSERT INTO boundary_catalog (project_id, signature, interface_digest,"
                " created_at) VALUES (?, ?, ?, ?)",
                (project_id, signature, interface_digest, occurred_at),
            )
        elif str(row[0]) != interface_digest:
            raise StoreIntegrityError(
                f"同签名不同接口字节（boundary_catalog 损坏隔离）：{signature}"
            )

    # ── 授权后字节核验（已提交 ref→CAS；拒绝时不打开不泄露）──────────
    def committed_bytes(self, tx: UnitOfWork, blobs: BlobStore, version: _VersionRow) -> bytes:
        """已提交引用链核验后取版本字节（SQL ref→CAS 实字节→长度一致）。

        同版本已承诺字节不符＝介质损坏（StoreIntegrityError 隔离），不是
        content_changed；SQL 未登记的摘要不得打开（ref 链先于物理读取）。
        """
        row = tx.execute(
            "SELECT byte_length FROM blob_refs WHERE digest = ?", (version.blob_digest,)
        ).fetchone()
        if row is None or int(row[0]) != version.byte_length:
            raise StoreIntegrityError(f"版本引用未登记或长度不符：{version.blob_digest}")
        data = blobs.read_bytes(version.blob_digest)
        if hash_evidence_bytes(data) != version.blob_digest or len(data) != version.byte_length:
            raise StoreIntegrityError(f"已承诺版本字节与摘要不符（介质损坏）：{version.version_id}")
        return data

    # ── 内部 ─────────────────────────────────────────────────────
    def _version_row(self, row: tuple[Any, ...]) -> _VersionRow:
        return _VersionRow(
            version_id=str(row[0]), project_id=str(row[1]), kind=str(row[2]),
            aggregate_id=str(row[3]), revision=int(row[4]),
            prior_id=None if row[5] is None else str(row[5]),
            blob_digest=str(row[6]), byte_length=int(row[7]), edit_digest=str(row[8]),
            domain_hash=str(row[9]), token=str(row[10]), actor_id=str(row[11]),
            created_at=str(row[12]), winning_request_id=str(row[13]),
            boundary_signature=None if row[14] is None else str(row[14]),
            source_design_version_id=None if row[15] is None else str(row[15]),
            geometry_fingerprint=None if row[16] is None else str(row[16]),
        )
