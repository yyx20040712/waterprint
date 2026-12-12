"""municipal 稳定集合分页实发（PG 六 nodeid）：三列表、固定集合、游标越域、执行计划。

输入:  真实工厂进程内 TestClient＋独立只读连接（同根惯例显式导入
       test_storage.py 私有上下文——不 import 其他 test_* 函数、不加 conftest、
       不重复收集）；手排行直接构造（独立 SQL——不经生产判定反算）
输出:  断言——期望唯一登记处=docs/norms/municipal-storage.md PAGE 生效段
       （同 timestamp 不同 ID 手排、迟到插入与权限边界、逐页序列/签名拒绝、
       EXPLAIN QUERY PLAN 无大 OFFSET/无无谓临时排序）
"""

# ══════════════════════════════════════════════════════════════════
# 规格：norms PAGE 生效段（设计 §5.2）。签名文件时点判据（§7 W2）：反射/
# 启动/未授权读取均不建签名文件；首次确需签发才在重验 state 路径建/取用；
# store 中无密钥；state 目录换链接或权限不安全→不发 cursor、受保 503、
# 链接目标零写入。成员边界=insert_clock（不是事件水位）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import contextlib
import re
import shutil
import sqlite3
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path as _Path

sys.path.insert(0, str(_Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）

import pytest
from fastapi.testclient import TestClient
from test_storage import W2_TOKEN, _settings, _sql

from waterprint_server.municipal import create_app
from waterprint_server.services.municipal_access import DeploymentCredentials

_AUTH = [("authorization", f"Bearer {W2_TOKEN}")]
_MIRROR_PAGE_SQL = (
    "SELECT project_id, owner_id, label_zh, created_at, updated_at, born_ord"
    " FROM projects WHERE born_ord <= ?"
    " AND (created_at, project_id) > (?, ?)"
    " AND (owner_id = ? OR EXISTS (SELECT 1 FROM project_access"
    " WHERE actor_id = ? AND project_id = projects.project_id))"
    " ORDER BY created_at, project_id LIMIT ?"
)


@contextlib.contextmanager
def _open_managed(tmp_path: _Path) -> Iterator[tuple[TestClient, object]]:
    """真实 lifespan app（显式私有 store/state；yield TestClient＋runtime）。"""
    settings = _settings(tmp_path, municipal_store_root=tmp_path / "store",
                         municipal_state_dir=tmp_path / "state", api_token=W2_TOKEN)
    app = create_app(settings)
    with TestClient(app) as client:
        yield client, app.state.municipal_runtime


def _post_json(client: TestClient, path: str, body: bytes, *, key: str | None = None) -> object:
    """建面实发（key=None=GET 面；七键命令须给 key）。"""
    headers = list(_AUTH)
    if key is not None:
        headers += [("content-type", "application/json"), ("idempotency-key", key)]
    method = client.post if key is not None else client.get
    return method(path, content=body if key is not None else None, headers=headers)


def _make_project(client: TestClient, *, label: str) -> str:
    response = _post_json(client, "/api/v2/projects", f'{{"label_zh":"{label}"}}'.encode(), key=str(uuid.uuid4()))
    assert response.status_code == 200, response.text
    return str(response.json()["project"]["project_id"])


def _make_child(client: TestClient, project_id: str, kind_path: str, label: str) -> str:
    response = _post_json(client, f"/api/v2/projects/{project_id}/{kind_path}",
                          f'{{"label_zh":"{label}"}}'.encode(), key=str(uuid.uuid4()))
    assert response.status_code == 200, response.text
    payload = response.json()
    return str(payload["process_design"]["design_id"] if "process_design" in payload
               else payload["case"]["case_id"] if "case" in payload else payload["site_layout_id"])


def _hand_project(  # noqa: PLR0913  # 手排行六列全量直插
    db: _Path, *, pid: str, label: str, created_at: str, born_ord: int, owner: str
) -> None:
    """手排行直插（独立连接；norms PAGE 同 timestamp 不同 ID 表）。"""
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?)", (pid, owner, label, created_at, created_at, born_ord))
    conn.commit()
    conn.close()


def _skeleton(sql: str) -> str:
    """SQL 骨架（字面值归一为 ?）——实际语句与 norms 镜像的结构比对。"""
    return re.sub(r"'[^']*'", "?", re.sub(r"\b\d+\b", "?", sql))


def _state_entries(state_dir: _Path) -> list[str]:
    """state 目录现存条目（签名文件时点观察面——不存在的目录=零条目）。"""
    return sorted(str(item.relative_to(state_dir)) for item in state_dir.rglob("*")) if state_dir.exists() else []


def test_list_projects(tmp_path: _Path) -> None:
    """#2 实发：多页/可见性/末页 null/页长边界；签名文件只随首次签发出场。"""
    with _open_managed(tmp_path) as (client, runtime):
        client.app.openapi()  # 反射（无签名动作——签名文件时点观察起点）
        assert _state_entries(runtime.state_dir) == []  # 反射/启动不建签名文件
        state_dir = runtime.state_dir
        for name in ("甲项目", "乙项目", "丙项目"):
            _make_project(client, label=name)
        page = client.get("/api/v2/projects", headers=_AUTH).json()
        assert page["snapshot_seq"] == 0 and len(page["items"]) == 3 and page["next_cursor"] is None
        assert _state_entries(state_dir) == []  # 无签发仍零条目
        # 未授权读取：401 且不泄露、不建签名文件
        denied = client.get("/api/v2/projects")
        assert denied.status_code == 401 and W2_TOKEN not in denied.text
        assert _state_entries(state_dir) == []
        # 多页：limit=2 → [2,2,1]，末页 null；cursor 须签发（首次才触 state）
        for extra in ("丁项目", "戊项目"):
            _make_project(client, label=extra)
        first = client.get("/api/v2/projects?limit=2", headers=_AUTH).json()
        assert [item["label_zh"] for item in first["items"]] == ["甲项目", "乙项目"]
        cursor = first["next_cursor"]
        assert cursor and _state_entries(state_dir)  # 首次确需签发才建/取用
        assert not list((runtime.store_root / "blobs").rglob("*.key"))  # store 中无密钥
        second = client.get(f"/api/v2/projects?limit=2&cursor={cursor}", headers=_AUTH).json()
        assert [item["label_zh"] for item in second["items"]] == ["丙项目", "丁项目"]
        third = client.get(f"/api/v2/projects?limit=2&cursor={second['next_cursor']}", headers=_AUTH).json()
        assert [item["label_zh"] for item in third["items"]] == ["戊项目"] and third["next_cursor"] is None
        # 页长边界（公开声明 1/100/1000）：0/越上限/非数字 → 422 validation_failed
        for query in ("limit=0", "limit=1001", "limit=abc"):
            bad = client.get(f"/api/v2/projects?{query}", headers=_AUTH)
            assert bad.status_code == 422 and bad.json()["code"] == "validation_failed"
        # 可见性过滤：另一主体只见获授权项目（每页重验）
        stranger = "actor-b-0000-0000-0000-000000000001"
        grants = sqlite3.connect(runtime.store_root / "waterprint.db")
        grants.execute("INSERT INTO project_access VALUES (?, ?, 0)", (stranger, page["items"][0]["project_id"]))
        grants.commit()
        grants.close()
        runtime.access.credentials = DeploymentCredentials(api_token="stranger-token-0123456789", principal_id=stranger)
        theirs = client.get("/api/v2/projects", headers=[("authorization", "Bearer stranger-token-0123456789")]).json()
        assert [item["project_id"] for item in theirs["items"]] == [page["items"][0]["project_id"]]
        runtime.access.credentials = DeploymentCredentials(api_token=W2_TOKEN, principal_id=runtime.root_id)
        # state 目录换链接：不发 cursor、受保 503、链接目标零写入
        moved = tmp_path / "state-real"
        shutil.move(state_dir, moved)
        state_dir.symlink_to(moved)
        preexisting = sorted(str(item.relative_to(moved)) for item in moved.rglob("*"))
        broken_cursor = client.get("/api/v2/projects?limit=2&cursor=" + cursor, headers=_AUTH)
        assert broken_cursor.status_code == 503 and broken_cursor.json()["code"] == "storage_unavailable"
        assert sorted(str(item.relative_to(moved)) for item in moved.rglob("*")) == preexisting  # 链接目标零写入


def test_list_process_designs(tmp_path: _Path) -> None:
    """#5 实发：项目/类型 keyset、head_revision null、不可见父 404、页界。"""
    with _open_managed(tmp_path) as (client, runtime):
        project_id = _make_project(client, label="设计宿主")
        for name in ("粗格栅", "细格栅", "沉砂池"):
            _make_child(client, project_id, "process-designs", name)
        page = client.get(f"/api/v2/projects/{project_id}/process-designs", headers=_AUTH).json()
        assert page["snapshot_seq"] == 0 and len(page["items"]) == 3 and page["next_cursor"] is None
        assert all(item["head_revision"] is None and item["project_id"] == project_id for item in page["items"])
        assert _state_entries(runtime.state_dir) == []  # 无签发零签名面
        first = client.get(f"/api/v2/projects/{project_id}/process-designs?limit=2", headers=_AUTH).json()
        assert len(first["items"]) == 2 and first["next_cursor"]
        second = client.get(f"/api/v2/projects/{project_id}/process-designs?limit=2&cursor={first['next_cursor']}", headers=_AUTH).json()
        assert len(second["items"]) == 1 and second["next_cursor"] is None
        # 空项目列表页合法（空 items＋null cursor）
        empty_id = _make_project(client, label="空壳")
        blank = client.get(f"/api/v2/projects/{empty_id}/process-designs", headers=_AUTH).json()
        assert blank["items"] == [] and blank["next_cursor"] is None
        # 不可见父 → 404（stranger 无授权——不泄露存在性）
        runtime.access.credentials = DeploymentCredentials(api_token="stranger-token-0123456789", principal_id="actor-b-0000-0000-0000-000000000001")
        hidden = client.get(f"/api/v2/projects/{project_id}/process-designs", headers=[("authorization", "Bearer stranger-token-0123456789")])
        assert hidden.status_code == 404 and hidden.json()["code"] == "resource_not_found"


def test_list_cases(tmp_path: _Path) -> None:
    """#10 实发：项目/类型 keyset；不能复用 #5 游标（operation 绑定拒）。"""
    with _open_managed(tmp_path) as (client, runtime):
        project_id = _make_project(client, label="案例宿主")
        for name in ("案例一", "案例二", "案例三"):
            _make_child(client, project_id, "cases", name)
        for name in ("设一", "设二"):
            _make_child(client, project_id, "process-designs", name)
        first = client.get(f"/api/v2/projects/{project_id}/cases?limit=2", headers=_AUTH).json()
        assert len(first["items"]) == 2 and all(item["head_revision"] is None for item in first["items"])
        second = client.get(f"/api/v2/projects/{project_id}/cases?limit=2&cursor={first['next_cursor']}", headers=_AUTH).json()
        assert len(second["items"]) == 1 and second["next_cursor"] is None
        # #5 的游标用于 #10 → 422（跨端点拒；游标签名文件合法在场）
        designs = client.get(f"/api/v2/projects/{project_id}/process-designs?limit=1", headers=_AUTH).json()
        assert designs["next_cursor"]
        cross = client.get(f"/api/v2/projects/{project_id}/cases?limit=2&cursor={designs['next_cursor']}", headers=_AUTH)
        assert cross.status_code == 422 and cross.json()["code"] == "validation_failed"
        assert _state_entries(runtime.state_dir)


def test_fixed_set_equal_sort_and_inserts(tmp_path: _Path) -> None:
    """同 timestamp 不同 ID 手排、迟到插入/倒钟不入旧游标页、更新无重排、页长变化。"""
    with _open_managed(tmp_path) as (client, runtime):
        db = runtime.store_root / "waterprint.db"
        ties = ("aaaaaaa1-0000-4000-8000-0000000000aa", "aaaaaaa2-0000-4000-8000-0000000000ff")
        for pid in ties:  # 手排行：同 timestamp、不同 ID——ID 升序定序（norms PAGE 表）
            _hand_project(db, pid=pid, label=pid[-2:], created_at="2026-12-12T00:00:00.000000Z", born_ord=1 if pid == ties[0] else 2, owner=runtime.root_id)
        bump = sqlite3.connect(db)
        bump.execute("UPDATE insert_clock SET generation = 2 WHERE id = 0")
        bump.commit()
        bump.close()
        first = client.get("/api/v2/projects?limit=1", headers=_AUTH).json()
        assert [item["label_zh"] for item in first["items"]] == ["aa"]  # ID 小者先
        cursor = first["next_cursor"]
        # 迟到插入（born_ord=3，同 timestamp）：不入 B=2 的续页
        _hand_project(db, pid="aaaaaaa3-0000-4000-8000-000000000033", label="迟到", created_at="2026-12-12T00:00:00.000000Z", born_ord=3, owner=runtime.root_id)
        late = sqlite3.connect(db)
        late.execute("UPDATE insert_clock SET generation = 3 WHERE id = 0")
        late.commit()
        late.close()
        walked = client.get(f"/api/v2/projects?limit=1&cursor={cursor}", headers=_AUTH).json()
        assert [item["label_zh"] for item in walked["items"]] == ["ff"] and walked["next_cursor"] is None
        # 倒钟（created_at 更早、born_ord 更大）：旧游标页仍不入；新首屏排最前
        _hand_project(db, pid="aaaaaaa4-0000-4000-8000-000000000044", label="倒钟", created_at="2025-01-01T00:00:00.000000Z", born_ord=4, owner=runtime.root_id)
        bump = sqlite3.connect(db)
        bump.execute("UPDATE insert_clock SET generation = 4 WHERE id = 0")
        bump.commit()
        bump.close()
        again = client.get("/api/v2/projects?limit=10", headers=_AUTH).json()
        assert [item["label_zh"] for item in again["items"]] == ["倒钟", "aa", "ff", "迟到"]
        # 更新显示字段不重排（排序键只有 created_at/id）
        reorder = sqlite3.connect(db)
        reorder.execute("UPDATE projects SET updated_at = '2030-01-01T00:00:00.000000Z' WHERE project_id = ?", (ties[1],))
        reorder.commit()
        reorder.close()
        stable = client.get("/api/v2/projects?limit=10", headers=_AUTH).json()
        assert [item["label_zh"] for item in stable["items"]] == ["倒钟", "aa", "ff", "迟到"]
        # 页长变化：limit 是本页长，不改过滤/排序（cursor 续页 limit=2 合法）
        head = client.get("/api/v2/projects?limit=1", headers=_AUTH).json()
        tail = client.get(f"/api/v2/projects?limit=10&cursor={head['next_cursor']}", headers=_AUTH).json()
        assert [item["label_zh"] for item in tail["items"]] == ["aa", "ff", "迟到"]


def test_cursor_scope_and_tamper(tmp_path: _Path) -> None:
    """跨主体/跨项目/篡改/截断/旧授权代次→422；撤权经代次推进拒旧 cursor。"""
    with _open_managed(tmp_path) as (client, runtime):
        db = runtime.store_root / "waterprint.db"
        host = _make_project(client, label="游标宿主")
        other = _make_project(client, label="另一宿主")
        for name in ("设一", "设二"):
            _make_child(client, host, "process-designs", name)
        for name in ("案一", "案二"):
            _make_child(client, other, "cases", name)
        stranger = "actor-b-0000-0000-0000-000000000001"
        grants = sqlite3.connect(db)
        grants.execute("INSERT INTO project_access VALUES (?, ?, 0)", (stranger, host))
        grants.execute("INSERT INTO project_access VALUES (?, ?, 0)", (stranger, other))
        grants.commit()
        grants.close()
        # 跨主体：stranger 拿不到 owner 的 cursor 上下文（重放按自身代次/作用域拒）
        owner_cursor = client.get(f"/api/v2/projects/{host}/process-designs?limit=1", headers=_AUTH).json()["next_cursor"]
        assert owner_cursor
        runtime.access.credentials = DeploymentCredentials(api_token="stranger-token-0123456789", principal_id=stranger)
        theirs_auth = [("authorization", "Bearer stranger-token-0123456789")]
        cross_actor = client.get(f"/api/v2/projects/{host}/process-designs?limit=1&cursor={owner_cursor}", headers=theirs_auth)
        assert cross_actor.status_code == 422 and cross_actor.json()["code"] == "validation_failed"
        # 跨项目：A 的 cursor 用于 B 的列表 → 422
        other_cursor = client.get(f"/api/v2/projects/{other}/cases?limit=1", headers=theirs_auth).json()["next_cursor"]
        cross_project = client.get(f"/api/v2/projects/{host}/process-designs?limit=1&cursor={other_cursor}", headers=theirs_auth)
        assert cross_project.status_code == 422
        # 篡改/截断（payload 段与 MAC 段、截尾）
        head, mac = owner_cursor.rpartition(".")[0], owner_cursor.rpartition(".")[2]
        for broken in (head[:-4] + ("0" if head[-4] != "0" else "1") + head[-3:] + "." + mac,
                       head + "." + (mac[:-1] + ("0" if mac[-1] != "0" else "1")),
                       owner_cursor[:-3]):
            tampered = client.get(f"/api/v2/projects/{host}/process-designs?limit=1&cursor={broken}", headers=theirs_auth)
            assert tampered.status_code == 422 and tampered.json()["code"] == "validation_failed"
        # 旧授权代次：撤权并推进 stranger 代次 → 旧 cursor 拒（撤权优先于稳定集合）
        revoker = sqlite3.connect(db)
        revoker.execute("DELETE FROM project_access WHERE actor_id = ? AND project_id = ?", (stranger, host))
        revoker.execute("INSERT INTO actor_acl_epoch VALUES (?, 1)", (stranger,))
        revoker.commit()
        revoker.close()
        stale = client.get(f"/api/v2/projects/{other}/cases?limit=1&cursor={other_cursor}", headers=theirs_auth)
        assert stale.status_code == 422  # 代次不符（撤权优先——旧 cursor 恒拒）
        runtime.access.credentials = DeploymentCredentials(api_token=W2_TOKEN, principal_id=runtime.root_id)
        fresh = client.get(f"/api/v2/projects/{host}/process-designs?limit=10", headers=_AUTH).json()
        assert len(fresh["items"]) == 2  # 新代次重新取首屏正常


def test_seek_plan_and_read_watermark(tmp_path: _Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """实际 SQL 计划（索引 seek、无 OFFSET/临时排序）与各次水位≠成员边界。"""
    with _open_managed(tmp_path) as (client, runtime):
        captured: list[str] = []
        original_connect = sqlite3.connect

        def traced(*args: object, **kwargs: object) -> sqlite3.Connection:
            conn = original_connect(*args, **kwargs)  # type: ignore[arg-type]
            conn.set_trace_callback(lambda sql: captured.append(sql) if "FROM projects WHERE born_ord" in sql else None)
            return conn

        monkeypatch.setattr(sqlite3, "connect", traced)
        for name in ("计划甲", "计划乙", "计划丙", "计划丁"):
            _make_project(client, label=name)
        page_one = client.get("/api/v2/projects?limit=2", headers=_AUTH).json()
        monkeypatch.undo()
        assert captured, "未捕获 #2 列表 SQL（seek 面未被实发触发）"
        # trace 内联展开绑定值——骨架比较（字面值归一）证实际 SQL=norms 镜像
        assert _skeleton(captured[0]) == _skeleton(_MIRROR_PAGE_SQL)
        with _sql(runtime.store_root / "waterprint.db") as conn:
            plan = conn.execute("EXPLAIN QUERY PLAN " + captured[0]).fetchall()
        detail = [row[3] for row in plan]
        assert any("USING INDEX projects_created_id" in row and "SEARCH" in row for row in detail)
        assert not any("USING TEMP B-TREE FOR ORDER BY" in row for row in detail)  # 无无谓临时排序
        assert not any(row.startswith("SCAN projects") for row in detail)  # 全局序索引 seek（无大 OFFSET）
        assert not any("OFFSET" in row for row in detail)
        # 成员边界=insert_clock 而非事件水位：插入推进代次、水位不动
        assert page_one["snapshot_seq"] == 0
        _make_project(client, label="计划戊")
        walked = client.get(f"/api/v2/projects?limit=2&cursor={page_one['next_cursor']}", headers=_AUTH).json()
        assert [item["label_zh"] for item in walked["items"]] == ["计划丙", "计划丁"]  # born>B 不挤入
        assert walked["snapshot_seq"] == 0  # 事件水位未动（不冒充成员边界）
        fresh = client.get("/api/v2/projects?limit=100", headers=_AUTH).json()
        assert [item["label_zh"] for item in fresh["items"]] == ["计划甲", "计划乙", "计划丙", "计划丁", "计划戊"]
