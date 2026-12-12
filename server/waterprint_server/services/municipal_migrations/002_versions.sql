-- municipal 存储迁移 002_versions（WP2-B3 设计 §3.2，字段为拟字段非新增 API）。
-- 职责：建本批业务表、同属外键、唯一性和索引；含事件/回执。逐表对应设计
-- §3.2 行（表名/约束不可漂移——账本 sql_sha256 核对原字节）；语句由迁移器
-- 按 sqlite3.complete_statement 静态拆分逐条 execute（禁 executescript）。
-- 约定：ID 列=canonical UUIDv4 小写（L0 Id）；时间戳列=UTC 六位小数 Z 形态
--（L0 Timestamp）；摘要列=小写 64 位 hex（L0 HashHex）。project_id 仅逻辑
-- 作用域不是路径；创建能力由部署主体政策给定，无成员管理端点。

-- 项目（#1 原子建项目/所有者授权；#2 只查可见集合；#3 子关系投影）。
CREATE TABLE projects (
    project_id TEXT    PRIMARY KEY,
    owner_id   TEXT    NOT NULL,
    label_zh   TEXT    NOT NULL,
    created_at TEXT    NOT NULL,
    updated_at TEXT    NOT NULL,
    born_ord   INTEGER NOT NULL UNIQUE  -- §5.2 稳定集合成员序（创建事务内取）
);

-- 项目内授权（缺行=无显式授权；owner 资格由 projects.owner_id 表达）。
CREATE TABLE project_access (
    actor_id   TEXT    NOT NULL,
    project_id TEXT    NOT NULL REFERENCES projects (project_id),
    can_write  INTEGER NOT NULL CHECK (can_write IN (0, 1)),
    PRIMARY KEY (actor_id, project_id)
);

-- 边界签名目录（#11 按确切签名取定义，不由"最近设计"猜；同签名不同接口
-- 字节按损坏隔离——接口冻结为 canonical 结构引用）。
CREATE TABLE boundary_catalog (
    project_id      TEXT NOT NULL REFERENCES projects (project_id),
    signature       TEXT NOT NULL,
    interface_digest TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    PRIMARY KEY (project_id, signature)
);

-- 稳定聚合身份（ProcessDesign/Case/SiteLayout；与版本不同——空头也持久）。
CREATE TABLE aggregates (
    aggregate_id    TEXT    PRIMARY KEY,
    project_id      TEXT    NOT NULL REFERENCES projects (project_id),
    kind            TEXT    NOT NULL CHECK (kind IN ('ProcessDesign', 'Case', 'SiteLayout')),
    label_zh        TEXT    NOT NULL,  -- #14 无标签输入存空串，不造持久域属性
    created_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL,
    born_ord        INTEGER NOT NULL UNIQUE,
    head_version_id TEXT,              -- 与 head_revision 成对（NULL=NULL 或同指一版）
    head_revision   INTEGER,
    UNIQUE (project_id, kind, aggregate_id),  -- 复合唯一=versions 复合外键目标
    CHECK ((head_version_id IS NULL) = (head_revision IS NULL)),  -- 单双空头成对
    FOREIGN KEY (aggregate_id, head_revision)
        REFERENCES versions (aggregate_id, revision)  -- 防串父：只指本聚合本序号
);

