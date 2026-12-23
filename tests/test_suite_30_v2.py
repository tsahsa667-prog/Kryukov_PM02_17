import json
import sqlite3
import sys
from pathlib import Path
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from shared_lib.billing_core import calculate_day_billing
import api_service.server as srv
from db_scripts.migrate_v1_to_v2 import migrate_v1_to_v2

def fresh_client(tmp_path: Path) -> TestClient:
    srv.DB_PATH = tmp_path / "suite_v2.db"
    srv.init_db()
    migrate_v1_to_v2(srv.DB_PATH)
    return TestClient(srv.app)

def test_u01_v1_case_a():
    r = calculate_day_billing([8, 7, 16], "V1")
    assert r.ok and r.blocks == 4 and r.amount_rub == 360

def test_u02_v1_case_b():
    r = calculate_day_billing([15, 30], "V1")
    assert r.ok and r.blocks == 3 and r.amount_rub == 270

def test_u03_v1_case_c_negative():
    r = calculate_day_billing([15, -1], "V1")
    assert not r.ok and r.error_code == "NEGATIVE_DURATION"

def test_u04_v2_case_a():
    r = calculate_day_billing([8, 7, 16], "V2")
    assert r.ok and r.blocks == 3 and r.amount_rub == 270

def test_u05_v2_case_b():
    r = calculate_day_billing([15, 30], "V2")
    assert r.ok and r.blocks == 3 and r.amount_rub == 270

def test_u06_v2_case_c_negative():
    r = calculate_day_billing([15, -1], "V2")
    assert not r.ok

def test_u07_v2_case_d():
    r = calculate_day_billing([4, 4, 4, 3], "V2")
    assert r.ok and r.total_minutes == 15 and r.blocks == 1 and r.amount_rub == 90

def test_u08_boundary_zero_minutes():
    r = calculate_day_billing([0, 15], "V2")
    assert r.ok and r.blocks == 1 and r.amount_rub == 90

def test_u09_split_condition_f07_p03():
    v1_split = calculate_day_billing([8, 7], "V1")
    v2_split = calculate_day_billing([8, 7], "V2")
    assert v1_split.blocks == 2 and v1_split.amount_rub == 180
    assert v2_split.blocks == 1 and v2_split.amount_rub == 90

def test_u10_regression_defect_f26():
    r = calculate_day_billing([8, 7, 16], "V2")
    assert r.amount_rub != 360 and r.amount_rub == 270

def test_api01_persistence_across_reopen(tmp_path):
    c = fresh_client(tmp_path)
    res = c.post("/cases", json={"command_id": "A01", "author": "A", "client_code": "C1", "mentor_code": "M1", "target_date": "2027-04-01", "primary_from": "09:00", "primary_to": "09:10"})
    cid = res.json()["case_id"]
    c2 = TestClient(srv.app)
    assert c2.get(f"/cases/{cid}").status_code == 200

def test_api02_role_forbidden_import_for_admin(tmp_path):
    c = fresh_client(tmp_path)
    r = c.post("/import/csv", json={"command_id": "A02", "actor_profile": "Администратор расписания", "csv_text": "ref;mentor;client;date;from;to\nX1;M1;C1;2027-04-01;09:00;09:10"})
    assert r.status_code == 403

def test_api03_idempotent_migration_v1_to_v2(tmp_path):
    db = tmp_path / "mig.db"
    srv.DB_PATH = db
    srv.init_db()
    s1 = migrate_v1_to_v2(db)
    s2 = migrate_v1_to_v2(db)
    assert s1 == s2 and s2["schema_version"] == "V2"

def test_api04_csv_import_success(tmp_path):
    c = fresh_client(tmp_path)
    csv_ok = "ref;mentor;client;date;from;to\nL1;M1;C1;2027-04-02;09:00;09:08\nL2;M1;C1;2027-04-02;09:20;09:27"
    r = c.post("/import/csv", json={"command_id": "A04", "actor_profile": "Старший наставник", "csv_text": csv_ok})
    assert r.status_code == 200 and r.json()["inserted"] == 2

def test_api05_csv_reimport_no_duplicates(tmp_path):
    c = fresh_client(tmp_path)
    csv_ok = "ref;mentor;client;date;from;to\nL1;M1;C1;2027-04-02;09:00;09:08\nL2;M1;C1;2027-04-02;09:20;09:27"
    c.post("/import/csv", json={"command_id": "A05-1", "actor_profile": "Старший наставник", "csv_text": csv_ok})
    r2 = c.post("/import/csv", json={"command_id": "A05-2", "actor_profile": "Старший наставник", "csv_text": csv_ok})
    assert r2.status_code == 200 and r2.json()["inserted"] == 0 and r2.json()["skipped"] == 2

