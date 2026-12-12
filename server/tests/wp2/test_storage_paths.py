"""municipal 路径配置拆件：四 paths nodeid（缺省/覆盖/拒绝/反射零 IO）。

输入:  净化隔离 CWD/HOME/XDG/WATERPRINT_* 的 tmp 根（同根惯例显式导入
       test_storage.py 私有上下文——不 import 其他 test_* 函数、不加 conftest、
       不重复收集）
输出:  断言结果——期望唯一登记处=docs/norms/municipal-storage.md SETTINGS 生
       效段（手排绝对 Path 与优先级/拒绝面/观察点；自 test_storage.py 按职责
       迁出，nodeid 与断言零变化——WP2-B3 W2 拆件）
"""

# ══════════════════════════════════════════════════════════════════
# 规格：norms SETTINGS 组（四 nodeid 均不充当业务锚——§5 表/§6.2）。行为判据
# 与红绿形态与迁出前逐字一致；拆件理由=原件 499 行贴预算顶（≤500），六个
# W2 业务锚 nodeid 必须留在 test_storage.py（§5 表 S 定位），配置组不是 S 锚。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path
from pathlib import Path as _Path

import pytest
from pydantic import ValidationError

sys.path.insert(0, str(_Path(__file__).resolve().parent))  # 同目录件自挂（L 通道先例）

from test_storage import _open_app, _settings

from waterprint_server.municipal import MunicipalAssemblyError, create_app
from waterprint_server.services.municipal_runtime import StorageUnavailable
from waterprint_server.settings import Settings


