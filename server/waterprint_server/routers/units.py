"""单元元数据端点：GET /api/units + GET /api/assumptions + GET /api/constraints（静态只读目录）。

输入:  无（静态 catalog——units/assumptions 服务层 lru_cache 直投；constraints
      经 ctx.settings.data_dir 装载 kb——CP1 D4）
输出:  UnitCatalog/AssumptionCatalog/ConstraintCatalog（服务层冻结模型——response_model 直用）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（META1 D2 2026-08-29；镜像测试 server/tests/routers/test_units.py）
#
# 【端点集（v1 冻结）】
#   GET /api/units         单元目录（36 条=32 包+4 内置 kind——params 批
#                          manifest 字段渲染与 canvas 流体色/中文名/摘要
#                          数据面前置）
#   GET /api/assumptions   设计假设清单（21 条——registry 代码即数据投影）
#   GET /api/constraints    约束知识库目录（kb 装载投影——条目数以数据包
#                          约束库为准不冻数量口径，b29 AUDIT-#29b；CP1 D4：
#                          ConstraintPicker 数据面；data_dir 经
#                          app.state.ctx[settings 真源]）
#
# 【行为规格】
#   R1 静态只读：units/assumptions 无请求参数无 ctx；constraints 经
#      app.state.ctx 取 data_dir（CP1 例外——kb 装载面，D6 不分页同款）
#      单例直投——router 零 if 零业务（≤150 行）。
#   R2 响应模型=服务层冻结 pydantic 模型（SceneGraph 先例：经 services
#      再导出——禁协议层重复声明漂移面）。
#   R3 确定性：双 GET sort_keys 字节同（服务层 R4 继承——端点测试常驻）。
#
# 【测试要求】路由集恰三件（/units、/assumptions、/constraints——WPR-06
#    更正：CP1 D5 +1 扩面后实际为三端点，镜像测试 _EXPECTED 同为三元组）、
#    200 形态（36 单元/21 假设/端口表）、双跑字节同。
#
# 【参照】META1 简报 D2/D3/D6；scene.py 同构（FE1 D1）
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from fastapi import APIRouter, Request

from waterprint_server.services import constraints as constraints_service
from waterprint_server.services import units as service
from waterprint_server.services.constraints import ConstraintCatalog
from waterprint_server.services.units import AssumptionCatalog, UnitCatalog

# 三端点同路由器（路由集恰三件，WPR-06 更正）：prefix=/api 母面承载
# /api/units、/api/assumptions 与 /api/constraints 三冻结路径共用
# tags=["units"]（META1 D2 端点范围＋CP1 D5 +1 扩面）。
router = APIRouter(prefix="/api", tags=["units"])


@router.get("/units", response_model=UnitCatalog)
async def list_units() -> UnitCatalog:
    """单元目录（32 包+4 内置 kind；unit_id 序+内置排末——D1/D5/D6）。"""
    return service.list_units()


@router.get("/assumptions", response_model=AssumptionCatalog)
async def list_assumptions() -> AssumptionCatalog:
    """设计假设清单（21 条 registry 声明序——六字段取五，D2/D6）。"""
    return service.list_assumptions()


@router.get("/constraints", response_model=ConstraintCatalog)
async def list_constraints(request: Request) -> ConstraintCatalog:
    """约束知识库目录（kb 声明序——CP1 D4/D6；data_dir 经 ctx；条目数以数据包约束库为准）。"""
    ctx = request.app.state.ctx
    return constraints_service.list_constraints(ctx.settings.data_dir)
