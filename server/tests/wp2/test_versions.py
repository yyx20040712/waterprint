"""municipal 版本域实发（15 nodeid）：三族发布/详情/内容全套判据＋竞争条件矩阵。

输入:  真实工厂 TestClient＋隔离数据包（真源拷贝可换字节）；竞争屏障=
       BlobStore.publish 到点集合；机件在同目录支撑件（不收集 nodeid）
输出:  断言——期望唯一登记处=docs/norms/municipal-storage.md VER 生效段
       （手算 canonical/ETag 文法/条件表/十格/两表示；独立 SELECT＋hashlib）
"""

import hashlib
import json
import sys
import threading
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）

from wp2_case_layout_support import (
    AUTH,
    CASE_BODY_KEYS,
    DESIGN_BODY_KEYS,
    LAYOUT_BODY_KEYS,
    MIN_BODY,
    ONE_BODY,
    assert_first_publish,
    boundary_design_body,
    cas_path,
    case_bound_body,
    case_hash_of,
    case_min_body,
    case_min_canonical,
    case_variant_body,
    content_rejects,
    design_ref_of,
    family_prep,
    layout_body,
    layout_hash_of,
    negotiation_matrix,
    open_isolated,
    post_version,
    publish_first,
    seed_case,
    seed_design,
    seed_layout,
    seed_project,
    sql_ro,
    state_of,
)


def _post(client: TestClient, design_id: str, *, key: str, body: bytes,
          if_match: str | None = None) -> object:
    """设计族实发（通用实发在支撑件 post_version）。"""
    return post_version(client, f"/api/v2/process-designs/{design_id}/revisions",
                        key=key, body=body, if_match=if_match)


def test_publish_design_revision(tmp_path: Path) -> None:
    """#6：policy 绑定（邻近候选不顶替）、首发全套、注册负例、数组不误 422。"""
    with open_isolated(tmp_path) as (client, runtime):
        # 邻近候选先落包（未登记）：扫描式装载会在端口构造期摘要核失败——必红面
        neighbor = tmp_path / "pkg" / "municipal" / "quantity-policies-9.9.9.json"
        neighbor.write_text('{"registry_version":"municipal-structure-1.0","rows":[]}',
                            encoding="utf-8")
        design_id = seed_design(client)
        revision_id, _etag = assert_first_publish(client, runtime, design_id)
        port = client.app.state.municipal_registry_port
        pkg_dir = tmp_path / "pkg" / "municipal"
        manifest = json.loads((pkg_dir / "manifest.json").read_text(encoding="utf-8"))
        registered = next(e for e in manifest["files"] if e["role"] == "quantity_policies")
        assert port.policy_source == (registered["path"], registered["sha256"])
        # 注册负例（L0 目录态映射）：未知 registry_version→404 unknown_registry_version
        unknown = _post(client, design_id, key=str(uuid.uuid4()), body=MIN_BODY.replace(
            b'"registry_version":"municipal-structure-1.0"', b'"registry_version":"nope-9.9"'))
        assert (unknown.status_code, unknown.json()["code"]) == (404, "unknown_registry_version")
        # 数组不是误 422：携带一实例的合法载荷正常推进 v2（老 token 基线）
        head_token = str(state_of(runtime.store_root / "waterprint.db")["versions"][0][7])  # type: ignore[attr-defined]
        second = _post(client, design_id, key=str(uuid.uuid4()), body=ONE_BODY,
                       if_match=head_token)
        assert second.status_code == 200, second.text
        assert second.json()["design_revision"]["revision"] == 2
        state = state_of(runtime.store_root / "waterprint.db")  # type: ignore[attr-defined]
        assert len(state["versions"]) == 2 and state["versions"][1][2] == revision_id
        assert state["clock"] == 2 and neighbor.exists()  # 未登记候选从未被装载顶替
    # 已登记文件被换字节则不发布（独立 app：端口未缓存、装载期摘要核、干净存储）
    with open_isolated(tmp_path, name="swapped") as (client2, runtime2):
        design2 = seed_design(client2)
        target = pkg_dir / str(registered["path"])
        target.write_bytes(target.read_bytes() + b"\n")  # 换字节（同 JSON、异摘要）
        swapped = _post(client2, design2, key=str(uuid.uuid4()), body=MIN_BODY)
        assert (swapped.status_code, swapped.json()["code"]) == (422, "validation_failed")
        clean = state_of(runtime2.store_root / "waterprint.db")  # type: ignore[attr-defined]
        assert clean["versions"] == [] and clean["clock"] == 0  # 零版本/零事件


