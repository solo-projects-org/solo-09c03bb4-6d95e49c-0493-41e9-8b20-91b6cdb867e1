"""SQLite 存储:上传版本、核对记录、许可清单、已发布日报。"""

import sqlite3

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS uploads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    biz_date TEXT NOT NULL,              -- 业务日期 YYYY-MM-DD
    kind TEXT NOT NULL CHECK (kind IN ('departures', 'receipts')),
    uploaded_at TEXT NOT NULL,
    source TEXT,                         -- 文件名 / 粘贴 / 样例
    payload TEXT NOT NULL                -- JSON 行数据
);
CREATE INDEX IF NOT EXISTS idx_uploads_date_kind ON uploads (biz_date, kind, id);

CREATE TABLE IF NOT EXISTS reconciliations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    biz_date TEXT NOT NULL,
    departures_upload_id INTEGER NOT NULL,  -- 核对时点的出场表版本
    receipts_upload_id INTEGER NOT NULL,    -- 核对时点的收车表版本
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,                   -- balanced / unbalanced / total_mismatch
    detail TEXT NOT NULL                    -- JSON 核对结果
);
CREATE INDEX IF NOT EXISTS idx_recon_date ON reconciliations (biz_date, id);

CREATE TABLE IF NOT EXISTS permit_lists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uploaded_at TEXT NOT NULL,
    source TEXT,                            -- 文件名 / 粘贴 / 样例
    row_count INTEGER NOT NULL,
    payload TEXT NOT NULL                   -- JSON 许可行数据(整份清单)
);

CREATE TABLE IF NOT EXISTS reports (
    biz_date TEXT PRIMARY KEY,              -- 同日唯一, 发布成功即替换
    reconciliation_id INTEGER NOT NULL,
    published_at TEXT NOT NULL,
    detail TEXT NOT NULL,                   -- JSON 日报快照
    permit_list_id INTEGER,                 -- 发报时固定的许可清单版本(NULL=未留据)
    permit_basis TEXT                       -- 发报时固定的许可依据 JSON(NULL=未留据)
);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DB_PATH"])
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _migrate_reports(conn):
    """旧库升级: 为已存在的 reports 表补发报许可依据两列。

    补出的列保持 NULL, 表示旧日报"未留发报依据", 查证页会提示补哪份资料。
    """
    cols = {row[1] for row in conn.execute("PRAGMA table_info(reports)")}
    if "permit_list_id" not in cols:
        conn.execute("ALTER TABLE reports ADD COLUMN permit_list_id INTEGER")
    if "permit_basis" not in cols:
        conn.execute("ALTER TABLE reports ADD COLUMN permit_basis TEXT")


def init_db(path):
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    _migrate_reports(conn)
    conn.commit()
    conn.close()
