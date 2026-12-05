"""closure image 子命令判定规则：分层 tar 头、whiteout、文本与配置面、清单绑定对账。

输入:  --image（镜像引用；经本地 daemon docker save 导出）＋ --release-manifest
       （发布清单；CLI 必绑，最终判定不得脱离清单，主控裁定 M3）＋repo（仓根）
输出:  Verdict 判定数据（image_reference/docker_export/image_layers/
       image_whiteouts/image_text_content/image_config＋reconciliation_scope 或
       image_artifact_presence/image_digest_reconciliation：名称/状态/详情/
       命中/排除/未执行）
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5b 创建；S5ab 整改 2026-12-04，B3/B4/M3，主控裁定）。
# 纯标准库（subprocess/tarfile/hashlib）；不启动容器、不推送 registry——
# 只 docker save/inspect 本地引用；导出 tar 落 ~/.cache/wp1-closure-image-scan
# （C-16 第 8 条：避开 /tmp）。格式解析与逐层扫描归 wp1_closure_image_archive、
# 清单绑定对账归 wp1_closure_image_reconcile（S5ab 拆件——行数预算只以拆分
# 满足，先登记后建）；本件承载 docker 交互与分层/配置判定。
#
# 【判定链】逐条：
#   1 image_reference：引用非空（Verdict 化；空引用即命中＋后续未执行）。
#   2 docker_export：docker save 导出 tar；docker 不可用/失败/坏 descriptor
#     （【B4】多 descriptor/缺 blob/坏 index 不静默——归档 format_hits 语义
#     化）＝命中＋后续判定登记未执行；【收尾波】引用图未证得同样保留主因
#     并把四个派生判定登记未执行（空层/空 config 不签发内容检查通过）——
#     presence/digest 以空账本仅作独立缺失诊断。【第四波 F6】引用图证得
#     （DescriptorProof.proven）且所有必要层读取完成方可构造成功的
#     docker_export 与四派生——每层 layer_events 的 open/遍历/内容读取在
#     真正发生 I/O 的窄边界转预期格式/I/O 错（OSError/tarfile.TarError 含
#     ReadError/EOFError/zlib.error，按具体类型、不捕获所有 Exception），
#     命中带层序与完整层名；复用同一次成员读取事件，某层失败不提交部分
#     inventory、不二次解析预检；未证得或读取失败＝四派生各自 FAIL＋顶层
#     not_run 逐名，对账传合并后的 proof_hits 与空期望 Id（不以旧 Id 冒充
#     已证）；未证得且无具体原因时给显式缺证命中。不把缺层转成「合法空
#     层」，不把已可读的 B3 路径违规混成 B4 解析失败。
#   3 image_layers：【B3】全部 tar 头检查（不只最终层字节）——成员顶层段
#     冻结面＝artifacts/{wheel,openapi,data,vectors}＋artifacts/
#     context-manifest.json；成员名禁入令牌；符号链接（配方无符号链接，
#     范围外改写面）；冻结面之外类型；跨层文件重名（配方未授权覆盖）。
#   4 image_whiteouts：任一层任一类型的 .wh.* 成员即命中（含目录型——
#     审核探针 image-nonregular-whiteout）。
#   5 image_text_content：文本面成员逐层 UTF-8 解码＋令牌扫描（命中报层与
#     成员:行号）；不可解码即命中；二进制成员（如 wheel zip）计入排除项。
#   6 image_config：无 Cmd/Entrypoint 且 history 无 empty_layer 执行层
#     （契约制品不可执行——非可运行 server/UI 镜像）。
#   7 清单绑定（【M3】CLI --release-manifest 必绑）：两态判定归
#     wp1_closure_image_reconcile.manifest_verdicts（prepared＝预扫显式标注；
#     released＝最终全量执法）。
#
# 【失败纪律】任一命中即整项 fail；docker 缺失/引用图未证得/清单不可用登
#   记未执行项，绝不冒充通过（空证据不当合法空镜像）；whiteout/跨层重名
#   在场时并集语义不可信——presence 判定仍执行，但对应判定已使整报告
#   fail。
#
# 【依赖】依赖方向单一：本模块 → wp1_closure_common＋wp1_closure_data_package
#   （_MINE_TOKENS）＋wp1_closure_image_archive（格式与扫描）＋
#   wp1_closure_image_reconcile（清单绑定对账）；全仓无循环 import、无
#   函数内 import。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
import tarfile
import tempfile
import zlib
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wp1_closure_common import FAIL, PASS, Verdict, _reason  # noqa: E402
from wp1_closure_data_package import _MINE_TOKENS  # noqa: E402
from wp1_closure_image_archive import (  # noqa: E402
    LAYOUT_CONTEXT_MEMBER,
    LAYOUT_DIRS,
    LAYOUT_TOP,
    is_text_member,
    layer_events,
    read_save_tar,
)
from wp1_closure_image_reconcile import manifest_verdicts  # noqa: E402
from wp1_closure_layer_history import LayerInventory, inventory_layers  # noqa: E402
from wp1_closure_oci_graph import OuterLedger, verify_save_graph  # noqa: E402

__all__ = ["image_checks"]

_EXPORT_ROOT = Path.home() / ".cache" / "wp1-closure-image-scan"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_LAYER_CHECK_NAMES = ("image_layers", "image_whiteouts", "image_text_content", "image_config")
_FACE_EXCLUDED = (
    "build_config/oci_recipe 为构建输入非制品内容（配方本身不入镜像）",
)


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


def _deferred_verdicts(note: str, reason: str) -> tuple[Verdict, ...]:
    """下游判定未执行登记（fail-closed：未执行项绝不冒充通过）。"""
    return tuple(
        Verdict(name, FAIL, note, (), (), (f"{name}: {reason}",))
        for name in _LAYER_CHECK_NAMES
    )


def _layer_verdicts(inventory: LayerInventory) -> tuple[Verdict, ...]:
    """image_layers／image_whiteouts／image_text_content 三判定（同一类型史账本取数）。"""
    layer_hits = [*inventory.path_violations, *inventory.history_hits]
    whiteout_hits: list[str] = []
    text_hits: list[str] = []
    binary: list[str] = []
    scanned = 0
    heads = 0
    for event in inventory.events:
        if not event.explicit:
            continue
        heads += 1
        tag = f"层{event.layer_index}({event.layer_hex[:12]}) 头{event.header_index}"
        tail = PurePosixPath(event.path).name
        if tail.startswith(".wh."):  # 任意层/类型独立记 whiteout（零容忍）
            whiteout_hits.append(
                f"层含 whiteout（类型={event.kind}，配方无删除语义）：{tag} → {event.path}"
            )
        if event.kind == "symlink":
            layer_hits.append(
                f"层含符号链接成员（配方无符号链接，范围外改写面）：{tag} → {event.path}"
                f" → {event.linkname}"
            )
            continue
        if event.kind == "other":
            layer_hits.append(f"层含冻结面之外类型成员（{event.kind}）：{tag} → {event.path}")
            continue
        if tokens := _mine_tokens(event.path):
            layer_hits.append(f"成员名含禁入令牌 {list(tokens)}：{tag} → {event.path}")
        if event.kind != "file":
            continue
        parts = event.path.split("/")
        if parts[0] != LAYOUT_TOP or (
            len(parts) < 3 or parts[1] not in LAYOUT_DIRS
        ) and event.path != LAYOUT_CONTEXT_MEMBER:
            layer_hits.append(f"层成员顶层含冻结面之外条目：{tag} → {event.path}")
        if is_text_member(event.path):
            try:
                text = (event.data or b"").decode("utf-8")
            except UnicodeDecodeError:
                text_hits.append(f"文本成员不可解码为 UTF-8：{tag} → {event.path}")
                continue
            scanned += 1
            for number, line in enumerate(text.splitlines(), start=1):
                if tokens := _mine_tokens(line):
                    text_hits.append(
                        f"文本扫描命中禁入令牌 {list(tokens)}：{tag} → {event.path}:{number}"
                    )
                    break
        else:
            binary.append(event.path)
    layers_verdict = Verdict(
        "image_layers", FAIL if layer_hits else PASS,
        f"层 {len({event.layer_index for event in inventory.events})}；物理头 {heads}；"
        f"路径账本 {len(inventory.files)} 无歧义/{len(inventory.ambiguous)} 不可投影；"
        f"顶层冻结面={LAYOUT_TOP}/{{{sorted(LAYOUT_DIRS)}}}＋{LAYOUT_CONTEXT_MEMBER}；"
        "完整类型史先于任一文件视图（B3）",
        tuple(layer_hits), (),
    )
    whiteouts = Verdict(
        "image_whiteouts", FAIL if whiteout_hits else PASS,
        f"白出成员 {len(whiteout_hits)}（预期 0——配方无删除语义，含目录型）",
        tuple(whiteout_hits), (),
    )
    texts = Verdict(
        "image_text_content", FAIL if text_hits else PASS,
        f"文本扫描 {scanned} 个成员（逐物理头全扫）；二进制 {len(binary)} 个",
        tuple(text_hits), tuple(binary) or _FACE_EXCLUDED,
    )
    return layers_verdict, whiteouts, texts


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


def image_checks(
    image_ref: str,
    *,
    require_no_mine_content: bool,
    release_manifest: Path | None,
    repo: Path,
) -> tuple[Verdict, ...]:
    """image 子命令判定链（fail-closed；见规格头逐条规则；M3 清单必绑）。"""
    del require_no_mine_content  # U-5：扫描无条件执行；旗标随入口 inputs 登记
    if release_manifest is None:
        return (Verdict(
            "release_manifest_binding", FAIL,
            "最终判定须绑定发布清单（M3：无清单输出不得作为最终结果）",
            ("--release-manifest 缺失——摘要对账与交叉约束无执法基准",),
            (), ("image 全部判定未执行：清单未绑定",),
        ),)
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
        export_error = _docker_save(image_ref, save_tar)
        archive = None
        parse_error = ""
        if not export_error:
            archive, parse_error = read_save_tar(save_tar)
        error = export_error or parse_error
        if error or archive is None:
            return (reference, Verdict("docker_export", FAIL, error, (error,), ()),
                    *_deferred_verdicts("docker save 未产出可解析 tar，本判定未执行", error))
        proof = verify_save_graph(OuterLedger(
            blobs=archive.blobs,
            member_kinds=archive.member_kinds,
            duplicates=archive.duplicates,
            manifest_raw=archive.manifest_raw,
            index_raw=archive.index_raw,
            oci_layout=archive.oci_layout,
            oci_layout_raw=archive.oci_layout_raw,
        ))
        # 【第四波 F6】引用图证得（proven）且所有必要层读取完成才可签发内容
        # 检查：每层 layer_events 的 open/遍历/内容读取在窄边界转预期格式/
        # I/O 错（tarfile.TarError 含 ReadError、EOFError、zlib.error、
        # OSError——按具体类型，不捕获所有 Exception），命中带层序与完整层
        # 名；复用同一次成员读取事件，某层失败不提交部分 inventory、不再
        # 解析一遍做预检。
        layer_streams: list[tuple[int, str, list[tuple]]] = []
        read_error = ""
        if proof.proven:
            for layer_index, layer in enumerate(proof.layer_blob_names):
                try:
                    layer_streams.append(
                        (layer_index, PurePosixPath(layer).name, layer_events(archive, layer)))
                except (OSError, tarfile.TarError, EOFError, zlib.error) as exc:
                    read_error = (
                        f"层{layer_index} 成员证据不可读（{layer}）："
                        f"tar 解析/读取失败（{_reason(exc)}）"
                    )
                    break
        unproven = (*proof.hits, *((read_error,) if read_error else ()))
        if not unproven and not proof.proven:
            # 未证得且无具体原因＝显式缺证命中（fail-closed；proven 时绝不触发）
            unproven = ("引用图未证得期望标识（缺证——不以无命中或旧 Id 代替，fail-closed）",)
        export = Verdict(
            "docker_export", FAIL if unproven else PASS,
            f"docker save 成功；层 {len(proof.layer_blob_names)}；内容寻址引用图核验完成"
            + ("；图命中（断边/错角色/形状非法不静默，B4）" if proof.hits else "")
            + ("；层证据不可读（B4）" if read_error else ""),
            unproven, (),
        )
        if unproven:
            # 图未证得或层证据不可读：docker_export 保留/合并主因，层/配置
            # 派生判定登记未执行——空层/空 config 不签发内容检查通过；
            # presence/digest 以空账本仅作独立缺失诊断（不把缺层转成「合法
            # 空层」，不以旧 Id 冒充已证）。
            inventory = inventory_layers((), layout_top=LAYOUT_TOP)
            note = (
                "层证据不可读——层/配置派生判定未执行（空证据不冒充通过）"
                if read_error else
                "引用图未证得——层/配置派生判定未执行（空证据不冒充通过）"
            )
            reason = read_error or "引用图未证得（图命中归 docker_export）"
            derived = _deferred_verdicts(note, reason)
            reconcile_id = ""
        else:
            inventory = inventory_layers(layer_streams, layout_top=LAYOUT_TOP)
            derived = (*_layer_verdicts(inventory), _config_verdict(proof.config))
            reconcile_id = proof.expected_id
        inspect_id, inspect_error = _docker_image_id(image_ref)
        extra = manifest_verdicts(
            release_manifest, repo, inventory, image_ref, inspect_id, inspect_error,
            expected_id=reconcile_id, proof_hits=unproven,
        )
        return (reference, export, *derived, *extra)
