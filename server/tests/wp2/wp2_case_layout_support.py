"""municipal case/layout 两族实发机件支撑（不收集 nodeid 的同目录支撑件）。

输入:  test_storage 同根私有上下文（_settings——只取夹具，不 import 其他
       test_* 函数、不加 conftest）、仓内数据包真源（隔离拷贝可换字节）
输出:  隔离真实 lifespan app 上下文（open_isolated）、项目/三族聚合种子与
       通用实发（seed_*/post_version）、三族载荷构造（boundary_design_body/
       case_*_body/layout_body）、族实发元数据（family_prep）、独立 SQL 状
       态观察（state_of/cas_path/sql_ro）、首发判据与拒绝面/协商矩阵助手
       （assert_first_publish/content_rejects/negotiation_matrix）——供
       test_versions.py 显式导入
"""

# ══════════════════════════════════════════════════════════════════
# 规格：norms VER 生效段（设计 §4.3/§5/§6.2 V 行；ADR-041 决策 2/3）。
# 机件只承载：载荷字节/种子/实发/独立 SELECT/CAS 定位与 W3 同款首发判据流；
# 家族专属判据（ref 三字段/签名精确查/伪造来源/实例归属/case_hash 复算/
# 竞争十格逐格/条件矩阵逐项）本体留 test_versions.py 各 nodeid。期望值=
# 手排 canonical/独立 hashlib/独立 SELECT（不调 server 产品判定、不反算随机
# 值——UUIDv4/token/时间戳只检文法与关系）。
# ══════════════════════════════════════════════════════════════════

import contextlib
import hashlib
import json
import shutil
import sqlite3
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Final

from fastapi.testclient import TestClient
from test_storage import W2_TOKEN, _settings  # 同根夹具（非 test_* 函数）
from waterprint.contracts.case_schema import CaseVersion
from waterprint.contracts.site_layout import SiteLayout

from waterprint_server.municipal import create_app
from waterprint_server.services.municipal_access import DeploymentCredentials
from waterprint_server.services.openapi_models import DesignRevisionDetail

_PKG_SRC = Path(__file__).resolve().parents[3] / "data" / "municipal"
AUTH = ("authorization", f"Bearer {W2_TOKEN}")  # 单主体头（实发面复用）
JSON = ("content-type", "application/json")
_Q: Final[dict[str, str]] = {"value": "250", "scale": 0, "unit": "mg/L",
                             "dimension": "concentration"}
_Q_DEG: Final[dict[str, str]] = {"value": "0", "scale": 0, "unit": "deg",
                                 "dimension": "plane_angle"}
_Q_M: Final[dict[str, str]] = {"value": "0", "scale": 0, "unit": "m", "dimension": "length"}
_METRIC: Final[list[dict[str, str]]] = [{"metric_key": "cod", "unit": "mg/L",
                                         "label_zh": "化学需氧量"}]
_INSTANCE_ID = "c0000000-0000-4000-8000-000000000001"
DESIGN_BODY_KEYS = frozenset({  # 设计终稿 CAS canonical 键集（14，码点序——norms 手排）
    "boundary_signature", "boundaries", "created_at", "design_id", "design_revision_id",
    "edges", "instances", "method_selections", "process_assumptions", "process_hash",
    "project_id", "registry_version", "revision", "schema_version"})
CASE_BODY_KEYS = frozenset({  # CaseVersion 终稿 CAS canonical 键集（14，码点序）
    "boundary_signature", "case_hash", "case_id", "case_version_id", "created_at",
    "discharge_standard", "effluent_bindings", "evaluation_metrics", "influent_bindings",
    "optimization_objectives", "project_constraints", "project_id", "revision",
    "schema_version"})
LAYOUT_BODY_KEYS = frozenset({  # SiteLayout 终稿 CAS canonical 键集（10，码点序）
    "based_on_design_revision", "coordinate_basis", "created_at", "geometry_fingerprint",
    "layout_hash", "layout_id", "placements", "project_id", "revision", "schema_version"})

