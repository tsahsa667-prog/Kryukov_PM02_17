from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import uvicorn

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from shared_lib.billing_core import calculate_day_billing

DB_PATH = BASE_DIR / "api_service" / "work.db"
SCRIPTS_DIR = BASE_DIR / "db_scripts"
TZ = timezone(timedelta(hours=7))

def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")

def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def init_db() -> None:
    with get_conn() as conn:
        for sql_file in ("01_create_v1.sql", "02_seed_small.sql"):
            path = SCRIPTS_DIR / sql_file
            if path.exists():
                conn.executescript(path.read_text(encoding="utf-8"))

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield

app = FastAPI(title="PM02 Variant 17 API", version="V2", lifespan=lifespan)

def time_to_min(hhmm: str) -> int:
    parts = hhmm.strip().split(":")
    if len(parts) != 2:
        raise ValueError("Формат времени должен быть ЧЧ:ММ")
    h, m = int(parts[0]), int(parts[1])
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError("Некорректные часы или минуты")
    return h * 60 + m

def min_to_time(total: int | None) -> str:
    if total is None:
        return "-"
    return f"{total // 60:02d}:{total % 60:02d}"

def req_hash(payload: dict) -> str:
    clean = {k: v for k, v in payload.items() if k != "command_id"}
    raw = json.dumps(clean, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

def check_idempotency(conn: sqlite3.Connection, command_id: str, payload: dict):
    row = conn.execute(
        "SELECT request_hash, status_code, response_json FROM processed_commands WHERE command_id = ?",
        (command_id,),
    ).fetchone()
    if not row:
        return None
    if row["request_hash"] and row["request_hash"] != req_hash(payload):
        raise HTTPException(
            status_code=409,
            detail=f"Конфликт: commandId '{command_id}' уже использован с другими данными",
        )
    return json.loads(row["response_json"])

def save_command(conn: sqlite3.Connection, command_id: str, actor: str, endpoint: str, payload: dict, resp: dict):
    conn.execute(
        """
        INSERT INTO processed_commands (command_id, actor_profile, endpoint, request_hash, status_code, response_json, created_at)
        VALUES (?, ?, ?, ?, 200, ?, ?)
        """,
        (command_id, actor, endpoint, req_hash(payload), json.dumps(resp, ensure_ascii=False), now_iso()),
    )

def log_event(conn: sqlite3.Connection, actor: str, entity_type: str, entity_id: str, action: str, old_s: str, new_s: str, basis: str = ""):
    conn.execute(
        """
        INSERT INTO audit_events (occurred_at, actor_profile, entity_type, entity_id, action, old_state, new_state, basis_ref)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (now_iso(), actor, entity_type, entity_id, action, old_s, new_s, basis),
    )

def check_participant_overlap(
    conn: sqlite3.Connection,
    session_date: str,
    mentor_code: str,
    client_code: str,
    start_min: int,
    end_min: int,
    exclude_session_id: int | None = None,
) -> str | None:
    sql = """
        SELECT session_id, ref_code, mentor_code, client_code, start_min, end_min
        FROM sessions
        WHERE session_date = ? AND status != 'cancelled'
          AND (mentor_code = ? OR client_code = ?)
          AND start_min < ? AND ? < end_min
    """
    params: list = [session_date, mentor_code, client_code, end_min, start_min]
    if exclude_session_id is not None:
        sql += " AND session_id != ?"
        params.append(exclude_session_id)
    conflict = conn.execute(sql, params).fetchone()
    if conflict:
        who = f"наставника {mentor_code}" if conflict["mentor_code"] == mentor_code else f"клиента {client_code}"
        return (
            f"Пересечение интервалов у {who} с сеансом {conflict['ref_code']} "
            f"({min_to_time(conflict['start_min'])}–{min_to_time(conflict['end_min'])})"
        )
    return None

def is_day_closed(conn: sqlite3.Connection, client_code: str, mentor_code: str, date_str: str) -> bool:
    inv = conn.execute(
        "SELECT 1 FROM daily_invoices WHERE client_code = ? AND mentor_code = ? AND invoice_date = ? AND status = 'closed'",
        (client_code, mentor_code, date_str),
    ).fetchone()
    return inv is not None

class CaseCreateRequest(BaseModel):
    command_id: str
    author: str
    client_code: str
    mentor_code: str
    target_date: str
    primary_from: str
    primary_to: str
    backup_from: str | None = None
    backup_to: str | None = None

class ScheduleCaseRequest(BaseModel):
    command_id: str
    actor_profile: str
    expected_version: int
    use_backup: bool = False
    mark_completed: bool = True

class TransferSessionRequest(BaseModel):
    command_id: str
    actor_profile: str
    expected_version: int
    new_mentor_code: str
    new_from: str
    new_to: str

class InvoiceActionRequest(BaseModel):
    command_id: str
    actor_profile: str
    client_code: str
    mentor_code: str
    invoice_date: str

class SendToCRequest(BaseModel):
    command_id: str
    actor_profile: str
    expected_version: int

class CDecisionRequest(BaseModel):
    command_id: str
    actor_profile: str
    case_id: str
    expected_version: int
    confirmed_minutes: int
    public_note: str
    internal_note: str = ""
@app.get("/health")
def health():
    with get_conn() as conn:
        last_cmd = conn.execute(
            "SELECT command_id FROM processed_commands ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
    return {
        "status": "ONLINE",
        "schema_version": "V2",
        "last_command_id": last_cmd["command_id"] if last_cmd else "нет",
        "last_error": "нет",
    }

@app.post("/cases")
def create_case(req: CaseCreateRequest):
    payload = req.model_dump()
    with get_conn() as conn:
        cached = check_idempotency(conn, req.command_id, payload)
        if cached:
            return cached

        try:
            p_start = time_to_min(req.primary_from)
            p_end = time_to_min(req.primary_to)
            if p_end <= p_start:
                raise ValueError("Плановая встреча должна иметь положительный интервал (конец > начала)")
            b_start = time_to_min(req.backup_from) if req.backup_from else None
            b_end = time_to_min(req.backup_to) if req.backup_to else None
            if b_start is not None and b_end is not None and b_end <= b_start:
                raise ValueError("Запасной интервал должен иметь положительный интервал")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        count = conn.execute("SELECT COUNT(*) AS cnt FROM cases").fetchone()["cnt"]
        case_id = f"CASE-{101 + count}"
        ts = now_iso()

        conn.execute(
            """
            INSERT INTO cases (
                case_id, client_code, mentor_code, target_date,
                primary_start_min, primary_end_min, backup_start_min, backup_end_min,
                status, version, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'submitted', 1, ?, ?)
            """,
            (case_id, req.client_code, req.mentor_code, req.target_date, p_start, p_end, b_start, b_end, ts, ts),
        )
        conn.execute(
            """
            INSERT INTO case_revisions (case_id, version, actor_profile, payload_json, comment, created_at)
            VALUES (?, 1, ?, ?, 'Первичная заявка из A', ?)
            """,
            (case_id, req.author, json.dumps(payload, ensure_ascii=False), ts),
        )
        log_event(conn, req.author, "case", case_id, "create_from_a", "none", "submitted", req.command_id)
        resp = {"case_id": case_id, "version": 1, "status": "submitted", "message": f"Заявка {case_id} создана"}
        save_command(conn, req.command_id, req.author, "POST /cases", payload, resp)
        return resp

@app.post("/cases/{case_id}/schedule")
def schedule_case(case_id: str, req: ScheduleCaseRequest):
    payload = req.model_dump()
    cid = case_id.strip().upper()
    with get_conn() as conn:
        cached = check_idempotency(conn, req.command_id, payload)
        if cached:
            return cached

        case = conn.execute("SELECT * FROM cases WHERE case_id = ?", (cid,)).fetchone()
        if not case:
            raise HTTPException(status_code=404, detail=f"Дело {cid} не найдено")
        if case["version"] != req.expected_version:
            raise HTTPException(status_code=409, detail=f"Устаревшая версия дела: ожидалась {req.expected_version}, актуальная {case['version']}")

        if req.use_backup:
            if case["backup_start_min"] is None:
                raise HTTPException(status_code=400, detail="Запасной интервал не указан")
            s_min, e_min = case["backup_start_min"], case["backup_end_min"]
        else:
            s_min, e_min = case["primary_start_min"], case["primary_end_min"]

        if is_day_closed(conn, case["client_code"], case["mentor_code"], case["target_date"]):
            raise HTTPException(status_code=409, detail="Дневной счёт уже закрыт — добавление сеанса запрещено")

        overlap_err = check_participant_overlap(conn, case["target_date"], case["mentor_code"], case["client_code"], s_min, e_min)
        if overlap_err:
            raise HTTPException(status_code=409, detail=overlap_err)

        s_count = conn.execute("SELECT COUNT(*) AS cnt FROM sessions").fetchone()["cnt"]
        ref_code = f"S-{101 + s_count}"
        s_status = "completed" if req.mark_completed else "planned"
        ts = now_iso()

        cur = conn.execute(
            """
            INSERT INTO sessions (ref_code, case_id, mentor_code, client_code, session_date, start_min, end_min, status, version, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (ref_code, cid, case["mentor_code"], case["client_code"], case["target_date"], s_min, e_min, s_status, ts, ts),
        )
        session_id = cur.lastrowid
        new_ver = case["version"] + 1
        conn.execute(
            "UPDATE cases SET status = 'scheduled_in_b', session_id = ?, version = ?, updated_at = ? WHERE case_id = ?",
            (session_id, new_ver, ts, cid),
        )
        log_event(conn, req.actor_profile, "case", cid, "schedule_in_b", case["status"], "scheduled_in_b", ref_code)
        resp = {
            "case_id": cid,
            "version": new_ver,
            "status": "scheduled_in_b",
            "session_id": session_id,
            "ref_code": ref_code,
            "message": f"Сеанс {ref_code} создан ({min_to_time(s_min)}–{min_to_time(e_min)})",
        }
        save_command(conn, req.command_id, req.actor_profile, f"POST /cases/{cid}/schedule", payload, resp)
        return resp

@app.post("/sessions/{session_id}/transfer")
def transfer_session(session_id: int, req: TransferSessionRequest):
    payload = req.model_dump()
    with get_conn() as conn:
        cached = check_idempotency(conn, req.command_id, payload)
        if cached:
            return cached

        sess = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if not sess:
            raise HTTPException(status_code=404, detail=f"Сеанс #{session_id} не найден")
        if sess["version"] != req.expected_version:
            raise HTTPException(status_code=409, detail=f"Версия сеанса устарела: актуальная {sess['version']}")

        if is_day_closed(conn, sess["client_code"], sess["mentor_code"], sess["session_date"]) or is_day_closed(
            conn, sess["client_code"], req.new_mentor_code, sess["session_date"]
        ):
            raise HTTPException(status_code=409, detail="День закрыт: перенос встречи запрещён (Ф-02)")

        try:
            s_min = time_to_min(req.new_from)
            e_min = time_to_min(req.new_to)
            if e_min <= s_min:
                raise ValueError("Для плановой встречи нужен положительный интервал (Ф-02)")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        overlap_err = check_participant_overlap(
            conn, sess["session_date"], req.new_mentor_code, sess["client_code"], s_min, e_min, exclude_session_id=session_id
        )
        if overlap_err:
            raise HTTPException(status_code=409, detail=overlap_err)

        old_desc = f"{sess['mentor_code']} {min_to_time(sess['start_min'])}-{min_to_time(sess['end_min'])}"
        new_desc = f"{req.new_mentor_code} {min_to_time(s_min)}-{min_to_time(e_min)}"
        new_ver = sess["version"] + 1
        ts = now_iso()

        conn.execute(
            "UPDATE sessions SET mentor_code = ?, start_min = ?, end_min = ?, version = ?, updated_at = ? WHERE session_id = ?",
            (req.new_mentor_code, s_min, e_min, new_ver, ts, session_id),
        )
        if sess["case_id"]:
            conn.execute(
                "UPDATE cases SET mentor_code = ?, primary_start_min = ?, primary_end_min = ?, updated_at = ? WHERE case_id = ?",
                (req.new_mentor_code, s_min, e_min, ts, sess["case_id"]),
            )
        log_event(conn, req.actor_profile, "session", sess["ref_code"], "transfer_session", old_desc, new_desc, req.command_id)
        resp = {
            "session_id": session_id,
            "ref_code": sess["ref_code"],
            "version": new_ver,
            "mentor_code": req.new_mentor_code,
            "slot": f"{min_to_time(s_min)}-{min_to_time(e_min)}",
            "message": f"Сеанс {sess['ref_code']} перенесён: {old_desc} -> {new_desc}",
        }
        save_command(conn, req.command_id, req.actor_profile, f"POST /sessions/{session_id}/transfer", payload, resp)
        return resp
@app.post("/invoices/preview")
def preview_invoice(req: InvoiceActionRequest):
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT session_id, ref_code, start_min, end_min
            FROM sessions
            WHERE client_code = ? AND mentor_code = ? AND session_date = ? AND status = 'completed'
            ORDER BY start_min
            """,
            (req.client_code, req.mentor_code, req.invoice_date),
        ).fetchall()
        if not rows:
            raise HTTPException(status_code=400, detail="Нет проведённых сеансов за указанный день")

        durations = [r["end_min"] - r["start_min"] for r in rows]
        calc = calculate_day_billing(durations, rule_version="V2")
        if not calc.ok:
            raise HTTPException(status_code=400, detail=calc.error_message)

        return {
            "preview_only": True,
            "rule_version": calc.rule_version,
            "sessions_count": len(rows),
            "durations": list(calc.durations),
            "total_minutes": calc.total_minutes,
            "blocks": calc.blocks,
            "amount_rub": calc.amount_rub,
        }

@app.post("/invoices/close")
def close_invoice(req: InvoiceActionRequest):
    payload = req.model_dump()
    with get_conn() as conn:
        cached = check_idempotency(conn, req.command_id, payload)
        if cached:
            return cached

        if is_day_closed(conn, req.client_code, req.mentor_code, req.invoice_date):
            raise HTTPException(status_code=409, detail="Счёт за этот день уже закрыт")

        rows = conn.execute(
            """
            SELECT session_id, ref_code, start_min, end_min
            FROM sessions
            WHERE client_code = ? AND mentor_code = ? AND session_date = ? AND status = 'completed'
            ORDER BY start_min
            """,
            (req.client_code, req.mentor_code, req.invoice_date),
        ).fetchall()
        if not rows:
            raise HTTPException(status_code=400, detail="Нет проведённых сеансов для закрытия счёта")

        durations = [r["end_min"] - r["start_min"] for r in rows]
        calc = calculate_day_billing(durations, rule_version="V2")
        if not calc.ok:
            raise HTTPException(status_code=400, detail=calc.error_message)

        inv_count = conn.execute("SELECT COUNT(*) AS cnt FROM daily_invoices").fetchone()["cnt"]
        inv_code = f"INV-{101 + inv_count}"
        ts = now_iso()

        cur = conn.execute(
            """
            INSERT INTO daily_invoices (
                invoice_code, client_code, mentor_code, invoice_date, rule_version,
                total_minutes, total_blocks, total_amount_rub, status, created_by, created_at
            ) VALUES (?, ?, ?, ?, 'V2', ?, ?, ?, 'closed', ?, ?)
            """,
            (inv_code, req.client_code, req.mentor_code, req.invoice_date, calc.total_minutes, calc.blocks, calc.amount_rub, req.actor_profile, ts),
        )
        invoice_id = cur.lastrowid

        for r in rows:
            mins = r["end_min"] - r["start_min"]
            line_calc = calculate_day_billing([mins], rule_version="V2")
            conn.execute(
                "INSERT INTO invoice_lines (invoice_id, session_id, minutes, blocks, amount_rub) VALUES (?, ?, ?, ?, ?)",
                (invoice_id, r["session_id"], mins, line_calc.blocks, line_calc.amount_rub),
            )

        log_event(conn, req.actor_profile, "invoice", inv_code, "close_day", "open", "closed", f"blocks={calc.blocks};rub={calc.amount_rub}")
        resp = {
            "invoice_code": inv_code,
            "rule_version": "V1",
            "total_minutes": calc.total_minutes,
            "blocks": calc.blocks,
            "amount_rub": calc.amount_rub,
            "message": f"Счёт {inv_code} закрыт: {calc.blocks} бл., {calc.amount_rub} руб.",
        }
        save_command(conn, req.command_id, req.actor_profile, "POST /invoices/close", payload, resp)
        return resp

@app.post("/cases/{case_id}/send-to-c")
def send_case_to_c(case_id: str, req: SendToCRequest):
    payload = req.model_dump()
    cid = case_id.strip().upper()
    with get_conn() as conn:
        cached = check_idempotency(conn, req.command_id, payload)
        if cached:
            return cached

        case = conn.execute("SELECT * FROM cases WHERE case_id = ?", (cid,)).fetchone()
        if not case:
            raise HTTPException(status_code=404, detail=f"Дело {cid} не найдено")
        if case["version"] != req.expected_version:
            raise HTTPException(status_code=409, detail=f"Устаревшая версия дела: актуальная {case['version']}")

        new_ver = case["version"] + 1
        conn.execute("UPDATE cases SET status = 'sent_to_c', version = ?, updated_at = ? WHERE case_id = ?", (new_ver, now_iso(), cid))
        log_event(conn, req.actor_profile, "case", cid, "send_to_c", case["status"], "sent_to_c", req.command_id)
        resp = {"case_id": cid, "version": new_ver, "status": "sent_to_c", "message": f"Дело {cid} передано в C (Методист)"}
        save_command(conn, req.command_id, req.actor_profile, f"POST /cases/{cid}/send-to-c", payload, resp)
        return resp

@app.post("/c-decisions")
def save_c_decision(req: CDecisionRequest):
    payload = req.model_dump()
    cid = req.case_id.strip().upper()
    with get_conn() as conn:
        cached = check_idempotency(conn, req.command_id, payload)
        if cached:
            return cached

        if "Методист" not in req.actor_profile:
            raise HTTPException(status_code=403, detail="Сохранять решение C может только профиль Методист")

        case = conn.execute("SELECT * FROM cases WHERE case_id = ?", (cid,)).fetchone()
        if not case:
            raise HTTPException(status_code=404, detail=f"Дело {cid} не найдено")
        if case["version"] != req.expected_version:
            raise HTTPException(status_code=409, detail=f"Устаревшее основание: актуальная версия {case['version']}")

        calc = calculate_day_billing([req.confirmed_minutes], rule_version="V2")
        if not calc.ok:
            raise HTTPException(status_code=400, detail=calc.error_message)

        ts = now_iso()
        conn.execute(
            """
            INSERT INTO c_decisions (case_id, base_version, confirmed_minutes, confirmed_blocks, public_note, internal_note, author_profile, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (cid, req.expected_version, req.confirmed_minutes, calc.blocks, req.public_note, req.internal_note, req.actor_profile, ts),
        )
        new_ver = case["version"] + 1
        conn.execute(
            """
            UPDATE cases SET status = 'decided_by_c', version = ?, c_decision_public = ?, c_decision_internal = ?, updated_at = ?
            WHERE case_id = ?
            """,
            (new_ver, req.public_note, req.internal_note, ts, cid),
        )
        log_event(conn, req.actor_profile, "case", cid, "c_decision_saved", case["status"], "decided_by_c", req.command_id)
        resp = {
            "case_id": cid,
            "version": new_ver,
            "status": "decided_by_c",
            "confirmed_minutes": req.confirmed_minutes,
            "confirmed_blocks": calc.blocks,
            "message": f"Решение C по {cid} сохранено ({req.confirmed_minutes} мин -> {calc.blocks} бл.)",
        }
        save_command(conn, req.command_id, req.actor_profile, "POST /c-decisions", payload, resp)
        return resp

@app.get("/cases/{case_id}")
def get_case(case_id: str, viewer: str = "B"):
    cid = case_id.strip().upper()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM cases WHERE case_id = ?", (cid,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Дело {cid} не найдено")
        sess = None
        if row["session_id"]:
            s = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (row["session_id"],)).fetchone()
            if s:
                sess = {
                    "session_id": s["session_id"],
                    "ref_code": s["ref_code"],
                    "mentor_code": s["mentor_code"],
                    "client_code": s["client_code"],
                    "session_date": s["session_date"],
                    "slot": f"{min_to_time(s['start_min'])}-{min_to_time(s['end_min'])}",
                    "minutes": s["end_min"] - s["start_min"],
                    "status": s["status"],
                    "version": s["version"],
                }
        events = conn.execute(
            "SELECT event_id, occurred_at, actor_profile, action, old_state, new_state FROM audit_events WHERE entity_id IN (?, ?) ORDER BY event_id",
            (cid, sess["ref_code"] if sess else ""),
        ).fetchall()

        data = {
            "case_id": row["case_id"],
            "client_code": row["client_code"],
            "mentor_code": row["mentor_code"],
            "target_date": row["target_date"],
            "primary_slot": f"{min_to_time(row['primary_start_min'])}-{min_to_time(row['primary_end_min'])}",
            "backup_slot": f"{min_to_time(row['backup_start_min'])}-{min_to_time(row['backup_end_min'])}",
            "status": row["status"],
            "version": row["version"],
            "b_comment": row["b_comment"],
            "c_decision_public": row["c_decision_public"],
            "session": sess,
            "events": [dict(e) for e in events],
        }
        if viewer != "A":
            data["c_decision_internal"] = row["c_decision_internal"]
        return data

