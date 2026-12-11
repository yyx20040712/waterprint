"""municipal 正式启动屏障与回环 HTTP 镜像测试（municipal B2 W4）。

输入:  server/waterprint_server/municipal（python -m 真实模块入口 main()）、
       api-contracts/openapi.json 与 municipal-implemented.toml（D−I 负例选
       样）、净化独立子进程（WATERPRINT_* 清空、无 .env 临时 CWD、就绪等待
       限本进程）与测试侧 socket.bind 观测（系统调用前截停）
输出:  断言结果——配置/清单拒绝先于 bind 且脱敏（双流无标记）、公开工厂
       拒绝 model_construct/model_copy 非法对象、合法配置 bind 恰等于重验
       host/port、回环真 HTTP 的 D−I 404 矩阵与旧面隔离
"""

# ══════════════════════════════════════════════════════════════════
# 规格：docs/norms/municipal-assembly.md START 摘录（期望唯一登记处）＋ B2
# 设计 §5（启动门语义与真 HTTP 矩阵）、§6.2（本件五 nodeid 红绿判据）。
# 夹具仅本件私有（设计 §6.1：不建 conftest/helper 新件）；bind 观测＝测试
# 树代码注入子进程（runpy 执行真实模块入口），不向产品码插 failpoint；
# 端口＝回环先取空闲再传入，确证端口竞争限次换端口；超时/中断必回收。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import tomllib
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from waterprint_server.municipal import MunicipalAssemblyError, create_app
from waterprint_server.settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[3]
SERVER_ROOT = REPO_ROOT / "server"
_CONTRACT_PATH = REPO_ROOT / "api-contracts" / "openapi.json"
_INVENTORY_PATH = REPO_ROOT / "api-contracts" / "municipal-implemented.toml"
# 手排标记（norms START）：合法标记/恰下限/短标记三态 token 与绑定样例。
MARKER_TOKEN = "probe-token-0123456789abcdef"  # 28 字符（合法且可辨识标记）
MIN_TOKEN = "probe-token-16ch"  # 恰 16 字符（达到 API_TOKEN_MIN_LENGTH 下限）
SHORT_TOKEN = "short-probe"  # 11 字符（短非空标记，<16）
_LOOPBACK_HOST = "127.0.0.1"
_OFF_LOOPBACK_HOST = "192.0.2.1"  # TEST-NET-1（非回环样例，不对外可达）
_WILDCARD_HOST = "0.0.0.0"  # 通配绑定（非回环）
_LOOPBACK_HOSTS = ("127.0.0.1", "::1", "localhost")  # settings 回环集合（norms START）
_OLD_SURFACES = ("/api/meta", "/api/runtime", "/docs", "/openapi.json")
# OpenAPI Path Item 的 HTTP 方法键全集（非方法键 summary/parameters/$ref 等跳过）。
_HTTP_METHOD_KEYS = frozenset(
    {"delete", "get", "head", "options", "patch", "post", "put", "trace"}
)
_SAMPLE_PARAM = "probe-sample"
_READY_TIMEOUT_S = 30.0
_SUBPROCESS_TIMEOUT_S = 60.0
_PORT_ATTEMPTS = 3
_SENTINEL = "BIND-OBSERVE:"
_SENTINEL_PLACEHOLDER = "@SENTINEL@"

# 测试侧 bind 观测（系统调用前截停）：子进程内先替换 socket.socket.bind，
# 记录请求地址后抛观测异常——任何 bind 尝试都不会抵达真实系统调用。
_OBSERVE_RUNNER = '''\
# 测试树观测代码（非产品 failpoint）：记录 bind 请求地址并在系统调用前截停。
# 仅归类 SystemExit（启动拒绝路径）；其余异常经 finally 哨兵兜底后以解释器
# 非零退出传播（traceback 入 stderr，不吞诊断）。
import json
import runpy
import socket
import sys

records = []


class _Intercepted(Exception):
    pass


def _observed(self, address):
    records.append([str(address[0]), int(address[1])])
    raise _Intercepted("bind observed before syscall")


socket.socket.bind = _observed
code = 0
try:
    runpy.run_module("waterprint_server.municipal", run_name="__main__")
except SystemExit as exc:
    code = exc.code if isinstance(exc.code, int) else 1
finally:
    print("@SENTINEL@" + json.dumps({"binds": records, "code": code}))
sys.exit(code)
'''