def test_publish_case_version(tmp_path: Path) -> None:  # noqa: PLR0915  # norms 逐格判据
    """#11：签名目录精确查/完整键/metric/unit、case_hash 独立复算、复用与负例。"""
    with open_isolated(tmp_path) as (client, runtime):
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        pid = seed_project(client)
        design_id = seed_design(client, project_id=pid)
        made = _post(client, design_id, key=str(uuid.uuid4()), body=boundary_design_body())
        assert made.status_code == 200, made.text
        signature, _interface = (str(v) for v in state_of(db)["catalog"][0])  # 独立 SELECT
        case_id = seed_case(client, project_id=pid)
        made = post_version(client, f"/api/v2/cases/{case_id}/versions",
                            key=str(uuid.uuid4()), body=case_bound_body(signature))
        assert made.status_code == 200, made.text
        etag, ref = made.headers["ETag"], made.json()["case_version"]
        assert set(ref) == {"case_version_id", "case_id", "revision", "case_hash"}
        version_id = ref["case_version_id"]
        assert uuid.UUID(version_id).version == 4 and version_id.replace("-", "") not in etag
        assert (ref["case_id"], ref["revision"], made.json()["snapshot_seq"]) == (case_id, 1, 2)
        row = state_of(db, "Case")["versions"][0]
        assert (row[0], row[1], row[2], row[8]) == (version_id, 1, None, signature)
        assert (row[9], row[10]) == (None, None)  # case 族不占 layout 两列
        cas = json.loads(cas_path(runtime.store_root, row[3]).read_bytes())  # type: ignore[attr-defined]
        assert set(cas) == CASE_BODY_KEYS and cas["boundary_signature"] == signature
        assert row[6] == ref["case_hash"] == case_hash_of(cas)  # 独立复算（L0 前像）
        envelope = json.loads(state_of(db, "Case")["events"][-1][1])
        assert envelope["type"] == "case_version_created"
        payload = envelope["payload"]
        assert (payload["case_id"], payload["case_version_id"]) == (case_id, version_id)
        assert payload["base_version_id"] is None and payload["boundary_signature"] == signature
        # 同项目第二 case 复用同一签名（相同接口可复用——不偷绑单一设计）
        case2 = seed_case(client, project_id=pid)
        reuse = post_version(client, f"/api/v2/cases/{case2}/versions",
                             key=str(uuid.uuid4()), body=case_bound_body(signature))
        assert reuse.status_code == 200, reuse.text
        # 最小体 edit_digest 手算 canonical 对照（norms 锚；空边界签名的最小 case）
        min_design = seed_design(client, project_id=pid)
        min_made = _post(client, min_design, key=str(uuid.uuid4()), body=MIN_BODY)
        assert min_made.status_code == 200, min_made.text
        signature_min = str(state_of(db)["catalog"][1][0])  # 空边界签名（独立 SELECT）
        case3 = seed_case(client, project_id=pid)
        minimal = post_version(client, f"/api/v2/cases/{case3}/versions",
                               key=str(uuid.uuid4()), body=case_min_body(signature_min))
        assert minimal.status_code == 200, minimal.text  # 空边界签名下的最小 case 首版
        minimal_id = minimal.json()["case_version"]["case_version_id"]
        rows = {r[0]: r for r in state_of(db, "Case")["versions"]}
        assert rows[minimal_id][5] == hashlib.sha256(case_min_canonical(  # 手算 edit_digest
            signature_min)).hexdigest()
        # 负例（受理校验先于回执——零回执/零版本增量；未知签名不按名称猜）
        ghost = post_version(client, f"/api/v2/cases/{case_id}/versions",
                             key=str(uuid.uuid4()), body=case_min_body("f" * 64))
        assert (ghost.status_code, ghost.json()["details"]) == (
            422, {"field": "boundary_signature"})  # 未知签名（不按名称猜）
        # 跨项目冻结引用：他项目目录签名不可用（按项目精确查）
        foreign = seed_case(client, project_id=seed_project(client, label="异项目"))
        cross = post_version(client, f"/api/v2/cases/{foreign}/versions",
                             key=str(uuid.uuid4()), body=case_min_body(signature))
        assert cross.status_code == 422 and cross.json()["code"] == "validation_failed"
        before = state_of(db)["receipts"]  # 负例基准（种子回执已定格）
        for mode in ("missing_effluent", "wrong_unit", "ghost"):  # 完整键/metric/unit 逐格
            bad = post_version(client, f"/api/v2/cases/{case3}/versions",
                               key=str(uuid.uuid4()),
                               body=case_variant_body(signature, mode=mode))
            assert (bad.status_code, bad.json()["code"]) == (422, "validation_failed"), mode
        after = state_of(db)
        assert after["receipts"] == before and len(state_of(db, "Case")["versions"]) == 3


