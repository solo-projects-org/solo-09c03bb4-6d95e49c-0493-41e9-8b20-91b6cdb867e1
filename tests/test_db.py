"""数据库升级测试: 旧库(无许可依据列)可原地补列, 旧日报记为"未留发报依据"。"""

import sqlite3

from tripcheck.db import init_db

OLD_REPORTS = """
CREATE TABLE reports (
    biz_date TEXT PRIMARY KEY,
    reconciliation_id INTEGER NOT NULL,
    published_at TEXT NOT NULL,
    detail TEXT NOT NULL
);
"""


def test_old_db_gets_permit_columns(tmp_path):
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.executescript(OLD_REPORTS)
    conn.execute(
        "INSERT INTO reports VALUES ('2026-12-01', 1, '2026-12-01T08:00:00', '{}')"
    )
    conn.commit()
    conn.close()

    init_db(path)  # 再启动: 补表、补列, 已有数据不动

    conn = sqlite3.connect(path)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(reports)")}
    assert {"permit_list_id", "permit_basis"} <= cols
    row = conn.execute(
        "SELECT permit_list_id, permit_basis FROM reports WHERE biz_date='2026-12-01'"
    ).fetchone()
    assert row == (None, None)
    assert conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='permit_lists'"
    ).fetchone() is not None
    conn.close()