# 设计族载荷（W3 同款最小体＋含一实例一双方向边界的边界体——case/layout 共用源）。
MIN_BODY = (
    b'{"registry_version":"municipal-structure-1.0","instances":[],"edges":[],'
    b'"boundaries":[],"process_assumptions":{},"method_selections":[]}'
)
ONE_BODY = MIN_BODY.decode().replace(
    '"instances":[]',
    '"instances":[{"instance_id":"c0000000-0000-4000-8000-000000000001",'
    '"unit_type":"coarse_bar_screen","registry_version":"municipal-structure-1.0",'
    '"label_zh":"粗格栅","parameters":{},"installation":{"counts":{"sets":1},'
    '"dimensions":{}}}]',
).encode()
MIN_EDIT_DIGEST = hashlib.sha256(
    b'{"boundaries":[],"edges":[],"instances":[],"method_selections":[],'
    b'"process_assumptions":{},"registry_version":"municipal-structure-1.0"}'
).hexdigest()
EMPTY_INTERFACE_DIGEST = hashlib.sha256(b"[]").hexdigest()  # 空边界 canonical 手排
_FP_A = "a" * 64  # layout 族冻结几何指纹文法样例（参与 layout_hash；非工程数值）
_FP_B = "b" * 64


def boundary_design_body() -> bytes:
    """含一实例＋双方向单指标边界的合法设计载荷（case/layout 两族种子源）。"""
    instance = json.loads(ONE_BODY.decode())
    inlet = {"boundary_id": str(uuid.uuid4()), "boundary_key": "inlet_main",
             "direction": "influent", "required_metrics": _METRIC,
             "ports": [{"port_key": "inlet", "stream_type": "raw", "role": "process_inlet"}]}
    outlet = {"boundary_id": str(uuid.uuid4()), "boundary_key": "outlet_main",
              "direction": "effluent", "required_metrics": _METRIC, "ports": [
                  {"port_key": "outlet", "stream_type": "treated", "role": "process_outlet"}]}
    return json.dumps({**instance, "edges": [], "boundaries": [inlet, outlet]},
                      ensure_ascii=False, separators=(",", ":")).encode()


def case_min_body(signature: str) -> bytes:
    """最小 case 载荷（冻结签名＋空绑定/不适用排放标准——edit 基准体）。"""
    return json.dumps({"boundary_signature": signature,
                       "discharge_standard": {"status": "not_applicable", "snapshot": None},
                       "effluent_bindings": [], "evaluation_metrics": [],
                       "influent_bindings": [], "optimization_objectives": [],
                       "project_constraints": []},
                      separators=(",", ":")).encode()


def case_min_canonical(signature: str) -> bytes:
    """最小 case edit_bytes 手排 canonical（键序码点序——norms 手算对照）。"""
    return json.dumps({"boundary_signature": signature,
                       "discharge_standard": {"snapshot": None, "status": "not_applicable"},
                       "effluent_bindings": [], "evaluation_metrics": [],
                       "influent_bindings": [], "optimization_objectives": [],
                       "project_constraints": []},
                      separators=(",", ":")).encode()


def _binding(key: str, *, unit: str = "mg/L") -> dict[str, object]:
    return {"boundary_key": key, "values": {"cod": {**_Q, "unit": unit}}}


def case_bound_body(signature: str, *, value: str = "250") -> bytes:
    """双方向完整绑定 case 载荷（influent+effluent 各一指标——完整键基准体）。"""
    body = json.dumps({"boundary_signature": signature,
                       "discharge_standard": {"status": "not_applicable", "snapshot": None},
                       "effluent_bindings": [_binding("outlet_main")],
                       "evaluation_metrics": [], "influent_bindings": [
                           _binding("inlet_main")],
                       "optimization_objectives": [], "project_constraints": []},
                      separators=(",", ":"))
    return body.replace('"250"', f'"{value}"').encode()