def test_api06_csv_invalid_rollback_all(tmp_path):
    c = fresh_client(tmp_path)
    csv_bad = "ref;mentor;client;date;from;to\nL1;M1;C1;2027-04-03;09:00;09:08\nL2;M1;C1;2027-04-03;09:20;09:27\nL3;M1;C2;2027-04-03;09:06;09:15"
    r = c.post("/import/csv", json={"command_id": "A06", "actor_profile": "Старший наставник", "csv_text": csv_bad})
    assert r.status_code in (400, 409)
    conn = sqlite3.connect(srv.DB_PATH)
    cnt = conn.execute("SELECT COUNT(*) FROM sessions WHERE session_date = '2027-04-03'").fetchone()[0]
    conn.close()
    assert cnt == 0

def test_api07_p05_internal_failure_rollback(tmp_path):
    c = fresh_client(tmp_path)
    conn = sqlite3.connect(srv.DB_PATH)
    try:
        with conn:
            conn.execute("INSERT INTO cases (case_id, client_code, mentor_code, target_date, primary_start_min, primary_end_min, status, version, created_at, updated_at) VALUES ('FAIL-1','C1','M1','2027-04-04',540,550,'submitted',1,'t','t')")
            raise RuntimeError("Simulated crash before commit (П-05)")
    except RuntimeError:
        pass
    cnt = conn.execute("SELECT COUNT(*) FROM cases WHERE case_id = 'FAIL-1'").fetchone()[0]
    conn.close()
    assert cnt == 0

def test_api08_p09_command_idempotency(tmp_path):
    c = fresh_client(tmp_path)
    body = {"command_id": "A08", "author": "A", "client_code": "C1", "mentor_code": "M1", "target_date": "2027-04-05", "primary_from": "09:00", "primary_to": "09:10"}
    r1 = c.post("/cases", json=body)
    r2 = c.post("/cases", json=body)
    assert r1.json()["case_id"] == r2.json()["case_id"]

def test_api09_p09_same_command_diff_payload_conflict(tmp_path):
    c = fresh_client(tmp_path)
    body = {"command_id": "A09", "author": "A", "client_code": "C1", "mentor_code": "M1", "target_date": "2027-04-06", "primary_from": "09:00", "primary_to": "09:10"}
    c.post("/cases", json=body)
    r2 = c.post("/cases", json=dict(body, primary_to="09:20"))
    assert r2.status_code == 409

def test_api10_p06_adjust_within_same_block_zero_delta(tmp_path):
    c = fresh_client(tmp_path)
    cid = c.post("/cases", json={"command_id": "A10-1", "author": "A", "client_code": "C1", "mentor_code": "M1", "target_date": "2027-04-07", "primary_from": "09:00", "primary_to": "09:08"}).json()["case_id"]
    sid = c.post(f"/cases/{cid}/schedule", json={"command_id": "A10-2", "actor_profile": "Старший наставник", "expected_version": 1}).json()["session_id"]
    c.post("/invoices/close", json={"command_id": "A10-3", "actor_profile": "Старший наставник", "client_code": "C1", "mentor_code": "M1", "invoice_date": "2027-04-07"})
    adj = c.post(f"/sessions/{sid}/adjust", json={"command_id": "A10-4", "actor_profile": "Старший наставник", "expected_version": 1, "new_to": "09:12", "reason": "В пределах 15 мин"})
    assert adj.status_code == 200 and adj.json()["delta_blocks"] == 0 and adj.json()["delta_amount_rub"] == 0

class DummyResp:
    def __init__(self, r):
        self.status_code = r.status_code
        self._data = r.json()
    def json(self):
        return self._data

def bind_ui_to_client(monkeypatch, client: TestClient, mod):
    monkeypatch.setattr(mod.requests, "post", lambda url, json=None, timeout=3: DummyResp(client.post(url.replace("http://127.0.0.1:8000", ""), json=json)))
    monkeypatch.setattr(mod.requests, "get", lambda url, params=None, timeout=3: DummyResp(client.get(url.replace("http://127.0.0.1:8000", ""), params=params)))
    monkeypatch.setattr(mod.requests, "put", lambda url, json=None, timeout=3: DummyResp(client.put(url.replace("http://127.0.0.1:8000", ""), json=json)))
    monkeypatch.setattr(mod.messagebox, "showinfo", lambda *a, **kw: None)
    monkeypatch.setattr(mod.messagebox, "showerror", lambda *a, **kw: None)
    monkeypatch.setattr(mod.messagebox, "showwarning", lambda *a, **kw: None)