@app.get("/cases")
def list_cases():
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM cases ORDER BY created_at DESC").fetchall()
        return [
            {
                "case_id": r["case_id"],
                "client_code": r["client_code"],
                "mentor_code": r["mentor_code"],
                "target_date": r["target_date"],
                "primary_slot": f"{min_to_time(r['primary_start_min'])}-{min_to_time(r['primary_end_min'])}",
                "minutes": r["primary_end_min"] - r["primary_start_min"],
                "status": r["status"],
                "version": r["version"],
            }
            for r in rows
        ]
class ReturnCaseRequest(BaseModel):
    command_id: str
    actor_profile: str
    expected_version: int
    reason: str

class ReviseCaseRequest(BaseModel):
    command_id: str
    author: str
    expected_version: int
    mentor_code: str
    target_date: str
    primary_from: str
    primary_to: str
    backup_from: str | None = None
    backup_to: str | None = None

class ConfirmCaseRequest(BaseModel):
    command_id: str
    actor_profile: str
    expected_version: int

@app.post("/cases/{case_id}/return")
def return_case_to_a(case_id: str, req: ReturnCaseRequest):
    payload = req.model_dump()
    cid = case_id.strip().upper()
    with get_conn() as conn:
        cached = check_idempotency(conn, req.command_id, payload)
        if cached:
            return cached
        if not req.reason.strip():
            raise HTTPException(status_code=400, detail="Укажите причину возврата заявки в A")
        case = conn.execute("SELECT * FROM cases WHERE case_id = ?", (cid,)).fetchone()
        if not case:
            raise HTTPException(status_code=404, detail=f"Дело {cid} не найдено")
        if case["version"] != req.expected_version:
            raise HTTPException(status_code=409, detail=f"Устаревшая версия дела: актуальная {case['version']}")

        new_ver = case["version"] + 1
        ts = now_iso()
        conn.execute(
            "UPDATE cases SET status = 'returned_to_a', b_comment = ?, version = ?, updated_at = ? WHERE case_id = ?",
            (req.reason.strip(), new_ver, ts, cid),
        )
        log_event(conn, req.actor_profile, "case", cid, "return_to_a", case["status"], "returned_to_a", req.reason.strip())
        resp = {"case_id": cid, "version": new_ver, "status": "returned_to_a", "message": f"Дело {cid} возвращено в A: {req.reason.strip()}"}
        save_command(conn, req.command_id, req.actor_profile, f"POST /cases/{cid}/return", payload, resp)
        return resp

