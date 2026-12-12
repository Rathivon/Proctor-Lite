import pytest
import os
import tempfile
from fastapi.testclient import TestClient

from backend.app.main import app, ADMIN_PASSWORD
from backend.app.db import init_db

@pytest.fixture
def client():
    # Use a temporary database for testing
    db_file = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    db_path = db_file.name
    db_file.close()

    os.environ["DB_PATH"] = db_path
    init_db(db_path)

    with TestClient(app) as c:
        yield c

    if os.path.exists(db_path):
        try:
            os.remove(db_path)
        except OSError:
            pass

def test_login_and_session_flow(client):
    # Test candidate login validation
    bad_res = client.post("/api/login", json={"candidate_name": "", "exam_code": "CS101"})
    assert bad_res.status_code == 400

    # Test successful candidate login
    res = client.post("/api/login", json={"candidate_name": "John Doe", "exam_code": "CS101"})
    assert res.status_code == 200
    data = res.json()
    assert "id" in data
    session_id = data["id"]
    assert data["candidate_name"] == "John Doe"
    assert data["exam_code"] == "CS101"
    assert data["status"] == "active"

    # Log client event - tab switch
    ev_res = client.post(f"/api/session/{session_id}/event", json={"event_type": "tab_switch", "detail": "User switched tabs"})
    assert ev_res.status_code == 200
    ev_data = ev_res.json()
    assert ev_data["status"] == "success"
    assert ev_data["risk_score"] == 2.0

    # Log audio anomaly event
    audio_ev = client.post(f"/api/session/{session_id}/event", json={"event_type": "audio_anomaly", "detail": "High noise spike"})
    assert audio_ev.status_code == 200
    assert audio_ev.json()["risk_score"] == 4.5

    # Log shortcut attempt event
    shortcut_ev = client.post(f"/api/session/{session_id}/event", json={"event_type": "shortcut_attempt", "detail": "Alt+Tab blocked"})
    assert shortcut_ev.status_code == 200
    assert shortcut_ev.json()["risk_score"] == 6.5

    # Get session details with admin bearer auth
    detail_res = client.get(f"/api/sessions/{session_id}", headers={"Authorization": f"Bearer {ADMIN_PASSWORD}"})
    assert detail_res.status_code == 200
    detail_data = detail_res.json()
    assert detail_data["session"]["id"] == session_id
    assert len(detail_data["events"]) == 3

    # Test overview stats endpoint
    stats_res = client.get("/api/stats", headers={"Authorization": f"Bearer {ADMIN_PASSWORD}"})
    assert stats_res.status_code == 200
    stats_data = stats_res.json()
    assert stats_data["total_sessions"] == 1
    assert stats_data["active_sessions"] == 1

    # End session
    end_res = client.post(f"/api/session/{session_id}/end")
    assert end_res.status_code == 200
    assert end_res.json()["status"] == "completed"

    # Get HTML report
    rep_res = client.get(f"/api/sessions/{session_id}/report?format=html", headers={"Authorization": f"Bearer {ADMIN_PASSWORD}"})
    assert rep_res.status_code == 200
    assert "ProctorLite Session Report" in rep_res.text

    # Get PDF report
    pdf_res = client.get(f"/api/sessions/{session_id}/report?format=pdf", headers={"Authorization": f"Bearer {ADMIN_PASSWORD}"})
    assert pdf_res.status_code == 200

def test_admin_auth_unauthorized(client):
    # Test unauthenticated access to admin endpoints
    res = client.get("/api/sessions")
    assert res.status_code == 401

    res_invalid = client.get("/api/sessions", headers={"Authorization": "Bearer wrongpassword"})
    assert res_invalid.status_code == 401
