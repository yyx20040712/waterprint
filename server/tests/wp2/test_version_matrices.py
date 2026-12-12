"""municipal 版本域竞争/条件矩阵（7 nodeid，自 test_versions.py 按职责迁出）。

输入:  真实工厂 TestClient＋隔离数据包；竞争屏障=BlobStore.publish 到点集合
输出:  断言——首发竞争（一胜一 409 十格同头）、条件基线矩阵（422/409 逐格
       ＋no-op 复用）、ABA 旧 token 不复活；W3 两断言恢复（M2）：详情默认
       JSON 版本 ID==所寻址 ID（经族元数据 detail_key/id_key——协商矩阵侧）、
       no-op 响应体版本 ID==原 head ID（不只核 ETag/SQL/回执）。期望唯一登记
       处=docs/norms/municipal-storage.md VER 生效段
"""

import sys
import threading
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from waterprint_server.services.municipal_versions import VersionRepository

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）

from wp2_case_layout_support import family_prep, open_isolated, post_version
from wp2_sql_observers import sql_ro, state_of


@pytest.mark.parametrize("kind", ["design", "case", "layout"])
def test_first_publish_race(tmp_path: Path, kind: str) -> None:  # noqa: PLR0915
    """[design/case/layout] 屏障均见零头：一胜一 409（expected_base 恰零长串、十格同头）。"""
    with open_isolated(tmp_path) as (client, runtime):
        spec = family_prep(client, kind)
        aggregate_id = str(spec["aggregate_id"])
        # 屏障＝两请求受理观察的头读到点（均读到零头、尚未进入串行预备——slots=1
        # 下名额串行化预备段，CAS 屏障会自相等待；同步点随 B2/M1 整改裁定迁移）
        barrier = threading.Barrier(2)
        original_read_head = VersionRepository.read_head
        observed = {"count": 0}

        def synced_read_head(*args: object, **kwargs: object) -> object:
            observed["count"] += 1
            if observed["count"] <= 2:  # 前两次调用＝两请求受理观察的头读
                barrier.wait(timeout=30)
            return original_read_head(*args, **kwargs)  # type: ignore[arg-type]

        VersionRepository.read_head = synced_read_head  # type: ignore[method-assign]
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
        VersionRepository.read_head = original_read_head  # type: ignore[method-assign]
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
        noop_inner = noop.json()[spec["detail_key"]]  # W3 断言恢复（M2）：体指认原 head
        if spec["id_key"] in noop_inner:  # design/case 四字段 ref：显式版本 ID==原 head ID
            assert noop_inner[spec["id_key"]] == head_id
        else:  # layout 三字段正典（X-25 无显式修订 ID）：layout_hash＋revision 指认原 head
            assert (noop_inner["layout_hash"], noop_inner["revision"]) == (
                state_of(db, spec["kind_db"])["versions"][-1][6], 1)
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
        spec = family_prep(client, "design")
        key_a = str(uuid.uuid4())
        first = post_version(client, str(spec["path"]), key=key_a, body=spec["bodies"][0])
        assert first.status_code == 200
        token_a = first.headers["ETag"]
        version_a = first.json()["design_revision"]["design_revision_id"]
        db = runtime.store_root / "waterprint.db"  # type: ignore[attr-defined]
        second = post_version(client, str(spec["path"]), key=str(uuid.uuid4()),
                              body=spec["bodies"][1], if_match=token_a)
        assert (second.status_code, second.headers["ETag"] != token_a) == (200, True)
        token_b = second.headers["ETag"]
        # A→B→A：同内容回发（tokenB 基线）→新修订 3、新 token（消除 ABA）
        third = post_version(client, str(spec["path"]), key=str(uuid.uuid4()),
                             body=spec["bodies"][0], if_match=token_b)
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
            stale_try = post_version(client, str(spec["path"]), key=str(uuid.uuid4()),
                                     body=spec["bodies"][1], if_match=stale)
            assert stale_try.status_code == 409
            assert (stale_try.json()["details"]["expected_base"],
                    stale_try.json()["details"]["current_base"]) == (stale, token_c)
        # 同内容只对当前头 no-op（tokenC）；旧 ETag 不复活
        noop = post_version(client, str(spec["path"]), key=str(uuid.uuid4()),
                            body=spec["bodies"][0], if_match=token_c)
        assert (noop.status_code, noop.headers["ETag"], len(state_of(db)["versions"])) == (
            200, token_c, 3)
        assert noop.json()["design_revision"]["design_revision_id"] == rows[2][0]  # no-op 体=v3
        # 原回执仍重放：key_a 重放 v1 原响应（原版本/原 ETag；头已到 v3 不改响应）
        replay = post_version(client, str(spec["path"]), key=key_a, body=spec["bodies"][0])
        assert replay.status_code == 200 and replay.content == first.content
        assert replay.headers["ETag"] == token_a  # 原版本 ETag（头已到 v3 不改响应）
        assert {name.lower() for name in replay.headers} >= {"idempotency-replayed"}
        assert state_of(db)["clock"] == 3
        assert str(state_of(db)["head"][0]) == rows[2][0]  # 当前头=v3（旧 token 不复活）