@app.put("/cases/{case_id}/revise")
def revise_case_from_a(case_id: str, req: ReviseCaseRequest):
    payload = req.model_dump()
    cid = case_id.strip().upper()
    with get_conn() as conn:
        cached = check_idempotency(conn, req.command_id, payload)
        if cached:
            return cached
        case = conn.execute("SELECT * FROM cases WHERE case_id = ?", (cid,)).fetchone()
        if not case:
            raise HTTPException(status_code=404, detail=f"Дело {cid} не найдено")
        if case["version"] != req.expected_version:
            raise HTTPException(status_code=409, detail=f"Устаревшая версия дела: актуальная {case['version']}")

        try:
            p_start = time_to_min(req.primary_from)
            p_end = time_to_min(req.primary_to)
            if p_end <= p_start:
                raise ValueError("Плановая встреча должна иметь положительный интервал")
            b_start = time_to_min(req.backup_from) if req.backup_from else None
            b_end = time_to_min(req.backup_to) if req.backup_to else None
            if b_start is not None and b_end is not None and b_end <= b_start:
                raise ValueError("Запасной интервал должен иметь положительный интервал")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        new_ver = case["version"] + 1
        ts = now_iso()
        conn.execute(
            """
            UPDATE cases SET mentor_code = ?, target_date = ?, primary_start_min = ?, primary_end_min = ?,
                backup_start_min = ?, backup_end_min = ?, status = 'submitted', version = ?, updated_at = ?
            WHERE case_id = ?
            """,
            (req.mentor_code, req.target_date, p_start, p_end, b_start, b_end, new_ver, ts, cid),
        )
        conn.execute(
            """
            INSERT INTO case_revisions (case_id, version, actor_profile, payload_json, comment, created_at)
            VALUES (?, ?, ?, ?, 'Исправленная редакция из A', ?)
            """,
            (cid, new_ver, req.author, json.dumps(payload, ensure_ascii=False), ts),
        )
        log_event(conn, req.author, "case", cid, "revise_from_a", case["status"], "submitted", f"v.{new_ver}")
        resp = {"case_id": cid, "version": new_ver, "status": "submitted", "message": f"Новая редакция {cid} (v.{new_ver}) отправлена в B"}
        save_command(conn, req.command_id, req.author, f"PUT /cases/{cid}/revise", payload, resp)
        return resp