def case_variant_body(signature: str, *, mode: str) -> bytes:
    """case 负例/变体载荷（缺方向绑定/单位不符/未知绑定键——受理校验负例面）。"""

    def bind(key: str, *, unit: str = "mg/L") -> dict[str, object]:
        return {"boundary_key": key, "values": {"cod": {**_Q, "unit": unit}}}

    influent = [bind("inlet_main")]
    effluent = {"missing_effluent": [], "ghost": [bind("ghost_key")]}.get(
        mode, [bind("outlet_main", unit="g/m3" if mode == "wrong_unit" else "mg/L")])
    return json.dumps(
        {"boundary_signature": signature,
         "discharge_standard": {"status": "not_applicable", "snapshot": None},
         "effluent_bindings": effluent, "evaluation_metrics": [],
         "influent_bindings": influent, "optimization_objectives": [],
         "project_constraints": []},
        ensure_ascii=False, separators=(",", ":")).encode()


def layout_body(ref: dict[str, object], *, fingerprint: str = _FP_A,
                placements: str | None = None) -> bytes:
    """layout 载荷（来源 ref 四字段＋冻结几何指纹＋局部坐标基准＋实例定位）。"""
    quantity = {"value": "0", "scale": 0, "unit": "m", "dimension": "length"}
    placement = {"position": {"x": dict(quantity), "y": dict(quantity)},
                 "rotation": {"value": "0", "scale": 0, "unit": "deg",
                              "dimension": "plane_angle"},
                 "ground_elevation": dict(quantity)}
    basis = {"kind": "local_engineering", "length_unit": "m",
             "origin": {"x": dict(quantity), "y": dict(quantity)}, "crs": None,
             "axis_convention": "nwu", "georeferencing_ref": None}
    keys = placements if placements is not None else json.dumps({_INSTANCE_ID: "P"})
    keys = keys.replace('"P"', json.dumps(placement, separators=(",", ":")))
    return json.dumps({"based_on_design_revision": ref, "coordinate_basis": basis,
                       "geometry_fingerprint": fingerprint,
                       "placements": json.loads(keys)},
                      ensure_ascii=False, separators=(",", ":")).encode()


@contextlib.contextmanager
def sql_ro(db: Path) -> Iterator[sqlite3.Connection]:
    """独立只读连接（WAL 一致读快照——mode=ro 持锁；immutable 在 WAL 自动
    checkpoint 重写主文件时会撕裂读，故本件不用 immutable）。"""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        yield conn
    finally:
        conn.close()


@contextlib.contextmanager
def open_isolated(
    tmp_path: Path, *, name: str = "main"
) -> Iterator[tuple[TestClient, object]]:
    """隔离数据包（真源拷贝）＋私有 store/state 的真实 lifespan app；name 分隔
    同一 tmp 多次开根（换字节负例需未缓存端口＋干净存储）。"""
    package = tmp_path / "pkg" / "municipal"
    package.mkdir(parents=True, exist_ok=True)
    for item in _PKG_SRC.iterdir():
        shutil.copy2(item, package / item.name)
    settings = _settings(tmp_path, municipal_store_root=tmp_path / f"{name}-store",
                         municipal_state_dir=tmp_path / f"{name}-state", api_token=W2_TOKEN)
    app = create_app(settings)
    with TestClient(app) as client:
        yield client, app.state.municipal_runtime


def post_version(client: TestClient, path: str, *, key: str, body: bytes,
                 if_match: str | None = None) -> object:
    """键命令实发（幂等键＋可选 If-Match 原值；单主体头）。"""
    headers = [JSON, ("idempotency-key", key), AUTH]
    if if_match is not None:
        headers.append(("if-match", if_match))
    return client.post(path, content=body, headers=headers)


def seed_project(client: TestClient, *, label: str = "版本域") -> str:
    """预置项目（W2 已验操作；返回 project_id）。"""
    made = client.post("/api/v2/projects", content=f'{{"label_zh":"{label}"}}'.encode(),
                       headers=[JSON, ("idempotency-key", str(uuid.uuid4())), AUTH])
    assert made.status_code == 200, made.text
    return str(made.json()["project"]["project_id"])


