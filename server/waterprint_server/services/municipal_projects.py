"""municipal 项目与稳定身份仓储：原子建项目/三类子身份、列表 seek 与 DTO 投影。

输入:  打开的读/写 UnitOfWork（同一实例）；调用方重查过的授权主体与幂等四
       元组（回执编排归 routers 胶水——本件只做同一写事务内的行级操作与
       同一读事务内的投影）
输出:  ProjectRepository（born_ord/建项目/建聚合/查询/快照投影）；
       ProjectRow/AggregateRow（行投影，含三族头 head_version_id——B4 §3.3）；
       create_aggregate（#4/9/14 三类子身份建面）；Detail/Page 模型组装
       （内外水位同一读事务——§3.2/§5）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §3.2/§5/§5.2——镜像测试 server/tests/wp2/
# test_storage.py（ST 锚）与 test_pagination.py（PG）；禁 import fastapi）
# 【建面】#1 原子建 Project+所有者授权（project_access owner 行 can_write=1
#   ——创建事务内、与项目行同 commit；不推进 actor_acl_epoch：#1 自动授权
#   新生对象不使翻页者 cursor 失效）＋born_ord 取 insert_clock 单行
#   UPDATE…RETURNING；#4/9/14 建稳定聚合身份（kind=ProcessDesign/Case/
#   SiteLayout，空版本清单/null 头、不发事件、#14 无标签输入存空串）。
# 【列表】固定序 created_at ASC, id ASC；首屏上界 B=insert_clock（同一读快
#   照），续页 born_ord<=B AND (created_at,id)>(last)；LIMIT limit+1、末页
#   next_cursor:null、无 OFFSET；#2 全局序索引 seek＋owner/EXISTS 精确 ACL
#   （索引见 002_versions.sql——projects_created_id/aggregates_listing）。
# 【快照】#3 项目行+三种子索引（各自按 ID 稳定排序）+内外水位同一读事务；
#   三族头按显式版本 ID 填（head_version_id——布局头是布局修订 ID，不是成员
#   ID；head_revision 数字不充当 ID）；非空头经同条 SQL 相关 EXISTS 五项核
#   （versions 的 version_id/project_id/kind/aggregate_id/revision 同匹配
#   ——002 复合外键只约束父 ID+修订号，不能证明 ID 匹配），错配=
#   StoreIntegrityError 损坏隔离，不把断链当空头、不以筛选条件丢掉空头或
#   坏头（WP2-B4 设计 §3.3；镜像 test_event_snapshots.py）；未发布空父保留
#   成员且值 null；本批无 Run/AI/Artifact——三清单恒空（空壳不发事件，
#   不增水位）。
# 【ID/时间】显式 ID=服务器 UUIDv4 小写连字符；时间=UTC 六位小数 Z 形态；
#   领域 schema_version 沿 L0 领域模型登记值 "1.0.0"（非工程数值）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from waterprint.contracts.case_schema import Case
from waterprint.contracts.design_schema import ProcessDesign, Project

from waterprint_server.services.municipal_runtime import StoreIntegrityError
from waterprint_server.services.municipal_uow import UnitOfWork
from waterprint_server.services.openapi_models import (
    CaseDetail,
    CaseIndexItem,
    CaseSummary,
    CaseSummaryPage,
    ProcessDesignDetail,
    ProcessDesignIndexItem,
    ProcessDesignSummary,
    ProcessDesignSummaryPage,
    ProjectDetail,
    ProjectSnapshotIndex,
    ProjectSummary,
    ProjectSummaryPage,
    SiteLayoutDetail,
    SiteLayoutIndexItem,
)

__all__ = ["AggregateRow", "ProjectRepository", "ProjectRow", "create_aggregate"]

_KIND_DESIGN: Final[str] = "ProcessDesign"
_KIND_CASE: Final[str] = "Case"
_KIND_LAYOUT: Final[str] = "SiteLayout"
_CLOCK_ROW_ID: Final[int] = 0  # 单行表固定主键（schema 代号）
_DOMAIN_SCHEMA_VERSION: Final[str] = "1.0.0"  # L0 领域模型登记值（events 先例）
_EMPTY_LABEL: Final[str] = ""  # #14 无标签输入（不造持久域属性——§3.2）


def _utc_now() -> str:
    """UTC 六位小数 Z 时间戳（migration applied_at 同形态）。"""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass(frozen=True)
class ProjectRow:
    """projects 行投影（#1 建面返回与 #2/#3 读面共用）。"""

    project_id: str
    owner_id: str
    label_zh: str
    created_at: str
    updated_at: str
    born_ord: int

    @property
    def member_id(self) -> str:
        """稳定集合成员键（#2 游标 last_id——§5.2）。"""
        return self.project_id


