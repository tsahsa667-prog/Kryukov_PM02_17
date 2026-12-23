import sys
from pathlib import Path
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import api_service.server as srv

def make_test_client(tmp_path: Path) -> TestClient:
    srv.DB_PATH = tmp_path / "test_v1.db"
    srv.init_db()
    return TestClient(srv.app)

def test_p01_overlap_then_exact_touch_and_closed_day_lock(tmp_path):
    client = make_test_client(tmp_path)

    r1 = client.post("/cases", json={
        "command_id": "T-P01-1",
        "author": "Слушатель (C1)",
        "client_code": "C1",
        "mentor_code": "M1",
        "target_date": "2027-02-10",
        "primary_from": "09:00",
        "primary_to": "09:15",
    })
    assert r1.status_code == 200
    c1_id = r1.json()["case_id"]

    s1 = client.post(f"/cases/{c1_id}/schedule", json={
        "command_id": "T-P01-2",
        "actor_profile": "Старший наставник",
        "expected_version": 1,
        "mark_completed": True,
    })
    assert s1.status_code == 200

    r2 = client.post("/cases", json={
        "command_id": "T-P01-3",
        "author": "Слушатель (C2)",
        "client_code": "C2",
        "mentor_code": "M1",
        "target_date": "2027-02-10",
        "primary_from": "09:10",
        "primary_to": "09:30",
    })
    assert r2.status_code == 200
    c2_id = r2.json()["case_id"]

    s2_fail = client.post(f"/cases/{c2_id}/schedule", json={
        "command_id": "T-P01-4",
        "actor_profile": "Старший наставник",
        "expected_version": 1,
        "mark_completed": True,
    })
    assert s2_fail.status_code == 409
    assert "Пересечение интервалов" in s2_fail.json()["detail"]

    rev2 = client.put(f"/cases/{c2_id}/revise", json={
        "command_id": "T-P01-5",
        "author": "Слушатель (C2)",
        "expected_version": 1,
        "mentor_code": "M1",
        "target_date": "2027-02-10",
        "primary_from": "09:15",
        "primary_to": "09:30",
    })
    assert rev2.status_code == 200

    s2_ok = client.post(f"/cases/{c2_id}/schedule", json={
        "command_id": "T-P01-6",
        "actor_profile": "Старший наставник",
        "expected_version": 2,
        "mark_completed": True,
    })
    assert s2_ok.status_code == 200
    sess2_id = s2_ok.json()["session_id"]

    inv = client.post("/invoices/close", json={
        "command_id": "T-P01-7",
        "actor_profile": "Старший наставник",
        "client_code": "C2",
        "mentor_code": "M1",
        "invoice_date": "2027-02-10",
    })
    assert inv.status_code == 200
    assert inv.json()["blocks"] == 1
    assert inv.json()["amount_rub"] == 90

    tr_blocked = client.post(f"/sessions/{sess2_id}/transfer", json={
        "command_id": "T-P01-8",
        "actor_profile": "Старший наставник",
        "expected_version": 1,
        "new_mentor_code": "M2",
        "new_from": "12:00",
        "new_to": "12:15",
    })
    assert tr_blocked.status_code == 409
    assert "закрыт" in tr_blocked.json()["detail"].lower()

def test_p09_command_idempotency_and_payload_conflict(tmp_path):
    client = make_test_client(tmp_path)
    body = {
        "command_id": "CMD-DUP-1",
        "author": "Слушатель (C1)",
        "client_code": "C1",
        "mentor_code": "M1",
        "target_date": "2027-02-11",
        "primary_from": "14:00",
        "primary_to": "14:15",
    }
    first = client.post("/cases", json=body)
    assert first.status_code == 200

    second = client.post("/cases", json=body)
    assert second.status_code == 200
    assert second.json()["case_id"] == first.json()["case_id"]

    modified = dict(body, primary_to="14:30")
    third = client.post("/cases", json=modified)
    assert third.status_code == 409

def test_p10_optimistic_locking_stale_version(tmp_path):
    client = make_test_client(tmp_path)
    r = client.post("/cases", json={
        "command_id": "CMD-OPT-1",
        "author": "Слушатель (C1)",
        "client_code": "C1",
        "mentor_code": "M1",
        "target_date": "2027-02-12",
        "primary_from": "15:00",
        "primary_to": "15:10",
    })
    cid = r.json()["case_id"]

    ok1 = client.post(f"/cases/{cid}/return", json={
        "command_id": "CMD-OPT-2",
        "actor_profile": "Старший наставник",
        "expected_version": 1,
        "reason": "Первая правка",
    })
    assert ok1.status_code == 200

    stale = client.post(f"/cases/{cid}/schedule", json={
        "command_id": "CMD-OPT-3",
        "actor_profile": "Администратор расписания",
        "expected_version": 1,
    })
    assert stale.status_code == 409
    assert "Устаревшая версия" in stale.json()["detail"]
