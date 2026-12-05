"""架构门禁镜像（R4 解码件）：F4–F6 B4 域——可信类型先验、gzip 解码失败
结构化转位、inner-tar 可读性编排；负例＝三波 missed 的 adv-image-* 原样
语义（子进程隔离，保留完整 stderr），正例＝一对一 pair-*（同一合法基座）。

输入:  scripts/check_municipal_closure.py image 子命令（save/inspect 传输
       替身经子进程注入——替身复用 municipal_invariant_archive_fixtures
       fake_transport）＋不变量工厂合成 combined 归档与单变量变异
输出:  断言结果（每个 adv-image-* 负例＝子进程产出结构化 verdict：真实
       exit 1、docker_export fail 且同条 hit 含定位主因与必需片段、四派生
       逐项 fail＋顶层 not_run 逐名登记；每个 pair-* 正例＝exit 0、8 个
       检查全过、not_run 为空）；夹具绝不向仓内写文件、不启动容器
"""

# ══════════════════════════════════════════════════════════════════
# 规格（WP1-b1 S5 第四波，2026-12-05；rework4 设计 §2 F4/F5/F6、§6；阶段
#   二补 §6 补充证人）：
#   本件是 F4/F5/F6 的常驻执法镜像（B4：先有可信类型与可读层，再签发内
#   容检查）。三个负例与三波复验 §2 的 missed adv-image-* 一一对应（单变
#   量）：① 主 config.mediaType 非字符串（数组）——媒体先验前不进集合运
#   算，hit 含 config、mediaType 与 descriptor 边定位；② 层 blob 截断——
#   允许同时有摘要不符，但必须有 F5 专属定位（gzip＋diff_ids＋原层名）；
#   ③ 自洽外图但压缩载荷非 tar——hit 含 tar 原因与层名。B4 判定基线：
#   修复前无结构化报告（子进程崩溃）即红，断言保留完整 stderr。三个正例
#   ＝同一基座不施加变异（完整层未截断/正确字符串角色/完整合法成员 tar）
#   ＝exit 0。补充证人（§6，不凑数字）：F4 角色位置×JSON 类型小型参数化
#   合同（config/layers/证明 config/payload 各位置非字符串＝结构化拒绝含
#   边与类型）；F5 已列解码错误族（截断 EOFError／deflate 破坏
#   zlib.error／头 FLG 破坏 BadGzipFile——逐一有 diff_ids＋层名＋gzip 定
#   位）；F6 后层不可读、早先层不签部分成功（两层自洽图第二层载荷非
#   tar＝docker_export 带层序＋完整层名命中，四派生各自 FAIL 不以先层
#   签发通过）。子进程跑器写临时目录、注入传输替身后原 CLI 链执行；不
#   替换图、解码或 verdict 函数；运行时不读取仓外过程目录。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import contextlib
import copy
import gzip
import hashlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.arch

_DERIVED = ("image_layers", "image_whiteouts", "image_text_content", "image_config")
_EXIT_LINE = re.compile(r"^EXIT (\d+)\n", re.DOTALL)


def _load(stem: str) -> ModuleType:
    """伴生夹具装载（明确同目录路径，兼容 --import-mode=importlib）。"""
    path = Path(__file__).resolve().parent / f"{stem}.py"
    spec = importlib.util.spec_from_file_location(stem, path)
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[stem] = module
    spec.loader.exec_module(module)
    return module


mf = _load("municipal_invariant_manifest_fixtures")
af = _load("municipal_invariant_archive_fixtures")

