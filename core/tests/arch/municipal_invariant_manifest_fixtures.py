"""两态不变量测试的清单正形工厂：受控清单副本、合规合成 wheel、单变量变异。

输入:  仓内 deploy/municipal-release-manifest.json（受控正形基线，只读深副本）
       ＋entries 中 core/waterprint 登记条目的仓内真实字节＋tmp_path
输出:  完整发布清单副本（released 原形／prepared 空态／单变量变异）、正形合成
       wheel（43 个 core 条目全量装入＋dist-info 三件＋RECORD 逐行实算）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 整改第二波，2026-12-04；设计 §5 组织）：非收集助手
# （无 test_ 前缀），消费面＝test_municipal_artifact_states.py 与
# test_municipal_archive_invariants.py，importlib 路径装载。
#
# 【正形派生】发布清单正形＝仓内受控清单的深副本（16 入口、五 shim、55
#   entries、五输入真实摘要、allowlist、install_verify_tests 47 件）——
#   不由本助手拼装期望面，变异只施加单变量。合成 wheel＝entries 的
#   core/waterprint/** 全量装入（仓内真实字节）＋dist-info 三件，RECORD
#   逐行按字节实算；版本/文件名/dist-info 三处一致（0.1.0）。
#
# 【期望值纪律】一切摘要由本助手用 hashlib 独立实算（不调用被测实现的核）。
# 【纪律】夹具绝不向仓内写文件：基线清单只读，变异只落 tmp_path。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import base64
import copy
import hashlib
import json
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
MANIFEST_REL = "deploy/municipal-release-manifest.json"
WHEEL_FILENAME = "waterprint_core-0.1.0-py3-none-any.whl"
DIST_INFO = "waterprint_core-0.1.0.dist-info"
VERSION = "0.1.0"
_DIGEST_SLOTS = ("context_manifest_sha256", "wheel_sha256", "oci_image_digest")


def manifest_document() -> dict:
    """受控正形清单的深副本（仓内 deploy/municipal-release-manifest.json）。"""
    document = json.loads((REPO_ROOT / MANIFEST_REL).read_bytes())
    assert isinstance(document, dict) and document.get("status") == "released"
    return copy.deepcopy(document)


def prepared_state(document: dict) -> dict:
    """prepared 空态（S5b 构建前合法形态）：三摘要槽与 version/image_ref 全空。"""
    document["status"] = "prepared"
    for slot in _DIGEST_SLOTS:
        document["digests"][slot] = ""
    document["artifact"]["version"] = ""
    document["artifact"]["image_ref"] = ""
    return document


def write_manifest(tmp_path: Path, document: dict, stem: str = "manifest-probe") -> Path:
    """清单副本落 tmp_path（变异只施加于副本）。"""
    path = tmp_path / f"{stem}.json"
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def compliant_wheel(
    tmp_path: Path,
    document: dict | None = None,
    *,
    files: dict[str, object] | None = None,
    skip_record: bool = False,
) -> tuple[Path, bytes]:
    """正形合成 wheel：entries 的 core/waterprint/** 全量装入（仓内真实字节）。

    RECORD 逐行实算（自身行空 hash/size）；METADATA Name/Version、dist-info
    目录名、wheel 文件名三处一致。files 可替换/追加成员（负例变异注入——
    RECORD 随之重算保持其余判定可独立运行；skip_record=True 时精确控制坏
    行）。返回（wheel 路径, 全字节）。
    """
    document = document if document is not None else manifest_document()
    members: dict[str, bytes] = {}
    for entry in document["entries"]:
        if entry.startswith("core/waterprint/") and entry.endswith(".py"):
            members[entry.removeprefix("core/")] = (REPO_ROOT / entry).read_bytes()
    assert len(members) == 43, f"core 区条目数漂移：{len(members)}"
    members[f"{DIST_INFO}/METADATA"] = (
        f"Metadata-Version: 2.1\nName: waterprint-core\nVersion: {VERSION}\n"
    ).encode()
    members[f"{DIST_INFO}/WHEEL"] = (
        b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    )
    if files:
        for name, data in files.items():
            members[name] = data if isinstance(data, bytes) else data.encode("utf-8")
    record_name = f"{DIST_INFO}/RECORD"
    if not skip_record:
        rows = []
        for name in sorted(members):
            if name == record_name:
                continue
            digest = base64.urlsafe_b64encode(hashlib.sha256(members[name]).digest())
            rows.append(f"{name},sha256={digest.decode().rstrip('=')},{len(members[name])}\n")
        rows.append(f"{record_name},,\n")
        members[record_name] = "".join(rows).encode("utf-8")
    elif record_name not in members:
        members[record_name] = ""
    path = tmp_path / WHEEL_FILENAME
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in members.items():
            # date_time 固定：writestr 按名缺省取当前时间，wheel 字节逐秒漂移
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            archive.writestr(info, data)
    return path, path.read_bytes()
