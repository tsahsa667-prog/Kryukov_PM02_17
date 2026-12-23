from datetime import datetime, timezone, timedelta
from pathlib import Path
import sqlite3
import time

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "api_service" / "work.db"
TZ = timezone(timedelta(hours=7))

def seed_and_benchmark():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    ts = datetime.now(TZ).isoformat(timespec="seconds")

    with conn:
        # 1. Индексы для ускорения фильтрации и поиска при >= 100 записях (Раздел 12)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_mentor_date ON sessions(mentor_code, session_date)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_cases_status_created ON cases(status, created_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_events(entity_id, event_id)")

        # 2. Генерация >= 120 записей и событий за 30 дней без конфликтов интервалов
        added = 0
        for day_idx in range(1, 31):
            date_str = f"2027-03-{day_idx:02d}"
            for slot_idx, (m_code, c_code, s_m, e_m) in enumerate([
                ("M1", "C1", 540, 552),   # 09:00-09:12 (12 мин)
                ("M1", "C2", 560, 575),   # 09:20-09:35 (15 мин)
                ("M2", "C1", 600, 610),   # 10:00-10:10 (10 мин)
                ("M2", "C2", 620, 642),   # 10:20-10:42 (22 мин)
            ], start=1):
                ref = f"LOAD-{day_idx:02d}-{slot_idx}"
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO sessions (
                        ref_code, mentor_code, client_code, session_date,
                        start_min, end_min, status, version, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'completed', 1, ?, ?)
                    """,
                    (ref, m_code, c_code, date_str, s_m, e_m, ts, ts),
                )
                if cur.rowcount > 0:
                    added += 1
                    conn.execute(
                        """
                        INSERT INTO audit_events (occurred_at, actor_profile, entity_type, entity_id, action, old_state, new_state, basis_ref)
                        VALUES (?, 'Генератор нагрузки', 'session', ?, 'seed_load', 'none', 'completed', 'DAY09')
                        """,
                        (ts, ref),
                    )

    # 3. Замер скорости выборки по фильтрам
    t0 = time.perf_counter()
    rows = conn.execute(
        "SELECT * FROM sessions WHERE mentor_code = 'M1' AND session_date BETWEEN '2027-03-01' AND '2027-03-30' ORDER BY session_date, start_min"
    ).fetchall()
    elapsed_ms = (time.perf_counter() - t0) * 1000

    total_sessions = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    total_events = conn.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
    conn.close()

    print(f"Добавлено нагрузочных сеансов: {added}")
    print(f"Всего сеансов в БД: {total_sessions} | Всего событий в журнале: {total_events}")
    print(f"Время выборки по индексу ({len(rows)} строк): {elapsed_ms:.2f} мс")

if __name__ == "__main__":
    seed_and_benchmark()