def test_publish_layout_revision(tmp_path: Path) -> None:  # noqa: PLR0915  # norms 逐格判据
    """#15：来源 ref 四字段核、placement 实例归属、冻结指纹入 layout_hash、三字段 ref。"""
    with open_isolated(tmp_path) as (client, runtime):
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        pid = seed_project(client)
        design_id = seed_design(client, project_id=pid)
        made = post_version(client, f"/api/v2/process-designs/{design_id}/revisions",
                            key=str(uuid.uuid4()), body=boundary_design_body())
        assert made.status_code == 200, made.text
        ref = design_ref_of(made.json())
        layout_id = seed_layout(client, project_id=pid)
        made = post_version(client, f"/api/v2/site-layouts/{layout_id}/revisions",
                            key=str(uuid.uuid4()), body=layout_body(ref))
        assert made.status_code == 200, made.text
        etag, detail = made.headers["ETag"], made.json()
        assert etag.startswith('"') and etag.endswith('"') and len(etag) == 34
        assert (detail["snapshot_seq"], detail["site_layout_revision"]["revision"]) == (2, 1)
        ref_out = detail["site_layout_revision"]
        assert set(ref_out) == {"layout_id", "revision", "layout_hash"}  # 三字段正典
        assert ref_out["layout_id"] == layout_id
        row = state_of(db, "SiteLayout")["versions"][0]
        version_id = row[0]
        assert (row[1], row[2]) == (1, None)
        assert (row[8], row[9], row[10]) == (None, ref["design_revision_id"], "a" * 64)
        cas = json.loads(cas_path(runtime.store_root, row[3]).read_bytes())  # type: ignore[attr-defined]
        assert set(cas) == LAYOUT_BODY_KEYS
        assert cas["geometry_fingerprint"] == "a" * 64  # 冻结入参原样入 CAS
        assert cas["based_on_design_revision"] == ref  # 四字段来源冻结
        assert row[6] == ref_out["layout_hash"] == layout_hash_of(cas)  # 指纹参与 hash（复算）
        payload = json.loads(state_of(db, "SiteLayout")["events"][-1][1])["payload"]
        assert (payload["site_layout_id"], payload["layout_revision_id"]) == (layout_id, version_id)
        assert payload["geometry_fingerprint"] == "a" * 64 and payload["base_revision_id"] is None
        # 异项目来源（跨项目冻结引用）与伪造 ref（process_hash 换格）逐格 422
        pid2 = seed_project(client, label="异项目布局")
        design2 = seed_design(client, project_id=pid2)
        made2 = post_version(client, f"/api/v2/process-designs/{design2}/revisions",
                             key=str(uuid.uuid4()), body=boundary_design_body())
        assert made2.status_code == 200, made2.text
        layout2 = seed_layout(client, project_id=pid2)
        cross = post_version(client, f"/api/v2/site-layouts/{layout2}/revisions",
                             key=str(uuid.uuid4()), body=layout_body(ref))
        assert (cross.status_code, cross.json()["code"]) == (422, "validation_failed")
        assert cross.json()["details"] == {"field": "based_on_design_revision"}
        forged = post_version(client, f"/api/v2/site-layouts/{layout2}/revisions",
                              key=str(uuid.uuid4()),
                              body=layout_body({**ref, "process_hash": "e" * 64}))
        assert (forged.status_code, forged.json()["code"]) == (422, "validation_failed")
        ghost = str(uuid.uuid4())
        ghostly = post_version(client, f"/api/v2/site-layouts/{layout2}/revisions",
                               key=str(uuid.uuid4()),
                               body=layout_body(ref2 := design_ref_of(made2.json()),
                                                placements=json.dumps({ghost: "P"})))
        assert (ghostly.status_code, ghostly.json()["details"]["field"]) == (
            422, f"placements/{ghost}")  # 实例归属：不发明实例
        ok = post_version(client, f"/api/v2/site-layouts/{layout2}/revisions",
                          key=str(uuid.uuid4()), body=layout_body(ref2))
        assert ok.status_code == 200, ok.text
        assert ok.json()["site_layout_revision"]["layout_id"] == layout2


