"""WP2 存储切片契约测试：历史 16 操作＋事件生效锚的并集全等与证据锚核。

输入:  server/waterprint_server/municipal.create_app 真实工厂、入库
       api-contracts/openapi.json 与运行清单 municipal-implemented.toml（期望
       端独立读取）、wp2_parity_support 三层比较器、内存变异样本（单错变异
       只施加于内存样本，真实仓只读）
输出:  断言——16 存储操作逐 ID 与唯一 OpenAPI 的 L1（挂载恰等）/L2（原始字
       段先行＋归一全等）/L3（可达闭包/安全方案同形）全等；单错变异可定位；
       D/I/C/A 独立摘录核（清单=独立历史 16＋事件切片生效锚精确并集——W4
       只加 pullEventLog、W5 增 getEventStream；S 锚逐字、提供方恰等）
"""

# ══════════════════════════════════════════════════════════════════
# 规格：docs/norms/municipal-storage.md PAR3 待生效段的 W2 批切片核（WP2-B3
# 设计 §6.2 C 行；§5 表逐行承诺）。语义与 wp2_parity_support 同源（复用其
# D 索引/L1/L2/L3 断言）；变异红证=单错必须被定位（闭包/组件级），不空集
# 判绿。执行环境：server venv ＋ --noconftest（L 通道）；无网络 I/O。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import sys
from copy import deepcopy
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp2_openapi_compare import l3_operation_findings  # noqa: E402
from wp2_parity_support import (  # noqa: E402
    _expected_mounts,
    _inventory,
    _l1_findings,
    _l2_findings,
    _l3_findings,
    _operation_index,
    _production_app,
    _stored,
)

# W2 八 ID＋W3 三 ID＋W4 五 ID（§5 表 S 定位——恰 16 个逐字 ID，全上线）。
# 事件切片生效锚（§8.1 W4 CHANGE——手排逐字，不从清单自算批准集合；W5 增
# getEventStream 后并集扩一）。
STORAGE_OPERATION_IDS = (
    "createProject", "listProjects", "getProject", "createProcessDesign",
    "listProcessDesigns", "createCase", "listCases", "createSiteLayout",
    "publishDesignRevision", "getDesignRevision", "getDesignRevisionContent",
    "publishCaseVersion", "getCaseVersion", "getCaseVersionContent",
    "publishSiteLayoutRevision", "getLayoutRevision",
)
_APPROVED_ANCHORS = {
    "createProject": "server/tests/wp2/test_storage.py::test_create_project",
    "listProjects": "server/tests/wp2/test_pagination.py::test_list_projects",
    "getProject": "server/tests/wp2/test_storage.py::test_get_project_snapshot",
    "createProcessDesign": "server/tests/wp2/test_storage.py::test_create_process_design",
    "listProcessDesigns": "server/tests/wp2/test_pagination.py::test_list_process_designs",
    "createCase": "server/tests/wp2/test_storage.py::test_create_case",
    "listCases": "server/tests/wp2/test_pagination.py::test_list_cases",
    "createSiteLayout": "server/tests/wp2/test_storage.py::test_create_site_layout",
    "publishDesignRevision": "server/tests/wp2/test_versions.py::test_publish_design_revision",
    "getDesignRevision": "server/tests/wp2/test_versions.py::test_get_design_revision",
    "getDesignRevisionContent": "server/tests/wp2/test_versions.py::test_get_design_content",
    "publishCaseVersion": "server/tests/wp2/test_versions.py::test_publish_case_version",
    "getCaseVersion": "server/tests/wp2/test_versions.py::test_get_case_version",
    "getCaseVersionContent": "server/tests/wp2/test_versions.py::test_get_case_content",
    "publishSiteLayoutRevision":
        "server/tests/wp2/test_versions.py::test_publish_layout_revision",
    "getLayoutRevision": "server/tests/wp2/test_versions.py::test_get_layout_revision",
}
# W4/W5 事件切片生效锚（与真实实现同一逻辑单元登记——非预挂桩）。
EVENT_EFFECTIVE_ANCHORS = {
    "getEventStream": "server/tests/wp2/test_event_replay.py::test_get_event_stream",
    "pullEventLog": "server/tests/wp2/test_event_replay.py::test_pull_event_log",
}
_APPROVED_ALL_ANCHORS = {**_APPROVED_ANCHORS, **EVENT_EFFECTIVE_ANCHORS}


