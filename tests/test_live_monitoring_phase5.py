import pytest
import os
import time
import numpy as np
from fastapi.testclient import TestClient

from backend.app.main import app, ADMIN_PASSWORD
from backend.app.db import init_db, create_session, get_session, reap_stale_sessions, add_event
from backend.app.evidence import TemporalConfirmationGate, face_analyzer

TEST_DB = "test_phase5_monitoring.db"

@pytest.fixture(autouse=True)
def setup_test_db():
    os.environ["DB_PATH"] = TEST_DB
    os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"
    init_db(TEST_DB)
    import sqlite3
    with sqlite3.connect(TEST_DB) as conn:
        for tbl in ("events_v3", "sessions_v3"):
            try:
                conn.execute(f"DELETE FROM {tbl}")
            except sqlite3.OperationalError:
                pass
        conn.commit()
    yield
    if os.path.exists(TEST_DB):
        try:
            os.remove(TEST_DB)
        except OSError:
            pass

def test_temporal_confirmation_gate_logic():
    """
    Verifies the Human-in-the-Loop Confirmation Gate:
    Requires >= 3 positive detections within 5 seconds before triggering confirmed alert.
    """
    gate = TemporalConfirmationGate(required_detections=3, window_seconds=5.0)
    sid = "test-session-gate-1"

    t0 = 1000.0
    # Detection 1 at t0 -> False
    assert gate.register_detection(sid, "phone_detected", now=t0) is False

    # Detection 2 at t0 + 2s -> False
    assert gate.register_detection(sid, "phone_detected", now=t0 + 2.0) is False

    # Detection 3 at t0 + 4s -> True (3 detections within 4s <= 5s window)
    assert gate.register_detection(sid, "phone_detected", now=t0 + 4.0) is True

    # Now test detection decay over time (> 5s window)
    sid2 = "test-session-gate-decay"
    gate.reset(sid2)
    # Detection 1 at t0
    assert gate.register_detection(sid2, "phone_detected", now=t0) is False
    # Detection 2 at t0 + 1s
    assert gate.register_detection(sid2, "phone_detected", now=t0 + 1.0) is False
    # Next detection at t0 + 7s (window expired for previous detections)
    assert gate.register_detection(sid2, "phone_detected", now=t0 + 7.0) is False

def test_reap_stale_sessions():
    """Verifies that abandoned sessions older than max_age_hours are auto-closed."""
    # Create active session
    sess = create_session("Stale Candidate", "CS101", db_path=TEST_DB)
    sid = sess["id"]
    
    # Session started just now should NOT be reaped
    reaped = reap_stale_sessions(max_age_hours=2.0, db_path=TEST_DB)
    assert reaped == 0
    s_fresh = get_session(sid, db_path=TEST_DB)
    assert s_fresh["status"] == "active"

    # Simulate old started_at (3 hours ago)
    import sqlite3
    conn = sqlite3.connect(TEST_DB)
    conn.execute("UPDATE sessions_v3 SET started_at = '2026-10-10 10:00:00' WHERE id = ?", (sid,))
    conn.commit()
    conn.close()

    # Now reap_stale_sessions should auto-abandon it
    reaped_now = reap_stale_sessions(max_age_hours=2.0, db_path=TEST_DB)
    assert reaped_now == 1
    s_reaped = get_session(sid, db_path=TEST_DB)
    assert s_reaped["status"] == "abandoned"

def test_invigilator_remote_controls_and_live_frames():
    """Verifies remote invigilator endpoints: live-frames, pause, message, and terminate."""
    client = TestClient(app)
    sess = create_session("Live Monitored Student", "CS101", db_path=TEST_DB)
    sid = sess["id"]
    headers = {"Authorization": f"Bearer {ADMIN_PASSWORD}"}

    # 1. Test live frames endpoint
    res_frames = client.get("/api/sessions/live-frames")
    assert res_frames.status_code == 200
    assert isinstance(res_frames.json(), dict)

    # 2. Test pause endpoint
    res_pause = client.post(f"/api/session/{sid}/pause", headers=headers)
    assert res_pause.status_code == 200
    assert res_pause.json()["status"] == "paused"

    # 3. Test message dispatch endpoint
    res_msg = client.post(
        f"/api/session/{sid}/message",
        json={"message": "Please adjust your camera to keep face centered."},
        headers=headers
    )
    assert res_msg.status_code == 200
    assert res_msg.json()["status"] == "sent"

    # 4. Test terminate endpoint
    res_term = client.post(
        f"/api/session/{sid}/terminate",
        json={"reason": "Candidate observed using external resources."},
        headers=headers
    )
    assert res_term.status_code == 200
    assert res_term.json()["status"] == "terminated"
    
    # Verify session marked flagged in database
    s = get_session(sid, db_path=TEST_DB)
    assert s["status"] == "flagged"
    assert s["cheating_status"] == "cheated"
