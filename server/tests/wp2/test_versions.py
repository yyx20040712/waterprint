"""municipal 版本域实发（W3 六 nodeid）：#6/7/8 全套判据（含 F2 重放侧引用）。

输入:  真实工厂 TestClient＋隔离数据包（真源拷贝可换字节）＋独立只读连接
       （test_storage 同根私有上下文）；竞争屏障=BlobStore.publish 到点集合；
       F2 版本侧断点机件在同目录 wp2_version_cuts_support.py（支撑件）
输出:  断言——期望唯一登记处=docs/norms/municipal-storage.md VER 生效段
       （手算 canonical/ETag 文法/条件表/十格/两表示/端口绑定；独立 SELECT
       ＋hashlib；随机值只检文法与关系）；W4 补 case/layout 至 15
"""

# 规格：norms VER 生效段（设计 §4.3/§5 #6–8/§6.2 V 行；ADR-041 决策 2/3）。

import contextlib
import hashlib
import json
import shutil
import sys
import threading
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）
from test_storage import W2_TOKEN, _settings, _sql  # 同根私有上下文

from waterprint_server.municipal import create_app
from waterprint_server.services.municipal_access import DeploymentCredentials

_PKG_SRC = Path(__file__).resolve().parents[3] / "data" / "municipal"
_AUTH = ("authorization", f"Bearer {W2_TOKEN}")  # 单主体头（实发面复用）
_JSON = ("content-type", "application/json")
# norms VER 手算 canonical 对照（外部 sha256sum 同值——最小载荷及其键序码点序形态）。
_MIN_BODY = (
    b'{"registry_version":"municipal-structure-1.0","instances":[],"edges":[],'
    b'"boundaries":[],"process_assumptions":{},"method_selections":[]}'
)
_MIN_EDIT_DIGEST = hashlib.sha256(
    b'{"boundaries":[],"edges":[],"instances":[],"method_selections":[],'
    b'"process_assumptions":{},"registry_version":"municipal-structure-1.0"}'
).hexdigest()
_ONE_BODY = _MIN_BODY.decode().replace(
    '"instances":[]',
    '"instances":[{"instance_id":"c0000000-0000-4000-8000-000000000001",'
    '"unit_type":"coarse_bar_screen","registry_version":"municipal-structure-1.0",'
    '"label_zh":"粗格栅","parameters":{},"installation":{"counts":{"sets":1},'
    '"dimensions":{}}}]',
).encode()
_EMPTY_INTERFACE_DIGEST = hashlib.sha256(b"[]").hexdigest()  # 空边界 canonical 手排
_CAS_KEYS = frozenset({  # 终稿模型 canonical 键集（14，码点序）
    "boundary_signature", "boundaries", "created_at", "design_id", "design_revision_id",
    "edges", "instances", "method_selections", "process_assumptions", "process_hash",
    "project_id", "registry_version", "revision", "schema_version"})


@contextlib.contextmanager
def _open(tmp_path: Path, *, name: str = "main") -> Iterator[tuple[TestClient, object]]:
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


def _post(client: TestClient, design_id: str, *, key: str, body: bytes,
          if_match: str | None = None) -> object:
    headers = [_JSON, ("idempotency-key", key), _AUTH]
    if if_match is not None:
        headers.append(("if-match", if_match))
    return client.post(f"/api/v2/process-designs/{design_id}/revisions",
                       content=body, headers=headers)


def _seed(client: TestClient, *, label: str = "版本域") -> str:
    """预置项目＋ProcessDesign 空壳（W2 已验操作；返回 design_id）。"""
    made = client.post("/api/v2/projects", content=f'{{"label_zh":"{label}"}}'.encode(),
                       headers=[_JSON, ("idempotency-key", str(uuid.uuid4())), _AUTH])
    assert made.status_code == 200, made.text
    project_id = str(made.json()["project"]["project_id"])
    design = client.post(f"/api/v2/projects/{project_id}/process-designs",
                         content='{"label_zh":"主干"}'.encode(),
                         headers=[_JSON, ("idempotency-key", str(uuid.uuid4())), _AUTH])
    assert design.status_code == 200, design.text
    return str(design.json()["process_design"]["design_id"])