@app.post("/cases/{case_id}/confirm")
def confirm_case_in_b(case_id: str, req: ConfirmCaseRequest):
    payload = req.model_dump()
    cid = case_id.strip().upper()
    with get_conn() as conn:
        cached = check_idempotency(conn, req.command_id, payload)
        if cached:
            return cached
        case = conn.execute("SELECT * FROM cases WHERE case_id = ?", (cid,)).fetchone()
        if not case:
            raise HTTPException(status_code=404, detail=f"Дело {cid} не найдено")
        if case["version"] != req.expected_version:
            raise HTTPException(status_code=409, detail=f"Устаревшая версия дела: актуальная {case['version']}")
        if case["status"] != "decided_by_c":
            raise HTTPException(status_code=400, detail="Подтвердить итог можно только после решения методиста C")

        dec = conn.execute(
            "SELECT confirmed_minutes, confirmed_blocks FROM c_decisions WHERE case_id = ? ORDER BY decision_id DESC LIMIT 1",
            (cid,),
        ).fetchone()
        new_ver = case["version"] + 1
        ts = now_iso()
        conn.execute("UPDATE cases SET status = 'confirmed_by_b', version = ?, updated_at = ? WHERE case_id = ?", (new_ver, ts, cid))
        if case["session_id"] and dec:
            s = conn.execute("SELECT start_min FROM sessions WHERE session_id = ?", (case["session_id"],)).fetchone()
            if s:
                conn.execute(
                    "UPDATE sessions SET end_min = ?, updated_at = ? WHERE session_id = ?",
                    (s["start_min"] + dec["confirmed_minutes"], ts, case["session_id"]),
                )
        log_event(conn, req.actor_profile, "case", cid, "confirm_final_in_b", case["status"], "confirmed_by_b", req.command_id)
        resp = {
            "case_id": cid,
            "version": new_ver,
            "status": "confirmed_by_b",
            "confirmed_minutes": dec["confirmed_minutes"] if dec else 0,
            "message": f"Итог по делу {cid} подтверждён в B и доступен слушателю A",
        }
        save_command(conn, req.command_id, req.actor_profile, f"POST /cases/{cid}/confirm", payload, resp)
        return resp


