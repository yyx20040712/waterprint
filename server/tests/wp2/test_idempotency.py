"""municipal 幂等回执实发（本波九 nodeid）：同键并发/原回执/两主体/原始线/F2 断点。

输入:  真实工厂进程内 TestClient（原始线/F2 用受控子进程真 uvicorn 回环）＋
       独立只读连接（同根惯例显式导入 test_storage.py 私有上下文——不 import
       其他 test_* 函数、不加 conftest、不重复收集）；F2=子进程内 SQL trace/
       ASGI send 包装发「已到」信号后阻塞等 SIGKILL（外部确认屏障，无随机
       sleep、无生产 failpoint）
输出:  断言——期望唯一登记处=docs/norms/municipal-storage.md ID/WIRE 生效段
       （H21 独立向量、raw 线判定表、F2 断点差集；判定次序=先 replay/
       conflict 再其余；未受理拒绝不建回执）
"""

# ══════════════════════════════════════════════════════════════════
# 规格：norms ID/WIRE 生效段（设计 §4.1/§4.2）。14 nodeid＝W2 九＋W3 五
# 版本侧断点（#6 首发；commit 前版本/头/seq/事件/outbox 全无——最多 CAS
# 孤儿、原键可执行；W2 三断点判据不变；两主体用受控可信解析器）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import contextlib
import json
import os
import select
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path as _Path

