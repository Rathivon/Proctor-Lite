import pytest
import os
import base64
import tempfile
from fastapi.testclient import TestClient

from backend.app.main import app, ADMIN_PASSWORD
from backend.app.db import init_db

@pytest.fixture
def client():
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

def test_exam_crud_and_submission(client):
    headers = {"Authorization": f"Bearer {ADMIN_PASSWORD}"}

    # 1. Verify default seeded exams exist
    res = client.get("/api/exams")
    assert res.status_code == 200
    exams = res.json()
    assert len(exams) >= 2
    codes = [e["code"] for e in exams]
    assert "CS101" in codes
    assert "AI201" in codes

    # 2. Admin creates a new custom exam
    new_exam_payload = {
        "title": "Data Structures & Algorithms Quiz",
        "code": "DSA202",
        "duration_mins": 20,
        "total_marks": 100,
        "pass_marks": 60,
        "description": "Short quiz on trees, graphs, and sorting algorithms.",
        "questions": [
            {
                "id": "q1",
                "question": "What is the time complexity of searching in a balanced BST?",
                "type": "mcq",
                "points": 50,
                "options": [
                    {"key": "A", "text": "O(1)"},
                    {"key": "B", "text": "O(log n)"},
                    {"key": "C", "text": "O(n)"},
                    {"key": "D", "text": "O(n²)"}
                ],
                "correct": "B"
            },
            {
                "id": "q2",
                "question": "Does Dijkstra algorithm work with negative edge weights?",
                "type": "mcq",
                "points": 50,
                "options": [
                    {"key": "A", "text": "Yes"},
                    {"key": "B", "text": "No"}
                ],
                "correct": "B"
            }
        ]
    }
    create_res = client.post("/api/exams", json=new_exam_payload, headers=headers)
    assert create_res.status_code == 200
    created_exam = create_res.json()
    assert created_exam["code"] == "DSA202"
    assert len(created_exam["questions"]) == 2

    # 3. Candidate logs in to take DSA202
    login_res = client.post("/api/login", json={"candidate_name": "Alice Smith", "exam_code": "DSA202"})
    assert login_res.status_code == 200
    session = login_res.json()
    session_id = session["id"]

    # 4. Candidate submits correct answers (B, B) -> 100%
    sub_res = client.post(f"/api/session/{session_id}/submit", json={"answers": {"q1": "B", "q2": "B"}})
    assert sub_res.status_code == 200
    sub_data = sub_res.json()
    assert sub_data["score"] == 100.0
    assert sub_data["percentage"] == 100.0
    assert sub_data["passed"] is True
    assert sub_data["cheating_status"] == "clean"

    # 5. Delete exam
    del_res = client.delete(f"/api/exams/{created_exam['id']}", headers=headers)
    assert del_res.status_code == 200

def test_tab_switch_screenshot_and_device_detection(client):
    headers = {"Authorization": f"Bearer {ADMIN_PASSWORD}"}

    # 1. Login candidate
    login_res = client.post("/api/login", json={"candidate_name": "Bob Cheater", "exam_code": "CS101"})
    session_id = login_res.json()["id"]

    # 2. Create valid test 10x10 base64 JPEG
    dummy_b64 = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAIBAQEBAQIBAQECAgICAgQDAgICAgUEBAMEBgUGBgYFBgYGBwkIBgcJBwYGCAsICQoKCgoKBggLDAsKDAkKCgr/2wBDAQICAgICAgUDAwUKBwYHCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgr/wAARCAAKAAoDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD+f+iiigD/2Q=="

    # 3. Candidate switches tab -> sends screenshot
    tab_res = client.post(f"/api/session/{session_id}/event", json={
        "event_type": "tab_switch",
        "detail": "Candidate switched to browser tab 'CheatSheet.com'",
        "frame_b64": dummy_b64
    })
    assert tab_res.status_code == 200
    tab_data = tab_res.json()
    assert tab_data["status"] == "success"
    assert tab_data["evidence_path"] is not None
    assert "/evidence/" in tab_data["evidence_path"]

    # 4. Secondary device detected -> instant FLAGGED
    device_res = client.post(f"/api/session/{session_id}/event", json={
        "event_type": "secondary_device_detected",
        "detail": "Dual monitor display and external capture device detected"
    })
    assert device_res.status_code == 200
    device_data = device_res.json()
    assert device_data["flagged"] is True
    assert device_data["cheating_status"] == "cheated"

    # 5. Check session detail
    detail_res = client.get(f"/api/sessions/{session_id}", headers=headers)
    assert detail_res.status_code == 200
    s_detail = detail_res.json()
    assert s_detail["session"]["status"] == "flagged"
    assert s_detail["session"]["cheating_status"] == "cheated"
    assert len(s_detail["events"]) == 2
    assert s_detail["events"][0]["evidence_path"] is not None

def test_live_streaming_feed_and_auth_update(client):
    headers = {"Authorization": f"Bearer {ADMIN_PASSWORD}"}

    # 1. Start candidate session
    login_res = client.post("/api/login", json={"candidate_name": "Live Candidate", "exam_code": "CS101"})
    assert login_res.status_code == 200
    session_id = login_res.json()["id"]

    # 2. Check live-frames endpoint
    res = client.get("/api/sessions/live-frames")
    assert res.status_code == 200
    assert isinstance(res.json(), dict)

    # 3. Simulate live frame stored in latest_live_frames
    from backend.app.main import latest_live_frames
    dummy_frame = "data:image/jpeg;base64,dummyframedata123"
    latest_live_frames[session_id] = dummy_frame

    # 4. Check /api/sessions/live-frames contains session_id
    res = client.get("/api/sessions/live-frames")
    assert res.status_code == 200
    frames = res.json()
    assert session_id in frames
    assert frames[session_id] == dummy_frame

    # 5. Check /api/session/{session_id}/live-frame
    single_res = client.get(f"/api/session/{session_id}/live-frame")
    assert single_res.status_code == 200
    assert single_res.json()["frame"] == dummy_frame

    # 6. Test admin password update endpoint
    pwd_res = client.post("/api/admin/password", json={"new_password": "newsecretpassword123"}, headers=headers)
    assert pwd_res.status_code == 200

    # 7. Verify new password works
    new_headers = {"Authorization": "Bearer newsecretpassword123"}
    stats_res = client.get("/api/stats", headers=new_headers)
    assert stats_res.status_code == 200

    # Clean up frame
    latest_live_frames.pop(session_id, None)