@dataclass(frozen=True)
class AggregateRow:
    """aggregates 行投影（#4/9/14 建面返回与 #3/#5/#10 读面共用）。"""

    aggregate_id: str
    project_id: str
    kind: str
    label_zh: str
    created_at: str
    updated_at: str
    born_ord: int
    head_revision: int | None
    head_version_id: str | None  # 三族索引头（显式版本 ID；空父 None——§3.3）

    @property
    def member_id(self) -> str:
        """稳定集合成员键（#5/#10 游标 last_id——§5.2）。"""
        return self.aggregate_id


def create_aggregate(  # §5 冻结命令签名（tx+四域参）
    uow: UnitOfWork, *, project_id: str, kind: str, label_zh: str, occurred_at: str
) -> AggregateRow:
    """#4/9/14 三类子身份建面（写事务内；空版本清单/null 头、零事件）。"""
    return ProjectRepository().create_aggregate(
        uow, project_id=project_id, kind=kind, label_zh=label_zh, occurred_at=occurred_at
    )


class ProjectRepository:
    """项目与稳定身份仓储（行级操作+seek 查询+DTO 投影；无状态）。"""

    # ── 计数器与建面 ──────────────────────────────────────────────
    def next_born_ord(self, uow: UnitOfWork) -> int:
        """稳定集合成员序（insert_clock 单行 UPDATE…RETURNING——§5.2）。"""
        row = uow.execute(
            "UPDATE insert_clock SET generation = generation + 1 WHERE id = ? RETURNING generation",
            (_CLOCK_ROW_ID,),
        ).fetchone()
        if row is None:
            raise StoreIntegrityError("insert_clock 种子行缺失——存储根异常（设计 §3.2）")
        return int(row[0])

    def insert_clock_value(self, uow: UnitOfWork) -> int:
        """首屏上界 B（同一读快照内读取；不是事件水位——§5.2）。"""
        row = uow.execute(
            "SELECT generation FROM insert_clock WHERE id = ?", (_CLOCK_ROW_ID,)
        ).fetchone()
        if row is None:
            raise StoreIntegrityError("insert_clock 种子行缺失——存储根异常（设计 §3.2）")
        return int(row[0])

    def create_project(  # §5 冻结命令签名（tx+三域参）
        self, uow: UnitOfWork, *, actor_id: str, label_zh: str, occurred_at: str
    ) -> ProjectRow:
        """#1 原子建项目+所有者授权（同一写事务；回执由调用方同事务落）。"""
        project_id = str(uuid.uuid4())
        born_ord = self.next_born_ord(uow)
        uow.execute(
            "INSERT INTO projects (project_id, owner_id, label_zh, created_at, updated_at,"
            " born_ord) VALUES (?, ?, ?, ?, ?, ?)",
            (project_id, actor_id, label_zh, occurred_at, occurred_at, born_ord),
        )
        uow.execute(
            "INSERT INTO project_access (actor_id, project_id, can_write) VALUES (?, ?, 1)",
            (actor_id, project_id),
        )
        return ProjectRow(
            project_id=project_id,
            owner_id=actor_id,
            label_zh=label_zh,
            created_at=occurred_at,
            updated_at=occurred_at,
            born_ord=born_ord,
        )

    def create_aggregate(
        self, uow: UnitOfWork, *, project_id: str, kind: str, label_zh: str, occurred_at: str
    ) -> AggregateRow:
        """#4/9/14 建稳定聚合身份（空版本清单/null 头；零事件——§3.4）。"""
        aggregate_id = str(uuid.uuid4())
        born_ord = self.next_born_ord(uow)
        uow.execute(
            "INSERT INTO aggregates (aggregate_id, project_id, kind, label_zh, created_at,"
            " updated_at, born_ord, head_version_id, head_revision)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL)",
            (aggregate_id, project_id, kind, label_zh, occurred_at, occurred_at, born_ord),
        )
        return AggregateRow(
            aggregate_id=aggregate_id,
            project_id=project_id,
            kind=kind,
            label_zh=label_zh,
            created_at=occurred_at,
            updated_at=occurred_at,
            born_ord=born_ord,
            head_revision=None,
            head_version_id=None,
        )

    # ── 读面 ──────────────────────────────────────────────────────
    def project_row(self, uow: UnitOfWork, project_id: str) -> ProjectRow | None:
        row = uow.execute(
            "SELECT project_id, owner_id, label_zh, created_at, updated_at, born_ord"
            " FROM projects WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        if row is None:
            return None
        return ProjectRow(
            project_id=str(row[0]), owner_id=str(row[1]), label_zh=str(row[2]),
            created_at=str(row[3]), updated_at=str(row[4]), born_ord=int(row[5]),
        )

    _AGGREGATE_SELECT: Final[str] = (
        "SELECT aggregate_id, project_id, kind, label_zh, created_at, updated_at,"
        " born_ord, head_revision, head_version_id,"
        " EXISTS (SELECT 1 FROM versions v WHERE v.version_id = aggregates.head_version_id"
        " AND v.project_id = aggregates.project_id AND v.kind = aggregates.kind"
        " AND v.aggregate_id = aggregates.aggregate_id"
        " AND v.revision = aggregates.head_revision) AS head_verified"
        " FROM aggregates"
    )

    def aggregates_by_kind(self, uow: UnitOfWork, project_id: str, kind: str) -> list[AggregateRow]:
        """项目内一种类的全部聚合（按 ID 稳定排序——#3 子索引；空头保留）。"""
        rows = uow.execute(
            self._AGGREGATE_SELECT + " WHERE project_id = ? AND kind = ?"
            " ORDER BY aggregate_id",
            (project_id, kind),
        ).fetchall()
        return [self._aggregate_row(row) for row in rows]

    def visible_project_page(  # noqa: PLR0913  # §5.2 seek 签名（作用域+边界+页长）
        self, uow: UnitOfWork, *, actor_id: str, upper_ord: int,
        after_at: str | None, after_id: str | None, limit: int,
    ) -> tuple[list[ProjectRow], bool]:
        """#2 seek 页（owner/EXISTS 精确 ACL；LIMIT limit+1 探末页）。"""
        rows = uow.execute(
            "SELECT project_id, owner_id, label_zh, created_at, updated_at, born_ord"
            " FROM projects WHERE born_ord <= ?"
            " AND (created_at, project_id) > (?, ?)"
            " AND (owner_id = ? OR EXISTS (SELECT 1 FROM project_access"
            " WHERE actor_id = ? AND project_id = projects.project_id))"
            " ORDER BY created_at, project_id LIMIT ?",
            (upper_ord, after_at or "", after_id or "", actor_id, actor_id, limit + 1),
        ).fetchall()
        has_more = len(rows) > limit
        return [self._project_row(row) for row in rows[:limit]], has_more

    def aggregate_page(  # noqa: PLR0913  # §5.2 seek 签名（作用域+边界+页长）
        self, uow: UnitOfWork, *, project_id: str, kind: str, upper_ord: int,
        after_at: str | None, after_id: str | None, limit: int,
    ) -> tuple[list[AggregateRow], bool]:
        """#5/#10 seek 页（项目/种类过滤；LIMIT limit+1 探末页）。"""
        rows = uow.execute(
            self._AGGREGATE_SELECT
            + " WHERE project_id = ? AND kind = ? AND born_ord <= ?"
            " AND (created_at, aggregate_id) > (?, ?)"
            " ORDER BY created_at, aggregate_id LIMIT ?",
            (project_id, kind, upper_ord, after_at or "", after_id or "", limit + 1),
        ).fetchall()
        has_more = len(rows) > limit
        return [self._aggregate_row(row) for row in rows[:limit]], has_more

    # ── DTO 投影（内外水位同一读事务——§3.2）───────────────────────
    def project_detail(self, row: ProjectRow, uow: UnitOfWork, watermark: int) -> ProjectDetail:
        """#3 项目详情（三种子索引+资源清单；调用方保证同读事务）。"""
        designs = self.aggregates_by_kind(uow, row.project_id, _KIND_DESIGN)
        cases = self.aggregates_by_kind(uow, row.project_id, _KIND_CASE)
        layouts = self.aggregates_by_kind(uow, row.project_id, _KIND_LAYOUT)
        return ProjectDetail(
            snapshot_seq=watermark,
            project=self._project_model(row, designs, cases, layouts),
            project_snapshot_index=ProjectSnapshotIndex(
                snapshot_seq=watermark,
                process_designs=[
                    ProcessDesignIndexItem(process_design_id=item.aggregate_id,
                                           current_revision_id=item.head_version_id)
                    for item in designs
                ],
                cases=[
                    CaseIndexItem(case_id=item.aggregate_id,
                                  current_version_id=item.head_version_id)
                    for item in cases
                ],
                site_layouts=[
                    SiteLayoutIndexItem(site_layout_id=item.aggregate_id,
                                        current_revision_id=item.head_version_id)
                    for item in layouts
                ],
            ),
        )

    def site_layout_detail(
        self, row: AggregateRow, project_id: str, watermark: int
    ) -> SiteLayoutDetail:
        """#14 详情（head:null——不建空版本，C-14 Q2）。"""
        return SiteLayoutDetail(
            snapshot_seq=watermark, site_layout_id=row.aggregate_id,
            project_id=project_id, head=None,
        )

    def process_design_detail(self, row: AggregateRow, watermark: int) -> ProcessDesignDetail:
        """#4 详情（空版本清单/null 头）。"""
        return ProcessDesignDetail(
            snapshot_seq=watermark,
            process_design=ProcessDesign(
                schema_version=_DOMAIN_SCHEMA_VERSION,
                design_id=row.aggregate_id,
                project_id=row.project_id,
                label_zh=row.label_zh,
                design_revision_ids=[],
                head_revision=None,
                created_at=row.created_at,
                updated_at=row.updated_at,
            ),
        )

    def case_detail(self, row: AggregateRow, watermark: int) -> CaseDetail:
        """#9 详情（空版本清单/null 头）。"""
        return CaseDetail(
            snapshot_seq=watermark,
            case=Case(
                schema_version=_DOMAIN_SCHEMA_VERSION,
                case_id=row.aggregate_id,
                project_id=row.project_id,
                label_zh=row.label_zh,
                case_version_ids=[],
                head_revision=None,
                created_at=row.created_at,
                updated_at=row.updated_at,
            ),
        )

    def project_summary_page(
        self, rows: list[ProjectRow], watermark: int, next_cursor: str | None
    ) -> ProjectSummaryPage:
        return ProjectSummaryPage(
            snapshot_seq=watermark,
            items=[
                ProjectSummary(
                    project_id=row.project_id, label_zh=row.label_zh,
                    created_at=row.created_at, updated_at=row.updated_at,
                )
                for row in rows
            ],
            next_cursor=next_cursor,
        )

    def process_design_summary_page(
        self, rows: list[AggregateRow], project_id: str, watermark: int, next_cursor: str | None
    ) -> ProcessDesignSummaryPage:
        return ProcessDesignSummaryPage(
            snapshot_seq=watermark,
            items=[
                ProcessDesignSummary(
                    design_id=row.aggregate_id, project_id=project_id, label_zh=row.label_zh,
                    head_revision=row.head_revision, created_at=row.created_at,
                    updated_at=row.updated_at,
                )
                for row in rows
            ],
            next_cursor=next_cursor,
        )

    def case_summary_page(
        self, rows: list[AggregateRow], project_id: str, watermark: int, next_cursor: str | None
    ) -> CaseSummaryPage:
        return CaseSummaryPage(
            snapshot_seq=watermark,
            items=[
                CaseSummary(
                    case_id=row.aggregate_id, project_id=project_id, label_zh=row.label_zh,
                    head_revision=row.head_revision, created_at=row.created_at,
                    updated_at=row.updated_at,
                )
                for row in rows
            ],
            next_cursor=next_cursor,
        )

    def _project_model(
        self, row: ProjectRow, designs: list[AggregateRow],
        cases: list[AggregateRow], layouts: list[AggregateRow],
    ) -> Project:
        """L0 Project（#3 详情内层；三清单从子关系投影——本批 Run/AI/Artifact 恒空）。"""
        return Project(
            schema_version=_DOMAIN_SCHEMA_VERSION,
            project_id=row.project_id,
            label_zh=row.label_zh,
            created_at=row.created_at,
            updated_at=row.updated_at,
            design_ids=[item.aggregate_id for item in designs],
            case_ids=[item.aggregate_id for item in cases],
            layout_ids=[item.aggregate_id for item in layouts],
            run_ids=[],
            ai_session_ids=[],
            artifact_ids=[],
        )

    # ── 内部 ──────────────────────────────────────────────────────
    def _project_row(self, row: tuple[Any, ...]) -> ProjectRow:
        return ProjectRow(
            project_id=str(row[0]), owner_id=str(row[1]), label_zh=str(row[2]),
            created_at=str(row[3]), updated_at=str(row[4]), born_ord=int(row[5]),
        )

    def _aggregate_row(self, row: tuple[Any, ...]) -> AggregateRow:
        """行投影＋头核验（非空头五项失配=损坏——不把断链当空头，§3.3）。"""
        head_version_id = None if row[8] is None else str(row[8])
        if head_version_id is not None and not int(row[9]):
            raise StoreIntegrityError(
                "聚合版本头与 versions 行五项失配——存储损坏（设计 §3.3；不把断链当空头）"
            )
        return AggregateRow(
            aggregate_id=str(row[0]), project_id=str(row[1]), kind=str(row[2]),
            label_zh=str(row[3]), created_at=str(row[4]), updated_at=str(row[5]),
            born_ord=int(row[6]),
            head_revision=None if row[7] is None else int(row[7]),
            head_version_id=head_version_id,
        )
