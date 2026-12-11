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
| `server/waterprint_server/municipal.py` | py | L5.main | municipal 隔离生产装配工厂：运行清单驱动挂载与 D/I/C/A 四向装配核对 | B2 设计 §4.1 | MunicipalAssemblyError、create_app |
<!-- WP2-FILE-CONTRACTS:SOURCE:END -->

<!-- WP2-FILE-CONTRACTS:INVENTORY:BEGIN（生成物——gen_contract_lines.py --sync-wp2 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；工序=先登记后建源码） -->
WP2 清册登记行（生成物——gen_contract_lines.py 自 scripts/wp2_file_contracts.toml 渲染，标记段内禁手编；类别 test/doc/config/data 等禁填 exports，不冒充 Python 导出面）：

| 路径 | 类别 | 层 | 唯一职责 | 来源契约 |
|------|------|----|----------|----------|
| `api-contracts/municipal-implemented.toml` | config | CONTRACT | municipal 运行清单：获准上线 v2 operationId 与 S 证据定位索引（B2 为显式空表，装配前读一次） | B2 设计 §4.1 |
<!-- WP2-FILE-CONTRACTS:INVENTORY:END -->
