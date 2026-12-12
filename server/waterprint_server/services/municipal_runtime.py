"""municipal 运行时根所有权与资源生命周期（lifespan 承载；W1 无业务操作）。

输入:  工厂重验后的 Settings（municipal_store_root/municipal_state_dir/
       data_dir——只消费 validated，不读环境、不重算 CWD/XDG）
输出:  MunicipalRuntime（open/close/lifespan 与组件属性）；StorageUnavailable
       （父链链接/非目录、与只读包重叠、锁或目录 fsync 不支持、假设清单
       缺失非法）；StoreIntegrityError（迁移/存储完整性隔离——设计 §3.1）
"""

# ══════════════════════════════════════════════════════════════════
# 规格说明（WP2-B3 设计 §3.1——镜像测试 server/tests/wp2/test_storage.py）
# 【根核验】开根前核验运行根及其既有父链：逐分量 lstat 拒符号链接与非目
#   录分量；再按词法比较拒绝与 data/projects/exports 三基点（含只读数据
#   包）重叠——词法检查不代替实际使用前核验，两者都在 open() 内执行。
# 【所有权】advisory file lock（ownership.lock，flock 非阻塞独占）持有到
#   close()；第二个进程 open 同根=StorageUnavailable；锁/目录 fsync 不受
#   支持的部署拒绝可写模式（open 失败=不提供服务）。
# 【布局与迁移】核验通过后先 migrate_store 就绪化（空根协议要求无半目录
#   现场），再建 blobs/sha256、staging、tmp（新目录父链逐级 fsync）；假设
#   清单从 validated.data_dir 下 assumptions/municipal-storage.toml 读取
#   （缺件/缺键/多余键/非法值一律拒开，不取隐式宽松值）。此时不创建状态
#   目录、不签发密钥（§2.2/§5.2——state_dir 仅记录；实际签发核验归 W2）。
# 【懒加载】blob/uow/migration/events/receipts 经固定路径函数级 import 进
#   入（AGENTS 既定机制；避免 services 内环依赖——异常真源在本件）。
# 【lifespan】open → yield → close（异常/关机都关根释放锁）；仅真实启动
#   调用（工厂反射零磁盘副作用）。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import fcntl
import os
import stat
import tomllib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Final

from waterprint_server.settings import Settings

if TYPE_CHECKING:  # 组件槽类型（懒加载真源在 open 内固定路径 import——避免内环）
    from waterprint_server.services.municipal_access import ProjectAccess
    from waterprint_server.services.municipal_blob import BlobStore
    from waterprint_server.services.municipal_events import EventWriter
    from waterprint_server.services.municipal_receipts import ReceiptRepository
    from waterprint_server.services.municipal_uow import StoreConnections

__all__ = ["MunicipalRuntime", "StorageUnavailable", "StoreIntegrityError"]

_LOCK_NAME: Final[str] = "ownership.lock"
_LAYOUT_DIRS: Final[tuple[tuple[str, ...], ...]] = (("blobs", "sha256"), ("staging",), ("tmp",))
_ASSUMPTIONS_SUBDIR: Final[str] = "assumptions"
_ASSUMPTIONS_FILE: Final[str] = "municipal-storage.toml"
_KEY_SLOTS: Final[str] = "write_admission_slots"
_KEY_WAIT: Final[str] = "write_wait_seconds"
_ASSUMPTIONS_KEYS: Final[frozenset[str]] = frozenset({_KEY_SLOTS, _KEY_WAIT})
_ASSUMPTIONS_SCHEMA: Final[int] = 1  # 清单 schema 版本（代号；装载器只认现值）


class StorageUnavailable(Exception):  # noqa: N818  # 503 域态非程序缺陷（ConditionalSaveRejected 先例）
    """存储不可用（根核验/锁/目录 fsync/假设清单失败——已声明 503 面）。"""


class StoreIntegrityError(Exception):
    """存储完整性隔离（损坏/身份不明/账本矛盾——拒读封新写，不自动修复）。"""


