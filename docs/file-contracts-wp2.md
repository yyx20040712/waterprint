# WP2 源码与清册分册（file-contracts 职责分册·wp2 角色）

> 主表「职责分册」索引成员：承载 WP2 产品源码职责行（SOURCE 块）与非
> Python 清册行（INVENTORY 块）。生成块由 scripts/gen_contract_lines.py
> --sync-wp2 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；记录
> 真源=该 TOML（本册不镜写 WP1 通道）。职责表口径与分册索引见主表
> docs/file-contracts.md §8；已登记未创建文件由 check_structure.py 逐项
> [PENDING]，WP2 默认严格口径（--allow-wp2-pending 仅登记过渡）。

<!-- WP2-FILE-CONTRACTS:SOURCE:BEGIN（生成物——gen_contract_lines.py --sync-wp2 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；工序=先登记后建源码） -->
WP2 产品源码预登记行（生成物——gen_contract_lines.py 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；工序=先登记后建源码；已登记未创建文件由 scripts/check_structure.py 逐项 [PENDING]，默认严格口径）：

| 路径 | 类别 | 层 | 唯一职责 | 来源契约 | 计划导出名 |
|------|------|----|----------|----------|------------|
| `server/waterprint_server/municipal.py` | py | L5.main | municipal 隔离生产装配工厂：Settings 边界重验、按清单序完整挂载提供方与正式启动入口（D/I/C/A 解析与核对拆 municipal_assembly） | B2 设计 §4.1 | MunicipalAssemblyError、create_app |
| `server/waterprint_server/municipal_assembly.py` | py | L5.assembly | municipal 装配核对拆件：D/I/C/A 的解析、双向校验与装配阻断异常（接受显式文件路径与提供方入参） | WP2-B3 设计 §2.2（ADR-029/041） | MunicipalAssemblyError、contract_index、inventory_ids、provider_index、verify_mounts |
<!-- WP2-FILE-CONTRACTS:SOURCE:END -->

<!-- WP2-FILE-CONTRACTS:INVENTORY:BEGIN（生成物——gen_contract_lines.py --sync-wp2 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；工序=先登记后建源码） -->
WP2 清册登记行（生成物——gen_contract_lines.py 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；类别 test/doc/config/data 等禁填 exports，不冒充 Python 导出面）：

| 路径 | 类别 | 层 | 唯一职责 | 来源契约 |
|------|------|----|----------|----------|
| `api-contracts/municipal-implemented.toml` | config | CONTRACT | municipal 运行清单：获准上线 v2 operationId 与 S 证据定位索引（装配前读一次的显式 TOML 表） | B2 设计 §4.1 |
| `core/tests/arch/test_wp2_file_contracts.py` | test | ARCH | WP2 登记/分册闭合 ARCH 镜像测试（登记渲染零漂、分册索引、注册器拒绝集、类别门） | B2 设计 §3.6/§6.2 REG |
| `core/tests/arch/wp2_registry_samples.py` | test | ARCH | WP2 登记 ARCH 控制样本、期望读取与隔离副本夹具件（B2 手排历史样本、norms 生效行读取、登记/准入/注记探针控制样本、sync 与结构隔离副本直跑夹具；不收集 nodeid、不以工具结果作期望） | WP2-B3 设计 §6（ADR-029/041） |
| `core/tests/server_contracts/test_wp2_media_reflection.py` | test | L | municipal H5 媒体反射常驻对照（SSE 两条与 binary 两条的入库 200.content 正反对照） | B2 设计 §6.2 MEDIA/附录 A |
| `core/tests/server_contracts/test_wp2_route_parity.py` | test | L | municipal 真实入口路由 parity 比较基座（L1/L2/L3 与非空证人，期望独立读入库契约与运行清单） | B2 设计 §4.3/§6.2 PAR |
| `core/tests/server_contracts/wp2_parity_support.py` | test | L | municipal 路由 parity 通用支撑件（路由枚举、原字段与 L1/L2/L3 断言，复用 wp2_openapi_compare；不收集 nodeid） | WP2-B3 设计 §6（ADR-029/041） |
| `docs/adr/ADR-043-municipal-registry-port.md` | doc | ADR | municipal 注册适配裁决记录：registry_port 四条精确装配边、备选路线与限制（Accepted；ignore_imports 归 W3） | WP2-B3 设计 §2.2（ADR-029/041） |
| `docs/municipal-storage.md` | doc | DOCS | municipal 新格式存储架构承接文档（存储/启动/隔离操作口径与已验证边界，承接 architecture 正文细节） | WP2-B3 设计 §2–5（ADR-029/041） |
| `docs/norms/municipal-storage.md` | doc | NORMS | municipal 存储规范摘录与手排对照（REG3/SQL/CAS/VER/ID/WIRE/PAGE/PAR3 分组；本波生效段=REG3 与 settings 期望） | WP2-B3 设计 §6.2（ADR-029/041） |
| `server/tests/wp2/test_municipal_entry.py` | test | S | municipal 正式启动屏障与回环 HTTP（真实模块入口、脱敏失败路径、D−I 负例矩阵） | B2 设计 §5/§6.2 START |
<!-- WP2-FILE-CONTRACTS:INVENTORY:END -->