def test_get_design_revision(tmp_path: Path) -> None:
    """#7：协商矩阵、text identity/强 tag、公共头、历史字节/tag 不变。"""
    with open_isolated(tmp_path) as (client, runtime):
        design_id = seed_design(client)
        revision_id, etag = assert_first_publish(client, runtime, design_id)
        base = f"/api/v2/design-revisions/{revision_id}"
        negotiation_matrix(client, base, revision_id, etag)
        # 历史稳定性：头推进后 JSON 水位前进，text 字节/tag 不变
        head_token = str(state_of(runtime.store_root / "waterprint.db")["versions"][0][7])  # type: ignore[attr-defined]
        advanced = _post(client, design_id, key=str(uuid.uuid4()), body=ONE_BODY,
                         if_match=head_token)
        assert advanced.status_code == 200, advanced.text
        assert advanced.headers["ETag"] != etag
        assert client.get(base, headers=[AUTH]).json()["snapshot_seq"] == 2  # 水位=已提交事件数
        later_text = client.get(base, headers=[AUTH, ("accept", "text/plain")])
        assert later_text.content == revision_id.encode("ascii")  # 历史 text 字节不变
        assert later_text.headers["ETag"] == etag  # 历史 tag 不变


def test_get_case_version(tmp_path: Path) -> None:
    """#12：协商矩阵、text identity/强 tag 直送 #11 配对、异项目事件前后水位。"""
    with open_isolated(tmp_path) as (client, runtime):
        spec = family_prep(client, "case")
        version_id, etag, _detail = publish_first(client, runtime, spec)
        base = f"/api/v2/case-versions/{version_id}"
        negotiation_matrix(client, base, version_id, etag)
        # ETag 直送配对发布验证：text 头强 tag 作 If-Match 同体重发 → no-op（原 tag 复用）
        token = client.get(base, headers=[AUTH, ("accept", "text/plain")]).headers["ETag"]
        paired = post_version(client, str(spec["path"]), key=str(uuid.uuid4()),
                              body=spec["bodies"][0], if_match=token)
        assert (paired.status_code, paired.headers["ETag"]) == (200, etag)
        # 异项目事件前进后 JSON 水位前进；历史 text 字节/tag 不变（不挂永久版 tag）
        other = seed_design(client, project_id=seed_project(client, label="异项目"))
        bumped = _post(client, other, key=str(uuid.uuid4()), body=MIN_BODY)
        assert bumped.status_code == 200, bumped.text
        assert client.get(base, headers=[AUTH]).json()["snapshot_seq"] == 3  # 预发＋本版＋异项目
        later = client.get(base, headers=[AUTH, ("accept", "text/plain")])
        assert later.content == version_id.encode("ascii") and later.headers["ETag"] == etag


