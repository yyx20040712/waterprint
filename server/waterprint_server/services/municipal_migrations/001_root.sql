-- municipal 存储迁移 001_root（WP2-B3 设计 §3.1.3）。
-- 职责：建新格式身份（store_meta 单行含持久 root_id）、兼容版本/迁移账本
--（schema_version：版本主键/迁移名/原字节 SHA-256/应用时刻/最小读写版）
-- 与根级基础表（event_clock 单行已提交水位、insert_clock 单行列表可见代次、
-- actor_acl_epoch 逐主体授权代次）。语句由迁移器按 sqlite3.complete_statement
-- 静态拆分逐条 execute（禁 executescript 隐式提交）；store_meta/root_id 与
-- 计数器种子行由迁移器以绑定参数写入（root_id 不可预置于静态 SQL）。
-- 本文件字节整体受账本 sql_sha256 核对——任何改动即启动拒（设计 §3.1.2）。

CREATE TABLE schema_version (
    version     INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL,
    sql_sha256  TEXT    NOT NULL,
    applied_at  TEXT    NOT NULL,
    min_reader  INTEGER NOT NULL,
    min_writer  INTEGER NOT NULL
);

CREATE TABLE store_meta (
    id      INTEGER PRIMARY KEY CHECK (id = 0),
    format  TEXT    NOT NULL,
    root_id TEXT    NOT NULL UNIQUE
);

CREATE TABLE event_clock (
    id   INTEGER PRIMARY KEY CHECK (id = 0),
    high INTEGER NOT NULL CHECK (high >= 0)
);

CREATE TABLE insert_clock (
    id         INTEGER PRIMARY KEY CHECK (id = 0),
    generation INTEGER NOT NULL CHECK (generation >= 0)
);

CREATE TABLE actor_acl_epoch (
    actor_id   TEXT    PRIMARY KEY,
    generation INTEGER NOT NULL CHECK (generation >= 0)
);
