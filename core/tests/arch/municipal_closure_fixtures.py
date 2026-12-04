"""municipal 闭包门禁测试的共用助手：CLI 参数、子进程入口、数据包副本工厂、判定直调与命中断言。

输入:  真实仓数据包与独立快照（只读）＋tmp_path 副本＋scripts/ 下的入口与判定模块
输出:  常量与普通函数／工厂（不放 pytest fixture——各测试件保留薄夹具）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP1-b1 S4a2 第二提交，2026-11-24；C-13 第 7 条；主控裁定 B、C）
#
# 【性质】非测试助手模块：无 test_／properties_ 前缀＝pytest 不收集（python_files
#   白名单外）。消费面＝test_municipal_closure.py、test_municipal_closure_registry.py、
#   test_municipal_closure_registry_structure.py、test_municipal_closure_data_package.py、
#   test_municipal_closure_wheel.py、test_municipal_closure_image.py（S5b 起），
#   以 importlib 路径装载（先例 core/tests/units_lib/condition_mapping_facts.py）。
#   助手名不带下划线：消费件以模块属性取用（ruff SLF001 不豁免测试件）。
#
# 【内容】此前内联在 test_municipal_closure.py 的助手：source_args／SOURCE_ARGS（source
#   子命令参数）、run／main（子进程与进程内入口）、checks（报告按名索引）、
#   copy_package（数据包副本）、judge（两项判定直调）、edit（改写副本并同步摘要）、
#   hit（命中断言）、definition／register／escaped_policy（变异工厂）、cases（参数表
#   → parametrize 实参）。【S5b 2026-12-04】追加 wheel／镜像合成工厂：
#   make_wheel（RECORD 摘要自动实算的合成 wheel；可注入坏成员/坏行）、
#   make_image_tar（docker-archive 兼容面合成 save tar）、fake_docker（image
#   判定件 _docker_save/_docker_image_id 的可注入替身——判定链测试不依赖
#   本机 docker daemon）。
#
# 【judge 的调用路径】经入口模块 check_municipal_closure.registry_data_checks（主控裁定
#   C）：再拆后判定链分属多个模块，测试件不再直接 import 判定模块。
#
# 【纪律】夹具绝不向仓内写文件：入库数据包只读，变异只施加于 tmp_path 副本。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import base64
import gzip
import hashlib
import importlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
import zipfile
from collections.abc import Callable
from pathlib import Path

# scripts/ 已由 core/tests/conftest.py 加入 sys.path
closure = importlib.import_module("check_municipal_closure")
sources = importlib.import_module("wp1_closure_sources")

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA = REPO_ROOT / "data" / "municipal"
SNAPSHOT = REPO_ROOT / "core/tests/contracts/vectors/municipal_registry_v1.json"
VERSION = "municipal-structure-1.0"
MANIFEST = "manifest.json"
STRUCTURE = "registry-structure-1.0.json"
POLICIES = "quantity-policies-1.0.0.json"
Edit = Callable[[dict], object]

# source 子命令的全部可执行入口（16 个）。此前测试入口集为 10 个，漏 S4a 的
# waterprint.contracts.request_fingerprint 与 S4a2 第一提交的
# waterprint.contracts.idempotency_conditional_save；本提交一并补入（联动更正，
# 主控裁定 L2 补充），并随拆分增两个 municipal 同包模块。【S5a 2026-12-04】
# 增 S4b 两件 server 入口（openapi_catalog／openapi_schema），对齐 §7.2 命令块
# 16 入口正形（C-14：16 入口全部存在且可执行；release_manifest_rules 的
# entries≡闭包比对以全量闭包为基准——14 入口口径下闭包缺 server 区必误报）。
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


def source_args(*entries: str, data_root: str = "data/municipal") -> list[str]:
    """source 子命令参数（implementation-plan §7.2 形状）。"""
    return [
        "source",
        *("--entry=" + name for name in entries),
        f"--registry-version={VERSION}",
        "--openapi=api-contracts/openapi.json",
        f"--data-root={data_root}",
        "--release-manifest=deploy/municipal-release-manifest.json",
    ]


SOURCE_ARGS = source_args(*SOURCE_ENTRIES)


def stdlib_python() -> str:
    """基座解释器（venv 外的系统 Python）；取不到时退回当前解释器。"""
    base = getattr(sys, "_base_executable", "")
    return base if base and Path(base).is_file() else sys.executable


def run(argv: list[str]) -> subprocess.CompletedProcess[str]:
    """子进程隔离模式直跑门禁脚本（真实仓 cwd）。"""
    script = str(REPO_ROOT / "scripts" / "check_municipal_closure.py")
    return subprocess.run(
        [stdlib_python(), "-I", script, *argv],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=REPO_ROOT,
        check=False,
    )


def checks(report: dict) -> dict:
    """报告的 checks 按判定名索引。"""
    return {check["name"]: check for check in report["checks"]}


def main(argv: list[str], capsys) -> dict:
    """进程内跑入口；报告 JSON 取自 capsys，并核对退出码与报告一致。"""
    code = closure.main(argv)
    report = json.loads(capsys.readouterr().out)
    assert report["exit_code"] == code
    return report


def copy_package(tmp_path: Path) -> Path:
    """数据包副本（仓外）：夹具只改副本。"""
    root = tmp_path / "municipal"
    shutil.copytree(DATA, root)
    return root


def judge(root: Path, snapshot: Path = SNAPSHOT, version: str = VERSION) -> dict:
    """两项判定经入口编排函数直调 → {判定名: Verdict}。"""
    return {v.name: v for v in closure.registry_data_checks(root, version, snapshot)}


def edit(root: Path, name: str, change: Edit) -> None:
    """改写副本内一个 JSON 文件并同步在场登记文件的摘要——变异只命中被测判定。"""
    path = root / name
    document = json.loads(path.read_text(encoding="utf-8"))
    change(document)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if name == MANIFEST:
        manifest = document
    else:
        manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        present = isinstance(entry, dict) and isinstance(entry.get("path"), str)
        if present and (root / entry["path"]).is_file():
            entry["sha256"] = hashlib.sha256((root / entry["path"]).read_bytes()).hexdigest()
    (root / MANIFEST).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def hit(verdict, *fragments: str) -> None:
    """断言判定为 fail 且存在同时含全部片段的命中。"""
    assert verdict.status == "fail", (verdict.detail, verdict.hits)
    assert any(
        all(fragment in text for fragment in fragments) for text in verdict.hits
    ), (fragments, verdict.hits)


def definition(document: dict, index: int = 0) -> dict:
    """结构文件第 index 个定义。"""
    return document["definitions"][index]


def register(root: Path, name: str, content: bytes) -> None:
    """向副本放入新文件并登记为 quantity_policies（清单合规），只测内容判定。"""
    (root / name).write_bytes(content)
    edit(root, MANIFEST, lambda m: m["files"].append(
        {"role": "quantity_policies", "path": name, "sha256": ""}))


def escaped_policy(root: Path, kind: str) -> str:
    """策略文件移到越界位置并返回其登记路径；目标在场且字节不变（去掉路径约束即放行）。"""
    names = {
        "absolute": "policies.json",
        "dotdot": "../policies.json",
        "backslash": "..\\policies.json",
        "symlink": "../policies.json",
    }
    name = names[kind]
    data = (root / POLICIES).read_bytes()
    (root / POLICIES).unlink()
    (root / name).write_bytes(data)
    if kind == "symlink":
        (root / "link.json").symlink_to(root / name)
        return "link.json"
    return str(root / name) if kind == "absolute" else name


def cases(table: tuple) -> dict:
    """变异表（首列＝例名）→ pytest.mark.parametrize 的实参字典（ids＝例名）。"""
    return {"argvalues": [row[1:] for row in table], "ids": [row[0] for row in table]}


# ── S5b：合成 wheel／docker save tar 工厂（wheel/image 判定链用） ─────────

WHEEL_FILENAME = "waterprint_core-0.1.0-py3-none-any.whl"
DIST_INFO = "waterprint_core-0.1.0.dist-info"
IMAGE_REF = "waterprint-municipal-contracts:wp1"
IMAGE_WHEEL_MEMBER = f"artifacts/wheel/{WHEEL_FILENAME}"
IMAGE_CONTEXT_MEMBER = "artifacts/context-manifest.json"


def _b64digest(data: bytes) -> str:
    """RECORD 摘要形态：sha256=<urlsafe-b64 无填充>。"""
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    return f"sha256={digest}"


def _wheel_record(files: dict[str, str], record_name: str) -> str:
    """按成员字节实算 RECORD 文本（RECORD 自身行空 hash/size）。"""
    rows = [
        f"{name},{_b64digest(data.encode())},{len(data)}\n"
        for name, data in sorted(files.items()) if name != record_name
    ]
    rows.append(f"{record_name},,\n")
    return "".join(rows)


def make_wheel(path: Path, files: dict[str, str] | None = None, *, skip_record: bool = False) -> Path:
    """合成 wheel：标准包＋dist-info 三件，RECORD 自动实算。

    files 可替换/追加成员（负探针注入坏成员、坏 RECORD、令牌内容）；
    skip_record=True 时不自动重算 RECORD（files 显式给定时可精确控制坏行）。
    """
    record_name = f"{DIST_INFO}/RECORD"
    content: dict[str, str] = {
        "waterprint/__init__.py": "\n",
        "waterprint/contracts/demo.py": "X = 1\n",
        f"{DIST_INFO}/METADATA": "Metadata-Version: 2.1\nName: waterprint-core\nVersion: 0.1.0\n",
        f"{DIST_INFO}/WHEEL": "Wheel-Version: 1.0\nGenerator: hatchling\n",
        record_name: "",
    }
    if files:
        content.update(files)
    if not skip_record:
        content[record_name] = _wheel_record(content, record_name)
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in content.items():
            archive.writestr(name, data)
    return path


def _blob_name(data: bytes) -> str:
    """docker save 的 blob 路径（内容寻址形态）。"""
    return f"blobs/sha256/{hashlib.sha256(data).hexdigest()}"


def make_image_tar(
    path: Path,
    layer_files: dict[str, bytes],
    *,
    image_id: str | None = None,
    config: dict | None = None,
    layers: list[dict[str, bytes]] | None = None,
) -> tuple[Path, str]:
    """合成 docker-archive 兼容面 save tar：返回（tar 路径, 镜像 .Id 64hex）。

    layers=None 时单层打包 layer_files；config 可注入 Cmd/history 变异
    （缺省=无 Cmd/Entrypoint、纯 COPY history）；image_id 缺省=配置 blob
    摘要（与 docker inspect .Id 形态一致）。
    """
    def _layer_tar(files) -> bytes:
        """层 tar（dict=普通文件成员；list[(name, data, kind)] 支持类型化成员——
        kind="file"|"dir"|"link"（link 的 data=链接目标））。"""
        buffer = io.BytesIO()
        items = (
            [(name, data, "file") for name, data in files.items()]
            if isinstance(files, dict) else list(files)
        )
        with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
            for name, data, kind in items:
                info = tarfile.TarInfo(name)
                if kind == "dir":
                    info.type = tarfile.DIRTYPE
                    tar.addfile(info)
                elif kind == "link":
                    info.type = tarfile.SYMTYPE
                    info.linkname = data if isinstance(data, str) else data.decode()
                    tar.addfile(info)
                else:
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
        return buffer.getvalue()

    blobs: dict[str, bytes] = {}
    layer_blobs = [
        _layer_tar(files) for files in (layers if layers is not None else [layer_files])
    ]
    # classic 合规构造（S5 整改批 2 迁移，主控批准的构造输入迁移项）：config 带
    # rootfs.diff_ids＝实际层 tar 字节（解压后）SHA-256——图核 classic 分支的
    # diff_ids 绑定由此证得；config 注入面保留（Cmd/history 变异只覆盖其键）。
    base_config = {
        "architecture": "amd64", "os": "linux", "config": {},
        "history": [{"created_by": "COPY dist /artifacts # buildkit"}],
    }
    config = {**base_config, **(config or {})}
    config.setdefault("rootfs", {
        "type": "layers",
        "diff_ids": [
            "sha256:" + hashlib.sha256(
                gzip.decompress(blob) if blob[:2] == b"\x1f\x8b" else blob
            ).hexdigest()
            for blob in layer_blobs
        ],
    })
    config_data = json.dumps(config).encode()
    config_name = _blob_name(config_data)
    blobs["manifest.json"] = json.dumps([{
        "Config": config_name,
        "RepoTags": [IMAGE_REF],
        "Layers": [_blob_name(blob) for blob in layer_blobs],
    }]).encode()
    blobs[config_name] = config_data
    for blob in layer_blobs:
        blobs[_blob_name(blob)] = blob
    hex_id = image_id or config_name.removeprefix("blobs/sha256/")
    with tarfile.open(path, "w") as tar:
        for name, data in blobs.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path, hex_id


def fake_docker(save_tar: Path, image_id: str):
    """image 判定件 docker 替身：monkeypatch（_docker_save, _docker_image_id）二件组。"""
    image = importlib.import_module("wp1_closure_image")

    def _save(_ref: str, dest: Path) -> str:
        shutil.copyfile(save_tar, dest)
        return ""

    def _inspect(_ref: str) -> tuple[str, str]:
        return image_id, ""

    return image, _save, _inspect
