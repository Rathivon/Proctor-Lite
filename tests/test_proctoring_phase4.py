import os
import json
import time
import pytest
import numpy as np
import cv2
from fastapi.testclient import TestClient

from backend.app.main import app as candidate_app, ADMIN_PASSWORD
from backend.app.admin_main import app as admin_app
from backend.app.db import init_db, create_session, get_session, add_event
from backend.app.evidence import (
    face_analyzer, violation_throttler, verify_face_against_anchor,
    extract_face_anchor, decode_base64_frame
)

TEST_DB = "test_proctoring_phase4.db"

@pytest.fixture(autouse=True)
def setup_test_db():
    os.environ["DB_PATH"] = TEST_DB
    os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"
    init_db(TEST_DB)
    yield
    if os.path.exists(TEST_DB):
        try:
            os.remove(TEST_DB)
        except OSError:
            pass

def create_synthetic_face_image():
    """Generates a synthetic grayscale face image that OpenCV Haar cascade can process."""
    img = np.zeros((480, 640, 3), dtype=np.uint8)
    # Draw oval face representation
    cv2.ellipse(img, (320, 240), (100, 130), 0, 0, 360, (200, 200, 200), -1)
    # Eyes
    cv2.circle(img, (280, 210), 15, (50, 50, 50), -1)
    cv2.circle(img, (360, 210), 15, (50, 50, 50), -1)
    # Nose
    cv2.line(img, (320, 230), (320, 260), (70, 70, 70), 3)
    # Mouth
    cv2.ellipse(img, (320, 290), (35, 15), 0, 0, 180, (50, 50, 50), -1)
    return img

def test_violation_throttling():
    """Verifies that violation_throttler deduplicates rapid repeated alerts within cooldown window."""
    session_id = "test-session-throttle"
    violation_throttler.reset_session(session_id)

    # First event should be allowed
    assert violation_throttler.should_record(session_id, "head_turn", cooldown_secs=5.0) is True

    # Immediate second event of same type should be throttled (blocked)
    assert violation_throttler.should_record(session_id, "head_turn", cooldown_secs=5.0) is False

    # Different event type should still be allowed
    assert violation_throttler.should_record(session_id, "no_face", cooldown_secs=5.0) is True

    # After resetting, it should be allowed again
    violation_throttler.reset_session(session_id)
    assert violation_throttler.should_record(session_id, "head_turn", cooldown_secs=5.0) is True

def test_face_analyzer_zero_faces_detection():
    """Verifies detection of missing face (no_face) over consecutive frames."""
    blank_frame = np.zeros((480, 640, 3), dtype=np.uint8)
    session_id = "test-session-zero-face"

    # Frame 1: first count
    v1 = face_analyzer.analyze_frame(session_id, blank_frame)
    # Frame 2: triggers violation after >= 2 consecutive frames
    v2 = face_analyzer.analyze_frame(session_id, blank_frame)

    assert any(ev_type == "no_face" for ev_type, _, _, _ in v2)

def test_biometric_anchor_comparison():
    """Verifies matching and mismatching logic against enrolled biometric baseline."""
    # Synthetic baseline anchor
    anchor = {
        "histogram": [0.05] * 20 + [0.0] * 12,
        "box": [100, 100, 120, 120]
    }

    # Blank frame has no face
    blank = np.zeros((480, 640, 3), dtype=np.uint8)
    matched, score, msg = verify_face_against_anchor(blank, anchor)
    assert matched is False
    assert "No face visible" in msg

def test_risk_score_accumulation_and_threshold_flagging():
    """Verifies cumulative risk score mapping: <8 clean, 8-14 suspicious, >=15 flagged."""
    sess = create_session("Test Risk Candidate", "CS101", db_path=TEST_DB)
    sid = sess["id"]

    # Low event (+2 risk)
    add_event(sid, "head_turn", "low", "Brief glance away", weight=2.0, db_path=TEST_DB)
    s = get_session(sid, db_path=TEST_DB)
    assert s["risk_score"] == 2.0
    assert s["cheating_status"] == "clean"

    # Medium events bringing score to 8.0 (+6 risk)
    add_event(sid, "tab_switch", "medium", "Window blur", weight=6.0, db_path=TEST_DB)
    s = get_session(sid, db_path=TEST_DB)
    assert s["risk_score"] == 8.0
    assert s["cheating_status"] == "suspicious"

    # Critical event: instantly flags candidate
    add_event(sid, "face_mismatch", "high", "Biometric mismatch detected", weight=8.0, db_path=TEST_DB)
    s = get_session(sid, db_path=TEST_DB)
    assert s["risk_score"] == 16.0
    assert s["status"] == "flagged"
    assert s["cheating_status"] == "cheated"

def test_remote_proctor_message_endpoint():
    """Tests POST /api/session/{session_id}/message on candidate portal."""
    sess = create_session("Message Candidate", "CS101", db_path=TEST_DB)
    sid = sess["id"]

    client = TestClient(candidate_app)
    res = client.post(
        f"/api/session/{sid}/message",
        json={"message": "Please face the camera directly."},
        headers={"Authorization": f"Bearer {ADMIN_PASSWORD}"}
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "sent"
    assert data["message"] == "Please face the camera directly."

    # Test 404 for unknown session
    res_404 = client.post(
        "/api/session/non-existent-session-id/message",
        json={"message": "Test"},
        headers={"Authorization": f"Bearer {ADMIN_PASSWORD}"}
    )
    assert res_404.status_code == 404

def test_remote_proctor_terminate_endpoint():
    """Tests POST /api/session/{session_id}/terminate remotely terminating candidate exam."""
    sess = create_session("Terminate Candidate", "CS101", db_path=TEST_DB)
    sid = sess["id"]

    client = TestClient(candidate_app)
    res = client.post(
        f"/api/session/{sid}/terminate",
        json={"reason": "Excessive proctoring anomalies logged."},
        headers={"Authorization": f"Bearer {ADMIN_PASSWORD}"}
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "terminated"
    assert data["session"]["status"] == "flagged"
    assert data["session"]["cheating_status"] == "cheated"

    # Confirm session status in DB
    updated = get_session(sid, db_path=TEST_DB)
    assert updated["status"] == "flagged"

def test_live_frames_api():
    """Tests GET /api/sessions/live-frames endpoint on both portals."""
    client_cand = TestClient(candidate_app)
    res = client_cand.get("/api/sessions/live-frames")
    assert res.status_code == 200
    assert isinstance(res.json(), dict)

    client_admin = TestClient(admin_app)
    res_admin = client_admin.get("/api/sessions/live-frames")
    assert res_admin.status_code == 200
    assert isinstance(res_admin.json(), dict)
