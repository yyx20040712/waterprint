"""架构门禁镜像夹具（H 伴生件，非收集件）：仓副本／16 入口 CLI 帮手＋CLI 证人数据。

输入:  基线仓整仓副本输入（ignore 缓存/venv/node_modules 等非源码树）；
       staleness.py 受控改写的宿主模块定位
输出:  make_repo_copy（仓副本工厂）、run_source（原 CLI 链子进程隔离）、
       CASES（19 个常驻 CLI 证人负例：体与命中片段，参数值/顺序/ids 原样）
职责:  只承载输入帮手与证人数据，不自行收集、不持有判为绿的 oracle；由
       test_municipal_hygiene_occurrences.py（fixture 薄接入）与
       test_municipal_hygiene_combinations.py（R4-H 拆件伴生，见
       wp1_file_contracts.toml hygiene 行 R4-H 验证索引）消费后复核。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SOURCE_ENTRIES = (
    "waterprint.contracts.canonical_json",
    "waterprint.contracts.preimages_design",
    "waterprint.contracts.preimages_context",
    "waterprint.contracts.derived_preimages",
    "waterprint.contracts.run_fingerprint",
    "waterprint.contracts.request_fingerprint",
    "waterprint.contracts.idempotency_conditional_save",
    "waterprint.contracts.result_fingerprints",
    "waterprint.contracts.source_set",
    "waterprint.contracts.staleness",
    "waterprint.registry.municipal",
    "waterprint.registry.municipal_package",
    "waterprint.registry.municipal_design_revision",
    "waterprint.registry.quantity_policies",
    "waterprint_server.services.openapi_catalog",
    "waterprint_server.services.openapi_schema",
)
ENTRY_MODULE = Path("core/waterprint/contracts/staleness.py")
_IGNORE = shutil.ignore_patterns(
    ".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", "dist",
)


def make_repo_copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """基线仓副本（完整 CLI 链用）：复制整仓，十六入口 source 应 exit 0。"""
    root = tmp_path_factory.mktemp("hygiene-repo") / "repo"
    shutil.copytree(REPO_ROOT, root, ignore=_IGNORE)
    return root


def stdlib_python() -> str:
    """基座解释器（venv 外系统 Python）。"""
    base = getattr(sys, "_base_executable", "")
    return base if base and Path(base).is_file() else sys.executable


def run_source(repo: Path) -> tuple[int, dict]:
    """仓副本上跑十六入口 source 子命令（原 CLI 链，子进程隔离）。"""
    args = [
        stdlib_python(), "-I", str(repo / "scripts/check_municipal_closure.py"), "source",
    ]
    for name in SOURCE_ENTRIES:
        args += [f"--entry={name}"]
    args += [
        "--registry-version=municipal-structure-1.0",
        "--openapi=api-contracts/openapi.json",
        "--data-root=data/municipal",
        "--release-manifest=deploy/municipal-release-manifest.json",
    ]
    proc = subprocess.run(
        args, cwd=repo, capture_output=True, text=True, encoding="utf-8",
        errors="replace", check=False, timeout=300,
    )
    return proc.returncode, json.loads(proc.stdout)


# ── CLI 证人数据（M4 假绿一一对应；自 test_municipal_hygiene_occurrences
#    原样迁入：体/片段/参数值/顺序/ids 不变）────────────────────────────

CASES = (
    pytest.param(
        "class Audit:\n    def choose(self):\n        return self.current()\n",
        ("latest/current 来源选择器",),
        id="selector-call-self-current",
    ),
    pytest.param(
        'def audit(sources):\n    return sources.get("latest")\n',
        ("latest", "取键"),
        id="selector-key-get",
    ),
    pytest.param(
        'def audit():\n    return {"/api/project/save": "/api/v2/project/save"}\n',
        ("旧 URL 兼容映射",),
        id="url-edge-in-return",
    ),
    # ── 收尾波复验 8 探针（rework2 §3.1/§3.2 一一对应）────────────────
    pytest.param(
        "class Audit:\n    def choose(self):\n        callback = self.current\n"
        "        return callback()\n",
        ("latest/current",),
        id="selector-alias-call-self-current",
    ),
    pytest.param(
        'def audit(sources):\n    return sources.__getitem__("latest")\n',
        ("latest", "取键"),
        id="selector-explicit-dunder-getitem",
    ),
    pytest.param(
        'def audit(sources):\n    return sources.get("la" + "test")\n',
        ("latest",),
        id="selector-literal-concatenation-key",
    ),
    pytest.param(
        'KEY = "other"\nKEY = "latest"\n\n\ndef audit(sources):\n    return sources.get(KEY)\n',
        ("latest",),
        id="selector-reassigned-static-key",
    ),
    pytest.param(
        'def audit(mapping):\n    mapping["/api/project/save"]: str = "/api/v2/project/save"\n',
        ("旧 URL 兼容映射",),
        id="url-annotated-subscript",
    ),
    pytest.param(
        'def audit():\n    return dict([("/api/project/save", "/api/v2/project/save")])\n',
        ("旧 URL 兼容映射",),
        id="url-dict-pair-sequence",
    ),
    pytest.param(
        'def audit(mapping):\n    mapping.update([("/api/project/save", "/api/v2/project/save")])\n',
        ("旧 URL 兼容映射",),
        id="url-update-pair-sequence",
    ),
    pytest.param(
        'OLD = "/api/project/save"\nNEW = "/api/v2/project/save"\n\n\ndef audit():\n'
        "    return {OLD: NEW}\n",
        ("旧 URL 兼容映射",),
        id="url-static-constants",
    ),
    # ── 退回补全（主控对抗探针 ctl-*：绑定形态不完备，代码体原样）────
    pytest.param(
        'OLD: str = "/api/project/save"\nNEW: str = "/api/v2/project/save"\n'
        "def audit():\n    return {OLD: NEW}\n",
        ("旧 URL 兼容映射",),
        id="ctl-ast-annassign-url-constants",
    ),
    pytest.param(
        'KEY: str = "latest"\ndef audit(sources):\n    return sources.get(KEY)\n',
        ("latest", "取键"),
        id="ctl-ast-annassign-selector-key",
    ),
    pytest.param(
        "class Audit:\n    def choose(self):\n        callback: type = self.current\n"
        "        return callback()\n",
        ("latest/current",),
        id="ctl-ast-annassign-alias-call",
    ),
    pytest.param(
        'KEY = "la"\nKEY += "test"\ndef audit(sources):\n    return sources.get(KEY)\n',
        ("latest", "取键"),
        id="ctl-ast-augassign-selector-key",
    ),
    pytest.param(
        'OLD, NEW = "/api/project/save", "/api/v2/project/save"\ndef audit():\n'
        "    return {OLD: NEW}\n",
        ("旧 URL 兼容映射",),
        id="ctl-ast-tuple-unpack-url-constants",
    ),
    pytest.param(
        'def audit(sources):\n    return sources.get(KEY := "latest")\n',
        ("latest", "取键"),
        id="ctl-ast-walrus-selector-key",
    ),
    # ── 终局扩展（主控对抗探针 v3：链式赋值与星号解包，代码体原样）────
    pytest.param(
        'A = B = "latest"\ndef audit(sources):\n    return sources.get(A)\n',
        ("latest", "取键"),
        id="ctl-ast-chained-assign-selector",
    ),
    pytest.param(
        'FIRST, *REST = "latest", "other", "x"\ndef audit(sources):\n'
        "    return sources.get(FIRST)\n",
        ("latest", "取键"),
        id="ctl-ast-starred-unpack-selector",
    ),
)