-- 不可变版本行：仅插入，不 UPDATE/REPLACE 历史（§4.3/§3.2）。
CREATE TABLE versions (
    version_id        TEXT    PRIMARY KEY,
    project_id        TEXT    NOT NULL,
    kind              TEXT    NOT NULL,
    aggregate_id      TEXT    NOT NULL,
    revision          INTEGER NOT NULL CHECK (revision >= 1),
    prior_id          TEXT,  -- 同父/同 kind 前版（首版 NULL）；复合外键防串父
    blob_digest       TEXT    NOT NULL REFERENCES blob_refs (digest),
    byte_length       INTEGER NOT NULL CHECK (byte_length >= 0),
    edit_digest       TEXT    NOT NULL,  -- §4.3 版本内容诊断摘要（本设计=edit_bytes）
    domain_hash       TEXT    NOT NULL,  -- L0 hash_semantic 工程根摘要
    token             TEXT    NOT NULL UNIQUE,  -- 服务端签发强 ETag（§4.3）
    actor_id          TEXT    NOT NULL,
    created_at        TEXT    NOT NULL,
    winning_request_id TEXT   NOT NULL,
    boundary_signature TEXT,  -- case 族冻结签名（kind 条件语义；#11 精确查目录）
    source_design_version_id TEXT,  -- layout 族显式工艺来源（同项目 FK 或条件连接）
    geometry_fingerprint TEXT,  -- layout 族冻结几何指纹（参与 layout_hash）
    UNIQUE (aggregate_id, revision),  -- 版本序号在聚合内连续唯一
    UNIQUE (version_id, project_id, kind, aggregate_id),  -- prior 复合外键目标
    FOREIGN KEY (project_id, kind, aggregate_id)
        REFERENCES aggregates (project_id, kind, aggregate_id),  -- 归属防串父
    FOREIGN KEY (prior_id, project_id, kind, aggregate_id)
        REFERENCES versions (version_id, project_id, kind, aggregate_id)
);

-- 已耐久发布 CAS 的 SQL 登记（不同版本可共享摘要；授权不随物理去重）。
CREATE TABLE blob_refs (
    digest      TEXT    PRIMARY KEY,
    byte_length INTEGER NOT NULL CHECK (byte_length >= 0)
);

-- 命令回执（§4.2.2）：前四列复合主键=幂等作用域四元组（项目外操作以显式
-- 'global' 占位，不用 NULL；#1 响应产生的项目 ID 不进本次作用域）。
CREATE TABLE receipts (
    actor_id            TEXT    NOT NULL,
    operation_id        TEXT    NOT NULL,
    project_scope       TEXT    NOT NULL,
    idempotency_key     TEXT    NOT NULL,
    request_fingerprint TEXT    NOT NULL,
    original_request_id TEXT    NOT NULL,
    original_status     INTEGER NOT NULL,
    stored_result_ref   TEXT    NOT NULL,
    media_type          TEXT    NOT NULL,
    response_bytes      BLOB    NOT NULL,  -- 原响应体（不可变 BLOB，不按当下对象再生）
    response_headers    TEXT    NOT NULL,  -- 白名单响应头 canonical JSON
    receipt_id          TEXT    NOT NULL UNIQUE,  -- 服务端内部索引（非业务 ID）
    PRIMARY KEY (actor_id, operation_id, project_scope, idempotency_key)
);

-- 事件（§3.4）：seq=event_clock 单调分配（不用 AUTOINCREMENT/每项目 MAX/
-- 时间戳）；信封持久为 canonical JSON 字节；原事件不可改。
CREATE TABLE events (
    seq           INTEGER PRIMARY KEY,
    project_id    TEXT NOT NULL,
    envelope_bytes BLOB NOT NULL
);

-- 事务内 outbox（§3.4/B4）：seq 即事件 seq；delivered_at NULL=待发（可重复
-- 投递不重执，未来发送后另笔条件 ACK 同 seq）。
CREATE TABLE outbox (
    seq          INTEGER PRIMARY KEY REFERENCES events (seq),
    delivered_at TEXT
);

-- 索引（§3.4/§5.2：项目索引按 (project_id,seq)；待发按 seq 部分索引；
-- 列表查询按稳定集合序 seek，避免全表物化排序）。
CREATE INDEX events_project_seq ON events (project_id, seq);
CREATE INDEX outbox_pending_seq ON outbox (seq) WHERE delivered_at IS NULL;
CREATE INDEX projects_created_id ON projects (created_at, project_id, born_ord);
CREATE INDEX aggregates_listing ON aggregates (project_id, kind, created_at, aggregate_id, born_ord);