def _state(db: Path) -> dict[str, object]:
    """独立 SQL 观察（版本/回执/事件/outbox/头/目录/指针——norms 独立 SELECT 面）。"""
    with _sql(db) as conn:
        return {
            "versions": conn.execute(
                "SELECT version_id, revision, prior_id, blob_digest, byte_length,"
                " edit_digest, domain_hash, token, boundary_signature FROM versions"
                " ORDER BY revision").fetchall(),
            "receipts": conn.execute("SELECT count(*) FROM receipts").fetchone()[0],
            "events": conn.execute("SELECT seq, envelope_bytes FROM events ORDER BY"
                                   " seq").fetchall(),
            "outbox": conn.execute(
                "SELECT seq, delivered_at FROM outbox ORDER BY seq").fetchall(),
            "head": conn.execute("SELECT head_version_id, head_revision FROM aggregates"
                                 " WHERE kind = 'ProcessDesign'").fetchone(),
            "catalog": conn.execute("SELECT signature, interface_digest FROM"
                                    " boundary_catalog").fetchall(),
            "blob_refs": conn.execute("SELECT digest, byte_length FROM blob_refs").fetchall(),
            "clock": conn.execute("SELECT high FROM event_clock WHERE id = 0").fetchone()[0],
        }


def _cas_path(store_root: Path, digest: str) -> Path:
    return store_root / "blobs" / "sha256" / digest[:2] / digest


def _assert_first_publish(client, runtime, design_id: str) -> tuple[str, str]:
    """首发全套断言（norms VER：ETag 文法/SQL 行/CAS 字节/事件/回执/目录）。"""
    made = _post(client, design_id, key=str(uuid.uuid4()), body=_MIN_BODY)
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
    state = _state(db)
    rows = state["versions"]
    assert len(rows) == 1 and state["clock"] == 1 and state["head"] == (revision_id, 1)
    row = rows[0]
    assert (row[0], row[1], row[2]) == (revision_id, 1, None)  # 首版 prior NULL
    assert row[5] == _MIN_EDIT_DIGEST  # norms 手算 edit_digest 对照
    assert row[7] == etag and isinstance(row[8], str) and row[8] != "0" * 64
    cas_bytes = _cas_path(runtime.store_root, row[3]).read_bytes()  # type: ignore[attr-defined]
    assert hashlib.sha256(cas_bytes).hexdigest() == row[3] and len(cas_bytes) == row[4]
    cas = json.loads(cas_bytes)
    assert set(cas) == _CAS_KEYS and cas["process_hash"] == row[6]
    assert (cas["design_revision_id"], cas["revision"]) == (revision_id, 1)
    assert state["blob_refs"] == [(row[3], row[4])]
    assert state["catalog"] == [(row[8], _EMPTY_INTERFACE_DIGEST)]  # norms 空边界手排
    assert len(state["events"]) == 1 and len(state["outbox"]) == 1
    assert state["outbox"][0][1] is None
    envelope = json.loads(state["events"][0][1])
    assert envelope["type"] == "design_revision_created" and envelope["seq"] == 1
    payload = envelope["payload"]
    assert payload["base_revision_id"] is None  # 首版 base ID=null
    assert (payload["design_revision_id"], payload["process_design_id"]) == (revision_id, design_id)
    with _sql(db) as conn:
        receipt = conn.execute(
            "SELECT original_status, response_headers FROM receipts"
            " WHERE stored_result_ref = ?", (revision_id,)).fetchone()
    assert receipt[0] == 200 and json.loads(receipt[1])["ETag"] == etag
    return revision_id, etag