def seed_design(client: TestClient, *, label: str = "版本域", project_id: str | None = None,
                body: bytes = MIN_BODY) -> str:
    """预置项目＋ProcessDesign 空壳（返回 design_id；publish 由调用方实发）。"""
    pid = project_id or seed_project(client, label=label)
    design = client.post(f"/api/v2/projects/{pid}/process-designs",
                         content='{"label_zh":"主干"}'.encode(),
                         headers=[JSON, ("idempotency-key", str(uuid.uuid4())), AUTH])
    assert design.status_code == 200, design.text
    return str(design.json()["process_design"]["design_id"])


def seed_case(client: TestClient, *, project_id: str, label: str = "案例") -> str:
    """预置 Case 空壳（同项目可复用身份；返回 case_id）。"""
    made = client.post(f"/api/v2/projects/{project_id}/cases",
                       content=f'{{"label_zh":"{label}"}}'.encode(),
                       headers=[JSON, ("idempotency-key", str(uuid.uuid4())), AUTH])
    assert made.status_code == 200, made.text
    return str(made.json()["case"]["case_id"])


def seed_layout(client: TestClient, *, project_id: str) -> str:
    """预置 SiteLayout 空壳（严格 {} 请求体；返回 layout_id）。"""
    made = client.post(f"/api/v2/projects/{project_id}/site-layouts", content=b"{}",
                       headers=[JSON, ("idempotency-key", str(uuid.uuid4())), AUTH])
    assert made.status_code == 200, made.text
    return str(made.json()["site_layout_id"])  # #14 响应顶层平铺（无包装键）


def state_of(db: Path, kind: str = "ProcessDesign") -> dict[str, object]:
    """独立 SQL 观察（版本/回执/事件/outbox/头/目录/指针——norms 独立 SELECT 面）。"""
    with sql_ro(db) as conn:
        return {
            "versions": conn.execute(
                "SELECT version_id, revision, prior_id, blob_digest, byte_length,"
                " edit_digest, domain_hash, token, boundary_signature,"
                " source_design_version_id, geometry_fingerprint FROM versions"
                " WHERE kind = ? ORDER BY revision", (kind,)).fetchall(),
            "receipts": conn.execute("SELECT count(*) FROM receipts").fetchone()[0],
            "events": conn.execute("SELECT seq, envelope_bytes FROM events ORDER BY"
                                   " seq").fetchall(),
            "outbox": conn.execute(
                "SELECT seq, delivered_at FROM outbox ORDER BY seq").fetchall(),
            "head": conn.execute("SELECT head_version_id, head_revision FROM aggregates"
                                 " WHERE kind = ?", (kind,)).fetchone(),
            "catalog": conn.execute("SELECT signature, interface_digest FROM"
                                    " boundary_catalog").fetchall(),
            "blob_refs": conn.execute("SELECT digest, byte_length FROM blob_refs").fetchall(),
            "clock": conn.execute("SELECT high FROM event_clock WHERE id = 0").fetchone()[0],
        }


def cas_path(store_root: Path, digest: str) -> Path:
    """CAS 物理路径定位（摘要分桶——norms SQL/CAS 手排）。"""
    return store_root / "blobs" / "sha256" / digest[:2] / digest


def design_ref_of(detail: DesignRevisionDetail | dict) -> dict[str, object]:
    """#6 响应→来源 ref 四字段投影（layout 族冻结入参取自发布回执）。"""
    body = detail if isinstance(detail, dict) else detail.model_dump(mode="json")
    return dict(body["design_revision"])


def _seeder(client: TestClient, kind: str, pid: str):
    """族种子闭包（另发无头壳；条件矩阵「无头携合法 token」格用）。"""

    def seed(label: str = "无头壳") -> str:
        if kind == "design":
            return seed_design(client, label=label, project_id=pid)
        if kind == "case":
            return seed_case(client, label=label, project_id=pid)
        return seed_layout(client, project_id=pid)

    return seed