sys.path.insert(0, str(_Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）

import pytest
from fastapi.testclient import TestClient
from test_storage import W2_TOKEN, _settings, _sql

from waterprint_server.municipal import create_app
from waterprint_server.routers.municipal_protocol import MunicipalHttpError, new_request_id
from waterprint_server.routers.municipal_wire import ensure_scope_coherence
from waterprint_server.services.municipal_access import DeploymentCredentials

_SERVER_ROOT = _Path(__file__).resolve().parents[2]
_READINESS_TIMEOUT_S = 30.0
_SUBPROCESS_TIMEOUT_S = 90.0
F2_BODY = '{"label_zh":"断点体"}'.encode()
_F2_DRIVER = r'''
import os, sqlite3, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
barrier, port, root, needle = sys.argv[2], sys.argv[3], Path(sys.argv[4]), sys.argv[5]
sys.argv = sys.argv[:1]
def reached():  # IPC「已到」信号＋阻塞等 SIGKILL（无随机 sleep）
    print("REACHED " + barrier, flush=True); sys.stdin.buffer.read(1)
if needle:
    original_connect = sqlite3.connect
    def traced(*args, **kwargs):
        conn = original_connect(*args, **kwargs)
        conn.set_trace_callback(lambda sql: reached() if needle in sql else None)
        return conn
    sqlite3.connect = traced
from waterprint_server.municipal import create_app
from waterprint_server.settings import Settings
app = create_app(Settings(
    host="127.0.0.1", port=int(port), api_token=sys.argv[0] if False else os.environ["WATERPRINT_API_TOKEN"],
    municipal_store_root=root, municipal_state_dir=Path(os.environ["WATERPRINT_MUNICIPAL_STATE_DIR"]),
))
if barrier == "after-commit-before-response":
    async def cut_app(scope, receive, send):
        async def forwarding(message):
            if message.get("type") == "http.response.start":
                reached()
            await send(message)
        await app(scope, receive, forwarding)
else:
    cut_app = app
import uvicorn
uvicorn.run(cut_app, host="127.0.0.1", port=int(port), log_level="warning", access_log=False)
'''


@contextlib.contextmanager
def _open(tmp_path: _Path, *, token: str = W2_TOKEN) -> Iterator[tuple[TestClient, object]]:
    """真实 lifespan app（显式私有 store/state；token 可替——两主体面）。"""
    settings = _settings(tmp_path, municipal_store_root=tmp_path / "store",
                         municipal_state_dir=tmp_path / "state", api_token=token)
    app = create_app(settings)
    with TestClient(app) as client:
        yield client, app.state.municipal_runtime


def _post(  # noqa: PLR0913  # 实发面（头列表原样构造）
    client: TestClient, path: str, *, key: str, body: bytes, token: str = W2_TOKEN,
    headers: list[tuple[str, str]] | None = None,
) -> object:
    """七键命令实发（显式原始头列表——重复行/原样大小写由用例构造）。"""
    base = headers if headers is not None else [
        ("content-type", "application/json"), ("idempotency-key", key),
        ("authorization", f"Bearer {token}"),
    ]
    return client.post(path, content=body, headers=base)


def _body(label: str) -> bytes:
    return f'{{"label_zh":"{label}"}}'.encode()


def _counts(db: _Path) -> dict[str, int]:
    """独立 SQL 计数（projects/receipts/insert_clock/events/outbox——F2 差集面）。"""
    with _sql(db) as conn:
        return {
            "projects": conn.execute("SELECT count(*) FROM projects").fetchone()[0],
            "receipts": conn.execute("SELECT count(*) FROM receipts").fetchone()[0],
            "insert_clock": conn.execute("SELECT generation FROM insert_clock WHERE id = 0").fetchone()[0],
            "events": conn.execute("SELECT count(*) FROM events").fetchone()[0],
            "outbox": conn.execute("SELECT count(*) FROM outbox").fetchone()[0],
        }


def test_same_key_concurrent_and_changed(tmp_path: _Path) -> None:
    """同键并发只一个可见效果；异 body 409 幂等冲突不改原行（先 replay/conflict）。"""
    with _open(tmp_path) as (client, runtime):
        db = runtime.store_root / "waterprint.db"
        key = str(uuid.uuid4())
        barrier = threading.Barrier(2)
        results: list[object] = []

        def fire() -> None:
            local = TestClient(client.app)  # 独立 portal 线程（无 lifespan 二次进入）
            barrier.wait(timeout=30)
            results.append(local.post(
                "/api/v2/projects", content=_body("并发体"),
                headers=[("content-type", "application/json"), ("idempotency-key", key),
                         ("authorization", f"Bearer {W2_TOKEN}")],
            ))

        workers = [threading.Thread(target=fire) for _ in range(2)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=30)
        assert all(getattr(r, "status_code", 0) == 200 for r in results), [r.text for r in results]
        replayed = sorted("idempotency-replayed" in {name.lower() for name in r.headers} for r in results)
        assert replayed == [False, True]  # 恰一次执行＋一次重放（名额串行预备面）
        assert _counts(db) == {"projects": 1, "receipts": 1, "insert_clock": 1,
                               "events": 0, "outbox": 0}
        # 异 body 同键 → 409 idempotency_conflict（L0 十格前三：conflict_type/
        # original_request_id/stored_result_ref），原行不改
        changed = _post(client, "/api/v2/projects", key=key, body=_body("改动体"))
        assert changed.status_code == 409
        details = changed.json()["details"]
        assert details["conflict_type"] == "idempotency_payload_mismatch"
        with _sql(db) as conn:
            original_request_id, stored_ref, receipt_id = conn.execute(
                "SELECT original_request_id, stored_result_ref, receipt_id FROM receipts"
            ).fetchone()
        assert details["original_request_id"] == original_request_id
        assert details["stored_result_ref"] == stored_ref  # 指原结果（新建项目 ID）
        with _sql(db) as conn:
            assert conn.execute("SELECT request_fingerprint, original_status FROM receipts").fetchall() == [
                conn.execute("SELECT request_fingerprint, original_status FROM receipts").fetchall()[0]
            ]
        assert _counts(db)["receipts"] == 1 and _counts(db)["projects"] == 1


def test_replay_before_head_and_conflict_receipt(tmp_path: _Path) -> None:
    """头前进后重放不改响应（原体冻结）；冲突回执信封字段与 SQL 原行全等。"""
    with _open(tmp_path) as (client, runtime):
        db = runtime.store_root / "waterprint.db"
        key = str(uuid.uuid4())
        first = _post(client, "/api/v2/projects", key=key, body=_body("原体"))
        assert first.status_code == 200
        original_body = first.content
        writer = sqlite3.connect(db)
        writer.execute("UPDATE event_clock SET high = high + 5 WHERE id = 0")  # 模拟头前进
        writer.commit()
        writer.close()
        replay = _post(client, "/api/v2/projects", key=key, body=_body("原体"))
        assert replay.status_code == 200
        assert replay.content == original_body  # 原字节重放（水位已前进亦不改）
        assert {name.lower() for name in replay.headers} >= {"idempotency-replayed"}
        fresh = client.get("/api/v2/projects", headers=[("authorization", f"Bearer {W2_TOKEN}")]).json()
        assert fresh["snapshot_seq"] == 5  # 新读才见前进后的水位
        conflict = _post(client, "/api/v2/projects", key=key, body=_body("异体"))
        assert conflict.status_code == 409
        envelope = conflict.json()
        with _sql(db) as conn:
            row = conn.execute(
                "SELECT original_request_id, stored_result_ref, receipt_id, original_status"
                " FROM receipts"
            ).fetchone()
        assert envelope["details"]["original_request_id"] == row[0]
        assert envelope["details"]["stored_result_ref"] == row[1]
        assert row[3] == 200 and row[2]  # 原行不改：状态 200、receipt_id 非空
        assert _counts(db) == {"projects": 1, "receipts": 1, "insert_clock": 1,
                               "events": 0, "outbox": 0}


def test_principal_rotation_isolation_and_mismatch(tmp_path: _Path) -> None:
    """同主体换发重放；异主体同键独立执行；伪造内接缝 409 fail closed。"""
    with _open(tmp_path, token="principal-master-0123456789") as (client, runtime):
        db = runtime.store_root / "waterprint.db"
        key = str(uuid.uuid4())
        first = _post(client, "/api/v2/projects", key=key, body=_body("轮换体"),
                      token="principal-master-0123456789")
        assert first.status_code == 200
        original_id = first.json()["project"]["project_id"]
        # 轮换：同主体新凭据（另一 token、同 actor_id）→ 同键重放原体
        runtime.access.credentials = DeploymentCredentials(
            api_token="principal-rotated-0123456789", principal_id=runtime.root_id
        )
        rotated = _post(client, "/api/v2/projects", key=key, body=_body("轮换体"),
                        token="principal-rotated-0123456789")
        assert rotated.status_code == 200 and rotated.content == first.content
        assert {name.lower() for name in rotated.headers} >= {"idempotency-replayed"}
        # 隔离：另一获准主体同操作/scope/键独立执行（不读他人回执）
        runtime.access.credentials = DeploymentCredentials(
            api_token="second-principal-0123456789", principal_id="second-actor-0000-0000-0000-000000000001"
        )
        second = _post(client, "/api/v2/projects", key=key, body=_body("轮换体"),
                       token="second-principal-0123456789")
        assert second.status_code == 200
        assert second.json()["project"]["project_id"] != original_id  # 独立新建
        with _sql(db) as conn:
            scopes = conn.execute("SELECT actor_id, project_scope FROM receipts").fetchall()
        assert len(scopes) == 2 and len({row[0] for row in scopes}) == 2
        # 内接缝伪造（scope.actor_id≠auth_subject）→ 409 零业务效果
        from waterprint.contracts.idempotency_conditional_save import IdempotencyScope

        forged = IdempotencyScope(actor_id="second-actor-0000-0000-0000-000000000001",
                                  operation_id="createProject", project_scope="global", idempotency_key=key)
        with pytest.raises(MunicipalHttpError) as seam:
            ensure_scope_coherence(forged, runtime.root_id, new_request_id())
        assert seam.value.status == 409
        assert seam.value.envelope.code == "idempotency_conflict"
        assert _counts(db) == {"projects": 2, "receipts": 2, "insert_clock": 2,
                               "events": 0, "outbox": 0}


def test_raw_header_lines(tmp_path: _Path) -> None:
    """原始多头（同值/异大小写/歧义）、单行 If-Match 逗号、obs-text 拒绝面。"""
    with _open(tmp_path) as (client, runtime):
        db = runtime.store_root / "waterprint.db"
        assert _counts(db)["projects"] == 0
        key = str(uuid.uuid4())
        # POST 同值多头（白名单头）→ 400 malformed_request；零命令写
        duplicated = _post(client, "/api/v2/projects", key=key, body=_body("多头"), headers=[
            ("content-type", "application/json"), ("Content-Type", "application/json"),
            ("idempotency-key", key), ("authorization", f"Bearer {W2_TOKEN}"),
        ])
        assert duplicated.status_code == 400 and duplicated.json()["code"] == "malformed_request"
        # 异大小写头名同值 idempotency-key 两行 → 同值亦拒
        mixed_case = _post(client, "/api/v2/projects", key=key, body=_body("多头"), headers=[
            ("content-type", "application/json"), ("IDEMPOTENCY-KEY", key),
            ("idempotency-key", key), ("authorization", f"Bearer {W2_TOKEN}"),
        ])
        assert mixed_case.status_code == 400
        # 鉴权歧义恒 401（读写均然——POST/GET 双 Authorization 均拒且不验其一）
        auth_overlap = _post(client, "/api/v2/projects", key=key, body=_body("多头"), headers=[
            ("content-type", "application/json"), ("idempotency-key", key),
            ("authorization", f"Bearer {W2_TOKEN}"), ("Authorization", f"Bearer {W2_TOKEN}"),
        ])
        assert auth_overlap.status_code == 401
        assert auth_overlap.json()["code"] == "authentication_required"
        ambiguous_get = client.get("/api/v2/projects", headers=[
            ("authorization", f"Bearer {W2_TOKEN}"), ("Authorization", f"Bearer {W2_TOKEN}"),
        ])
        assert ambiguous_get.status_code == 401
        assert ambiguous_get.json()["code"] == "authentication_required"
        # 单行 If-Match 引号内逗号不是重复行（进指纹后正常受理）
        legal_comma = _post(client, "/api/v2/projects", key=key, body=_body("逗号标签"), headers=[
            ("content-type", "application/json"), ("idempotency-key", key),
            ("if-match", '"a,b"'), ("authorization", f"Bearer {W2_TOKEN}"),
        ])
        assert legal_comma.status_code == 200 and _counts(db)["projects"] == 1
        # obs-text If-Match（原字节可逆解码）→ L0 指纹层 400 malformed_request
        obs_text = client.post("/api/v2/projects", content=_body("宽字节"), headers=[
            (b"content-type", b"application/json"), (b"idempotency-key", str(uuid.uuid4()).encode()),
            (b"if-match", b'"caf\xe9"'), (b"authorization", f"Bearer {W2_TOKEN}".encode()),
        ])
        assert obs_text.status_code == 400 and obs_text.json()["code"] == "malformed_request"
        assert _counts(db) == {"projects": 1, "receipts": 1, "insert_clock": 1,
                               "events": 0, "outbox": 0}


def test_raw_query_fingerprint(tmp_path: _Path) -> None:
    """?flag 400/?flag= 有值为空/+ 不转空格/同名保序——指纹差异可辨。"""
    with _open(tmp_path) as (client, runtime):
        db = runtime.store_root / "waterprint.db"
        key = str(uuid.uuid4())
        headers = [("content-type", "application/json"), ("idempotency-key", key),
                   ("authorization", f"Bearer {W2_TOKEN}")]
        # ?flag（无等号段）→ 400 malformed_request（L0 query 规范化）
        bare = client.post("/api/v2/projects?flag", content=_body("q"), headers=headers)
        assert bare.status_code == 400 and bare.json()["code"] == "malformed_request"
        assert _counts(db)["projects"] == 0  # 未受理拒绝零命令写
        # ?flag= 有值为空 → 受理；同键同 query 重放
        empty_value = client.post("/api/v2/projects?flag=", content=_body("q"), headers=headers)
        assert empty_value.status_code == 200
        replayed = client.post("/api/v2/projects?flag=", content=_body("q"), headers=headers)
        assert replayed.status_code == 200 and {n.lower() for n in replayed.headers} >= {"idempotency-replayed"}
        # 百分号解码改变值 → 指纹不同 → 409（?flag= 与 ?flag=%3D 不是同一前像）
        decoded = client.post("/api/v2/projects?flag=%3D", content=_body("q"), headers=headers)
        assert decoded.status_code == 409
        # 字面 + 不转空格：b+c 与 b%20c 指纹不同 → 409
        plus = client.post("/api/v2/projects?a=b+c", content=_body("q"), headers=headers)
        assert plus.status_code == 409
        encoded_space = client.post("/api/v2/projects?a=b%20c", content=_body("q"), headers=headers)
        assert encoded_space.status_code == 409
        # 同名保序：k=1&k=2 与 k=2&k=1 指纹不同 → 409
        ordered = client.post("/api/v2/projects?k=1&k=2", content=_body("q"), headers=headers)
        assert ordered.status_code == 409
        assert client.post("/api/v2/projects?k=2&k=1", content=_body("q"), headers=headers).status_code == 409
        assert _counts(db) == {"projects": 1, "receipts": 1, "insert_clock": 1,
                               "events": 0, "outbox": 0}


def test_strict_json_body_errors(tmp_path: _Path) -> None:
    """重复键/坏 UTF-8/超限声明/未知字段（安全投影）——未受理拒绝零命令写。"""
    with _open(tmp_path) as (client, runtime):
        db = runtime.store_root / "waterprint.db"
        headers = lambda: [  # noqa: E731
            ("content-type", "application/json"), ("idempotency-key", str(uuid.uuid4())),
            ("authorization", f"Bearer {W2_TOKEN}"),
        ]
        duplicate = client.post("/api/v2/projects", content=b'{"label_zh":"a","label_zh":"b"}', headers=headers())
        assert duplicate.status_code == 422 and duplicate.json()["code"] == "canonical_duplicate_key"
        bad_utf8 = client.post("/api/v2/projects", content=b'{"label_zh":"\xff\xfe"}', headers=headers())
        assert bad_utf8.status_code == 422 and bad_utf8.json()["code"] == "canonical_malformed_json"
        oversized = client.post("/api/v2/projects", content=b"{}", headers=[
            ("content-type", "application/json"), ("idempotency-key", str(uuid.uuid4())),
            ("content-length", "99999999999"), ("authorization", f"Bearer {W2_TOKEN}"),
        ])
        assert oversized.status_code == 400 and oversized.json()["code"] == "malformed_request"
        length_mismatch = client.post("/api/v2/projects", content=b'{"label_zh":"x"}', headers=[
            ("content-type", "application/json"), ("idempotency-key", str(uuid.uuid4())),
            ("content-length", "3"), ("authorization", f"Bearer {W2_TOKEN}"),
        ])
        assert length_mismatch.status_code == 400
        unknown = client.post("/api/v2/projects", content='{"label_zh":"泄漏标记","rogue":1}'.encode(), headers=headers())
        assert unknown.status_code == 422 and unknown.json()["code"] == "validation_failed"
        assert "泄漏标记" not in unknown.text  # 只投影 loc/type 安全字段，不回显 input
        assert unknown.json()["details"]["errors"] == [{"loc": ["rogue"], "type": "extra_forbidden"}]
        valid = client.post("/api/v2/projects", content='{"label_zh":"严格容器"}'.encode(), headers=headers())
        assert valid.status_code == 200
        assert _counts(db) == {"projects": 1, "receipts": 1, "insert_clock": 1,
                               "events": 0, "outbox": 0}


# ══ F2 断点（受控子进程真 uvicorn＋外部确认屏障＋SIGKILL）════════════


def _clean_env(port: int, root: _Path, state: _Path) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items()
           if not key.startswith("WATERPRINT_") and key != "PYTHONPATH"}
    env.update({
        "PYTHONPATH": str(_SERVER_ROOT),
        "WATERPRINT_HOST": "127.0.0.1",
        "WATERPRINT_PORT": str(port),
        "WATERPRINT_API_TOKEN": W2_TOKEN,
        "WATERPRINT_MUNICIPAL_STORE_ROOT": str(root),
        "WATERPRINT_MUNICIPAL_STATE_DIR": str(state),
    })
    return env


def _free_port() -> int:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_ready(proc: subprocess.Popen[str], port: int, barrier: str) -> None:
    """子进程就绪等待（连上或早亡即返回/失败；无随机 sleep）。"""
    import socket

    deadline = time.monotonic() + _READINESS_TIMEOUT_S
    while True:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            if proc.poll() is not None:
                _, err = proc.communicate(timeout=10)
                pytest.fail(f"F2 子进程早退（{barrier}）：{err[-1500:]}")
            if time.monotonic() > deadline:
                proc.kill()
                pytest.fail(f"F2 子进程就绪超时（{barrier}）")


def _fire_keyed_request(port: int, key: str) -> None:
    """父侧实发键请求（响应丢失即断点面——连接被杀/超时皆可）。"""
    import httpx

    try:
        with httpx.Client(trust_env=False, timeout=10.0) as loopback:
            loopback.post(
                f"http://127.0.0.1:{port}/api/v2/projects",
                content=F2_BODY,
                headers=[("content-type", "application/json"), ("idempotency-key", key),
                         ("authorization", f"Bearer {W2_TOKEN}")],
            )
    except (httpx.HTTPError, OSError):
        pass


def _f2_cut(tmp_path: _Path, barrier: str) -> tuple[dict[str, int], str]:
    """断点子进程：就绪后父发键请求，屏障确认即 SIGKILL（返回重开前计数）。"""
    from waterprint_server.services.municipal_migration import migrate_store

    root, state = tmp_path / "store", tmp_path / "state"
    root.mkdir()
    state.mkdir()
    migrate_store(root)  # 父先就绪化（子进程无迁移写入——COMMIT 屏障唯一）
    from wp2_version_cuts_support import (
        _CUT_NEEDLES,
        fire_version_cut,
        seed_version_cut,
        version_counts,
    )
    version_cut = barrier in ("after-version", "after-head", "after-seq",
                              "after-event", "after-outbox")
    if version_cut:
        seed_version_cut(root / "waterprint.db")
    script = tmp_path / f"f2-driver-{barrier}.py"
    script.write_text(_F2_DRIVER, encoding="utf-8")
    port = _free_port()
    argv = [sys.executable, "-I", str(script), str(_SERVER_ROOT), barrier, str(port),
            str(root), _CUT_NEEDLES.get(barrier, "")]
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, cwd=tmp_path,
                            env=_clean_env(port, root, state))
    _wait_ready(proc, port, barrier)
    key = str(uuid.uuid4())
    if version_cut:
        fire_version_cut(port, key)
    else:
        _fire_keyed_request(port, key)
    deadline = time.monotonic() + 30.0
    while True:  # 逐行等「已到」（跳过服务日志行；超时=屏障未到达即失败）
        readable, _, _ = select.select([proc.stdout], [], [], 1.0)
        if readable and proc.stdout.readline().startswith("REACHED"):
            break
        if proc.poll() is not None:
            _, err = proc.communicate(timeout=10)
            pytest.fail(f"F2 子进程早退（{barrier}）：{err[-1500:]}")
        if time.monotonic() > deadline:
            proc.kill()
            pytest.fail(f"屏障未到达（{barrier}）")
    proc.kill()
    proc.wait(timeout=30)
    return (version_counts if version_cut else _counts)(root / "waterprint.db"), key


