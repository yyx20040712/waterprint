"""municipal 运行时根所有权与资源生命周期（lifespan 承载；W1 无业务操作）。

输入:  工厂重验后的 Settings（municipal_store_root/municipal_state_dir/
       data_dir——只消费 validated，不读环境、不重算 CWD/XDG）
输出:  MunicipalRuntime（open/close/lifespan 与组件属性）；StorageUnavailable
       （父链链接/非目录、与只读包重叠、锁或目录 fsync 不支持、假设清单
       缺失非法）；StoreIntegrityError（迁移/存储完整性隔离——设计 §3.1）；
       StoreFormatError（存储格式不容真源自 WP2-B4 W2 起移本件——迁移器
       与备份器共同异常面，公开登记面经 municipal_migration 再导出）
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
#   现场），再建 blobs/sha256、staging、tmp（新目录父链逐级 fsync）；存储
#   运行假设由 municipal_event_policy.load_storage_policy 从
#   validated.data_dir 下 assumptions/municipal-storage.toml 单次读取
#  （键集四向核对，缺件/缺键/多余键/非法值一律拒开，不取隐式宽松值——
#   WP2-B4 设计 §2.3；W3 起组件交接消费同一策略对象）。此时不创建状态
#   目录、不签发密钥（§2.2/§5.2——state_dir 仅记录；实际签发核验归 W2）。
# 【开根失败】锁取得后的任一步失败（假设/迁移/布局/组件）都就地释放根
#   锁再传播——不等 lifespan yield 之后的 finally（§3.2.3）。
# 【懒加载】blob/uow/migration/events/receipts/policy/access 经固定路径函
#   数级 import 进入（AGENTS 既定机制；避免 services 内环依赖——异常真
#   源在本件）。
# 【lifespan】open → 启动握手 → yield → 独立任务收敛停机 → close。启动或
#   服务期取消都进入同一收敛面；shield 循环等维护/订阅读线程/ACK 确定结果，
#   外层重复取消不得提前释放根，底层任务自身取消则直接传播不空转。
# ══════════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import fcntl
import os
import stat
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Final

from waterprint_server.settings import Settings

if TYPE_CHECKING:  # 组件槽类型（懒加载真源在 open 内固定路径 import——避免内环）
    from waterprint_server.services.municipal_access import ProjectAccess
    from waterprint_server.services.municipal_blob import BlobStore
    from waterprint_server.services.municipal_checkpoint import CheckpointService
    from waterprint_server.services.municipal_event_policy import StoragePolicy
    from waterprint_server.services.municipal_events import EventWriter
    from waterprint_server.services.municipal_outbox import OutboxPump
    from waterprint_server.services.municipal_receipts import ReceiptRepository
    from waterprint_server.services.municipal_subscriptions import SubscriptionHub
    from waterprint_server.services.municipal_uow import StoreConnections

__all__ = ["MunicipalRuntime", "StorageUnavailable", "StoreIntegrityError"]

_LOCK_NAME: Final[str] = "ownership.lock"
_LAYOUT_DIRS: Final[tuple[tuple[str, ...], ...]] = (("blobs", "sha256"), ("staging",), ("tmp",))


class StorageUnavailable(Exception):  # noqa: N818  # 503 域态非程序缺陷（ConditionalSaveRejected 先例）
    """存储不可用（根核验/锁/目录 fsync/假设清单失败——已声明 503 面）。"""


class StoreIntegrityError(Exception):
    """存储完整性隔离（损坏/身份不明/账本矛盾——拒读封新写，不自动修复）。"""


class StoreFormatError(Exception):
    """存储格式不容（非 SQLite/账本矛盾/未来版/降级/备份不合格——拒启拒升）。

    真源自 WP2-B4 W2 起移本件（迁移器与备份器共同异常面，两件互不
    import——设计 §2.2）；公开登记面经 municipal_migration 显式再导出。
    """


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
        self._policy: StoragePolicy | None = None
        self.blobs: BlobStore | None = None
        self.connections: StoreConnections | None = None
        self.events: EventWriter | None = None
        self.receipts: ReceiptRepository | None = None
        # W3（设计 §4.1/§4.2）：投递器与订阅器——open 装配、lifespan 在服务
        # 事件循环内启动唯一任务并完成启动握手；W6 检查点仅装配内部维护面，
        # close 前先排干维护，再等投递线程收敛并释放锁，不启动自动轮转。
        self.hub: SubscriptionHub | None = None
        self.pump: OutboxPump | None = None
        self.checkpoint: CheckpointService | None = None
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
    def policy(self) -> StoragePolicy | None:
        """存储运行策略（开根后可用——W5 起 #27 预检/发送边界经装配面消费）。"""
        return self._policy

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
    def _load_assumptions(self) -> StoragePolicy:
        """读受信运行数据路径下的存储运行假设（单源装载器；不取隐式宽松值）。"""
        from waterprint_server.services.municipal_event_policy import (  # noqa: PLC0415  # 固定路径懒加载（策略单源——§2.3）
            load_storage_policy,
        )

        return load_storage_policy(self._data_dir)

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
        try:
            policy = self._load_assumptions()  # 同一检查点 fail-closed（§2.3/§3.2.3）
            self._policy = policy  # W3 起组件交接消费同一策略对象（§2.3）
            migrate_store(self.store_root)  # 先就绪化（空根协议要求无半目录现场）
            for parts in _LAYOUT_DIRS:
                _mkdir_persisted(self.store_root.joinpath(*parts))
            self.blobs = BlobStore(self.store_root)
            self.connections = StoreConnections(
                self.store_root / "waterprint.db",
                admission_slots=policy.write_admission_slots,
                wait_seconds=policy.write_wait_seconds,
            )
            self.events = EventWriter()
            self.receipts = ReceiptRepository()
            self.connections.initialize_admission()  # 重开无活动持有者：未决标记即拒新写
            self.root_id = self._read_root_id(self.connections)
            from waterprint_server.services.municipal_access import (  # noqa: PLC0415  # W2 授权服务（生产解析器；open 装配——§4.1）
                DeploymentCredentials,
                ProjectAccess,
            )

            self.access = ProjectAccess(
                credentials=DeploymentCredentials(
                    api_token=self._api_token, principal_id=self.root_id
                )
            )
            self._assemble_delivery(policy)  # W3：投递器/订阅器交接（§4.1）
            self._opened = True
        except BaseException:  # 失败开根就地释放锁再原样传播（清理守卫，不吞错——§3.2.3）
            self._release_ownership_lock()
            raise

    def _assemble_delivery(self, policy: StoragePolicy) -> None:
        """W3/W6 运行组件装配（EventRepository→SubscriptionHub→OutboxPump→
        CheckpointService——同一策略对象；构造零副作用，不启动自动轮转）。"""
        from waterprint_server.services.municipal_checkpoint import (  # noqa: PLC0415  # W6 常驻维护面（不启动自动轮转）
            CheckpointService,
        )
        from waterprint_server.services.municipal_event_store import (  # noqa: PLC0415  # 固定路径懒加载（AGENTS 既定机制）
            EventRepository,
        )
        from waterprint_server.services.municipal_outbox import (  # noqa: PLC0415
            OutboxPump,
        )
        from waterprint_server.services.municipal_subscriptions import (  # noqa: PLC0415
            SubscriptionHub,
        )

        assert self.connections is not None and self.access is not None  # 装配序守卫
        repository = EventRepository(self.connections)
        self.hub = SubscriptionHub(
            access=self.access, connections=self.connections,
            repository=repository, policy=policy,
        )
        self.pump = OutboxPump(connections=self.connections, hub=self.hub, policy=policy)
        self.checkpoint = CheckpointService(self)  # 仅装配内部维护入口；无定时/自动轮转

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
        handle = os.open(
            self.store_root / _LOCK_NAME, os.O_RDWR | os.O_CREAT, stat.S_IRUSR | stat.S_IWUSR,
        )
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            os.close(handle)
            raise StorageUnavailable("运行根已被其他进程持有（flock 占用）") from exc
        except OSError as exc:
            os.close(handle)
            raise StorageUnavailable(f"advisory 锁不受支持——拒可写模式（{exc}）") from exc
        self._lock_fd = handle  # 持有 fd 到 close（锁随 fd 生命周期）

    def _release_ownership_lock(self) -> None:
        """释放根独占（close 与失败开根共用——失败不泄漏锁，§3.2.3）。"""
        if self._lock_fd is not None:
            fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
            os.close(self._lock_fd)
            self._lock_fd = None

    def close(self) -> None:
        """关根（释放锁；幂等；连接面由各 UoW 上下文自管，无长连句柄）。

        投递任务与订阅面由 lifespan 停机段先行收敛（_stop_delivery——等线
        程收敛后才走本出口释放根锁，§4.1.5）。
        """
        self._release_ownership_lock()
        self.blobs = self.connections = self.events = self.receipts = None
        self.hub = self.pump = None
        self.checkpoint = None
        self.root_id = None
        self.access = None
        self._opened = False

    # ── W3 投递生命周期（设计 §4.1.1/§4.1.5）──────────────────────
    async def _start_delivery(self) -> None:
        """事件循环内启动唯一投递任务并完成启动握手。"""
        if self.pump is None or self.hub is None:
            raise StorageUnavailable("投递组件未装配——拒提供服务（设计 §4.1）")
        await self.pump.start()

    async def _stop_delivery(self) -> None:
        """先停新维护并排干，再停订阅/投递；全部线程收敛后才释放根锁。"""
        try:
            if self.checkpoint is not None:
                await self.checkpoint.aclose()  # 禁新维护＋等待在途轮转确定结果
        finally:
            try:
                if self.hub is not None:
                    await self.hub.aclose()  # 停新订阅＋终止全部订阅（队列外信号）
            finally:
                if self.pump is not None:
                    await self.pump.aclose()

    async def _converge_delivery(self) -> None:
        """独立任务屏蔽外层重复取消；整个停机链确定后才传播取消/异常。"""
        task = asyncio.create_task(
            self._stop_delivery(), name="municipal-delivery-shutdown"
        )
        interrupted = False
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                if task.cancelled():
                    raise  # 底层收敛任务自身已取消：不得形成无进展等待循环
                interrupted = True  # 仅外层被取消；shield 保留底层任务继续收敛
        if task.cancelled():  # 进入本辅助前即已取消的边界同样直接传播
            await task
        if interrupted:
            failure = task.exception()  # 先取回异常，避免取消遮蔽停机故障
            if failure is not None:
                raise asyncio.CancelledError from failure
            raise asyncio.CancelledError
        task.result()  # 非取消路径保留原停机异常与结果

    @asynccontextmanager
    async def lifespan(self, app: object) -> AsyncIterator[None]:
        """FastAPI lifespan：开根→握手→服务；启动/服务取消均收敛后关根。"""
        _ = app
        self.open()
        try:
            try:
                await self._start_delivery()
                yield
            finally:
                await self._converge_delivery()
        finally:
            self.close()