def test_get_layout_revision(tmp_path: Path) -> None:
    """#16：独立不可变 revision_id 寻址、协商、直送 #15 配对、不以父 ID 替代。"""
    with open_isolated(tmp_path) as (client, runtime):
        spec = family_prep(client, "layout")
        layout_id = spec["aggregate_id"]
        version_id, etag, _detail = publish_first(client, runtime, spec)
        base = f"/api/v2/layout-revisions/{version_id}"
        negotiation_matrix(client, base, version_id, etag)
        token = client.get(base, headers=[AUTH, ("accept", "text/plain")]).headers["ETag"]
        paired = post_version(client, str(spec["path"]), key=str(uuid.uuid4()),
                              body=spec["bodies"][0], if_match=token)
        assert (paired.status_code, paired.headers["ETag"]) == (200, etag)
        # 独立寻址：layout 父 ID（跨版本不变）不可替代 revision_id（#15 ref 不含 ID）
        wrong = client.get(f"/api/v2/layout-revisions/{layout_id}", headers=[AUTH])
        assert wrong.status_code == 404 and "content" not in wrong.json()
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        head_token = str(state_of(db, "SiteLayout")["versions"][0][7])
        second = post_version(client, str(spec["path"]), key=str(uuid.uuid4()),
                              body=spec["bodies"][1], if_match=head_token)
        assert second.status_code == 200, second.text
        v2 = str(state_of(db, "SiteLayout")["versions"][1][0])
        assert client.get(f"/api/v2/layout-revisions/{version_id}", headers=[AUTH]).status_code == 200
        again = client.get(f"/api/v2/layout-revisions/{v2}", headers=[AUTH])
        assert again.json()["site_layout_revision"]["layout_id"] == layout_id  # 父 ID 跨版不变
        assert v2 != layout_id and client.get(f"/api/v2/layout-revisions/{v2}",
                                              headers=[AUTH]).headers.get("etag") is None


def test_get_design_content(tmp_path: Path) -> None:
    """#8：授权读取封装、无编辑 ETag、拒绝不出字节、损坏不出字节。"""
    with open_isolated(tmp_path) as (client, runtime):
        design_id = seed_design(client)
        revision_id, _etag = assert_first_publish(client, runtime, design_id)
        base = f"/api/v2/design-revisions/{revision_id}/content"
        content = client.get(base, headers=[AUTH])
        assert content.status_code == 200
        assert "etag" not in {name.lower() for name in content.headers}  # 无编辑 ETag
        payload = content.json()
        assert (set(payload), payload["snapshot_seq"]) == ({"snapshot_seq", "content"}, 1)
        assert (set(payload["content"]), payload["content"]["design_revision_id"]) == (
            DESIGN_BODY_KEYS, revision_id)
        content_rejects(client, runtime, base, "ProcessDesign")  # 401/404/损坏隔离共用机件


def test_get_case_content(tmp_path: Path) -> None:
    """#13：与 #8 同授权/完整性链——封装读取、无编辑 ETag、拒绝不出字节。"""
    with open_isolated(tmp_path) as (client, runtime):
        spec = family_prep(client, "case")
        version_id, _etag, _detail = publish_first(client, runtime, spec)
        base = f"/api/v2/case-versions/{version_id}/content"
        content = client.get(base, headers=[AUTH])
        assert content.status_code == 200
        assert "etag" not in {name.lower() for name in content.headers}  # 无编辑 ETag
        payload = content.json()
        # 水位=种子设计事件＋本版事件（case 预发一篇——见 family_prep）
        assert (set(payload), payload["snapshot_seq"]) == ({"snapshot_seq", "content"}, 2)
        row = state_of(runtime.store_root / "waterprint.db", "Case")["versions"][0]  # type: ignore[attr-defined]
        cas_bytes = cas_path(runtime.store_root, row[3]).read_bytes()  # type: ignore[attr-defined]
        assert payload["content"] == json.loads(cas_bytes)  # content=CAS canonical 本体
        assert payload["content"]["case_version_id"] == version_id
        content_rejects(client, runtime, base, "Case")  # 401/404/损坏隔离共用机件