def test_publish_design_revision(tmp_path: Path) -> None:
    """#6：policy 绑定（邻近候选不顶替）、首发全套、注册负例、数组不误 422。"""
    with _open(tmp_path) as (client, runtime):
        # 邻近候选先落包（未登记）：扫描式装载会在端口构造期摘要核失败——必红面
        neighbor = tmp_path / "pkg" / "municipal" / "quantity-policies-9.9.9.json"
        neighbor.write_text('{"registry_version":"municipal-structure-1.0","rows":[]}',
                            encoding="utf-8")
        design_id = _seed(client)
        revision_id, _etag = _assert_first_publish(client, runtime, design_id)
        port = client.app.state.municipal_registry_port
        pkg_dir = tmp_path / "pkg" / "municipal"
        manifest = json.loads((pkg_dir / "manifest.json").read_text(encoding="utf-8"))
        registered = next(e for e in manifest["files"] if e["role"] == "quantity_policies")
        assert port.policy_source == (registered["path"], registered["sha256"])
        # 注册负例（L0 目录态映射）：未知 registry_version→404 unknown_registry_version
        unknown = _post(client, design_id, key=str(uuid.uuid4()), body=_MIN_BODY.replace(
            b'"registry_version":"municipal-structure-1.0"', b'"registry_version":"nope-9.9"'))
        assert (unknown.status_code, unknown.json()["code"]) == (404, "unknown_registry_version")
        # 数组不是误 422：携带一实例的合法载荷正常推进 v2（老 token 基线）
        head_token = str(_state(runtime.store_root / "waterprint.db")["versions"][0][7])  # type: ignore[attr-defined]
        second = _post(client, design_id, key=str(uuid.uuid4()), body=_ONE_BODY,
                       if_match=head_token)
        assert second.status_code == 200, second.text
        assert second.json()["design_revision"]["revision"] == 2
        state = _state(runtime.store_root / "waterprint.db")  # type: ignore[attr-defined]
        assert len(state["versions"]) == 2 and state["versions"][1][2] == revision_id
        assert state["clock"] == 2 and neighbor.exists()  # 未登记候选从未被装载顶替
    # 已登记文件被换字节则不发布（独立 app：端口未缓存、装载期摘要核、干净存储）
    with _open(tmp_path, name="swapped") as (client2, runtime2):
        design2 = _seed(client2)
        target = pkg_dir / str(registered["path"])
        target.write_bytes(target.read_bytes() + b"\n")  # 换字节（同 JSON、异摘要）
        swapped = _post(client2, design2, key=str(uuid.uuid4()), body=_MIN_BODY)
        assert (swapped.status_code, swapped.json()["code"]) == (422, "validation_failed")
        clean = _state(runtime2.store_root / "waterprint.db")  # type: ignore[attr-defined]
        assert clean["versions"] == [] and clean["clock"] == 0  # 零版本/零事件


def test_get_design_revision(tmp_path: Path) -> None:
    """#7：协商矩阵、text identity/强 tag、公共头、历史字节/tag 不变。"""
    with _open(tmp_path) as (client, runtime):
        design_id = _seed(client)
        revision_id, etag = _assert_first_publish(client, runtime, design_id)
        base = f"/api/v2/design-revisions/{revision_id}"
        auth = [_AUTH]
        default = client.get(base, headers=auth)
        assert default.status_code == 200
        assert default.headers["content-type"].startswith("application/json")
        assert "etag" not in {name.lower() for name in default.headers}  # JSON 无编辑 ETag
        assert default.json()["design_revision"]["design_revision_id"] == revision_id
        headers = {name.lower(): value for name, value in default.headers.items()}
        vary = {piece.strip().lower() for piece in headers["vary"].split(",")}
        assert vary >= {"accept", "origin"}
        for directive in ("private", "no-store", "no-transform"):
            assert directive in headers["cache-control"]
        # 明确首选 text/plain：体=ASCII identity ID（无引号/换行/BOM）＋强 tag 原样送 #6
        text = client.get(base, headers=[*auth, ("accept", "text/plain")])
        assert text.status_code == 200
        assert text.headers["content-type"].startswith("text/plain")
        assert text.content == revision_id.encode("ascii")
        assert (b'"' not in text.content, b"\n" not in text.content) == (True, True)
        assert (text.content[:3], text.headers["ETag"]) != (b"\xef\xbb\xbf", None)
        assert text.headers["ETag"] == etag
        # 协商矩阵（norms VER：q=0 排除/通配/同权→JSON；显式优先→text）
        for accept, want_text in (
            ("text/plain;q=0", False), ("*/*", False), ("application/json", False),
            ("text/plain;q=0.5, application/json;q=0.5", False),
            ("application/json;q=0.2, text/plain;q=0.8", True),
        ):
            picked = client.get(base, headers=[*auth, ("accept", accept)])
            assert (picked.content == revision_id.encode("ascii")) == want_text, accept
        multi = client.get(base, headers=[*auth, ("accept", "text/plain;q=0.9"),
                                          ("accept", "application/json;q=0.1")])
        assert multi.content == revision_id.encode("ascii")  # 多行 Accept 按原序合并
        # 历史稳定性：头推进后 JSON 水位前进，text 字节/tag 不变
        head_token = str(_state(runtime.store_root / "waterprint.db")["versions"][0][7])  # type: ignore[attr-defined]
        advanced = _post(client, design_id, key=str(uuid.uuid4()), body=_ONE_BODY,
                         if_match=head_token)
        assert advanced.status_code == 200, advanced.text
        assert advanced.headers["ETag"] != etag
        assert client.get(base, headers=auth).json()["snapshot_seq"] == 2  # 水位=已提交事件数
        later_text = client.get(base, headers=[*auth, ("accept", "text/plain")])
        assert later_text.content == revision_id.encode("ascii")  # 历史 text 字节不变
        assert later_text.headers["ETag"] == etag  # 历史 tag 不变