def family_prep(client: TestClient, kind: str) -> dict[str, Any]:
    """族实发准备（竞争/条件矩阵共用）：种子聚合＋同族双编辑体＋族元数据。

    design＝空壳＋最小/一实例两体；case＝边界设计首发取冻结签名（独立
    SELECT 目录行）＋双绑/最小两体；layout＝设计发布取 ref＋两几何指纹体。
    """
    pid = seed_project(client)
    if kind == "design":
        aggregate, bodies = seed_design(client, project_id=pid), (MIN_BODY, ONE_BODY)
        meta = {"kind_db": "ProcessDesign", "resource_type": "ProcessDesign",
                "detail_key": "design_revision", "id_key": "design_revision_id",
                "operation": "publishDesignRevision"}
    elif kind == "case":
        design_id = seed_design(client, project_id=pid)
        published = post_version(client, f"/api/v2/process-designs/{design_id}/revisions",
                                 key=str(uuid.uuid4()), body=boundary_design_body())
        assert published.status_code == 200, published.text
        db = client.app.state.municipal_runtime.store_root / "waterprint.db"
        signature = str(state_of(db)["catalog"][0][0])  # 独立 SELECT 取冻结签名
        aggregate = seed_case(client, project_id=pid)
        # 两竞争体均须合法且编辑内容互异（值 250/180——同签名不同绑定值）
        bodies = (case_bound_body(signature), case_bound_body(signature, value="180"))
        meta = {"kind_db": "Case", "resource_type": "Case", "detail_key": "case_version",
                "id_key": "case_version_id", "operation": "publishCaseVersion"}
    else:
        design_id = seed_design(client, project_id=pid)
        published = post_version(client, f"/api/v2/process-designs/{design_id}/revisions",
                                 key=str(uuid.uuid4()), body=boundary_design_body())
        assert published.status_code == 200, published.text
        ref = design_ref_of(published.json())
        aggregate = seed_layout(client, project_id=pid)
        bodies = (layout_body(ref, fingerprint=_FP_A), layout_body(ref, fingerprint=_FP_B))
        meta = {"kind_db": "SiteLayout", "resource_type": "SiteLayout",
                "detail_key": "site_layout_revision", "id_key": "layout_revision_id",
                "operation": "publishSiteLayoutRevision"}
    path = {"design": f"/api/v2/process-designs/{aggregate}/revisions",
            "case": f"/api/v2/cases/{aggregate}/versions",
            "layout": f"/api/v2/site-layouts/{aggregate}/revisions"}[kind]
    path_of = {"design": lambda aid: f"/api/v2/process-designs/{aid}/revisions",
               "case": lambda aid: f"/api/v2/cases/{aid}/versions",
               "layout": lambda aid: f"/api/v2/site-layouts/{aid}/revisions"}[kind]
    return {"aggregate_id": aggregate, "path": path, "path_of": path_of,
            "seeder": _seeder(client, kind, pid), "bodies": bodies, **meta}


def publish_first(client: TestClient, runtime: object, spec: dict[str, Any],
                  body: bytes | None = None) -> tuple[str, str, dict]:
    """族首发实发＋共通 SQL 事实（恰一版本/事件/outbox、ETag 文法、头推进）。

    返回（显式 ID, ETag, 详情 JSON）；族专属判据（ref 形状/摘要复算/事件载
    荷字段）本体留 test_versions.py 各 nodeid。
    """
    made = post_version(client, str(spec["path"]), key=str(uuid.uuid4()),
                        body=spec["bodies"][0] if body is None else body)
    assert made.status_code == 200, made.text
    etag = made.headers["ETag"]
    assert etag.startswith('"') and etag.endswith('"') and len(etag) == 34
    inner = etag[1:-1]
    assert len(inner) == 32 and all(ch in "0123456789abcdef" for ch in inner)
    detail = made.json()
    db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
    state = state_of(db, str(spec["kind_db"]))
    # 族作用域恰一版本；全局水位=种子设计事件（case/layout 预发一篇）＋本版
    watermark = 1 if spec["kind_db"] == "ProcessDesign" else 2
    ref = detail[spec["detail_key"]]
    # design/case ref 四字段含显式 ID；layout 三字段 ref 不含——以本族头行取
    # 显式寻址 ID（#3 索引同源）
    explicit_id = str(ref[spec["id_key"]]) if spec["id_key"] in ref else str(state["head"][0])
    assert len(state["versions"]) == 1 and state["clock"] == watermark
    assert state["head"] == (explicit_id, 1)
    assert len(state["events"]) == watermark and len(state["outbox"]) == watermark
    assert state["outbox"][-1][1] is None
    envelope = json.loads(state["events"][-1][1])
    assert envelope["seq"] == watermark and detail["snapshot_seq"] == watermark
    return explicit_id, etag, detail


