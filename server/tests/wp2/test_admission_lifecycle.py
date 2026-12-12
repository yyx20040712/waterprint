"""municipal 写受理名额生命周期实发回归（B2/M1 整改镜像）。

输入:  真实工厂 TestClient＋隔离数据包（write_admission_slots=1 运行假设真源
       拷贝）；外部 sqlite3 写锁与 BlobStore.publish 屏障（受控测试侧注入）
输出:  断言——①BEGIN IMMEDIATE 失败恰释放一次名额：解锁后同一 StoreConnections
       实例重试成功（修复前红＝名额泄漏，重试持续 503 storage_unavailable）；
       ②名额覆盖预备段：A 滞留 CAS 屏障期间 B 的名额取得被阻塞（修复前红＝
       名额至 write_uow 进入才取得，B 在同窗内完成预备甚至整请求）
"""

import sqlite3
import sys
import threading
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）

from wp2_case_layout_support import MIN_BODY, open_isolated, post_version, seed_design


def test_begin_failure_releases_admission(tmp_path: Path) -> None:
    """①外部写锁令 BEGIN IMMEDIATE 失败→解锁后同实例重试成功（恰释放一次）。"""
    with open_isolated(tmp_path) as (client, runtime):
        design_id = seed_design(client)
        path = f"/api/v2/process-designs/{design_id}/revisions"
        blocker = sqlite3.connect(runtime.store_root / "waterprint.db")
        try:
            blocker.execute("BEGIN IMMEDIATE")  # 外部写锁：服务端 BEGIN IMMEDIATE 必失败
            first = post_version(client, path, key=str(uuid.uuid4()), body=MIN_BODY)
            assert first.status_code == 500, first.text  # 未预期事务错误面（sqlite3.Error）
        finally:
            blocker.execute("ROLLBACK")
            blocker.close()
        # 解锁后同一 StoreConnections 实例重试成功（修复前红：名额泄漏→持续 503）
        retry = post_version(client, path, key=str(uuid.uuid4()), body=MIN_BODY)
        assert retry.status_code == 200, retry.text


def test_admission_covers_preparation(tmp_path: Path) -> None:
    """②名额覆盖预备段：A 滞留 CAS 屏障期间 B 名额取得被阻塞（串行预备段）。"""
    with open_isolated(tmp_path) as (client, runtime):
        design_a, design_b = seed_design(client), seed_design(client)
        in_cas_a, in_cas_b = threading.Event(), threading.Event()
        release_a = threading.Event()
        original_publish = runtime.blobs.publish
        calls: list[bytes] = []

        def hooked(data: bytes) -> object:
            """CAS 到点集合（实发屏障——同 test_first_publish_race 机件）。"""
            calls.append(data)
            if len(calls) == 1:  # 首个到达者＝A（启动顺序保证）：滞留至放行
                in_cas_a.set()
                assert release_a.wait(timeout=30), "A 屏障滞留超时"
            else:  # 其后到达者＝B：只记录到点（不放行闸）
                in_cas_b.set()
            return original_publish(data)

        runtime.blobs.publish = hooked  # type: ignore[method-assign]
        results: dict[str, object] = {}

        def fire(name: str, design_id: str) -> None:
            local = TestClient(client.app)  # 独立 portal 线程（无 lifespan 二次进入）
            results[name] = post_version(
                local, f"/api/v2/process-designs/{design_id}/revisions",
                key=str(uuid.uuid4()), body=MIN_BODY)

        worker_a = threading.Thread(target=fire, args=("a", design_a))
        worker_a.start()
        assert in_cas_a.wait(timeout=30)  # A 已进入预备段（持名额）
        worker_b = threading.Thread(target=fire, args=("b", design_b))
        worker_b.start()
        b_during = in_cas_b.wait(timeout=0.5)
        assert not b_during, "B 在 A 滞留预备段期间取得名额并进入预备（名额未覆盖预备段）"
        release_a.set()
        worker_a.join(timeout=30)
        worker_b.join(timeout=30)
        runtime.blobs.publish = original_publish  # type: ignore[method-assign]
        assert in_cas_b.wait(timeout=30)  # 放行后 B 方进入预备段
        assert results["a"].status_code == 200, results["a"].text  # type: ignore[attr-defined]
        assert results["b"].status_code == 200, results["b"].text  # type: ignore[attr-defined]