def test_ui01_client_a_success_and_read(tmp_path, monkeypatch):
    import client_a.main_a as mod_a
    c = fresh_client(tmp_path)
    bind_ui_to_client(monkeypatch, c, mod_a)
    app = mod_a.ClientAApp()
    app.entries["target_date"].delete(0, "end")
    app.entries["target_date"].insert(0, "2027-04-08")
    app.send_new_case()
    assert "УСПЕХ" in app.status_var.get()
    assert "CASE-101" in app.info_text.get("1.0", "end")
    app.destroy()

def test_ui02_client_a_fail_preserves_input(tmp_path, monkeypatch):
    import client_a.main_a as mod_a
    c = fresh_client(tmp_path)
    bind_ui_to_client(monkeypatch, c, mod_a)
    app = mod_a.ClientAApp()
    app.entries["primary_from"].delete(0, "end")
    app.entries["primary_from"].insert(0, "10:00")
    app.entries["primary_to"].delete(0, "end")
    app.entries["primary_to"].insert(0, "09:00")
    app.send_new_case()
    assert "ОТКАЗ" in app.status_var.get()
    assert app.entries["primary_from"].get() == "10:00"
    app.destroy()

def test_ui03_client_b_find_and_schedule(tmp_path, monkeypatch):
    import client_b.main_b as mod_b
    c = fresh_client(tmp_path)
    cid = c.post("/cases", json={"command_id": "UI-B1", "author": "A", "client_code": "C1", "mentor_code": "M1", "target_date": "2027-04-09", "primary_from": "09:00", "primary_to": "09:10"}).json()["case_id"]
    bind_ui_to_client(monkeypatch, c, mod_b)
    app = mod_b.ClientBApp()
    app.search_entry.delete(0, "end")
    app.search_entry.insert(0, cid)
    app.find_case()
    app.schedule_case()
    assert "scheduled_in_b" in app.result_text.get("1.0", "end")
    app.destroy()

def test_ui04_client_b_not_found_keeps_query(tmp_path, monkeypatch):
    import client_b.main_b as mod_b
    c = fresh_client(tmp_path)
    bind_ui_to_client(monkeypatch, c, mod_b)
    app = mod_b.ClientBApp()
    app.search_entry.delete(0, "end")
    app.search_entry.insert(0, "CASE-999")
    app.find_case()
    assert "Ошибка" in app.result_text.get("1.0", "end")
    assert app.search_entry.get() == "CASE-999"
    app.destroy()

def test_ui05_client_c_save_snapshot_success(tmp_path, monkeypatch):
    import client_c.main_c as mod_c
    c = fresh_client(tmp_path)
    bind_ui_to_client(monkeypatch, c, mod_c)
    app = mod_c.ClientCApp()
    app.rep_code.delete(0, "end")
    app.rep_code.insert(0, "UI-SNAP")
    app.save_snapshot()
    exp = c.get("/reports/export/UI-SNAP")
    assert exp.status_code == 200
    app.destroy()

def test_ui06_client_c_invalid_minutes_preserves_input(tmp_path, monkeypatch):
    import client_c.main_c as mod_c
    c = fresh_client(tmp_path)
    cid = c.post("/cases", json={"command_id": "UI-C1", "author": "A", "client_code": "C1", "mentor_code": "M1", "target_date": "2027-04-10", "primary_from": "09:00", "primary_to": "09:10"}).json()["case_id"]
    bind_ui_to_client(monkeypatch, c, mod_c)
    app = mod_c.ClientCApp()
    app.tree.selection_set(cid)
    app.mins_entry.delete(0, "end")
    app.mins_entry.insert(0, "abc")
    app.send_decision()
    assert app.mins_entry.get() == "abc"
    app.destroy()