def test_get_design_content(tmp_path: Path) -> None:
    """#8：授权读取封装、无编辑 ETag、拒绝不出字节、损坏不出字节。"""
    with _open(tmp_path) as (client, runtime):
        design_id = _seed(client)
        revision_id, _etag = _assert_first_publish(client, runtime, design_id)
        base = f"/api/v2/design-revisions/{revision_id}/content"
        auth = [_AUTH]
        content = client.get(base, headers=auth)
        assert content.status_code == 200
        assert "etag" not in {name.lower() for name in content.headers}  # 无编辑 ETag
        payload = content.json()
        assert (set(payload), payload["snapshot_seq"]) == ({"snapshot_seq", "content"}, 1)
        assert (set(payload["content"]), payload["content"]["design_revision_id"]) == (
            _CAS_KEYS, revision_id)
        # 未认证/凭据不符→401
        assert client.get(base).status_code == 401
        assert client.get(base, headers=[("authorization", "Bearer wrong")]).status_code == 401
        # 不可见显式 ID 统一 404（不泄露字节/存在性）
        stranger_token = "stranger-token-0123456789abcdef"
        runtime.access.credentials = DeploymentCredentials(
            api_token=stranger_token, principal_id="99999900-0000-4000-8000-000000000009")
        stranger = client.get(base, headers=[("authorization", f"Bearer {stranger_token}")])
        assert stranger.status_code == 404 and "content" not in stranger.json()
        runtime.access.credentials = DeploymentCredentials(
            api_token=W2_TOKEN, principal_id=runtime.root_id)
        # CAS 被换字节→完整性与摘要不符→500 隔离，绝不出坏字节
        state = _state(runtime.store_root / "waterprint.db")  # type: ignore[attr-defined]
        target = _cas_path(runtime.store_root, str(state["versions"][0][3]))  # type: ignore[attr-defined]
        target.write_bytes(b"corrupted-payload")
        broken = client.get(base, headers=auth)
        assert (broken.status_code, "content" in broken.json(),
                broken.json()["code"]) == (500, False, "internal_error")