@pytest.mark.parametrize("kind", ["design", "case", "layout"])
def test_first_publish_race(tmp_path: Path, kind: str) -> None:  # noqa: PLR0915
    """[design/case/layout] 屏障均见零头：一胜一 409（expected_base 恰零长串、十格同头）。"""
    with open_isolated(tmp_path) as (client, runtime):
        spec = family_prep(client, kind)
        aggregate_id = str(spec["aggregate_id"])
        # 屏障放行前两请求均过受理观察、CAS 前精确同步（monkeypatch 到点集合）
        barrier = threading.Barrier(2)
        original_publish = runtime.blobs.publish
        gate = lambda data: (barrier.wait(timeout=30), original_publish(data))[1]  # noqa: E731
        runtime.blobs.publish = gate  # type: ignore[method-assign]
        results: list[tuple[bytes, object]] = []

        def fire(body: bytes) -> None:
            local = TestClient(client.app)  # 独立 portal 线程（无 lifespan 二次进入）
            results.append((body, post_version(local, str(spec["path"]),
                                               key=str(uuid.uuid4()), body=body)))

        workers = [threading.Thread(target=fire, args=(body,)) for body in spec["bodies"]]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=30)
        runtime.blobs.publish = original_publish  # type: ignore[method-assign]
        codes = sorted(response.status_code for _body, response in results)
        assert codes == [200, 409], [response.text for _b, response in results]
        winner = next(r for _b, r in results if r.status_code == 200)
        loser_body, loser = next((b, r) for b, r in results if r.status_code == 409)
        envelope, details = loser.json(), loser.json()["details"]
        assert (envelope["code"], envelope["retryable"]) == ("save_base_conflict", False)
        assert set(details) == {"conflict_type", "resource_type", "resource_id",
            "expected_base", "current_base", "current_version_id", "current_content_hash",
            "updated_by", "updated_at", "winning_request_id"}
        assert details["expected_base"] == ""  # 长度零字符串（非 null/引号头/可重发 token）
        assert details["conflict_type"] == "version_head_advanced"
        assert details["resource_type"] == spec["resource_type"]
        assert details["resource_id"] == aggregate_id
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        watermark = 1 if spec["kind_db"] == "ProcessDesign" else 2  # 种子设计事件
        with sql_ro(db) as conn:
            row = conn.execute(
                "SELECT (SELECT count(*) FROM versions WHERE kind=?),"
                " (SELECT count(*) FROM events), (SELECT count(*) FROM outbox),"
                " (SELECT count(*) FROM receipts WHERE operation_id=?),"
                " v.version_id, v.edit_digest, v.token, v.actor_id,"
                " v.winning_request_id FROM versions v WHERE v.kind=?",
                (spec["kind_db"], spec["operation"], spec["kind_db"])).fetchone()
            assert row[0] == 1 and row[1] == row[2] == watermark  # 本族恰一版本；水位含种子
            assert row[3] == 2  # 胜者成功回执＋输家终局回执
            head = conn.execute("SELECT head_version_id FROM aggregates"
                                " WHERE kind=?", (spec["kind_db"],)).fetchone()[0]
        winner_id = str(head)  # 胜者显式 ID=获胜提交头行（layout ref 不含版本 ID）
        assert row[4] == winner_id == details["current_version_id"]  # 十格=同一获胜提交头
        assert details["current_content_hash"] == row[5]
        assert details["current_base"] == row[6] == winner.headers["ETag"]
        assert details["updated_by"] == row[7] and details["winning_request_id"] == row[8]
        # 输家同键同体重试→重放原 409 十格（持久终局回执）；普通稍后漏头→422
        with sql_ro(db) as conn:
            loser_key = conn.execute("SELECT idempotency_key FROM receipts"
                                     " WHERE original_status = 409").fetchone()[0]
        loser_replay = post_version(client, str(spec["path"]), key=loser_key,
                                    body=loser_body)
        assert (loser_replay.status_code, loser_replay.json()["details"]) == (409, details)
        late = post_version(client, str(spec["path"]), key=str(uuid.uuid4()),
                            body=spec["bodies"][0])
        assert (late.status_code, late.json()["code"]) == (422, "save_base_required")
        assert state_of(db)["clock"] == watermark  # 竞争后零新事件（422 不写版本/头/事件）


