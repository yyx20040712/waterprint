"""closure image 子命令判定规则：docker save 分层导出、层成员与 whiteout、文本与配置面、摘要对账。

输入:  --image（镜像引用；经本地 daemon docker save 导出）＋可选
       --release-manifest（发布清单）＋repo（仓根，登记目录输入枚举用）
输出:  Verdict 判定数据（image_reference/docker_export/image_layers/
       image_whiteouts/image_text_content/image_config/image_artifact_presence/
       image_digest_reconciliation：名称/状态/详情/命中/排除/未执行）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5b，2026-12-04；implementation-plan §7.2、§7.4；U-5；
#   C-03 §7.6.1 拆件形态）。纯标准库（subprocess/tarfile/hashlib）；不启动
#   容器、不推送 registry——只 docker save/inspect 本地引用；导出 tar 落
#   ~/.cache/wp1-closure-image-scan（C-16 第 8 条：避开 /tmp）。
#
# 【判定链】逐条：
#   1 image_reference：引用非空（Verdict 化；空引用即命中＋后续未执行）。
#   2 docker_export：docker save 导出 tar 并按 docker-archive 兼容面解析
#     （manifest.json 的 Config＋Layers 指向 blobs）；docker 不可用/失败/
#     tar 不可解析=命中＋后续判定登记未执行（fail-closed，不冒充通过）。
#   3 image_layers：逐层文件成员冻结面＝顶层恰 artifacts/{wheel,openapi,
#     data,vectors} 与 artifacts/context-manifest.json（deploy/
#     Dockerfile.municipal-contracts 的 COPY 目标面，配方字节登记于清单
#     inputs.oci_recipe）；成员名禁入令牌（与 data_package 同组单一来源）；
#     未知顶层/令牌命中即 fail。
#   4 image_whiteouts：任一层含 .wh.*（含 .wh..wh..opq 不透明白出）即命中
#     ——本制品配方无删除语义，白出可疑（可藏先层内容）。
#   5 image_text_content：文本面成员逐层 UTF-8 解码＋令牌扫描（命中报层与
#     成员:行号）；不可解码即命中；二进制成员（如 wheel zip）计入排除项
#     如实披露。各层全扫（dormant bytes 零容忍），不只扫最终联合层。
#   6 image_config：镜像配置无 Cmd/Entrypoint（不可执行——契约制品非可
#     运行 server/UI 镜像）且 history 无 empty_layer 执行层（配方无 RUN）。
#   7 image_artifact_presence（仅 --release-manifest 给出时）：层成员并集
#     ↔ 登记面映射恰等（openapi→artifacts/openapi/openapi.json；
#     municipal_data→artifacts/data/municipal/；public_vectors→
#     artifacts/vectors/；wheel→artifacts/wheel 恰一 .whl；
#     context-manifest.json→artifacts/context-manifest.json）；双向恰等
#     （少装=缺件、多装=休眠内容）。build_config/oci_recipe 是构建输入、
#     非制品内容（配方本身不入镜像），记入排除项。
#   8 image_digest_reconciliation（仅 --release-manifest 给出时，released 态）：
#     三槽真实对账——镜像内 context-manifest.json 字节 SHA-256 ↔
#     digests.context_manifest_sha256；镜像内 wheel 字节 SHA-256 ↔
#     digests.wheel_sha256；docker image inspect .Id ↔ digests.oci_image_digest
#     （本地未推送镜像无 RepoDigests，.Id=镜像配置摘要=本地规范标识；
#     U-5 禁对外发布）。登记≠实算双值在案。
#
# 【失败纪律】任一命中即整项 fail；docker 缺失/清单不可用登记未执行项，
#   绝不冒充通过；whiteout 存在时并集语义不可信——presence 判定仍执行，
#   但 whiteout 判定已使整报告 fail。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_common＋wp1_closure_data_package
#   （_MINE_TOKENS 单一来源）；全仓无循环 import、无函数内 import。自身私有
#   助手：_mine_tokens、_docker_save、_docker_image_id、_layer_members、
#   _read_save_tar、_scan_layer、_layer_verdicts、_config_verdict、
#   _expected_members、_presence_verdict、_digest_verdict、_manifest_verdicts。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import FAIL, PASS, Verdict, _load_json, _reason  # noqa: E402
from wp1_closure_data_package import _MINE_TOKENS  # noqa: E402

__all__ = ["image_checks"]

_EXPORT_ROOT = Path.home() / ".cache" / "wp1-closure-image-scan"
_TOP_LEVEL = "artifacts"  # COPY 目标统一挂 /artifacts（deploy/Dockerfile.municipal-contracts）
_ARTIFACT_DIRS = frozenset({"wheel", "openapi", "data", "vectors"})
_CONTEXT_MEMBER = "artifacts/context-manifest.json"
_TEXT_SUFFIXES = frozenset({
    ".json", ".py", ".txt", ".md", ".toml", ".yaml", ".yml", ".xml", ".cfg", ".ini", ".sh",
})
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
# 登记面 → 镜像内路径映射（deploy/Dockerfile.municipal-contracts COPY 面冻结；
# build_config/oci_recipe 是构建输入非制品内容，不入镜像）
_WHEEL_PREFIX = f"{_TOP_LEVEL}/wheel/"
_OPENAPI_MEMBER = f"{_TOP_LEVEL}/openapi/openapi.json"
_CONTEXT_MANIFEST_MEMBER = _CONTEXT_MEMBER
_DIR_SLOT_PREFIX = {
    "municipal_data": "artifacts/data/municipal/",
    "public_vectors": "artifacts/vectors/",
}
_FACE_EXCLUDED = (
    "build_config/oci_recipe 为构建输入非制品内容（配方本身不入镜像）",
)
_LAYER_CHECK_NAMES = ("image_layers", "image_whiteouts", "image_text_content", "image_config")
_SAVE_TAR_ERROR = "save tar 不可解析"


def _mine_tokens(text: str) -> tuple[str, ...]:
    """禁入令牌命中（含式、不区分大小写；与 data_package 同组单一来源）。"""
    folded = text.casefold()
    return tuple(token for token in _MINE_TOKENS if token in folded)


def _docker_save(image_ref: str, dest: Path) -> str:
    """docker save 导出；返回失败原因，成功为空串。"""
    try:
        result = subprocess.run(
            ["docker", "save", image_ref, "-o", str(dest)],
            capture_output=True, text=True, check=False, timeout=600,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"docker save 不可用（{_reason(exc)}）"
    if result.returncode != 0:
        output = (result.stderr or result.stdout).strip()[:300]
        return f"docker save 失败（exit {result.returncode}）：{output}"
    return ""


def _docker_image_id(image_ref: str) -> tuple[str, str]:
    """docker image inspect .Id →（64hex, 失败原因）。"""
    try:
        result = subprocess.run(
            ["docker", "image", "inspect", "--format", "{{.Id}}", image_ref],
            capture_output=True, text=True, check=False, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "", f"docker inspect 不可用（{_reason(exc)}）"
    if result.returncode != 0:
        output = (result.stderr or result.stdout).strip()[:200]
        return "", f"docker inspect 失败：{output}"
    image_id = result.stdout.strip().removeprefix("sha256:")
    if not _HEX64.fullmatch(image_id):
        return "", f"docker inspect .Id 形态异常：{result.stdout.strip()[:80]!r}"
    return image_id, ""


def _layer_members(
    layer_names: list[str], blobs: dict[str, bytes]
) -> tuple[list[str], list[str]]:
    """逐层收集文件成员层名与总并集（目录项/非普通文件不计）。"""
    per_layer: list[str] = []
    union: set[str] = set()
    for layer in layer_names:
        data = blobs.get(layer)
        if data is None:
            continue
        with tarfile.open(fileobj=BytesIO(data), mode="r:*") as tar:
            members = [info.name for info in tar.getmembers() if info.isfile()]
        per_layer.append(layer)
        union.update(members)
    return per_layer, sorted(union)


def _read_save_tar(tar_path: Path) -> tuple[list[str], dict, dict[str, bytes], str]:
    """读 docker save tar：返回（层名列表, 配置对象, blobs, 失败原因）。"""
    blobs: dict[str, bytes] = {}
    try:
        with tarfile.open(tar_path, mode="r:*") as outer:
            for info in outer.getmembers():
                if info.isfile():
                    blobs[PurePosixPath(info.name).as_posix()] = outer.extractfile(info).read()
    except (OSError, tarfile.TarError) as exc:
        return [], {}, {}, f"{_SAVE_TAR_ERROR}（{_reason(exc)}）"
    manifest_raw = blobs.get("manifest.json")
    if manifest_raw is None:
        return [], {}, {}, f"{_SAVE_TAR_ERROR}：缺 manifest.json（非 docker-archive 兼容面）"
    try:
        descriptor = json.loads(manifest_raw.decode("utf-8"))[0]
        layers = [PurePosixPath(name).as_posix() for name in descriptor["Layers"]]
        config = json.loads(blobs[descriptor["Config"]].decode("utf-8"))
        if not isinstance(config, dict):
            raise ValueError("配置须为对象")
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        return [], {}, {}, f"manifest.json/config 解析失败（{_reason(exc)}）"
    return layers, config, blobs, ""


def _deferred_verdicts(note: str, reason: str) -> tuple[Verdict, ...]:
    """下游判定未执行登记（fail-closed：未执行项绝不冒充通过）。"""
    return tuple(
        Verdict(name, FAIL, note, (), (), (f"{name}: {reason}",))
        for name in _LAYER_CHECK_NAMES
    )


def _scan_layer(layer: str, data: bytes) -> tuple[list[str], list[str], list[str], list[str], int]:
    """单层扫描：返回（层命中, 白出命中, 文本命中, 二进制披露, 文本扫描数）。"""
    layer_hits: list[str] = []
    whiteouts: list[str] = []
    text_hits: list[str] = []
    binary: list[str] = []
    scanned = 0
    with tarfile.open(fileobj=BytesIO(data), mode="r:*") as tar:
        for info in tar.getmembers():
            if not info.isfile():
                continue
            name = PurePosixPath(info.name).as_posix()
            if PurePosixPath(name).name.startswith(".wh."):
                whiteouts.append(f"层含 whiteout（配方无删除语义）：{layer} → {name}")
            parts = name.split("/")
            if parts[0] != _TOP_LEVEL or (
                len(parts) < 3 or parts[1] not in _ARTIFACT_DIRS
            ) and name != _CONTEXT_MEMBER:
                layer_hits.append(f"层成员顶层含冻结面之外条目：{layer} → {name}")
            if tokens := _mine_tokens(name):
                layer_hits.append(f"成员名含禁入令牌 {list(tokens)}：{layer} → {name}")
            raw = tar.extractfile(info).read()
            if PurePosixPath(name).suffix.lower() not in _TEXT_SUFFIXES:
                binary.append(name)
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                text_hits.append(f"文本成员不可解码为 UTF-8：{layer} → {name}")
                continue
            scanned += 1
            for number, line in enumerate(text.splitlines(), start=1):
                if tokens := _mine_tokens(line):
                    text_hits.append(
                        f"文本扫描命中禁入令牌 {list(tokens)}：{layer} → {name}:{number}"
                    )
                    break
    return layer_hits, whiteouts, text_hits, binary, scanned


def _layer_verdicts(layer_names: list[str], blobs: dict[str, bytes]) -> tuple[Verdict, ...]:
    """image_layers／image_whiteouts／image_text_content 三判定（逐层全扫）。"""
    layer_hits: list[str] = []
    whiteout_hits: list[str] = []
    text_hits: list[str] = []
    binary: list[str] = []
    scanned = 0
    present = 0
    for layer in layer_names:
        data = blobs.get(layer)
        if data is None:
            layer_hits.append(f"层 blob 不在场（manifest.json Layers 与 blobs 不符）：{layer}")
            continue
        present += 1
        hits, whites, texts, bins, count = _scan_layer(layer, data)
        layer_hits.extend(hits)
        whiteout_hits.extend(whites)
        text_hits.extend(texts)
        binary.extend(bins)
        scanned += count
    _, union = _layer_members(layer_names, blobs)
    layers = Verdict(
        "image_layers", FAIL if layer_hits else PASS,
        f"层 {present}/{len(layer_names)}；并集成员 {len(union)}；"
        f"顶层冻结面={_TOP_LEVEL}/{{{sorted(_ARTIFACT_DIRS)}}}＋{_CONTEXT_MEMBER}",
        tuple(layer_hits), (),
    )
    whiteouts = Verdict(
        "image_whiteouts", FAIL if whiteout_hits else PASS,
        f"白出成员 {len(whiteout_hits)}（预期 0——配方无删除语义）",
        tuple(whiteout_hits), (),
    )
    texts = Verdict(
        "image_text_content", FAIL if text_hits else PASS,
        f"文本扫描 {scanned} 个成员（逐层全扫）；二进制 {len(binary)} 个",
        tuple(text_hits), tuple(binary) or _FACE_EXCLUDED,
    )
    return layers, whiteouts, texts


def _config_verdict(config: dict) -> Verdict:
    """image_config：无 Cmd/Entrypoint 且无 empty_layer 执行层（不可执行契约制品）。"""
    hits: list[str] = []
    runtime = config.get("config") if isinstance(config.get("config"), dict) else {}
    if runtime.get("Cmd") is not None:
        hits.append(f"镜像配置含 Cmd（契约制品不可执行）：{runtime.get('Cmd')!r}")
    if runtime.get("Entrypoint") is not None:
        hits.append(f"镜像配置含 Entrypoint（契约制品不可执行）：{runtime.get('Entrypoint')!r}")
    history = config.get("history") if isinstance(config.get("history"), list) else []
    hits.extend(
        f"history 含 empty_layer 执行层（配方无 RUN）：{entry.get('created_by')!r}"
        for entry in history if isinstance(entry, dict) and entry.get("empty_layer")
    )
    detail = (
        f"architecture={config.get('architecture')!r} os={config.get('os')!r}；"
        f"history {len(history)} 条（全部文件层）；无 Cmd/Entrypoint=不可执行契约制品"
    )
    return Verdict("image_config", FAIL if hits else PASS, detail, tuple(hits), ())


def _expected_members(document: dict, repo: Path) -> tuple[set[str], list[str]]:
    """登记面 → 镜像内路径映射的期望成员集（缺登记/不可枚举的原因列表）。"""
    expected: set[str] = {_CONTEXT_MANIFEST_MEMBER}
    reasons: list[str] = []
    inputs = document.get("inputs") if isinstance(document.get("inputs"), dict) else {}
    spec = inputs.get("openapi")
    if isinstance(spec, dict) and isinstance(spec.get("path"), str):
        expected.add(_OPENAPI_MEMBER)
    else:
        reasons.append("inputs/openapi 不在场，映射期望缺件")
    for slot, prefix in _DIR_SLOT_PREFIX.items():
        spec = inputs.get(slot)
        path = None
        if isinstance(spec, dict) and isinstance(spec.get("path"), str):
            path = PurePosixPath(spec["path"])
        if path is None:
            reasons.append(f"inputs/{slot} 不在场，映射期望缺件")
            continue
        root = repo.joinpath(*path.parts)
        if not root.is_dir():
            reasons.append(f"inputs/{slot} 登记目录不可枚举：{spec.get('path')}")
            continue
        expected.update(
            f"{prefix}{node.relative_to(root).as_posix()}"
            for node in sorted(root.rglob("*")) if node.is_file()
        )
    return expected, reasons


def _presence_verdict(
    document: dict, repo: Path, union_members: list[str]
) -> tuple[Verdict, list[str]]:
    """image_artifact_presence：层并集 ↔ 登记面映射恰等；附带 wheel 成员名单。"""
    union = set(union_members)
    expected, reasons = _expected_members(document, repo)
    wheels = sorted(
        name for name in union if name.startswith(_WHEEL_PREFIX) and name.endswith(".whl")
    )
    if len(wheels) != 1:
        reasons.append(f"镜像内 wheel 须恰一（{_WHEEL_PREFIX}*.whl）：{wheels}")
    else:
        expected.add(wheels[0])
    hits = [f"镜像多于登记面（休眠内容）：{name}" for name in sorted(union - expected)]
    hits.extend(f"登记面未装入镜像：{name}" for name in sorted(expected - union))
    hits.extend(reasons)
    verdict = Verdict(
        "image_artifact_presence", FAIL if hits else PASS,
        f"层并集 {len(union)} ≡ 登记面映射 {len(expected)}（wheel 恰一）",
        tuple(hits), _FACE_EXCLUDED,
    )
    return verdict, wheels


def _inner_members(layers: list[str], blobs: dict[str, bytes]) -> dict[str, bytes]:
    """层内成员字节表（成员名→内容；presence 的 wheel 与三槽对账的读取面）。"""
    members: dict[str, bytes] = {}
    for layer in layers:
        data = blobs.get(layer)
        if data is None:
            continue
        with tarfile.open(fileobj=BytesIO(data), mode="r:*") as tar:
            for info in tar.getmembers():
                if info.isfile():
                    members[PurePosixPath(info.name).as_posix()] = tar.extractfile(info).read()
    return members


def _digest_verdict(
    document: dict, inner: dict[str, bytes], wheels: list[str], image_ref: str
) -> Verdict:
    """image_digest_reconciliation：三槽摘要 ↔ 构建物（released 态，登记≠实算双值）。"""
    status = document.get("status")
    digests = document.get("digests") if isinstance(document.get("digests"), dict) else {}
    hits: list[str] = []

    def reconcile(slot: str, actual: str, note: str = "") -> None:
        declared = digests.get(slot)
        if not (isinstance(declared, str) and _HEX64.fullmatch(declared)):
            hits.append(f"digests/{slot} 须 64 位小写十六进制：{declared!r}")
        elif actual and declared != actual:
            hits.append(
                f"digests/{slot} 与构建物不符（疑似被篡改）登记={declared!r} 实算={actual!r}"
            )
        elif not actual:
            hits.append(f"digests/{slot} 实算未成（{note}）")

    if status != "released":
        hits.append(f"摘要对账须 released 态（status={status!r}）")
        return Verdict(
            "image_digest_reconciliation", FAIL,
            f"三槽摘要 ↔ 构建物（status={status!r}）", tuple(hits), (),
        )
    if _CONTEXT_MANIFEST_MEMBER in inner:
        reconcile(
            "context_manifest_sha256",
            hashlib.sha256(inner[_CONTEXT_MANIFEST_MEMBER]).hexdigest(),
        )
    else:
        hits.append(f"镜像缺 {_CONTEXT_MANIFEST_MEMBER}，context_manifest_sha256 无对账基准")
    if len(wheels) == 1:
        reconcile("wheel_sha256", hashlib.sha256(inner[wheels[0]]).hexdigest())
    else:
        hits.append(f"镜像内 wheel 非恰一，wheel_sha256 无对账基准：{wheels}")
    actual_id, error = _docker_image_id(image_ref)
    reconcile("oci_image_digest", actual_id, error)
    detail = (
        f"三槽摘要 ↔ 构建物（镜像内 context-manifest/wheel 字节＋docker inspect .Id；"
        f"status={status!r}）"
    )
    return Verdict("image_digest_reconciliation", FAIL if hits else PASS, detail, tuple(hits), ())


def _manifest_verdicts(
    release_manifest: Path,
    repo: Path,
    layers: list[str],
    blobs: dict[str, bytes],
    image_ref: str,
) -> tuple[Verdict, ...]:
    """发布清单对账：登记面 presence 恰等＋三槽摘要 reconciliation。

    清单不可用时只出一张 fail 判定（image_manifest_readable）并登记两项
    未执行——可独立执行的规则不被单点失败阻断，但未执行项绝不冒充通过。
    """
    try:
        document = _load_json(release_manifest.read_bytes())
        if not isinstance(document, dict):
            raise ValueError("顶层须为对象")
    except (OSError, ValueError) as exc:
        return (Verdict(
            "image_manifest_readable", FAIL,
            "发布清单不可用，对账两项未执行",
            (f"发布清单不可读或不可解析（{_reason(exc)}）：{release_manifest.name}",),
            (),
            ("image_artifact_presence/image_digest_reconciliation: 清单不可用，未执行",),
        ),)
    _, union = _layer_members(layers, blobs)
    presence, wheels = _presence_verdict(document, repo, union)
    return presence, _digest_verdict(document, _inner_members(layers, blobs), wheels, image_ref)


def image_checks(
    image_ref: str,
    *,
    require_no_mine_content: bool,
    release_manifest: Path | None,
    repo: Path,
) -> tuple[Verdict, ...]:
    """image 子命令判定链（fail-closed；见规格头逐条规则）。"""
    del require_no_mine_content  # U-5：扫描无条件执行；旗标随入口 inputs 登记
    present = bool(image_ref.strip())
    reference = Verdict(
        "image_reference", PASS if present else FAIL,
        "镜像引用须非空", () if present else (image_ref,), (),
    )
    if not present:
        deferred = tuple(
            Verdict(name, FAIL, "镜像引用缺失，本判定未执行", (), (), (f"{name}: 引用缺失",))
            for name in ("docker_export", *_LAYER_CHECK_NAMES)
        )
        return (reference, *deferred)
    _EXPORT_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="scan-", dir=_EXPORT_ROOT) as workdir:
        save_tar = Path(workdir) / "image.tar"
        error = _docker_save(image_ref, save_tar) or _read_save_tar_note(save_tar)
        if error:
            return (reference, Verdict("docker_export", FAIL, error, (error,), ()),
                    *_deferred_verdicts("docker save 未产出可解析 tar，本判定未执行", error))
        layers, config, blobs, parse_error = _read_save_tar(save_tar)
        if parse_error:
            return (reference, Verdict("docker_export", FAIL, parse_error, (parse_error,), ()),
                    *_deferred_verdicts(_SAVE_TAR_ERROR + "，本判定未执行", parse_error))
        export = Verdict(
            "docker_export", PASS,
            f"docker save 成功；层 {len(layers)}", (), (),
        )
        extra: tuple[Verdict, ...] = ()
        if release_manifest is not None:
            extra = _manifest_verdicts(release_manifest, repo, layers, blobs, image_ref)
        return (reference, export, *_layer_verdicts(layers, blobs), _config_verdict(config),
                *extra)


def _read_save_tar_note(save_tar: Path) -> str:
    """预读 save tar 的可解析性（不覆盖 _read_save_tar 的正式解析）。"""
    try:
        with tarfile.open(save_tar, mode="r:*"):
            return ""
    except (OSError, tarfile.TarError) as exc:
        return f"{_SAVE_TAR_ERROR}（{_reason(exc)}）"
