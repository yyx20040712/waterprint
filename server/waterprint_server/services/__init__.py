"""服务层包根：用例编排（每用例一文件，只调 core L4，禁 import fastapi）。

输入:  routers 传入的服务请求（纯数据）+ ServiceContext（装配束）
输出:  领域结果（core 产出 + 任务状态）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（骨架冻结）
#
# 【六个服务文件】projects（项目 IO 用例）/ calculation（计算与方案
#   应用）/ enumeration（枚举用例）/ exports（导出用例）/ scene
#   （三维场景图用例——FE1：最近结果集→core build_scene 纯投影）/
#   units（单元目录+假设清单用例——META1：静态只读 catalog 投影）。
# 【铁律】服务文件禁止 import fastapi/starlette（分层 §13.4）；
#   core 调用只经 waterprint.app（L4 正门）；事务性编排
#   （方案应用原子写）在本层实现。
# 【ServiceContext】（SERVER 2026-08-26 实装注记）服务函数为模块级
#   公开面（镜像测试 getattr 契约），首参统一 ServiceContext——
#   create_app 每次构建新束挂 app.state（工厂可重复构建无全局状态，
#   main.py R1）；tasks 数据区=exports_dir/tasks（结果/行文件/取消
#   标记，§16 A6 任务产物目录语义）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # S4b（C-14 2026-11-24）：三类型仅用于注解（ postponed evaluation），
    # 移入 TYPE_CHECKING 块——包根零运行期重 import，使 services 下新主干
    # 文档模块（openapi_catalog/openapi_schema 等）的 AST import 闭包不再
    # 经 jobs 链触达 waterprint.app（闭包 source 门 fail-closed；运行期
    # 行为零变化，Manager/Settings/SseLimiter 无人从本包根取名）。
    from waterprint_server.jobs.manager import Manager
    from waterprint_server.settings import Settings
    from waterprint_server.sse_limits import SseLimiter


@dataclass(frozen=True)
class ServiceContext:
    """服务装配束（每 app 一份；禁模块级可变全局——main R1 工厂可重复）。"""

    settings: Settings
    manager: Manager
    # R1-2（AU-2 接线 2026-08-26）：领域异常名→HTTP 码名义表经 main 注入
    # （fastapi/status 面 main 独占——services 禁 import fastapi，数值经
    # 注入流动而非字面量）；TaskStatus 消费面回填结构化 error_code。
    domain_error_codes: Mapping[str, int] = field(default_factory=dict)
    # B6（SSE 治理 2026-09-06）：四维限流器（events 两端点建连/订阅面；
    # None=不限流——直调测试装配束/旧构造面兼容；sse_limits 零 fastapi
    # 依赖，本层 import 不破「services 禁 fastapi」铁律）。
    sse_limiter: SseLimiter | None = None

    @property
    def projects_dir(self) -> Path:
        """项目文件基点（R1 路径安全：一切项目路径经 safe_child 拼接）。"""
        return self.settings.projects_dir

    @property
    def exports_dir(self) -> Path:
        """导出产物基点。"""
        return self.settings.exports_dir

    @property
    def artifacts_dir(self) -> Path:
        """任务产物区（结果 serialize/枚举行 feather/取消标记，§16 A6）。"""
        return self.settings.exports_dir / "tasks"

    @property
    def cancel_dir(self) -> Path:
        """取消标记区（协作令牌文件面）。"""
        return self.artifacts_dir / "cancel"

    @property
    def templates_dir(self) -> Path:
        """Excel 模板包基点（data/templates，UF-16 模板录入批）。"""
        return self.settings.data_dir / "templates"