class MunicipalRuntime:
    """运行时根所有权与组件生命周期（构造零磁盘副作用；open 才触盘）。"""

    def __init__(self, settings: Settings) -> None:
        self.store_root = settings.municipal_store_root
        self.state_dir = settings.municipal_state_dir  # 仅记录；签发核验归 W2 keyset
        self._data_dir = settings.data_dir
        self._api_token = settings.api_token  # 生产解析器凭据（常时比较；空=无主体）
        self._legacy_bases = self._absolutized(
            (settings.data_dir, settings.projects_dir, settings.exports_dir)
        )
        self._lock_fd: int | None = None
        self._opened = False
        self.blobs: BlobStore | None = None
        self.connections: StoreConnections | None = None
        self.events: EventWriter | None = None
        self.receipts: ReceiptRepository | None = None
        # W2（设计 §4.1/§5.2）：稳定主体 ID=存储根 root_id；open 装配生产解析
        # 器（api_token 常时比较，空=无主体）与 ACL 查询——测试侧可换受控解析
        # 器接同一权限服务；反射期零触达。
        self.root_id: str | None = None
        self.access: ProjectAccess | None = None

    @staticmethod
    def _absolutized(bases: tuple[Path, ...]) -> tuple[Path, ...]:
        """词法绝对化（相对值按构造时 CWD；不用 resolve() 跟随链接）。"""
        return tuple(base if base.is_absolute() else Path.cwd() / base for base in bases)

    @property
    def protection_bases(self) -> tuple[Path, ...]:
        """游标 state 签发面不得落入的受保护基点（存储根＋数据包/旧目录）。"""
        return (self.store_root, self._data_dir, *self._legacy_bases)

    @property
    def data_dir(self) -> Path:
        """受信只读数据包基点（W3 注册端口装载源＝data_dir/municipal/manifest.json）。"""
        return self._data_dir

    # ── 核验面 ────────────────────────────────────────────────────
    def _verify_root_chain(self, root: Path) -> None:
        """逐分量核验既有父链（拒符号链接/非目录分量；缺失分量待建面）。"""
        probe = Path(root.anchor)
        for part in root.parts[len(probe.parts):]:
            probe = probe / part
            try:
                info = os.lstat(probe)
            except FileNotFoundError:
                return  # 既有链已核完；其余分量在受控布局创建面新建
            if stat.S_ISLNK(info.st_mode):
                raise StorageUnavailable(f"运行根父链含符号链接分量：{probe}")
            if not stat.S_ISDIR(info.st_mode):
                raise StorageUnavailable(f"运行根父链含非目录分量：{probe}")

    def _reject_legacy_overlap(self) -> None:
        """两 municipal 基点与 data/projects/exports 重叠（相等或互含）即拒。"""
        for base in (self.store_root, self.state_dir):
            for legacy in self._legacy_bases:
                if base.is_relative_to(legacy) or legacy.is_relative_to(base):
                    raise StorageUnavailable(
                        f"municipal 基点与只读包/旧目录重叠：{base} ⊥ {legacy}（设计 §2.2）"
                    )

    # ── 假设清单 ──────────────────────────────────────────────────
    def _load_assumptions(self) -> tuple[int, float]:
        """读受信运行数据路径下的存储运行假设（无可用配置不取隐式宽松值）。"""
        path = self._data_dir / _ASSUMPTIONS_SUBDIR / _ASSUMPTIONS_FILE
        try:
            with path.open("rb") as handle:
                payload = tomllib.load(handle)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise StorageUnavailable(f"存储运行假设不可读/不可解析：{path}（{exc}）") from exc
        if payload.get("schema_version") != _ASSUMPTIONS_SCHEMA:
            raise StorageUnavailable(f"存储运行假设 schema_version 不符：{path}")
        entries = payload.get("assumption")
        values: dict[str, object] = {}
        if not isinstance(entries, list):
            raise StorageUnavailable(f"存储运行假设缺 assumption 表：{path}")
        for entry in entries:
            key = entry.get("key") if isinstance(entry, dict) else None
            if not isinstance(key, str) or key not in _ASSUMPTIONS_KEYS or key in values:
                raise StorageUnavailable(f"存储运行假设键非法/重复/多余：{path}")
            values[key] = entry.get("default")
        slots, wait = values.get(_KEY_SLOTS), values.get(_KEY_WAIT)
        if not isinstance(slots, int) or isinstance(slots, bool) or slots < 1:
            raise StorageUnavailable(f"write_admission_slots 非法（须正整数）：{path}")
        if not isinstance(wait, (int, float)) or isinstance(wait, bool) or wait < 1:
            raise StorageUnavailable(f"write_wait_seconds 非法（须 >=1 秒）：{path}")
        return slots, float(wait)

    # ── 开根面 ────────────────────────────────────────────────────
    def open(self) -> None:
        """就绪存储（核验→布局→锁→假设→迁移→组件）；失败不提供服务。"""
        if self._opened:
            return
        from waterprint_server.services.municipal_blob import (  # noqa: PLC0415  # 固定路径懒加载（AGENTS 既定机制；services 内环解依赖——异常真源在本件）
            BlobStore,
            _fsync_directory,
            _mkdir_persisted,
        )
        from waterprint_server.services.municipal_events import EventWriter  # noqa: PLC0415
        from waterprint_server.services.municipal_migration import migrate_store  # noqa: PLC0415
        from waterprint_server.services.municipal_receipts import ReceiptRepository  # noqa: PLC0415
        from waterprint_server.services.municipal_uow import StoreConnections  # noqa: PLC0415

        self._verify_root_chain(self.store_root)
        self._reject_legacy_overlap()
        _mkdir_persisted(self.store_root)  # 建根（父链逐级 fsync；已存在=零变化）
        _fsync_directory(self.store_root)  # 目录 fsync 能力探针（不支持=拒可写）
        self._acquire_ownership_lock()
        slots, wait = self._load_assumptions()
        migrate_store(self.store_root)  # 先就绪化（空根协议要求无半目录现场）
        for parts in _LAYOUT_DIRS:
            _mkdir_persisted(self.store_root.joinpath(*parts))
        self.blobs = BlobStore(self.store_root)
        self.connections = StoreConnections(
            self.store_root / "waterprint.db", admission_slots=slots, wait_seconds=wait
        )
        self.events = EventWriter()
        self.receipts = ReceiptRepository()
        self.root_id = self._read_root_id(self.connections)
        from waterprint_server.services.municipal_access import (  # noqa: PLC0415  # W2 授权服务（生产解析器；open 装配——§4.1）
            DeploymentCredentials,
            ProjectAccess,
        )

        self.access = ProjectAccess(
            credentials=DeploymentCredentials(api_token=self._api_token, principal_id=self.root_id)
        )
        self._opened = True

    def _read_root_id(self, connections: StoreConnections) -> str:
        """读已发布库的稳定根 ID（主体 ID/游标隔离键——§4.1/§5.2）。"""
        connection = connections.connect_read()
        try:
            connection.execute("BEGIN")
            row = connection.execute("SELECT root_id FROM store_meta").fetchone()
            connection.execute("ROLLBACK")
        finally:
            connection.close()
        if row is None or not str(row[0]):
            raise StoreIntegrityError("store_meta 根身份缺失——存储根异常（设计 §3.2）")
        return str(row[0])

    def _acquire_ownership_lock(self) -> None:
        """根独占（advisory flock 到关机；不支持锁的部署拒可写模式）。"""
        handle = os.open(self.store_root / _LOCK_NAME, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            os.close(handle)
            raise StorageUnavailable("运行根已被其他进程持有（flock 占用）") from exc
        except OSError as exc:
            os.close(handle)
            raise StorageUnavailable(f"advisory 锁不受支持——拒可写模式（{exc}）") from exc
        self._lock_fd = handle  # 持有 fd 到 close（锁随 fd 生命周期）

    def close(self) -> None:
        """关根（释放锁；幂等；连接面由各 UoW 上下文自管，无长连句柄）。"""
        if self._lock_fd is not None:
            fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
            os.close(self._lock_fd)
            self._lock_fd = None
        self.blobs = self.connections = self.events = self.receipts = None
        self.root_id = None
        self.access = None
        self._opened = False

    @asynccontextmanager
    async def lifespan(self, app: object) -> AsyncIterator[None]:
        """FastAPI lifespan（仅真实启动）：开根→服务→关根（异常不投递）。"""
        _ = app
        self.open()
        try:
            yield
        finally:
            self.close()