def _purge_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """norms SETTINGS 隔离面：CWD/XDG/WATERPRINT_* 归零（私 tmp）。"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    for name in ("MUNICIPAL_STORE_ROOT", "MUNICIPAL_STATE_DIR", "DATA_DIR"):
        monkeypatch.delenv(f"WATERPRINT_{name}", raising=False)


@pytest.mark.parametrize("xdg_mode", ["absolute", "unset", "empty", "relative"])
def test_municipal_paths_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, xdg_mode: str) -> None:
    """缺省：store=构造时 CWD 下 waterprint-data；state 走 XDG（空/未设/相对→HOME）。"""
    _purge_env(tmp_path, monkeypatch)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    xdg = tmp_path / "xdg"
    values = {"absolute": str(xdg), "unset": None, "empty": "", "relative": "relative/xdg"}
    value = values[xdg_mode]
    if value is None:
        monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    else:
        monkeypatch.setenv("XDG_STATE_HOME", value)
    settings = Settings(_env_file=None)
    assert settings.municipal_store_root == Path.cwd() / "waterprint-data"  # 构造时 CWD
    if xdg_mode == "absolute":
        assert settings.municipal_state_dir == xdg / "waterprint" / "municipal"
    else:
        assert settings.municipal_state_dir == home / ".local" / "state" / "waterprint" / "municipal"
    assert not (tmp_path / "waterprint-data").exists()  # 构造零磁盘副作用


def test_municipal_paths_overrides(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """覆盖优先级（显式>env>.env>缺省）；工厂重验绑定（切 CWD/env 后只认重验值）。"""
    _purge_env(tmp_path, monkeypatch)
    monkeypatch.setenv("WATERPRINT_MUNICIPAL_STORE_ROOT", str(tmp_path / "from-env"))
    monkeypatch.setenv("WATERPRINT_MUNICIPAL_STATE_DIR", str(tmp_path / "state-env"))
    (tmp_path / ".env").write_text(
        f"WATERPRINT_MUNICIPAL_STORE_ROOT={tmp_path / 'from-dotenv'}\n", encoding="utf-8"
    )
    state = tmp_path / "状 态 dir"
    explicit = Settings(municipal_store_root=str(tmp_path / "storeA"), municipal_state_dir=str(state))
    assert explicit.municipal_store_root == tmp_path / "storeA" and explicit.municipal_state_dir == state
    assert Settings(_env_file=None).municipal_store_root == tmp_path / "from-env"  # env 面
    monkeypatch.delenv("WATERPRINT_MUNICIPAL_STORE_ROOT")
    monkeypatch.delenv("WATERPRINT_MUNICIPAL_STATE_DIR")
    assert Settings().municipal_store_root == tmp_path / "from-dotenv"  # .env 面（>缺省）
    (tmp_path / ".env").unlink()
    relative = explicit.model_copy(update={"municipal_store_root": "rel-store"})  # 合法相对值
    moved = tmp_path / "moved"
    moved.mkdir()
    monkeypatch.chdir(moved)
    monkeypatch.setenv("WATERPRINT_MUNICIPAL_STORE_ROOT", str(tmp_path / "other-env"))
    with _open_app(relative) as runtime:
        assert runtime.store_root == moved / "rel-store"  # 只认重验值（丢弃返回值必红）
        assert (moved / "rel-store" / "waterprint.db").is_file()  # 实际 DB 在重验根
        assert runtime.state_dir == state
    monkeypatch.chdir(tmp_path)


def test_municipal_paths_reject_unsafe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """词法/模型/装配三层拒绝面（norms SETTINGS）；链接根在开根时拒且不写目标。"""
    _purge_env(tmp_path, monkeypatch)
    ok = str(tmp_path / "ok-root")
    for bad in ("", "   ", "a\0b", "a/../b", "..", ".", "/"):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, municipal_store_root=bad)
        with pytest.raises(ValidationError):
            Settings(_env_file=None, municipal_store_root=ok, municipal_state_dir=bad)
    with pytest.raises(ValidationError, match="绝对路径"):
        Settings(_env_file=None, municipal_store_root=ok, municipal_state_dir="rel/state")
    for state in (tmp_path / "base", tmp_path / "base" / "in"):
        with pytest.raises(ValidationError, match="彼此包含"):
            Settings(_env_file=None, municipal_store_root=tmp_path / "base", municipal_state_dir=state)
    legacy = _settings(tmp_path)
    for kwargs in (
        {"municipal_store_root": legacy.data_dir},  # 与 data_dir 重叠
        {"municipal_state_dir": legacy.projects_dir / "x"},  # 落入 projects_dir
        {"municipal_store_root": tmp_path, "municipal_state_dir": tmp_path.with_name(tmp_path.name + "-sib")},  # 含 exports_dir 之亲
    ):
        with pytest.raises(MunicipalAssemblyError, match="重叠"):
            create_app(_settings(tmp_path, **kwargs))
    forged = Settings.model_construct(municipal_store_root=Path("bad/../root"))
    with pytest.raises(MunicipalAssemblyError, match="重验"):
        create_app(forged)  # model_construct 绕构造仍在工厂被拒（零 bind/目录）
    settings = _settings(tmp_path, municipal_store_root=tmp_path / "link-root", municipal_state_dir=tmp_path / "st")
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "link-root").symlink_to(outside)
    with pytest.raises(StorageUnavailable, match="符号链接"), _open_app(settings):
        pass
    assert not any(outside.iterdir())  # 链接目标零写入
    (tmp_path / "link-root").unlink()
    (tmp_path / "link-root").write_text("plain", encoding="utf-8")
    with pytest.raises(StorageUnavailable, match="非目录"), _open_app(settings):
        pass


def test_municipal_paths_reflection_no_io(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """反射零磁盘副作用：mkdir/SQLite open/bind 观察点不被触发（主证）。"""
    _purge_env(tmp_path, monkeypatch)
    settings = _settings(tmp_path, municipal_store_root=tmp_path / "reflect-store", municipal_state_dir=tmp_path / "reflect-state")
    def _boom(where: str) -> None:
        raise AssertionError(f"反射期出现 {where}")

    monkeypatch.setattr(os, "mkdir", lambda *a, **k: _boom("os.mkdir"))
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: _boom("sqlite3.connect"))
    monkeypatch.setattr("socket.socket.bind", lambda self, address: _boom("socket.bind"))
    app = create_app(settings)
    app.openapi()
    assert not (tmp_path / "reflect-store").exists() and not (tmp_path / "reflect-state").exists()