@pytest.mark.parametrize("kind", ["design"])
def test_first_publish_race(tmp_path: Path, kind: str) -> None:  # noqa: PLR0915
    """[design] 屏障均见零头：一胜一 409（expected_base 恰零长串、十格同头）。"""
    with _open(tmp_path) as (client, runtime):
        design_id = _seed(client)
        barrier = threading.Barrier(2)
        original_publish = runtime.blobs.publish
        # 屏障放行前两请求均过受理观察、CAS 前精确同步（monkeypatch 到点集合）
        runtime.blobs.publish = lambda data: (barrier.wait(timeout=30),  # type: ignore[method-assign]
                                              original_publish(data))[1]
        results: list[tuple[bytes, object]] = []

        def fire(body: bytes) -> None:
            local = TestClient(client.app)  # 独立 portal 线程（无 lifespan 二次进入）
            results.append((body, _post(local, design_id, key=str(uuid.uuid4()), body=body)))

        workers = [threading.Thread(target=fire, args=(body,))
                   for body in (_MIN_BODY, _ONE_BODY)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=30)
        runtime.blobs.publish = original_publish  # type: ignore[method-assign]
        codes = sorted(response.status_code for _body, response in results)
        assert codes == [200, 409], [response.text for _b, response in results]
        winner = next(r for _b, r in results if r.status_code == 200)
        loser_body, loser = next((b, r) for b, r in results if r.status_code == 409)
        winner_id = winner.json()["design_revision"]["design_revision_id"]
        envelope = loser.json()
        assert (envelope["code"], envelope["retryable"]) == ("save_base_conflict", False)
        details = envelope["details"]
        assert set(details) == {
            "conflict_type", "resource_type", "resource_id", "expected_base", "current_base",
            "current_version_id", "current_content_hash", "updated_by", "updated_at",
            "winning_request_id"}
        assert details["expected_base"] == ""  # 长度零字符串（非 null/引号头/可重发 token）
        assert details["conflict_type"] == "version_head_advanced"
        assert details["resource_type"] == "ProcessDesign" and details["resource_id"] == design_id
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        with _sql(db) as conn:
            row = conn.execute(
                "SELECT (SELECT count(*) FROM versions), (SELECT count(*) FROM events),"
                " (SELECT count(*) FROM outbox), (SELECT count(*) FROM receipts WHERE"
                " operation_id='publishDesignRevision'), v.version_id, v.edit_digest,"
                " v.token, v.actor_id, v.winning_request_id FROM versions v").fetchone()
            assert row[0] == row[1] == row[2] == 1  # 恰一版本/事件/outbox
            assert row[3] == 2  # 胜者成功回执＋输家终局回执
            head = conn.execute("SELECT head_version_id FROM aggregates"
                                " WHERE kind='ProcessDesign'").fetchone()[0]
        assert head == winner_id
        assert row[4] == winner_id == details["current_version_id"]  # 十格=同一获胜提交头
        assert details["current_content_hash"] == row[5]
        assert details["current_base"] == row[6] == winner.headers["ETag"]
        assert details["updated_by"] == row[7] and details["winning_request_id"] == row[8]
        # 输家同键同体重试→重放原 409 十格（持久终局回执）；普通稍后漏头→422
        with _sql(db) as conn:
            loser_key = conn.execute(
                "SELECT idempotency_key FROM receipts WHERE original_status = 409"
            ).fetchone()[0]
        loser_replay = _post(client, design_id, key=loser_key, body=loser_body)
        assert (loser_replay.status_code, loser_replay.json()["details"]) == (409, details)
        late = _post(client, design_id, key=str(uuid.uuid4()), body=_MIN_BODY)
        assert late.status_code == 422  # 先有头再到的漏头＝save_base_required（非竞争格）
        assert late.json()["code"] == "save_base_required"
        assert _state(db)["clock"] == 1  # 竞争后零新事件（422 不写版本/头/事件）


@pytest.mark.parametrize("kind", ["design"])
def test_conditions_and_noop(tmp_path: Path, kind: str) -> None:  # noqa: PLR0915
    """[design] 条件矩阵：漏头/任态/弱/空/非法 422、无头携合法 token 422、错 token 409。"""
    with _open(tmp_path) as (client, runtime):
        design_id = _seed(client)
        key1 = str(uuid.uuid4())
        first = _post(client, design_id, key=key1, body=_MIN_BODY)
        assert first.status_code == 200
        token1 = first.headers["ETag"]
        head_id = first.json()["design_revision"]["design_revision_id"]
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        # 已有头普通漏头/任态/弱/空/非法单标签→422 save_base_required（各建自己回执）
        for if_match in (None, "*", 'W/"abc"', "", "abc"):
            rejected = _post(client, design_id, key=str(uuid.uuid4()), body=_MIN_BODY,
                             if_match=if_match)
            assert rejected.status_code == 422, (if_match, rejected.text)
            assert (rejected.json()["code"], rejected.json()["details"]) == (
                "save_base_required", {})
        # 无头携合法 token→422（另一空壳设计；reason=version_head_absent 同码）
        empty_design = _seed(client, label="无头壳")
        carried = _post(client, empty_design, key=str(uuid.uuid4()), body=_MIN_BODY,
                        if_match=f'"{uuid.uuid4().hex}"')
        assert (carried.status_code, carried.json()["code"]) == (422, "save_base_required")
        # 终局拒绝回执=自己的安全回执（stored_result_ref 指自己 receipt_id，不假造 version_id）
        with _sql(db) as conn:
            rejects = conn.execute(
                "SELECT original_status, stored_result_ref, receipt_id FROM receipts"
                " WHERE original_status != 200").fetchall()
        assert len(rejects) == 6 and {row[0] for row in rejects} == {422}
        assert all(row[1] == row[2] for row in rejects)  # 自引用
        # 合法强 token 与当前头不同→409 十格（即使内容恰同也先冲突）
        stale_token = f'"{uuid.uuid4().hex}"'
        conflict = _post(client, design_id, key=str(uuid.uuid4()), body=_MIN_BODY,
                         if_match=stale_token)
        assert conflict.status_code == 409
        details = conflict.json()["details"]
        assert details["conflict_type"] == "version_head_advanced"
        assert details["expected_base"] == stale_token  # 去 OWS 后请求原值
        assert (details["current_base"], details["current_version_id"]) == (token1, head_id)
        # 基线合法＋内容相同→no-op（原 version+原 ETag、零新版本/事件、新键自回执）
        receipts_before = _state(db)["receipts"]
        noop = _post(client, design_id, key=str(uuid.uuid4()), body=_MIN_BODY, if_match=token1)
        assert (noop.status_code, noop.headers["ETag"]) == (200, token1)  # 不另签发
        assert noop.json()["design_revision"]["design_revision_id"] == head_id
        after_noop = _state(db)
        assert (len(after_noop["versions"]), after_noop["clock"]) == (1, 1)
        assert after_noop["receipts"] == receipts_before + 1  # 新键得自己回执
        # 基线合法＋内容不同→推进 v2；原键重放即使头已前进也不改响应
        second = _post(client, design_id, key=str(uuid.uuid4()), body=_ONE_BODY, if_match=token1)
        assert (second.status_code, second.headers["ETag"] != token1) == (200, True)
        assert _state(db)["clock"] == 2
        replay = _post(client, design_id, key=key1, body=_MIN_BODY)
        assert replay.status_code == 200 and replay.content == first.content
        assert replay.headers["ETag"] == token1  # 原版本 ETag 等适用头原样回
        assert {name.lower() for name in replay.headers} >= {"idempotency-replayed"}
        assert _state(db)["clock"] == 2  # 重放零新事件