@pytest.mark.parametrize("operation_id", STORAGE_OPERATION_IDS)
def test_storage_operation_equals_contract(operation_id: str) -> None:
    """真工厂实际上下文与唯一 OpenAPI：该操作整套 L1/L2/L3 全等（空 findings）。"""
    stored = _stored()
    ids = tuple(_inventory()["implemented"])
    expected = _expected_mounts(stored, ids)
    app = _production_app()
    assert _l1_findings(app, expected) == []
    assert _l2_findings(app, stored, (operation_id,)) == []
    assert _l3_findings(app, stored, (operation_id,)) == []


def test_approved_storage_slice_and_evidence() -> None:
    """独立摘录核 D/I/C/A 与 S 锚（生效并集）；单错变异（内存样本）必被定位。"""
    stored = _stored()
    implemented = dict(_inventory()["implemented"])
    # I：独立历史 16＋事件切片生效锚精确并集（W4 恰加 pullEventLog），值逐字
    # 为已批 S 锚（仓根相对 nodeid），锚文件真实含该用例。
    assert set(implemented) == set(STORAGE_OPERATION_IDS) | set(EVENT_EFFECTIVE_ANCHORS)
    for operation_id, anchor in _APPROVED_ALL_ANCHORS.items():
        assert implemented[operation_id] == anchor
        relative, node = anchor.split("::")
        source = (REPO_ROOT / relative).read_text(encoding="utf-8")
        assert f"def {node}(" in source  # S 锚=可独立收集的真实正向用例
    # D：历史 16＋事件生效锚逐个 (METHOD, path) 与入库段全等（键集超集=其余操作仍在册）。
    index = _operation_index(stored)
    for operation_id in _APPROVED_ALL_ANCHORS:
        method, path = index[operation_id]
        assert stored["paths"][path][method.lower()]["operationId"] == operation_id
    # C：静态提供方（project_router＋version_router＋event_router）显式 ID
    # 恰等生效并集（先查实际生产提供方与 D[I]——装配双向核对同源）。
    from waterprint_server.municipal_assembly import provider_index
    from waterprint_server.routers.municipal_event_routes import event_router
    from waterprint_server.routers.municipal_projects import project_router
    from waterprint_server.routers.municipal_versions import version_router

    assert set(provider_index((project_router, version_router))) == set(STORAGE_OPERATION_IDS)
    assert set(provider_index((event_router,))) == set(EVENT_EFFECTIVE_ANCHORS)
    providers = provider_index((project_router, version_router, event_router))
    assert set(providers) == set(STORAGE_OPERATION_IDS) | set(EVENT_EFFECTIVE_ANCHORS)
    # A：成品挂载恰等于 D[I]（L1 全等由参数化用例承载；此处核投影键集）。
    assert _expected_mounts(stored, tuple(implemented)) == _expected_mounts(
        stored, tuple(_APPROVED_ALL_ANCHORS)
    )
    # 单错变异定位（内存样本）：可达闭包不等与同名组件不同形各一，必非空。
    app = _production_app()
    method, path = index["createProject"]
    document = app.openapi()
    closure_broken = deepcopy(document)
    closure_broken["paths"][path][method.lower()]["responses"]["200"]["content"][
        "application/json"
    ]["schema"] = {"$ref": "#/components/schemas/GhostSchema"}
    findings, _, _ = l3_operation_findings(
        "createProject", closure_broken, stored, method, path
    )
    assert findings and any("断链" in finding and "GhostSchema" in finding for finding in findings)
    component_drift = deepcopy(document)
    component_drift["components"]["schemas"]["Project"]["properties"]["rogue"] = {"type": "string"}
    findings, _, _ = l3_operation_findings(
        "createProject", component_drift, stored, method, path
    )
    assert findings and any("同名组件不同形" in finding and "Project" in finding for finding in findings)
