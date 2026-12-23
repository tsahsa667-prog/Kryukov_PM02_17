from pathlib import Path

p = Path("api_service/server.py")
txt = p.read_text(encoding="utf-8")

txt = txt.replace('version="V1"', 'version="V2"')
txt = txt.replace('"schema_version": "V1"', '"schema_version": "V2"')
txt = txt.replace('rule_version="V1"', 'rule_version="V2"')
txt = txt.replace("'V1', ?, ?, ?, 'closed'", "'V2', ?, ?, ?, 'closed'")

adjust_block = '''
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
'''

if "adjust_closed_session" not in txt:
    txt = txt.replace('if __name__ == "__main__":', adjust_block + '\nif __name__ == "__main__":')
    p.write_text(txt, encoding="utf-8")
    print("Сервер успешно обновлён до V2 с поддержкой Ф-05 и Ф-06!")
else:
    print("Маршрут корректировки уже добавлен.")