def test_aba_preserves_old_tokens(tmp_path: Path) -> None:
    """A→B→A 仍新修订：旧 token 不复活、原回执仍重放、同内容仅当前头 no-op。"""
    with _open(tmp_path) as (client, runtime):
        design_id = _seed(client)
        key_a = str(uuid.uuid4())
        first = _post(client, design_id, key=key_a, body=_MIN_BODY)
        assert first.status_code == 200
        token_a = first.headers["ETag"]
        version_a = first.json()["design_revision"]["design_revision_id"]
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        second = _post(client, design_id, key=str(uuid.uuid4()), body=_ONE_BODY, if_match=token_a)
        assert (second.status_code, second.headers["ETag"] != token_a) == (200, True)
        token_b = second.headers["ETag"]
        # A→B→A：同内容回发（tokenB 基线）→新修订 3、新 token（消除 ABA）
        third = _post(client, design_id, key=str(uuid.uuid4()), body=_MIN_BODY, if_match=token_b)
        assert third.status_code == 200
        token_c = third.headers["ETag"]
        assert token_c not in (token_a, token_b)
        assert third.json()["design_revision"]["revision"] == 3
        with _sql(db) as conn:
            rows = conn.execute("SELECT version_id, revision, edit_digest, token FROM versions"
                                " ORDER BY revision").fetchall()
        assert [row[1] for row in rows] == [1, 2, 3]
        assert rows[2][2] == rows[0][2]  # 内容恰同→edit_digest 相同
        assert rows[2][0] != rows[0][0] and rows[2][3] != rows[0][3]  # 仍是新不可变版本
        assert rows[2][0] != version_a
        # 旧 token 不复活：对 v3 头用 tokenA/tokenB→409（expected/current 十格对应）
        for stale in (token_a, token_b):
            stale_try = _post(client, design_id, key=str(uuid.uuid4()), body=_ONE_BODY,
                              if_match=stale)
            assert stale_try.status_code == 409
            assert (stale_try.json()["details"]["expected_base"],
                    stale_try.json()["details"]["current_base"]) == (stale, token_c)
        # 同内容只对当前头 no-op（tokenC）；旧 ETag 不复活
        noop = _post(client, design_id, key=str(uuid.uuid4()), body=_MIN_BODY, if_match=token_c)
        assert (noop.status_code, noop.headers["ETag"], len(_state(db)["versions"])) == (
            200, token_c, 3)
        # 原回执仍重放：key_a 重放 v1 原响应（原版本/原 ETag；头已到 v3 不改响应）
        replay = _post(client, design_id, key=key_a, body=_MIN_BODY)
        assert replay.status_code == 200 and replay.content == first.content
        assert replay.headers["ETag"] == token_a  # 原版本 ETag（头已到 v3 不改响应）
        assert {name.lower() for name in replay.headers} >= {"idempotency-replayed"}
        assert _state(db)["clock"] == 3