class AdjustSessionRequest(BaseModel):
    command_id: str
    actor_profile: str
    expected_version: int
    new_to: str
    reason: str

@app.post("/sessions/{session_id}/adjust")
def adjust_closed_session(session_id: int, req: AdjustSessionRequest):
    payload = req.model_dump()
    with get_conn() as conn:
        cached = check_idempotency(conn, req.command_id, payload)
        if cached:
            return cached

        if "Старший наставник" not in req.actor_profile:
            raise HTTPException(status_code=403, detail="Корректировку закрытого сеанса (Ф-06) выполняет только Старший наставник")
        if not req.reason.strip():
            raise HTTPException(status_code=400, detail="Укажите причину корректировки")

        sess = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if not sess:
            raise HTTPException(status_code=404, detail=f"Сеанс #{session_id} не найден")
        if sess["version"] != req.expected_version:
            raise HTTPException(status_code=409, detail=f"Версия сеанса устарела: актуальная {sess['version']}")

        line = conn.execute("SELECT * FROM invoice_lines WHERE session_id = ?", (session_id,)).fetchone()
        if not line:
            raise HTTPException(status_code=400, detail="Сеанс не входит в закрытый счёт (используйте обычную правку)")
        inv = conn.execute("SELECT * FROM daily_invoices WHERE invoice_id = ?", (line["invoice_id"],)).fetchone()

        try:
            new_end = time_to_min(req.new_to)
            if new_end <= sess["start_min"]:
                raise ValueError("Новое время окончания должно быть больше начала сеанса")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        overlap_err = check_participant_overlap(
            conn, sess["session_date"], sess["mentor_code"], sess["client_code"],
            sess["start_min"], new_end, exclude_session_id=session_id
        )
        if overlap_err:
            raise HTTPException(status_code=409, detail=overlap_err)

        inv_lines = conn.execute(
            "SELECT il.session_id, s.start_min, s.end_min FROM invoice_lines il JOIN sessions s ON s.session_id = il.session_id WHERE il.invoice_id = ?",
            (inv["invoice_id"],),
        ).fetchall()
        new_durations = []
        for row in inv_lines:
            end_m = new_end if row["session_id"] == session_id else row["end_min"]
            new_durations.append(end_m - row["start_min"])

        recalc = calculate_day_billing(new_durations, rule_version=inv["rule_version"])
        if not recalc.ok:
            raise HTTPException(status_code=400, detail=recalc.error_message)

        delta_blocks = recalc.blocks - inv["total_blocks"]
        delta_rub = recalc.amount_rub - inv["total_amount_rub"]
        old_end = sess["end_min"]
        new_ver = sess["version"] + 1
        ts = now_iso()

        conn.execute("UPDATE sessions SET end_min = ?, version = ?, updated_at = ? WHERE session_id = ?", (new_end, new_ver, ts, session_id))
        conn.execute(
            """
            INSERT INTO adjustments (invoice_id, session_id, reason, old_end_min, new_end_min, delta_blocks, delta_amount_rub, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (inv["invoice_id"], session_id, req.reason.strip(), old_end, new_end, delta_blocks, delta_rub, req.actor_profile, ts),
        )
        log_event(
            conn, req.actor_profile, "session", sess["ref_code"], "adjust_closed_session",
            f"end={min_to_time(old_end)}", f"end={min_to_time(new_end)};delta_rub={delta_rub}", req.reason.strip()
        )
        resp = {
            "session_id": session_id,
            "ref_code": sess["ref_code"],
            "version": new_ver,
            "invoice_code": inv["invoice_code"],
            "invoice_rule_version": inv["rule_version"],
            "new_total_blocks": recalc.blocks,
            "new_total_amount_rub": recalc.amount_rub,
            "delta_blocks": delta_blocks,
            "delta_amount_rub": delta_rub,
            "message": f"Корректировка {sess['ref_code']} проведена по правилу {inv['rule_version']}: дельта {delta_blocks:+d} бл. ({delta_rub:+d} руб.)",
        }
        save_command(conn, req.command_id, req.actor_profile, f"POST /sessions/{session_id}/adjust", payload, resp)
        return resp

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)

class SplitSessionRequest(BaseModel):
    command_id: str
    actor_profile: str
    expected_version: int
    split_at: str
    preview_only: bool = False

class ImportCsvRequest(BaseModel):
    command_id: str
    actor_profile: str
    csv_text: str

class SaveSnapshotRequest(BaseModel):
    command_id: str
    actor_profile: str
    filter_code: str
    mentor_code: str = ""
    date_from: str = ""
    date_to: str = ""

@app.post("/sessions/{session_id}/split")
def split_session(session_id: int, req: SplitSessionRequest):
    payload = req.model_dump()
    with get_conn() as conn:
        if not req.preview_only:
            cached = check_idempotency(conn, req.command_id, payload)
            if cached:
                return cached
            if "Старший наставник" not in req.actor_profile:
                raise HTTPException(status_code=403, detail="Разделение сеанса (Ф-07) выполняет только Старший наставник")

        sess = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if not sess:
            raise HTTPException(status_code=404, detail=f"Сеанс #{session_id} не найден")
        if sess["status"] != "completed":
            raise HTTPException(status_code=400, detail="Разделить можно только проведённый сеанс")
        if is_day_closed(conn, sess["client_code"], sess["mentor_code"], sess["session_date"]):
            raise HTTPException(status_code=409, detail="День закрыт: разделение сеанса запрещено (Ф-07)")
        if sess["version"] != req.expected_version:
            raise HTTPException(status_code=409, detail=f"Версия сеанса устарела: актуальная {sess['version']}")

        try:
            split_min = time_to_min(req.split_at)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        if not (sess["start_min"] < split_min < sess["end_min"]):
            raise HTTPException(status_code=400, detail="Точка разделения должна быть строго внутри интервала сеанса")

        part1_min = split_min - sess["start_min"]
        part2_min = sess["end_min"] - split_min
        v1_cmp = calculate_day_billing([part1_min, part2_min], rule_version="V1")
        v2_cmp = calculate_day_billing([part1_min, part2_min], rule_version="V2")

        comparison = {
            "part1_slot": f"{min_to_time(sess['start_min'])}-{min_to_time(split_min)}",
            "part1_minutes": part1_min,
            "part2_slot": f"{min_to_time(split_min)}-{min_to_time(sess['end_min'])}",
            "part2_minutes": part2_min,
            "v1_blocks": v1_cmp.blocks,
            "v1_amount_rub": v1_cmp.amount_rub,
            "v2_blocks": v2_cmp.blocks,
            "v2_amount_rub": v2_cmp.amount_rub,
        }
        if req.preview_only:
            return {"preview_only": True, **comparison}

        ts = now_iso()
        part2_ref = f"{sess['ref_code']}-B"
        conn.execute(
            "UPDATE sessions SET end_min = ?, version = ?, updated_at = ? WHERE session_id = ?",
            (split_min, sess["version"] + 1, ts, session_id),
        )
        cur = conn.execute(
            """
            INSERT INTO sessions (
                ref_code, case_id, mentor_code, client_code, session_date,
                start_min, end_min, status, version, parent_session_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'completed', 1, ?, ?, ?)
            """,
            (part2_ref, sess["case_id"], sess["mentor_code"], sess["client_code"], sess["session_date"], split_min, sess["end_min"], session_id, ts, ts),
        )
        log_event(
            conn, req.actor_profile, "session", sess["ref_code"], "split_session",
            f"{min_to_time(sess['start_min'])}-{min_to_time(sess['end_min'])}",
            f"{comparison['part1_slot']} + {comparison['part2_slot']} ({part2_ref})", req.command_id,
        )
        resp = {
            "parent_session_id": session_id,
            "child_session_id": cur.lastrowid,
            "child_ref_code": part2_ref,
            **comparison,
            "message": f"Сеанс {sess['ref_code']} разделён: V1={v1_cmp.amount_rub} руб. ({v1_cmp.blocks} бл.), V2={v2_cmp.amount_rub} руб. ({v2_cmp.blocks} бл.)",
        }
        save_command(conn, req.command_id, req.actor_profile, f"POST /sessions/{session_id}/split", payload, resp)
        return resp
@app.post("/import/csv")
def import_csv_batch(req: ImportCsvRequest):
    payload = req.model_dump()
    with get_conn() as conn:
        cached = check_idempotency(conn, req.command_id, payload)
        if cached:
            return cached
        if "Старший наставник" not in req.actor_profile:
            raise HTTPException(status_code=403, detail="Импорт CSV (Ф-08) разрешён только профилю Старший наставник")

        lines = [ln.strip() for ln in req.csv_text.strip().splitlines() if ln.strip()]
        if len(lines) < 2 or lines[0].lower() != "ref;mentor;client;date;from;to":
            raise HTTPException(status_code=400, detail="Строка 1: неверный заголовок CSV (ожидается ref;mentor;client;date;from;to)")

        parsed_rows = []
        seen_refs = set()
        for line_no, raw_line in enumerate(lines[1:], start=2):
            parts = [p.strip() for p in raw_line.split(";")]
            if len(parts) != 6:
                raise HTTPException(status_code=400, detail=f"Строка {line_no}: ожидалось 6 колонок")
            ref_c, m_c, cl_c, d_s, f_s, t_s = parts
            if not ref_c or ref_c in seen_refs:
                raise HTTPException(status_code=400, detail=f"Строка {line_no}: некорректный или повторяющийся ref '{ref_c}'")
            seen_refs.add(ref_c)

            m_row = conn.execute("SELECT is_active FROM mentors WHERE code = ?", (m_c,)).fetchone()
            if not m_row or m_row["is_active"] != 1:
                raise HTTPException(status_code=400, detail=f"Строка {line_no}: наставник '{m_c}' не найден")
            c_row = conn.execute("SELECT is_active FROM clients WHERE code = ?", (cl_c,)).fetchone()
            if not c_row or c_row["is_active"] != 1:
                raise HTTPException(status_code=400, detail=f"Строка {line_no}: клиент '{cl_c}' не найден")

            try:
                datetime.strptime(d_s, "%Y-%m-%d")
                s_m = time_to_min(f_s)
                e_m = time_to_min(t_s)
                if e_m <= s_m:
                    raise ValueError("время окончания должно быть больше начала")
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"Строка {line_no} ({ref_c}): {exc}")

            if is_day_closed(conn, cl_c, m_c, d_s):
                raise HTTPException(status_code=409, detail=f"Строка {line_no} ({ref_c}): день {d_s} уже закрыт")

            existing_ref = conn.execute("SELECT session_id, mentor_code, client_code, session_date, start_min, end_min FROM sessions WHERE ref_code = ?", (ref_c,)).fetchone()
            if existing_ref:
                if (existing_ref["mentor_code"], existing_ref["client_code"], existing_ref["session_date"], existing_ref["start_min"], existing_ref["end_min"]) != (m_c, cl_c, d_s, s_m, e_m):
                    raise HTTPException(status_code=409, detail=f"Строка {line_no} ({ref_c}): конфликт ключа ref с существующей записью #{existing_ref['session_id']}")
                parsed_rows.append({"line_no": line_no, "ref": ref_c, "mentor": m_c, "client": cl_c, "date": d_s, "start_min": s_m, "end_min": e_m})
                continue
            db_overlap = check_participant_overlap(conn, d_s, m_c, cl_c, s_m, e_m)
            if db_overlap:
                raise HTTPException(status_code=409, detail=f"Строка {line_no} ({ref_c}): {db_overlap}")

            for prev in parsed_rows:
                if prev["date"] == d_s and (prev["mentor"] == m_c or prev["client"] == cl_c):
                    if prev["start_min"] < e_m and s_m < prev["end_min"]:
                        raise HTTPException(status_code=409, detail=f"Строка {line_no} ({ref_c}): наложение со строкой {prev['line_no']} ({prev['ref']})")

            parsed_rows.append({"line_no": line_no, "ref": ref_c, "mentor": m_c, "client": cl_c, "date": d_s, "start_min": s_m, "end_min": e_m})

        ts = now_iso()
        inserted = 0
        skipped = 0
        for item in parsed_rows:
            if conn.execute("SELECT 1 FROM sessions WHERE ref_code = ?", (item["ref"],)).fetchone():
                skipped += 1
                continue
            conn.execute(
                "INSERT INTO sessions (ref_code, mentor_code, client_code, session_date, start_min, end_min, status, version, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'completed', 1, ?, ?)",
                (item["ref"], item["mentor"], item["client"], item["date"], item["start_min"], item["end_min"], ts, ts),
            )
            inserted += 1

        log_event(conn, req.actor_profile, "csv_import", req.command_id, "import_csv", "none", f"inserted={inserted};skipped={skipped}", req.command_id)
        resp = {"inserted": inserted, "skipped": skipped, "total_rows": len(parsed_rows), "message": f"Импорт CSV завершён: добавлено {inserted}, пропущено повторных {skipped}"}
        save_command(conn, req.command_id, req.actor_profile, "POST /import/csv", payload, resp)
        return resp

@app.post("/reports/snapshots")
def save_report_snapshot(req: SaveSnapshotRequest):
    payload = req.model_dump()
    f_code = req.filter_code.strip().upper()
    if not f_code:
        raise HTTPException(status_code=400, detail="Укажите код отбора (например, REP-01)")
    with get_conn() as conn:
        cached = check_idempotency(conn, req.command_id, payload)
        if cached:
            return cached

        sql = "SELECT ref_code, mentor_code, client_code, session_date, start_min, end_min, status FROM sessions WHERE status != 'cancelled'"
        params = []
        if req.mentor_code.strip():
            sql += " AND mentor_code = ?"
            params.append(req.mentor_code.strip())
        if req.date_from.strip():
            sql += " AND session_date >= ?"
            params.append(req.date_from.strip())
        if req.date_to.strip():
            sql += " AND session_date <= ?"
            params.append(req.date_to.strip())
        sql += " ORDER BY session_date, start_min, session_id"

        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
        existing = conn.execute("SELECT snapshot_version FROM saved_report_filters WHERE filter_code = ?", (f_code,)).fetchone()
        snap_ver = (existing["snapshot_version"] + 1) if existing else 1
        ts = now_iso()

        conn.execute(
            """
            INSERT INTO saved_report_filters (filter_code, mentor_code, date_from, date_to, snapshot_version, snapshot_json, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(filter_code) DO UPDATE SET
                mentor_code = excluded.mentor_code, date_from = excluded.date_from, date_to = excluded.date_to,
                snapshot_version = excluded.snapshot_version, snapshot_json = excluded.snapshot_json,
                created_by = excluded.created_by, created_at = excluded.created_at
            """,
            (f_code, req.mentor_code.strip(), req.date_from.strip(), req.date_to.strip(), snap_ver, json.dumps(rows, ensure_ascii=False), req.actor_profile, ts),
        )
        log_event(conn, req.actor_profile, "report_snapshot", f_code, "save_snapshot", "none", f"v.{snap_ver};rows={len(rows)}", req.command_id)
        resp = {"filter_code": f_code, "snapshot_version": snap_ver, "rows_count": len(rows), "message": f"Снимок отбора {f_code} (v.{snap_ver}) сохранён ({len(rows)} строк)"}
        save_command(conn, req.command_id, req.actor_profile, "POST /reports/snapshots", payload, resp)
        return resp

@app.get("/reports/export/{filter_code}")
def export_report_csv(filter_code: str, actor_profile: str = "Старший наставник"):
    if "Старший наставник" not in actor_profile:
        raise HTTPException(status_code=403, detail="Выгрузка сводки CSV (Ф-09) разрешена только Старшему наставнику")
    f_code = filter_code.strip().upper()
    with get_conn() as conn:
        snap = conn.execute("SELECT * FROM saved_report_filters WHERE filter_code = ?", (f_code,)).fetchone()
        if not snap:
            raise HTTPException(status_code=404, detail=f"Код отбора '{f_code}' не найден")
        rows = json.loads(snap["snapshot_json"])

        csv_lines = ["filter_code;snapshot_version;ref;mentor;client;date;from;to;minutes;blocks_v2;amount_rub_v2"]
        total_min = 0
        for r in rows:
            mins = r["end_min"] - r["start_min"]
            total_min += mins
            c_row = calculate_day_billing([mins], rule_version="V2")
            csv_lines.append(
                f"{f_code};{snap['snapshot_version']};{r['ref_code']};{r['mentor_code']};{r['client_code']};"
                f"{r['session_date']};{min_to_time(r['start_min'])};{min_to_time(r['end_min'])};{mins};{c_row.blocks};{c_row.amount_rub}"
            )
        day_calc = calculate_day_billing([total_min], rule_version="V2") if total_min > 0 else None
        return {
            "filter_code": f_code,
            "snapshot_version": snap["snapshot_version"],
            "rows_count": len(rows),
            "total_minutes": total_min,
            "total_blocks_v2": day_calc.blocks if day_calc else 0,
            "total_amount_rub_v2": day_calc.amount_rub if day_calc else 0,
            "csv_content": "\n".join(csv_lines),
        }
if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)