@pytest.mark.parametrize("kind", ["design", "case", "layout"])
def test_conditions_and_noop(tmp_path: Path, kind: str) -> None:  # noqa: PLR0915
    """[design/case/layout] 条件矩阵：漏头/任态/弱/空/非法 422、无头携合法 token 422、错 token 409。"""
    with open_isolated(tmp_path) as (client, runtime):
        spec = family_prep(client, kind)
        aggregate_id, key1 = str(spec["aggregate_id"]), str(uuid.uuid4())
        first = post_version(client, str(spec["path"]), key=key1, body=spec["bodies"][0])
        assert first.status_code == 200, first.text
        token1 = first.headers["ETag"]
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        head_id = str(state_of(db, spec["kind_db"])["head"][0])
        # 已有头普通漏头/任态/弱/空/非法单标签→422 save_base_required（各建自己回执）
        for if_match in (None, "*", 'W/"abc"', "", "abc"):
            rejected = post_version(client, str(spec["path"]), key=str(uuid.uuid4()),
                                    body=spec["bodies"][0], if_match=if_match)
            assert rejected.status_code == 422, (if_match, rejected.text)
            assert (rejected.json()["code"],
                    rejected.json()["details"]) == ("save_base_required", {})
        # 无头携合法 token→422（同族另一空壳；reason=version_head_absent 同码）
        empty_id = str(spec["seeder"]())
        carried = post_version(client, str(spec["path_of"](empty_id)),
                               key=str(uuid.uuid4()), body=spec["bodies"][0],
                               if_match=f'"{uuid.uuid4().hex}"')
        assert (carried.status_code, carried.json()["code"]) == (422, "save_base_required")
        # 终局拒绝回执=自己的安全回执（stored_result_ref 指自己 receipt_id，不假造 version_id）
        with sql_ro(db) as conn:
            rejects = conn.execute("SELECT original_status, stored_result_ref, receipt_id"
                                   " FROM receipts WHERE original_status != 200").fetchall()
        assert len(rejects) == 6 and {row[0] for row in rejects} == {422}
        assert all(row[1] == row[2] for row in rejects)  # 自引用
        # 合法强 token 与当前头不同→409 十格（即使内容恰同也先冲突）
        stale_token = f'"{uuid.uuid4().hex}"'
        conflict = post_version(client, str(spec["path"]), key=str(uuid.uuid4()),
                                body=spec["bodies"][0], if_match=stale_token)
        assert conflict.status_code == 409
        details = conflict.json()["details"]
        assert details["conflict_type"] == "version_head_advanced"  # 即使内容恰同也先冲突
        assert details["expected_base"] == stale_token  # 去 OWS 后请求原值
        assert (details["current_base"], details["current_version_id"]) == (token1, head_id)
        assert details["resource_id"] == aggregate_id
        # 基线合法＋内容相同→no-op（原 version+原 ETag、零新版本/事件、新键自回执）
        receipts_before = state_of(db)["receipts"]
        noop = post_version(client, str(spec["path"]), key=str(uuid.uuid4()),
                            body=spec["bodies"][0], if_match=token1)
        watermark = 1 if spec["kind_db"] == "ProcessDesign" else 2  # 种子设计事件
        assert (noop.status_code, noop.headers["ETag"]) == (200, token1)  # 不另签发
        after_noop = state_of(db, spec["kind_db"])  # 本族作用域（非默认设计族）
        assert (len(after_noop["versions"]), after_noop["clock"]) == (1, watermark)
        assert after_noop["head"] == (head_id, 1)  # 原 head/winning_request_id 不动
        assert after_noop["receipts"] == receipts_before + 1  # 新键得自己回执
        # 基线合法＋内容不同→推进 v2；原键重放即使头已前进也不改响应
        second = post_version(client, str(spec["path"]), key=str(uuid.uuid4()),
                              body=spec["bodies"][1], if_match=token1)
        assert (second.status_code, second.headers["ETag"] != token1) == (200, True)
        assert state_of(db)["clock"] == watermark + 1
        replay = post_version(client, str(spec["path"]), key=key1, body=spec["bodies"][0])
        assert replay.status_code == 200 and replay.content == first.content
        assert replay.headers["ETag"] == token1  # 原版本 ETag 等适用头原样回
        assert {name.lower() for name in replay.headers} >= {"idempotency-replayed"}
        assert state_of(db)["clock"] == watermark + 1  # 重放零新事件


