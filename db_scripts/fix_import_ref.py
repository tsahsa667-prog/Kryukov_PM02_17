from pathlib import Path

p = Path("api_service/server.py")
txt = p.read_text(encoding="utf-8")

old = "            db_overlap = check_participant_overlap(conn, d_s, m_c, cl_c, s_m, e_m)"
new = """            existing_ref = conn.execute("SELECT session_id, mentor_code, client_code, session_date, start_min, end_min FROM sessions WHERE ref_code = ?", (ref_c,)).fetchone()
            if existing_ref:
                if (existing_ref["mentor_code"], existing_ref["client_code"], existing_ref["session_date"], existing_ref["start_min"], existing_ref["end_min"]) != (m_c, cl_c, d_s, s_m, e_m):
                    raise HTTPException(status_code=409, detail=f"Строка {line_no} ({ref_c}): конфликт ключа ref с существующей записью #{existing_ref['session_id']}")
                parsed_rows.append({"line_no": line_no, "ref": ref_c, "mentor": m_c, "client": cl_c, "date": d_s, "start_min": s_m, "end_min": e_m})
                continue
            db_overlap = check_participant_overlap(conn, d_s, m_c, cl_c, s_m, e_m)"""

assert old in txt, "Строка не найдена!"
txt = txt.replace(old, new, 1)
p.write_text(txt, encoding="utf-8")
print("Правка повторного импорта по ref успешно внесена!")
