"""schema_common 镜像冒烟测试（锁定镜像规则 test_structure.py 要求同名件）。

主覆盖在 test_schema_common_v2.py（wp1/test-manifest.json 登记名）；
本件保持最小冒烟，避免与 v2 件重复收集语义。
"""

from __future__ import annotations

import uuid

from pydantic import TypeAdapter

from waterprint.contracts.schema_common import HashHex, Id, SiteLayoutRef


def test_id_and_hash_hex_adapters_smoke() -> None:
    value = str(uuid.uuid4())
    assert TypeAdapter(Id).validate_python(value) == value
    digest = "cd" * 32
    assert TypeAdapter(HashHex).validate_python(digest) == digest


def test_site_layout_ref_immutable_smoke() -> None:
    ref = SiteLayoutRef(
        layout_id=str(uuid.uuid4()), revision=1, layout_hash="ef" * 32
    )
    assert ref.model_dump(mode="json")["revision"] == 1