def test_aba_preserves_old_tokens(tmp_path: Path) -> None:
    """A→B→A 仍新修订：旧 token 不复活、原回执仍重放、同内容仅当前头 no-op。"""
    with open_isolated(tmp_path) as (client, runtime):
        design_id = seed_design(client)
        key_a = str(uuid.uuid4())
        first = _post(client, design_id, key=key_a, body=MIN_BODY)
        assert first.status_code == 200
        token_a = first.headers["ETag"]
        version_a = first.json()["design_revision"]["design_revision_id"]
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        second = _post(client, design_id, key=str(uuid.uuid4()), body=ONE_BODY, if_match=token_a)
        assert (second.status_code, second.headers["ETag"] != token_a) == (200, True)
        token_b = second.headers["ETag"]
        # A→B→A：同内容回发（tokenB 基线）→新修订 3、新 token（消除 ABA）
        third = _post(client, design_id, key=str(uuid.uuid4()), body=MIN_BODY, if_match=token_b)
        assert third.status_code == 200
        token_c = third.headers["ETag"]
        assert token_c not in (token_a, token_b)
        assert third.json()["design_revision"]["revision"] == 3
        rows = state_of(db)["versions"]
        assert [row[1] for row in rows] == [1, 2, 3]
        assert rows[2][5] == rows[0][5]  # 内容恰同→edit_digest 相同
        assert rows[2][0] != rows[0][0] and rows[2][7] != rows[0][7]  # 仍是新不可变版本
        assert rows[2][0] != version_a
        # 旧 token 不复活：对 v3 头用 tokenA/tokenB→409（expected/current 十格对应）
        for stale in (token_a, token_b):
            stale_try = _post(client, design_id, key=str(uuid.uuid4()), body=ONE_BODY,
                              if_match=stale)
            assert stale_try.status_code == 409
            assert (stale_try.json()["details"]["expected_base"],
                    stale_try.json()["details"]["current_base"]) == (stale, token_c)
        # 同内容只对当前头 no-op（tokenC）；旧 ETag 不复活
        noop = _post(client, design_id, key=str(uuid.uuid4()), body=MIN_BODY, if_match=token_c)
        assert (noop.status_code, noop.headers["ETag"], len(state_of(db)["versions"])) == (
            200, token_c, 3)
        # 原回执仍重放：key_a 重放 v1 原响应（原版本/原 ETag；头已到 v3 不改响应）
        replay = _post(client, design_id, key=key_a, body=MIN_BODY)
        assert replay.status_code == 200 and replay.content == first.content
        assert replay.headers["ETag"] == token_a  # 原版本 ETag（头已到 v3 不改响应）
        assert {name.lower() for name in replay.headers} >= {"idempotency-replayed"}
        assert state_of(db)["clock"] == 3
