-- municipal 存储迁移 003_event_checkpoint（WP2-B4 设计 §3.1/§3.2.3；ADR-036 决策 6）。
-- 职责：建三条边界表并种全零检查点行。event_evidence＝同事务事件核验（原
-- canonical 信封字节的 L0 hash_evidence_bytes 摘要与写入作用域，不复制
-- payload）；event_segments＝只追加归档段索引（区间闭合、首段从 1 起、
-- 链式 previous_id、顺序/数据双摘要、备份证据引用——每段只记索引引用，
-- 不在 SQL 再存整段）；event_checkpoint＝单行三边界（archived_through=C ≤
-- delivered_through=D ≤ 全局水位；C=0 ⇔ tip_id NULL；非空时 (C,tip_id)
-- 复合外键指段唯一 (last_seq,segment_id)；rotation_id/write_hold 是维护
-- 尝试与准入阻断标记，均不充当裁剪依据）。
-- 全零种子行服务空根（C=D=0）；v2→v3 升级由迁移器在同一 BEGIN IMMEDIATE
-- 内以真实连续 ACK 末号 UPDATE delivered_through（静态 SQL 不承载动态
-- 末号）。「后续段紧接前段并匹配前段 ID」无法以 CHECK 子查询表达，由
-- 写事务核验承载（§6.3）。语句由迁移器按 sqlite3.complete_statement 静态
-- 拆分逐条 execute（禁 executescript 隐式提交）；本文件字节整体受账本
-- sql_sha256 核对——任何改动即启动拒（设计 §3.1.2）。事件/出站/时钟三表
-- 沿用 002 原义，本迁移不改其字节。

CREATE TABLE event_evidence (
    seq             INTEGER PRIMARY KEY REFERENCES events (seq),
    envelope_sha256 TEXT NOT NULL
        CHECK (length(envelope_sha256) = 64 AND envelope_sha256 NOT GLOB '*[^0-9a-f]*'),
    scope_key       TEXT NOT NULL
);

CREATE TABLE event_segments (
    segment_id             TEXT    PRIMARY KEY
        CHECK (length(segment_id) = 64 AND segment_id NOT GLOB '*[^0-9a-f]*'),
    first_seq              INTEGER NOT NULL UNIQUE CHECK (first_seq >= 1),
    last_seq               INTEGER NOT NULL UNIQUE CHECK (last_seq >= first_seq),
    count                  INTEGER NOT NULL CHECK (count = last_seq - first_seq + 1),
    format_version         TEXT    NOT NULL CHECK (format_version = 'municipal-event-archive/1'),
    previous_id            TEXT    REFERENCES event_segments (segment_id),
    ordered_sha256         TEXT    NOT NULL
        CHECK (length(ordered_sha256) = 64 AND ordered_sha256 NOT GLOB '*[^0-9a-f]*'),
    data_sha256            TEXT    NOT NULL
        CHECK (length(data_sha256) = 64 AND data_sha256 NOT GLOB '*[^0-9a-f]*'),
    backup_id              TEXT    NOT NULL,
    backup_manifest_sha256 TEXT    NOT NULL
        CHECK (length(backup_manifest_sha256) = 64
               AND backup_manifest_sha256 NOT GLOB '*[^0-9a-f]*'),
    UNIQUE (last_seq, segment_id),  -- 检查点复合外键唯一目标（§3.1）
    CHECK ((previous_id IS NULL) = (first_seq = 1))  -- 首段从 1 起且前段 ID 为空
);

CREATE TABLE event_checkpoint (
    id                INTEGER PRIMARY KEY CHECK (id = 0),
    archived_through  INTEGER NOT NULL CHECK (archived_through >= 0),
    delivered_through INTEGER NOT NULL CHECK (delivered_through >= 0),
    tip_id            TEXT    REFERENCES event_segments (segment_id),
    rotation_id       TEXT,
    write_hold        TEXT,
    CHECK (archived_through <= delivered_through),
    CHECK ((archived_through = 0) = (tip_id IS NULL)),  -- C=0 ⇔ tip NULL
    FOREIGN KEY (archived_through, tip_id)
        REFERENCES event_segments (last_seq, segment_id)
);

INSERT INTO event_checkpoint (id, archived_through, delivered_through, tip_id, rotation_id, write_hold)
VALUES (0, 0, 0, NULL, NULL, NULL);
