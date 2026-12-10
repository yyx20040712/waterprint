"""WP1 server_contracts 契约自检测试：启动期三轴（反射轴／清单轴／合并轴）（S4b，C-14）。

覆盖:  api-contract §6（启动期自检扩展为分轴——各轴独立断言，漂移仍启动失败）；
       implementation-plan §5.1；方案 §7.1；C-14 追裁（三轴＝反射 47 既有和式／清单 37
       白名单常量／合并 84 二者之和；不设路径数断言，路径数由 dump 摘要行与
       test_api_contract.py 承载）。main.py 的镜像测试 server/tests/test_app_factory.py
       是锁定件（零改动），自检的失败路径由本件覆盖。
期望来源: 三轴期望取字面量 47／37／84 与失败消息里的轴名；不取自 main.py 的常量。
授权注记链: U-2 2026-11-23 → api-contract AC-5 → 主控裁定 C-14。
执行:  cd server && uv run pytest -c pyproject.toml --noconftest ../core/tests/server_contracts
       （同步用例、不用 conftest fixture；TestClient 不进 with——不触发 lifespan）。
"""

from __future__ import annotations

import importlib
from typing import Any

import pytest
from waterprint_server.services.openapi_schema import merge_openapi

_main = importlib.import_module("waterprint_server.main")
# 自检函数是 main.py 的模块私有名（镜像测试锁定，失败路径在本件直调——测试面私有访问先例）
_self_check = _main._contract_self_check  # noqa: SLF001

EXPECTED_REFLECTED = 47
EXPECTED_DECLARED = 40  # WP2-b2（ADR-041）：37→40（#37～#39）
EXPECTED_MERGED = 87


class _FakeApp:
    """openapi() 返回给定文档的最小 app 替身（自检只调 openapi()）。"""

    def __init__(self, document: dict[str, Any]) -> None:
        self._document = document

    def openapi(self) -> dict[str, Any]:
        return self._document


def _synthetic_reflection(operations: int) -> dict[str, Any]:
    """形状合规的合成反射文档：operations 条旧面操作，路径与 operationId 均不撞新段。"""
    return {
        # WP2-b1 C-15/D1 迁移：OPENAPI_VERSION=3.2.0 后合成反射面须随迁，
        # 否则 merge 形状检查先于合并轴断言拒绝（红=test_merged_axis，在档）。
        "openapi": "3.2.0",
        "info": {"title": "合成反射面", "version": "0.1.0"},
        "paths": {
            f"/api/legacy/{number}": {"get": {"operationId": f"legacyOp{number}"}}
            for number in range(operations)
        },
        "components": {
            "schemas": {},
            "securitySchemes": {
                "httpBearer": {"type": "http", "scheme": "bearer"},
                "sseTokenQuery": {"type": "apiKey", "in": "query", "name": "token"},
            },
        },
    }


def test_real_app_passes_the_three_axes() -> None:
    """生产 app：三轴全过（47＋40＝87），自检返回 None。"""
    assert _self_check(_main.app) is None
    assert EXPECTED_MERGED == EXPECTED_REFLECTED + EXPECTED_DECLARED


@pytest.mark.parametrize("operations", [EXPECTED_REFLECTED - 1, EXPECTED_REFLECTED + 1])
def test_reflection_axis_rejects_operation_count_drift(operations: int) -> None:
    """反射轴：旧面操作数偏离既有和式即启动失败（消息写明轴名与端点数）。"""
    with pytest.raises(RuntimeError, match=f"契约自检失败（反射轴）：端点集 {operations} != 47"):
        _self_check(_FakeApp(_synthetic_reflection(operations)))


def test_declared_axis_rejects_declared_count_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    """清单轴：新段操作数偏离白名单常量即启动失败。"""
    monkeypatch.setattr(_main, "EXPECTED_DECLARED_OPERATIONS", EXPECTED_DECLARED - 1)
    with pytest.raises(RuntimeError, match="契约自检失败（清单轴）：声明操作数 40 != 39"):
        _self_check(_FakeApp(_synthetic_reflection(EXPECTED_REFLECTED)))


def test_merged_axis_rejects_merged_count_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    """合并轴：合并操作数偏离「反射＋清单」即启动失败。"""

    def leaky_merge(reflected: dict[str, Any]) -> dict[str, Any]:
        merged = merge_openapi(reflected)
        del merged["paths"]["/api/v2/meta"]["get"]  # 移走恰一个操作（#36）；尾路径 settings 有两方法，禁 popitem
        return merged

    monkeypatch.setattr(_main, "merge_openapi", leaky_merge)
    with pytest.raises(RuntimeError, match="契约自检失败（合并轴）：合并操作数 86 != 87"):
        _self_check(_FakeApp(_synthetic_reflection(EXPECTED_REFLECTED)))