class _EntryDiedError(Exception):
    """入口进程早退（携带捕获输出——端口竞争识别与失败诊断用）。"""

    def __init__(self, returncode: int, out: str, err: str) -> None:
        super().__init__(f"入口早退 rc={returncode}")
        self.returncode = returncode
        self.out = out
        self.err = err


def _clean_env(**overrides: str) -> dict[str, str]:
    """净化子进程环境：剥 WATERPRINT_*，PYTHONPATH 钉 server 源码树。"""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("WATERPRINT_") and key != "PYTHONPATH"
    }
    env["PYTHONPATH"] = str(SERVER_ROOT)
    env.update(overrides)
    return env


def _free_loopback_port() -> int:
    """回环先取空闲端口（Settings 不接受端口 0——设计 §5 纪律）。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((_LOOPBACK_HOST, 0))
        return int(sock.getsockname()[1])


def _observe_runner(tmp_path: Path) -> Path:
    """观测 runner 落临时目录（测试树代码，绝不写产品路径）。"""
    path = tmp_path / "bind_observe_runner.py"
    path.write_text(_OBSERVE_RUNNER.replace(_SENTINEL_PLACEHOLDER, _SENTINEL), encoding="utf-8")
    return path


def _parse_sentinel(stdout: str) -> list[list[object]]:
    """提取观测哨兵（恰一行）；缺失/重复＝观测面损坏即失败。"""
    lines = [line for line in stdout.splitlines() if line.startswith(_SENTINEL)]
    assert len(lines) == 1, f"bind 观测哨兵异常：{stdout!r}"
    payload = json.loads(lines[0][len(_SENTINEL):])
    binds = payload["binds"]
    assert isinstance(binds, list)
    return binds


def _sentinel_only_stdout(stdout: str) -> bool:
    """stdout 除观测哨兵行外无其他内容（拒绝路径不写 stdout）。"""
    return not any(
        line.strip()
        for line in stdout.splitlines()
        if not line.startswith(_SENTINEL)
    )


def _run_entry_observed(
    overrides: dict[str, str], tmp_path: Path
) -> tuple[int, str, str, list[list[object]]]:
    """净化子进程经 runpy 真实模块入口启动；返回 (rc, stdout, stderr, binds)。"""
    runner = _observe_runner(tmp_path)
    completed = subprocess.run(
        [sys.executable, str(runner)],
        cwd=tmp_path,
        env=_clean_env(**overrides),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=_SUBPROCESS_TIMEOUT_S,
        check=False,
    )
    return (
        completed.returncode,
        completed.stdout,
        completed.stderr,
        _parse_sentinel(completed.stdout),
    )


def _start_entry(overrides: dict[str, str], tmp_path: Path) -> subprocess.Popen[str]:
    """回环冷启动真实 python -m 入口（无观测补丁——真监听）。"""
    return subprocess.Popen(
        [sys.executable, "-m", "waterprint_server.municipal"],
        cwd=tmp_path,
        env=_clean_env(**overrides),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _wait_ready(proc: subprocess.Popen[str], port: int) -> None:
    """就绪等待限本进程：连上或进程早亡（带输出诊断）即返回/抛早退。"""
    deadline = time.monotonic() + _READY_TIMEOUT_S
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            out, err = proc.communicate(timeout=10)
            raise _EntryDiedError(proc.returncode, out, err)
        try:
            with socket.create_connection((_LOOPBACK_HOST, port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.2)
    pytest.fail(f"入口进程 {proc.pid} 就绪超时（{_READY_TIMEOUT_S}s）")


def _start_loopback_entry(
    overrides: dict[str, str], tmp_path: Path
) -> tuple[subprocess.Popen[str], int]:
    """启动回环入口；确证端口竞争限次换端口（不吞其他启动失败）。"""
    for _ in range(_PORT_ATTEMPTS):
        port = _free_loopback_port()
        proc = _start_entry({**overrides, "WATERPRINT_PORT": str(port)}, tmp_path)
        try:
            _wait_ready(proc, port)
        except _EntryDiedError as died:
            if "address already in use" in died.err.lower():
                continue
            pytest.fail(f"入口进程早退 rc={died.returncode}\nstdout={died.out}\nstderr={died.err}")
        return proc, port
    pytest.fail(f"连续 {_PORT_ATTEMPTS} 次端口竞争——复核端口供给")


def _reclaim(proc: subprocess.Popen[str]) -> tuple[str, str]:
    """超时/中断必回收：terminate→wait，滞留转 kill；返回捕获输出。"""
    proc.terminate()
    try:
        out, err = proc.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate(timeout=10)
    return out, err


@contextlib.contextmanager
def _running_loopback_entry(
    overrides: dict[str, str], tmp_path: Path
) -> Iterator[tuple[int, subprocess.Popen[str]]]:
    proc, port = _start_loopback_entry(overrides, tmp_path)
    try:
        yield port, proc
    finally:
        _reclaim(proc)


def _stored_contract() -> dict[str, object]:
    return json.loads(_CONTRACT_PATH.read_text(encoding="utf-8"))


def _implemented_ids() -> set[str]:
    data = tomllib.loads(_INVENTORY_PATH.read_text(encoding="utf-8"))
    implemented = data["implemented"]
    assert isinstance(implemented, dict)
    return set(implemented)


def _v2_operation_total() -> int:
    """v2 段操作总数（全方法键；D−I 覆盖恒等式的独立核）。"""
    document = _stored_contract()
    return sum(
        1
        for path, item in document["paths"].items()
        if path.startswith("/api/v2/")
        for method, operation in item.items()
        if method in _HTTP_METHOD_KEYS and isinstance(operation, dict)
    )


def _unimplemented_samples() -> tuple[tuple[str, str, str], ...]:
    """D−I 负例全集（全部 HTTP 方法逐一：正确方法＋样本路径——norms START）。"""
    document = _stored_contract()
    implemented = _implemented_ids()
    samples: list[tuple[str, str, str]] = []
    for path, item in sorted(document["paths"].items()):
        if not path.startswith("/api/v2/"):
            continue
        for method, operation in item.items():
            if (
                method in _HTTP_METHOD_KEYS
                and isinstance(operation, dict)
                and operation.get("operationId") not in implemented
            ):
                samples.append((method.upper(), path, str(operation.get("operationId"))))
    return tuple(samples)


def _mounted_other_methods(path: str, sampled_method: str) -> set[str]:
    """已实现（D[I]）在该路径上除样本方法外的其他方法——存在即只接受 405＋Allow。"""
    document = _stored_contract()
    implemented = _implemented_ids()
    mounted: set[str] = set()
    for stored_path, item in document["paths"].items():
        if stored_path != path:
            continue
        for method, operation in item.items():
            if isinstance(operation, dict) and operation.get("operationId") in implemented:
                mounted.add(method.upper())
    return mounted - {sampled_method.upper()}


def _sample_path(path_template: str) -> str:
    return re.sub(r"\{[^}]+\}", _SAMPLE_PARAM, path_template)


def _request_unimplemented_matrix(port: int, headers: dict[str, str]) -> None:
    """D−I 负例矩阵（全部方法逐一真 HTTP）：未挂 404（非 501/成功）；仅存在其他方法时 405＋Allow。"""
    samples = _unimplemented_samples()
    assert samples, "D−I 负例样本为空（契约面变化——复核本件选样）"
    assert len(samples) == _v2_operation_total() - len(_implemented_ids()), (
        "D−I 负例覆盖不全（选样器漏方法/路径——复核本件选样）"
    )
    with httpx.Client(
        trust_env=False, headers=headers, timeout=5.0, follow_redirects=False
    ) as client:
        for method, path_template, operation_id in samples:
            url = f"http://{_LOOPBACK_HOST}:{port}{_sample_path(path_template)}"
            response = client.request(method, url)
            others = _mounted_other_methods(path_template, method)
            if others:
                assert response.status_code == 405, (operation_id, response.status_code)
                assert "allow" in {key.lower() for key in response.headers}, operation_id
            else:
                assert response.status_code == 404, (
                    operation_id,
                    response.status_code,
                    response.text[:200],
                )


def _assert_old_surfaces_isolated(port: int, headers: dict[str, str]) -> None:
    """旧面隔离：/api/meta、/api/runtime、/docs、/openapi.json 不回旧内容。"""
    with httpx.Client(
        trust_env=False, headers=headers, timeout=5.0, follow_redirects=False
    ) as client:
        for surface in _OLD_SURFACES:
            response = client.get(f"http://{_LOOPBACK_HOST}:{port}{surface}")
            assert response.status_code == 404, (surface, response.status_code)
            assert "api_version" not in response.text and "data_version" not in response.text


def test_cli_rejects_off_loopback_without_token(tmp_path: Path) -> None:
    """非回环（含通配绑定）＋空 token → 非零退出、明确为配置拒绝、零 bind。"""
    for host in (_WILDCARD_HOST, _OFF_LOOPBACK_HOST):
        returncode, out, err, binds = _run_entry_observed(
            {"WATERPRINT_HOST": host, "WATERPRINT_PORT": str(_free_loopback_port())},
            tmp_path,
        )
        assert returncode != 0, (host, out, err)
        assert binds == [], f"{host} 空 token 出现 bind 观测：{binds}"
        assert "启动拒绝" in err and "配置非法" in err  # 明确为配置错误（非地址错误）
        assert _sentinel_only_stdout(out), (host, out)  # stdout 除哨兵外无内容
    # 早退路径探针（m2）：配置拒绝进程早退时 _wait_ready 抛 _EntryDiedError 携带诊断。
    proc = _start_entry({"WATERPRINT_HOST": _OFF_LOOPBACK_HOST}, tmp_path)
    with pytest.raises(_EntryDiedError) as died:
        _wait_ready(proc, _free_loopback_port())
    assert died.value.returncode != 0 and "配置非法" in died.value.err


def test_cli_rejects_short_token_without_disclosure(tmp_path: Path) -> None:
    """短非空 token 两类绑定均拒；stdout 与 stderr 各自不含标记；未监听。"""
    for host in (_LOOPBACK_HOST, _OFF_LOOPBACK_HOST):
        returncode, out, err, binds = _run_entry_observed(
            {
                "WATERPRINT_HOST": host,
                "WATERPRINT_PORT": str(_free_loopback_port()),
                "WATERPRINT_API_TOKEN": SHORT_TOKEN,
            },
            tmp_path,
        )
        assert returncode != 0, (host, out, err)
        assert binds == [], (host, binds)
        assert "配置非法" in err  # 长度校验拒绝（非地址错误顶替）
        assert SHORT_TOKEN not in out, (host, out)
        assert SHORT_TOKEN not in err, (host, err)


def test_cli_binds_only_validated_host_and_port(tmp_path: Path) -> None:
    """bind 同源：合法配置 bind 恰等于重验 host/port（观测在系统调用前截停）；
    公开工厂对 model_construct/model_copy 非法对象均字段重验拒绝、零 bind。"""
    # 三个合法回环名＋空 token、回环＋达下限 token 均通过同一配置闸（norms START）。
    for host in _LOOPBACK_HOSTS:
        Settings(host=host, api_token="")
    Settings(host=_LOOPBACK_HOST, api_token=MIN_TOKEN)
    # 工厂边界重验：model_construct 与 model_copy(update=…) 两形态非法组合均拒。
    for bad in (
        Settings.model_construct(host=_OFF_LOOPBACK_HOST, api_token=""),
        Settings(host=_LOOPBACK_HOST, api_token="").model_copy(
            update={"host": _OFF_LOOPBACK_HOST, "api_token": ""}
        ),
    ):
        with pytest.raises(MunicipalAssemblyError) as excinfo:
            create_app(bad)
        assert "边界重验" in str(excinfo.value)
        assert _OFF_LOOPBACK_HOST not in str(excinfo.value)  # 不回显输入值
    # 回环＋空 token 越过配置闸 → bind 观测＝重验 host/port 恰一次。
    port = _free_loopback_port()
    _, out, err, binds = _run_entry_observed(
        {"WATERPRINT_HOST": _LOOPBACK_HOST, "WATERPRINT_PORT": str(port)}, tmp_path
    )
    assert binds == [[_LOOPBACK_HOST, port]], (binds, out, err)
    # 非回环＋达下限 token 越过同一配置闸 → bind 观测＝原 host/port（未对外开端口）。
    off_port = _free_loopback_port()
    _, out, err, binds = _run_entry_observed(
        {
            "WATERPRINT_HOST": _OFF_LOOPBACK_HOST,
            "WATERPRINT_PORT": str(off_port),
            "WATERPRINT_API_TOKEN": MIN_TOKEN,
        },
        tmp_path,
    )
    assert binds == [[_OFF_LOOPBACK_HOST, off_port]], (binds, out, err)
    assert MIN_TOKEN not in out + err  # 达下限 token 同样不回显


def _doctored_layout(tmp_path: Path) -> Path:
    """坏清单实验布局：复制真实包与契约目录（仅 doctor 运行清单文件）。

    层级须镜像真实仓库（<root>/server/waterprint_server——municipal.py 以
    自身解析位置 parents[2] 定位 <root>/api-contracts，设计 §4.1）。
    """
    root = tmp_path / "layout"
    shutil.copytree(
        SERVER_ROOT / "waterprint_server",
        root / "server" / "waterprint_server",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    (root / "api-contracts").mkdir()
    shutil.copy2(_CONTRACT_PATH, root / "api-contracts" / "openapi.json")
    return root


def test_invalid_runtime_inventory_never_opens_listener(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """合法标记 token＋坏运行清单三例：非零退出、零 bind、双流无标记；末段以同批坏清单进程内直接驱动 create_app 覆盖装配拒绝分支。"""
    root = _doctored_layout(tmp_path)
    anchor = (
        "server/tests/wp2/test_municipal_entry.py"
        "::test_invalid_runtime_inventory_never_opens_listener"
    )
    cases: tuple[tuple[str, str | None, str], ...] = (
        ("missing-inventory", None, "运行清单不可读"),
        ("bad-version", "schema_version = 2\n\n[implemented]\n", "schema_version 未知"),
        (
            "id-without-provider",
            "schema_version = 1\n\n[implemented]\ngetApiMeta = \"" + anchor + "\"\n",
            "提供方与清单双向不等",
        ),
    )
    for name, content, reason in cases:
        case_dir = tmp_path / name
        shutil.copytree(root, case_dir)
        if content is not None:  # None＝缺件（不写清单文件）
            (case_dir / "api-contracts" / "municipal-implemented.toml").write_text(
                content, encoding="utf-8"
            )
        returncode, out, err, binds = _run_entry_observed(
            {
                "WATERPRINT_HOST": _LOOPBACK_HOST,
                "WATERPRINT_PORT": str(_free_loopback_port()),
                "WATERPRINT_API_TOKEN": MARKER_TOKEN,
                "PYTHONPATH": str(case_dir / "server"),
            },
            case_dir,
        )
        assert returncode != 0, (name, out, err)
        assert binds == [], (name, binds)  # 零 bind（清单错误不得抵达监听）
        assert reason in err, (name, err)  # 清单/装配原因（非 token 校验失败）
        assert "配置非法" not in err, (name, err)
        assert MARKER_TOKEN not in out, (name, out)  # stdout 亦无标记
        assert MARKER_TOKEN not in err, (name, err)  # stderr 无标记
    # 进程内面：bad-version 与 id-without-provider 两例直接驱动 create_app。
    probe = tmp_path / "probe-implemented.toml"
    for _, content, reason in cases[1:]:
        probe.write_text(content, encoding="utf-8")
        with monkeypatch.context() as scoped:
            scoped.setattr("waterprint_server.municipal._INVENTORY_PATH", probe)
            with pytest.raises(MunicipalAssemblyError, match=reason):
                create_app(Settings(host=_LOOPBACK_HOST, api_token=""))


def test_loopback_http_observes_unimplemented_surface(tmp_path: Path) -> None:
    """回环＋空 token 与回环＋合法 token 冷启动真 HTTP：D−I 负例 404、旧面隔离。"""
    cases = (
        ("empty-token", {"WATERPRINT_HOST": _LOOPBACK_HOST}, {}),
        (
            "legal-token",
            {"WATERPRINT_HOST": _LOOPBACK_HOST, "WATERPRINT_API_TOKEN": MARKER_TOKEN},
            {"Authorization": f"Bearer {MARKER_TOKEN}"},
        ),
    )
    for _label, overrides, headers in cases:
        with _running_loopback_entry(overrides, tmp_path) as (port, proc):
            assert proc.poll() is None  # 服务进程存活（真监听而非退出替身）
            _request_unimplemented_matrix(port, headers)
            _assert_old_surfaces_isolated(port, headers)
        assert proc.poll() is not None  # 进程可回收（上下文出口已 terminate）