# 子进程跑器：注入 save/inspect 传输替身（复用工厂 fake_transport）后原 CLI
# 链执行 image 子命令；stdout 首行 EXIT <code>，其余为报告 JSON。运行器只
# 写测试 tmp_path，不写仓内。
_RUNNER = """import contextlib
import importlib
import importlib.util
import io
import shutil
import sys
from pathlib import Path

repo = Path(sys.argv[1]).resolve()
save_tar = Path(sys.argv[2])
image_hex = sys.argv[3]
manifest = Path(sys.argv[4])
sys.path.insert(0, str(repo / "scripts"))


def load(stem):
    directory = repo / "core/tests/arch"
    sys.path.insert(0, str(directory))
    spec = importlib.util.spec_from_file_location(stem, directory / f"{stem}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[stem] = module
    spec.loader.exec_module(module)
    return module


mf = load("municipal_invariant_manifest_fixtures")
af = load("municipal_invariant_archive_fixtures")
closure = importlib.import_module("check_municipal_closure")
image_module, save_stub, inspect_stub = af.fake_transport(save_tar, image_hex)
image_module._docker_save = save_stub
image_module._docker_image_id = inspect_stub


class Capture(io.StringIO):
    def reconfigure(self, **_kwargs):
        return None


buf = Capture()
with contextlib.redirect_stdout(buf):
    code = closure.main([
        "image", f"--image={af.IMAGE_REF}", "--require-no-mine-content",
        f"--release-manifest={manifest}",
    ])
sys.stdout.write(f"EXIT {code}\\n")
sys.stdout.write(buf.getvalue())
"""


def _stdlib_python() -> str:
    """基座解释器（venv 外系统 Python）。"""
    base = getattr(sys, "_base_executable", "")
    return base if base and Path(base).is_file() else sys.executable


def _positive_members(tmp_path: Path) -> list:
    """正形基座：受控清单＋正形 wheel＋context 字节→登记面布局层成员。"""
    document = mf.manifest_document()
    _wheel, wheel_bytes = mf.compliant_wheel(tmp_path, document)
    return af.layer_members(document, wheel_bytes, af.context_bytes(document))


