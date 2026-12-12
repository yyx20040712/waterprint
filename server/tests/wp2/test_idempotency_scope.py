"""municipal 聚合父项目幂等作用域实发回归（B1 整改镜像：三族两项目同键独立）。

输入:  真实工厂 TestClient＋隔离数据包（支撑件 open_isolated/family_prep/
       post_version）；单部署主体（同 actor 同 token）
输出:  断言——两项目同 actor/operation/Idempotency-Key 各自独立成功 200
       （修复前红＝#6/#11/#15 落 global 作用域：第二项目 409 idempotency_
       conflict/idempotency_payload_mismatch），且各自回执独立重放（原体/
       原 ETag＋Idempotency-Replayed；互不串台）。期望值＝独立实发与独立
       SELECT 面（docs/norms/municipal-storage.md 生效段）
"""

import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）

from wp2_case_layout_support import family_prep, open_isolated, post_version


@pytest.mark.parametrize("kind", ["design", "case", "layout"])
def test_cross_project_same_key_independent(tmp_path: Path, kind: str) -> None:
    """[三族] 两项目同 actor/operation/键＝两个独立意图空间（§4.2 三元组作用域）。"""
    with open_isolated(tmp_path) as (client, _runtime):
        first = family_prep(client, kind)
        second = family_prep(client, kind)
        assert first["aggregate_id"] != second["aggregate_id"]
        key = str(uuid.uuid4())  # 同一 actor、同一 operation、同一 Idempotency-Key
        made_a = post_version(client, str(first["path"]), key=key, body=first["bodies"][0])
        assert made_a.status_code == 200, made_a.text
        etag_a, body_a = made_a.headers["ETag"], made_a.content
        # 跨项目同键（修复前红：第二项目 409 idempotency_conflict）
        made_b = post_version(client, str(second["path"]), key=key, body=second["bodies"][0])
        assert made_b.status_code == 200, made_b.text
        etag_b, body_b = made_b.headers["ETag"], made_b.content
        assert body_a != body_b  # 两个独立结果（父项目/签名/服务器字段必异）
        assert etag_a != etag_b  # 各版本独立签发强 tag
        # 各自回执独立重放：同键回各自动作原体＋Replayed（互不串台）
        replay_a = post_version(client, str(first["path"]), key=key, body=first["bodies"][0])
        replay_b = post_version(client, str(second["path"]), key=key, body=second["bodies"][0])
        assert (replay_a.status_code, replay_a.headers["ETag"]) == (200, etag_a)
        assert (replay_b.status_code, replay_b.headers["ETag"]) == (200, etag_b)
        assert replay_a.content == body_a and replay_b.content == body_b
        assert {name.lower() for name in replay_a.headers} >= {"idempotency-replayed"}
        assert {name.lower() for name in replay_b.headers} >= {"idempotency-replayed"}