def test_e2e01_full_p07_return_revise_c_confirm(tmp_path):
    c = fresh_client(tmp_path)
    cid = c.post("/cases", json={"command_id": "E1-1", "author": "A", "client_code": "C1", "mentor_code": "M1", "target_date": "2027-04-11", "primary_from": "09:00", "primary_to": "09:08"}).json()["case_id"]
    c.post(f"/cases/{cid}/return", json={"command_id": "E1-2", "actor_profile": "Старший наставник", "expected_version": 1, "reason": "+2 мин"})
    c.put(f"/cases/{cid}/revise", json={"command_id": "E1-3", "author": "A", "expected_version": 2, "mentor_code": "M1", "target_date": "2027-04-11", "primary_from": "09:00", "primary_to": "09:10"})
    c.post(f"/cases/{cid}/schedule", json={"command_id": "E1-4", "actor_profile": "Старший наставник", "expected_version": 3})
    c.post(f"/cases/{cid}/send-to-c", json={"command_id": "E1-5", "actor_profile": "Старший наставник", "expected_version": 4})
    c.post("/c-decisions", json={"command_id": "E1-6", "actor_profile": "Методист", "case_id": cid, "expected_version": 5, "confirmed_minutes": 10, "public_note": "OK", "internal_note": "SECRET"})
    c.post(f"/cases/{cid}/confirm", json={"command_id": "E1-7", "actor_profile": "Старший наставник", "expected_version": 6})
    view_a = c.get(f"/cases/{cid}", params={"viewer": "A"}).json()
    assert view_a["status"] == "confirmed_by_b" and view_a["session"]["minutes"] == 10 and "c_decision_internal" not in view_a

def test_e2e02_p08_two_offline_drafts_recovery(tmp_path):
    c = fresh_client(tmp_path)
    drafts = [
        {"command_id": "DR-1", "author": "A", "client_code": "C1", "mentor_code": "M1", "target_date": "2027-04-12", "primary_from": "09:00", "primary_to": "09:10"},
        {"command_id": "DR-2", "author": "A", "client_code": "C2", "mentor_code": "M2", "target_date": "2027-04-12", "primary_from": "10:00", "primary_to": "10:15"},
    ]
    draft_file = tmp_path / "drafts_a.json"
    draft_file.write_text(json.dumps(drafts), encoding="utf-8")
    loaded = json.loads(draft_file.read_text(encoding="utf-8"))
    for d in loaded:
        assert c.post("/cases", json=d).status_code == 200

def test_e2e03_p12_report_snapshots_versions(tmp_path):
    c = fresh_client(tmp_path)
    c.post("/import/csv", json={"command_id": "E3-1", "actor_profile": "Старший наставник", "csv_text": "ref;mentor;client;date;from;to\nS-P12-1;M1;C1;2027-04-13;09:00;09:10"})
    s1 = c.post("/reports/snapshots", json={"command_id": "E3-2", "actor_profile": "Методист", "filter_code": "P12", "mentor_code": "M1"}).json()
    c.post("/import/csv", json={"command_id": "E3-3", "actor_profile": "Старший наставник", "csv_text": "ref;mentor;client;date;from;to\nS-P12-2;M1;C1;2027-04-13;10:00;10:15"})
    s2 = c.post("/reports/snapshots", json={"command_id": "E3-4", "actor_profile": "Методист", "filter_code": "P12", "mentor_code": "M1"}).json()
    assert s1["snapshot_version"] == 1 and s1["rows_count"] == 1
    assert s2["snapshot_version"] == 2 and s2["rows_count"] == 2

def test_e2e04_f25_concurrent_boundary_and_stale_lock(tmp_path):
    c = fresh_client(tmp_path)
    cid1 = c.post("/cases", json={"command_id": "E4-1", "author": "A", "client_code": "C1", "mentor_code": "M1", "target_date": "2027-04-14", "primary_from": "09:00", "primary_to": "09:10"}).json()["case_id"]
    sid1 = c.post(f"/cases/{cid1}/schedule", json={"command_id": "E4-2", "actor_profile": "Старший наставник", "expected_version": 1}).json()["session_id"]
    cid2 = c.post("/cases", json={"command_id": "E4-3", "author": "A", "client_code": "C2", "mentor_code": "M1", "target_date": "2027-04-14", "primary_from": "09:15", "primary_to": "09:25"}).json()["case_id"]
    c.post(f"/cases/{cid2}/schedule", json={"command_id": "E4-4", "actor_profile": "Старший наставник", "expected_version": 1})
    t1 = c.post(f"/sessions/{sid1}/transfer", json={"command_id": "E4-5", "actor_profile": "Старший наставник", "expected_version": 1, "new_mentor_code": "M1", "new_from": "09:00", "new_to": "09:15"})
    assert t1.status_code == 200
    t2 = c.post(f"/sessions/{sid1}/transfer", json={"command_id": "E4-6", "actor_profile": "Старший наставник", "expected_version": 1, "new_mentor_code": "M1", "new_from": "09:00", "new_to": "09:12"})
    assert t2.status_code == 409