def _run_image_subprocess(
    tmp_path: Path, save_tar: Path, image_hex: str
) -> tuple[int, dict | None, str]:
    """子进程隔离执行 image 子命令（B4：崩溃时保留完整 stderr 供断言消息）。"""
    runner = tmp_path / "image-subprocess-runner.py"
    runner.write_text(_RUNNER, encoding="utf-8")
    manifest = mf.write_manifest(tmp_path, mf.prepared_state(mf.manifest_document()))
    repo_root = Path(__file__).resolve().parents[3]
    proc = subprocess.run(
        [_stdlib_python(), "-I", str(runner), str(repo_root), str(save_tar),
         image_hex, str(manifest)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        check=False, timeout=300,
    )
    match = _EXIT_LINE.match(proc.stdout or "")
    if match is None:
        return proc.returncode if proc.returncode else 1, None, proc.stderr or ""
    report = json.loads(proc.stdout[match.end():])
    return int(match.group(1)), report, proc.stderr or ""


# ── ① 正形基座与三个单变量负例构造器 ─────────────────────────────


def _rewrite_member_payload(src: Path, dest: Path, name: str, payload: bytes) -> Path:
    """单成员字节替换重打包（其余物理头原样保留——单变量变异载体）。"""
    with tarfile.open(src, "r:*") as source, tarfile.open(dest, "w") as target:
        for member in source.getmembers():
            data = source.extractfile(member).read() if member.isfile() else None
            if member.name == name:
                replaced = copy.deepcopy(member)
                replaced.size = len(payload)
                data = payload
            else:
                replaced = member
            target.addfile(replaced, io.BytesIO(data) if data is not None else None)
    return dest


def _layer_tar_bytes(entries: list[tuple[str, bytes]]) -> bytes:
    """最小真实层 tar 字节（F6 后层不可读证人所需的「可读先层」）。"""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for name, data in entries:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _self_consistent_combined(
    tmp_path: Path, layer_payloads: list[tuple[bytes, bytes]],
) -> tuple[Path, str, tuple[str, ...]]:
    """负例专用自洽 combined 外图构造（与夹具工厂同口径，N 层推广）。

    layer_payloads＝逐层（解压字节, 压缩 blob）；config diff_ids＝解压字
    节实算、combined 布局含 BuildKit 证明、期望 Id＝嵌套 index 原字节哈
    希；不触碰锁定夹具的私有名。
    """
    layer_hexes = tuple(hashlib.sha256(blob).hexdigest() for _raw, blob in layer_payloads)
    config_data = json.dumps({
        "architecture": "amd64", "os": "linux", "config": {},
        "history": [
            {"created_by": "COPY dist /artifacts # buildkit"} for _blob in layer_payloads
        ],
        "rootfs": {"type": "layers", "diff_ids": [
            "sha256:" + hashlib.sha256(raw).hexdigest() for raw, _blob in layer_payloads
        ]},
    }).encode()
    config_hex = hashlib.sha256(config_data).hexdigest()
    primary_data = json.dumps({
        "schemaVersion": 2, "mediaType": af.MEDIA_IMAGE_MANIFEST,
        "config": {"mediaType": af.MEDIA_IMAGE_CONFIG, "size": len(config_data),
                   "digest": f"sha256:{config_hex}"},
        "layers": [{"mediaType": af.MEDIA_LAYER_GZIP, "size": len(blob),
                    "digest": f"sha256:{hexdigest}"}
                   for (raw, blob), hexdigest in zip(layer_payloads, layer_hexes, strict=True)],
    }).encode()
    primary_hex = hashlib.sha256(primary_data).hexdigest()
    empty_hex = "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"
    attestation_data = json.dumps({
        "schemaVersion": 2, "mediaType": af.MEDIA_IMAGE_MANIFEST,
        "artifactType": af.MEDIA_ATTESTATION,
        "config": {"mediaType": af.MEDIA_EMPTY_CONFIG, "size": 2,
                   "digest": f"sha256:{empty_hex}", "data": "e30="},
        "layers": [{"mediaType": af.MEDIA_ATTESTATION, "size": 2,
                    "digest": f"sha256:{empty_hex}"}],
        "subject": {"mediaType": af.MEDIA_IMAGE_MANIFEST, "size": len(primary_data),
                    "digest": f"sha256:{primary_hex}"},
    }).encode()
    attestation_hex = hashlib.sha256(attestation_data).hexdigest()
    nested_data = json.dumps({
        "schemaVersion": 2, "mediaType": af.MEDIA_IMAGE_INDEX,
        "manifests": [
            {"mediaType": af.MEDIA_IMAGE_MANIFEST, "size": len(primary_data),
             "digest": f"sha256:{primary_hex}",
             "platform": {"architecture": "amd64", "os": "linux"}},
            {"mediaType": af.MEDIA_IMAGE_MANIFEST, "size": len(attestation_data),
             "digest": f"sha256:{attestation_hex}",
             "annotations": {"vnd.docker.reference.type": "attestation-manifest",
                             "vnd.docker.reference.digest": f"sha256:{primary_hex}"}},
        ],
    }).encode()
    nested_hex = hashlib.sha256(nested_data).hexdigest()
    blobs = {
        "manifest.json": json.dumps([{
            "Config": f"blobs/sha256/{config_hex}",
            "RepoTags": [af.IMAGE_REF],
            "Layers": [f"blobs/sha256/{hexdigest}" for hexdigest in layer_hexes],
        }]).encode(),
        "index.json": json.dumps({
            "schemaVersion": 2, "mediaType": af.MEDIA_IMAGE_INDEX,
            "manifests": [{"mediaType": af.MEDIA_IMAGE_INDEX, "size": len(nested_data),
                           "digest": f"sha256:{nested_hex}"}],
        }).encode(),
        "oci-layout": json.dumps({"imageLayoutVersion": "1.0.0"}).encode(),
        f"blobs/sha256/{config_hex}": config_data,
        f"blobs/sha256/{primary_hex}": primary_data,
        f"blobs/sha256/{attestation_hex}": attestation_data,
        f"blobs/sha256/{nested_hex}": nested_data,
        f"blobs/sha256/{empty_hex}": b"{}",
    }
    for (_raw, blob), hexdigest in zip(layer_payloads, layer_hexes, strict=True):
        blobs[f"blobs/sha256/{hexdigest}"] = blob
    dest = tmp_path / "self-consistent-combined.tar"
    with tarfile.open(dest, "w") as outer:
        for name, data in blobs.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            outer.addfile(info, io.BytesIO(data))
    return dest, nested_hex, layer_hexes


def _case_media_unhashable(tmp_path: Path, members: list) -> tuple[Path, str, str | None]:
    """主 config.mediaType 改数组（完整外图自洽，仅媒体类型非字符串）。"""
    def _mutate(primary: dict) -> dict:
        primary["config"]["mediaType"] = []
        return primary

    save = af.save_image(tmp_path / "probe.tar", [af.file_layer(members)], primary_mutate=_mutate)
    return save.dest, save.image_manifest_hex, None


def _case_truncated_gzip(tmp_path: Path, members: list) -> tuple[Path, str, str | None]:
    """层 blob 截断 3 字节（声明摘要/尺寸随之失配，解码面同时破坏）。"""
    save = af.save_image(tmp_path / "plain.tar", [af.file_layer(members)])
    name = f"blobs/sha256/{save.layer_hexes[0]}"
    with tarfile.open(save.dest, "r:*") as archive:
        payload = bytes((archive.extractfile(name).read() or b"")[:-3])
    dest = _rewrite_member_payload(save.dest, tmp_path / "truncated.tar", name, payload)
    return dest, save.image_manifest_hex, save.layer_hexes[0]


def _case_invalid_inner_tar(tmp_path: Path, members: list) -> tuple[Path, str, str | None]:
    """自洽外图（combined）但压缩载荷 gzip 解开后非 tar；期望 Id 独立实算。"""
    del members
    bad_layer = gzip.compress(b"this is gzip data but not a tar archive")
    dest, nested_hex, layer_hexes = _self_consistent_combined(
        tmp_path, [(b"this is gzip data but not a tar archive", bad_layer)])
    return dest, nested_hex, layer_hexes[0]


# (负例构造器, docker_export 定位主因必需片段；构造器第三返回值＝原层名
#  （F5「diff_ids[i]＋原层名＋gzip」/F6「层名＋tar 原因」的逐字定位断言）)
NEGATIVE_CASES = (
    pytest.param(_case_media_unhashable, ("config", "mediaType"),
                 id="adv-image-config-media-unhashable"),
    pytest.param(_case_truncated_gzip, ("gzip", "diff_ids"),
                 id="adv-image-truncated-gzip"),
    pytest.param(_case_invalid_inner_tar, ("tar",),
                 id="adv-image-invalid-inner-tar"),
)


@pytest.mark.parametrize(("builder", "fragments"), NEGATIVE_CASES)
def test_image_decode_verdict_negative(
    tmp_path: Path, builder, fragments: tuple[str, ...]
) -> None:
    """B4 负例：必须有结构化 verdict——exit 1、docker_export 定位主因＋片段＋
    原层名、四派生逐项 fail 且顶层 not_run 逐名登记；无报告（崩溃）即断言
    失败并保留子进程完整 stderr。"""
    members = _positive_members(tmp_path)
    save_tar, image_hex, layer_hex = builder(tmp_path, members)
    code, report, stderr = _run_image_subprocess(tmp_path, save_tar, image_hex)
    assert report is not None, (
        f"B4 无结构化报告（子进程 returncode={code}）\nSTDERR:\n{stderr}")
    assert code == 1, (code, report)
    assert report["subcommand"] == "image", report
    assert report["status"] == "fail", report
    assert report["exit_code"] == 1, report
    checks = {c["name"]: c for c in report["checks"]}
    export = checks["docker_export"]
    assert export["status"] == "fail", export
    joined = "\n".join(export["hits"])
    assert all(fragment in joined for fragment in fragments), (fragments, export["hits"])
    assert re.search(r"blobs/sha256/[0-9a-f]{64}", joined), export["hits"]
    if layer_hex is not None:
        assert f"blobs/sha256/{layer_hex}" in joined, export["hits"]
    for name in _DERIVED:
        assert checks[name]["status"] == "fail", (name, checks[name])
        assert any(item.startswith(f"{name}:") for item in report["not_run"]), (
            name, report["not_run"])


# ── ② 一对一 pair-* 正例（同一合法基座，不施加变异）──────────────

PAIR_IDS = (
    "pair-adv-image-config-media-unhashable",
    "pair-adv-image-truncated-gzip",
    "pair-adv-image-invalid-inner-tar",
)


@pytest.mark.parametrize("_case", PAIR_IDS)
def test_image_decode_verdict_pair_positive(tmp_path: Path, _case: str) -> None:
    """pair-* 正例：完整 combined 外图＋正确字符串角色＋完整合法层＝exit 0。"""
    members = _positive_members(tmp_path)
    save = af.save_image(tmp_path / "good.tar", [af.file_layer(members)])
    code, report, stderr = _run_image_subprocess(tmp_path, save.dest, save.image_manifest_hex)
    assert report is not None, (
        f"正控无结构化报告（子进程 returncode={code}）\nSTDERR:\n{stderr}")
    assert (code, report["status"]) == (0, "pass"), (code, report, stderr)
    failed = {c["name"]: c for c in report["checks"] if c["status"] != "pass"}
    assert failed == {}, failed
    assert len(report["checks"]) == 8, [c["name"] for c in report["checks"]]
    assert report["not_run"] == [], report["not_run"]


# ── ③ §6 补充证人：F4 角色位置×JSON 类型小型参数化合同 ───────────

# (变异钩子名, 单行 mediaType 非字符串变异, 命中须含片段＝角色位置＋字段＋JSON 类型)
MEDIA_TYPE_CONTRACTS = (
    pytest.param("primary_mutate",
                 lambda p: {**p, "config": {**p["config"], "mediaType": []}},
                 ("config", "mediaType", "list"), id="media-type-list-at-config"),
    pytest.param("primary_mutate",
                 lambda p: {**p, "layers": [{**p["layers"][0], "mediaType": {}}, *p["layers"][1:]]},
                 ("layers[0]", "mediaType", "dict"), id="media-type-dict-at-layer"),
    pytest.param("attestation_mutate",
                 lambda a: {**a, "config": {**a["config"], "mediaType": []}},
                 ("config", "mediaType", "list"), id="media-type-list-at-attestation-config"),
    pytest.param("attestation_mutate",
                 lambda a: {**a, "layers": [{**a["layers"][0], "mediaType": []}]},
                 ("payload[0]", "mediaType", "list"), id="media-type-list-at-payload"),
)


@pytest.mark.parametrize(("hook", "mutate", "fragments"), MEDIA_TYPE_CONTRACTS)
def test_media_type_nonstring_contract(
    tmp_path: Path, hook: str, mutate, fragments: tuple[str, ...],
) -> None:
    """F4 合同证人：各角色位置的 mediaType 非字符串＝结构化拒绝（无异常逃逸），
    hit 报所在边、mediaType 字段与 JSON 类型。"""
    members = _positive_members(tmp_path)
    save = af.save_image(tmp_path / "probe.tar", [af.file_layer(members)], **{hook: mutate})
    code, report, stderr = _run_image_subprocess(tmp_path, save.dest, save.image_manifest_hex)
    assert report is not None, (
        f"F4 无结构化报告（子进程 returncode={code}）\nSTDERR:\n{stderr}")
    assert code == 1, (code, report)
    checks = {c["name"]: c for c in report["checks"]}
    export = checks["docker_export"]
    assert export["status"] == "fail", export
    joined = "\n".join(export["hits"])
    assert all(fragment in joined for fragment in fragments), (fragments, export["hits"])
    for name in _DERIVED:
        assert checks[name]["status"] == "fail", (name, checks[name])
        assert any(item.startswith(f"{name}:") for item in report["not_run"]), (
            name, report["not_run"])


# ── ④ §6 补充证人：F5 已列解码错误族 ─────────────────────────────


def _damaged_layer(tmp_path: Path, members: list, mode: str) -> tuple[Path, str, str]:
    """层 blob 单字节族破坏（同长度改字节＋截断三种形态——错误族逐一覆盖）。"""
    save = af.save_image(tmp_path / "plain.tar", [af.file_layer(members)])
    name = f"blobs/sha256/{save.layer_hexes[0]}"
    with tarfile.open(save.dest, "r:*") as archive:
        payload = bytearray(archive.extractfile(name).read())
    if mode == "truncate":        # EOFError（截断流提前结束）
        payload = payload[:-3]
    elif mode == "deflate":       # zlib.error（deflate 数据中段翻转）
        payload[20] ^= 0xFF
    else:                         # header：BadGzipFile（FLG 保留位非法）
        payload[2] = 7
    dest = _rewrite_member_payload(
        save.dest, tmp_path / f"damaged-{mode}.tar", name, bytes(payload))
    return dest, save.image_manifest_hex, save.layer_hexes[0]


@pytest.mark.parametrize(
    "mode", ["truncate", "deflate", "header"], ids=["eof-truncated", "zlib-corrupt", "badgzip-header"],
)
def test_gzip_decode_error_family(tmp_path: Path, mode: str) -> None:
    """F5 证人：解码错误族逐一有结构化 hit（diff_ids＋原层名＋gzip），不崩溃。"""
    members = _positive_members(tmp_path)
    save_tar, image_hex, layer_hex = _damaged_layer(tmp_path, members, mode)
    code, report, stderr = _run_image_subprocess(tmp_path, save_tar, image_hex)
    assert report is not None, (
        f"F5 无结构化报告（子进程 returncode={code}）\nSTDERR:\n{stderr}")
    assert code == 1, (code, report)
    checks = {c["name"]: c for c in report["checks"]}
    export = checks["docker_export"]
    assert export["status"] == "fail", export
    joined = "\n".join(export["hits"])
    assert "gzip" in joined and "diff_ids" in joined, export["hits"]
    assert f"blobs/sha256/{layer_hex}" in joined, export["hits"]


# ── ⑤ §6 补充证人：F6 后层不可读、早先层不签部分成功 ─────────────


def _case_second_layer_unreadable(tmp_path: Path, members: list) -> tuple[Path, str, str]:
    """两层自洽外图：第一层完整合法，第二层压缩载荷非 tar（层序定位证人）。"""
    del members
    good = _layer_tar_bytes([("artifacts/openapi/openapi.json", b"{}\n")])
    raw_bad = b"this is gzip data but not a tar archive"
    dest, nested_hex, layer_hexes = _self_consistent_combined(
        tmp_path, [(good, gzip.compress(good)), (raw_bad, gzip.compress(raw_bad))])
    return dest, nested_hex, layer_hexes[1]


def test_second_layer_unreadable_no_partial_success(tmp_path: Path) -> None:
    """F6 证人：引用图自洽但后层不可读＝docker_export 带层序＋完整层名命中，
    四派生各自 FAIL＋顶层 not_run 逐名（早先可读层不签发部分成功）。"""
    save_tar, image_hex, bad_layer_hex = _case_second_layer_unreadable(
        tmp_path, _positive_members(tmp_path))
    code, report, stderr = _run_image_subprocess(tmp_path, save_tar, image_hex)
    assert report is not None, (
        f"F6 无结构化报告（子进程 returncode={code}）\nSTDERR:\n{stderr}")
    assert code == 1, (code, report)
    assert report["status"] == "fail", report
    checks = {c["name"]: c for c in report["checks"]}
    export = checks["docker_export"]
    assert export["status"] == "fail", export
    joined = "\n".join(export["hits"])
    assert "层1" in joined and "tar" in joined, export["hits"]
    assert f"blobs/sha256/{bad_layer_hex}" in joined, export["hits"]
    for name in _DERIVED:
        assert checks[name]["status"] == "fail", (name, checks[name])
        assert any(item.startswith(f"{name}:") for item in report["not_run"]), (
            name, report["not_run"])