@contextlib.contextmanager
def _reopen(tmp_path: _Path) -> Iterator[tuple[TestClient, object]]:
    """重启原根（独立新 app＋真实 lifespan 开根——SIGKILL 后锁已释放）。"""
    settings = _settings(tmp_path, municipal_store_root=tmp_path / "store",
                         municipal_state_dir=tmp_path / "state", api_token=W2_TOKEN)
    app = create_app(settings)
    with TestClient(app) as client:
        yield client, app.state.municipal_runtime


# ══ W3 版本侧断点（§6.2 单函数八参数：元组前五＝版本侧，机件与判据在支撑件）
_PERSISTED_COUNTS = {"projects": 1, "receipts": 1, "insert_clock": 1, "events": 0,
                    "outbox": 0}
_F2_BARRIERS = ("after-version", "after-head", "after-seq", "after-event",
                "after-outbox", "after-receipt", "before-commit",
                "after-commit-before-response")


@pytest.mark.parametrize("barrier", _F2_BARRIERS)
def test_f2_cut(tmp_path: _Path, barrier: str) -> None:
    """F2 断点：commit 前切点＝子进程 SIGKILL（全无/最多孤儿、原键可执行）；
    after-commit-before-response＝弃响应只重放；版本侧判据见 test_versions."""
    if barrier == "after-commit-before-response":
        counts, key = _f2_cut(tmp_path, barrier)
        assert counts == _PERSISTED_COUNTS
        with _reopen(tmp_path) as (client, _runtime):
            replay = _post(client, "/api/v2/projects", key=key, body=F2_BODY)
            assert replay.status_code == 200
            assert json.loads(replay.content)["project"]["label_zh"] == "断点体"
            assert {name.lower() for name in replay.headers} >= {"idempotency-replayed"}
            assert _counts(tmp_path / "store" / "waterprint.db") == _PERSISTED_COUNTS
        return
    if barrier in ("after-version", "after-head", "after-seq", "after-event", "after-outbox"):
        from wp2_version_cuts_support import version_f2_cut
        return version_f2_cut(tmp_path, barrier, _f2_cut(tmp_path, barrier))
    counts, key = _f2_cut(tmp_path, barrier)
    assert counts == {"projects": 0, "receipts": 0, "insert_clock": 0, "events": 0, "outbox": 0}
    with _reopen(tmp_path) as (client, _runtime):
        again = _post(client, "/api/v2/projects", key=key, body=F2_BODY)
        assert again.status_code == 200  # 原键可执行（得新 ID）
        assert {name.lower() for name in again.headers}.isdisjoint({"idempotency-replayed"})
        assert _counts(tmp_path / "store" / "waterprint.db") == _PERSISTED_COUNTS