def _tupleize(value: object) -> object:
    """CAS JSON→严格模型输入形状（list→tuple 递归——L0 归一同义，测试侧独立）。"""

    if isinstance(value, list):
        return tuple(_tupleize(item) for item in value)
    if isinstance(value, dict):
        return {key: _tupleize(item) for key, item in value.items()}
    return value


def case_hash_of(cas: dict) -> str:
    """case_hash 独立复算（L0 build_case_preimage→hash_semantic——norms 手算面）。"""
    from waterprint.contracts.canonical_json import HashDomain, hash_semantic
    from waterprint.contracts.preimages_design import build_case_preimage

    staged = CaseVersion.model_validate(
        _tupleize({**cas, "case_hash": "0" * 64})  # 阶段一占位（前像排除自摘要字段）
    )
    return hash_semantic(HashDomain("case_hash"), build_case_preimage(staged)).value


def layout_hash_of(cas: dict) -> str:
    """layout_hash 独立复算（L0 build_layout_preimage→hash_semantic——含几何指纹）。"""
    from waterprint.contracts.canonical_json import HashDomain, hash_semantic
    from waterprint.contracts.preimages_context import build_layout_preimage

    staged = SiteLayout.model_validate(_tupleize({**cas, "layout_hash": "0" * 64}))
    return hash_semantic(HashDomain("layout_hash"), build_layout_preimage(staged)).value


def assert_first_publish(
    client: TestClient, runtime: object, design_id: str
) -> tuple[str, str]:
    """首发全套判据（norms VER：ETag 文法/SQL 行/CAS 字节/事件/回执/目录）。"""
    made = post_version(client, f"/api/v2/process-designs/{design_id}/revisions",
                        key=str(uuid.uuid4()), body=MIN_BODY)
    assert made.status_code == 200, made.text
    etag = made.headers["ETag"]
    assert etag.startswith('"') and etag.endswith('"') and len(etag) == 34  # DQUOTE+32hex+DQUOTE
    inner = etag[1:-1]
    assert len(inner) == 32 and all(ch in "0123456789abcdef" for ch in inner)
    detail = made.json()
    revision_id = detail["design_revision"]["design_revision_id"]
    ref = detail["design_revision"]
    assert uuid.UUID(revision_id).version == 4 and revision_id.replace("-", "") != inner
    assert (detail["snapshot_seq"], ref["design_id"], ref["revision"]) == (1, design_id, 1)
    db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
    state = state_of(db)
    rows = state["versions"]
    assert len(rows) == 1 and state["clock"] == 1 and state["head"] == (revision_id, 1)
    row = rows[0]
    assert (row[0], row[1], row[2]) == (revision_id, 1, None)  # 首版 prior NULL
    assert row[5] == MIN_EDIT_DIGEST  # norms 手算 edit_digest 对照
    assert row[7] == etag and isinstance(row[8], str) and row[8] != "0" * 64
    cas_bytes = cas_path(runtime.store_root, row[3]).read_bytes()  # type: ignore[attr-defined]
    assert hashlib.sha256(cas_bytes).hexdigest() == row[3] and len(cas_bytes) == row[4]
    cas = json.loads(cas_bytes)
    assert set(cas) == DESIGN_BODY_KEYS and cas["process_hash"] == row[6]
    assert (cas["design_revision_id"], cas["revision"]) == (revision_id, 1)
    assert state["blob_refs"] == [(row[3], row[4])]
    assert state["catalog"] == [(row[8], EMPTY_INTERFACE_DIGEST)]  # norms 空边界手排
    assert len(state["events"]) == 1 and len(state["outbox"]) == 1
    assert state["outbox"][0][1] is None
    envelope = json.loads(state["events"][0][1])
    assert envelope["type"] == "design_revision_created" and envelope["seq"] == 1
    payload = envelope["payload"]
    assert payload["base_revision_id"] is None  # 首版 base ID=null
    assert (payload["design_revision_id"], payload["process_design_id"]) == (revision_id, design_id)
    with sql_ro(db) as conn:
        receipt = conn.execute(
            "SELECT original_status, response_headers FROM receipts"
            " WHERE stored_result_ref = ?", (revision_id,)).fetchone()
    assert receipt[0] == 200 and json.loads(receipt[1])["ETag"] == etag
    return revision_id, etag


