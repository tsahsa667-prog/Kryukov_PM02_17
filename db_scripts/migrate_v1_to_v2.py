from datetime import datetime, timezone, timedelta
from pathlib import Path
import sqlite3

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB = BASE_DIR / "api_service" / "work.db"
TZ = timezone(timedelta(hours=7))

def migrate_v1_to_v2(db_path: Path = DEFAULT_DB) -> dict:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")

    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS schema_meta (
                meta_key TEXT PRIMARY KEY,
                meta_value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        cols = [r["name"] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()]
        if "parent_session_id" not in cols:
            conn.execute("ALTER TABLE sessions ADD COLUMN parent_session_id INTEGER REFERENCES sessions(session_id)")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS saved_report_filters (
                filter_code TEXT PRIMARY KEY,
                mentor_code TEXT DEFAULT '',
                date_from TEXT DEFAULT '',
                date_to TEXT DEFAULT '',
                snapshot_version INTEGER NOT NULL DEFAULT 1,
                snapshot_json TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("UPDATE daily_invoices SET rule_version = 'V1' WHERE rule_version IS NULL OR rule_version = ''")

        ts = datetime.now(TZ).isoformat(timespec="seconds")
        conn.execute(
            """
            INSERT INTO schema_meta (meta_key, meta_value, updated_at)
            VALUES ('schema_version', 'V2', ?)
            ON CONFLICT(meta_key) DO UPDATE SET meta_value = 'V2', updated_at = excluded.updated_at
            """,
            (ts,),
        )

    summary = {
        "schema_version": "V2",
        "mentors_count": conn.execute("SELECT COUNT(*) FROM mentors").fetchone()[0],
        "clients_count": conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0],
        "cases_count": conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0],
        "sessions_count": conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
        "invoices_v1_count": conn.execute("SELECT COUNT(*) FROM daily_invoices WHERE rule_version = 'V1'").fetchone()[0],
    }
    conn.close()
    return summary

if __name__ == "__main__":
    res1 = migrate_v1_to_v2()
    res2 = migrate_v1_to_v2()
    assert res1 == res2, "Повторная миграция изменила данные!"
    print("Миграция V1 -> V2 успешно выполнена и проверена повторным запуском:", res2)