def negotiation_matrix(client: TestClient, base: str, identity: str, etag: str) -> None:
    """#12/#16 表示协商矩阵（默认/通配/显式优先/同权/排除＋多行合并＋公共头）。"""
    auth = [AUTH]
    default = client.get(base, headers=auth)
    assert default.status_code == 200
    assert default.headers["content-type"].startswith("application/json")
    assert "etag" not in {name.lower() for name in default.headers}  # JSON 无编辑 ETag
    headers = {name.lower(): value for name, value in default.headers.items()}
    vary = {piece.strip().lower() for piece in headers["vary"].split(",")}
    assert vary >= {"accept", "origin"}
    for directive in ("private", "no-store", "no-transform"):
        assert directive in headers["cache-control"]
    text = client.get(base, headers=[*auth, ("accept", "text/plain")])
    assert (text.status_code, text.headers["content-type"].startswith("text/plain")) == (200, True)
    assert text.content == identity.encode("ascii")
    assert (b'"' not in text.content, b"\n" not in text.content) == (True, True)
    assert (text.content[:3], text.headers["ETag"]) != (b"\xef\xbb\xbf", None)
    assert text.headers["ETag"] == etag  # 该版持久化强 tag（直送配对发布）
    for accept, want_text in (
        ("text/plain;q=0", False), ("*/*", False), ("application/json", False),
        ("text/plain;q=0.5, application/json;q=0.5", False),
        ("application/json;q=0.2, text/plain;q=0.8", True),
    ):
        picked = client.get(base, headers=[*auth, ("accept", accept)])
        assert (picked.content == identity.encode("ascii")) == want_text, accept
    multi = client.get(base, headers=[*auth, ("accept", "text/plain;q=0.9"),
                                      ("accept", "application/json;q=0.1")])
    assert multi.content == identity.encode("ascii")  # 多行 Accept 按原序合并


def content_rejects(client: TestClient, runtime: object, base: str, kind_db: str) -> None:
    """#8/#13 拒绝面共用机件（norms VER：拒绝不打开不泄露字节）。

    未认证/凭据不符→401；不可见显式 ID 统一 404（不泄露存在性）；CAS 被换
    字节→完整性与摘要不符→500 隔离，绝不出坏字节。凭据轮换后按原主体还原。
    """
    assert client.get(base).status_code == 401
    assert client.get(base, headers=[("authorization", "Bearer wrong")]).status_code == 401
    stranger_token = "stranger-token-0123456789abcdef"
    runtime.access.credentials = DeploymentCredentials(
        api_token=stranger_token, principal_id="99999900-0000-4000-8000-000000000009")
    stranger = client.get(base, headers=[("authorization", f"Bearer {stranger_token}")])
    assert stranger.status_code == 404 and "content" not in stranger.json()
    runtime.access.credentials = DeploymentCredentials(
        api_token=W2_TOKEN, principal_id=runtime.root_id)  # 轮换还原（原主体）
    state = state_of(runtime.store_root / "waterprint.db", kind_db)  # type: ignore[attr-defined]
    target = cas_path(runtime.store_root, str(state["versions"][0][3]))  # type: ignore[attr-defined]
    target.write_bytes(b"corrupted-payload")  # CAS 换字节（同长度路径、异摘要）
    broken = client.get(base, headers=[AUTH])
    assert (broken.status_code, "content" in broken.json(),
            broken.json()["code"]) == (500, False, "internal_error")
