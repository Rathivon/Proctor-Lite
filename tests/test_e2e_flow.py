import os
import sys
import requests
import json
import base64
import cv2
import numpy as np

# Ensure root directory is on sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient
from backend.app.main import app, ADMIN_PASSWORD

BASE_URL = "http://127.0.0.1:8000"
ADMIN_TOKEN = ADMIN_PASSWORD or "adminsecret"
HEADERS = {"Authorization": f"Bearer {ADMIN_TOKEN}"}

# Adaptive Client: Uses live HTTP requests if server is listening, otherwise FastAPI TestClient
class AdaptiveClient:
    def __init__(self):
        self.is_live = False
        try:
            r = requests.get(f"{BASE_URL}/api/health", timeout=0.4)
            if r.status_code == 200:
                self.is_live = True
        except Exception:
            self.is_live = False
        self.test_client = TestClient(app) if not self.is_live else None

    def get(self, url, **kwargs):
        if self.is_live:
            return requests.get(url, **kwargs)
        path = url.replace(BASE_URL, "")
        return self.test_client.get(path, **kwargs)

    def post(self, url, **kwargs):
        if self.is_live:
            return requests.post(url, **kwargs)
        path = url.replace(BASE_URL, "")
        return self.test_client.post(path, **kwargs)

    def delete(self, url, **kwargs):
        if self.is_live:
            return requests.delete(url, **kwargs)
        path = url.replace(BASE_URL, "")
        return self.test_client.delete(path, **kwargs)

http_client = AdaptiveClient()

def run_e2e_test():
    print(f"--- 1. Testing Admin Stats & Available Exams (Mode: {'Live Server' if http_client.is_live else 'In-Memory TestClient'}) ---")
    res = http_client.get(f"{BASE_URL}/api/stats", headers=HEADERS)
    assert res.status_code == 200, f"Stats failed: {res.text}"
    stats = res.json()
    print(f"Stats: Total Sessions={stats['total_sessions']}, Active={stats['active_sessions']}, Flagged={stats['flagged_sessions']}, Exams={stats['total_exams']}")

    res = http_client.get(f"{BASE_URL}/api/exams")
    assert res.status_code == 200
    exams = res.json()
    print(f"Available Exams: {[e['code'] for e in exams]}")
    assert any(e["code"] == "CS101" for e in exams)

    print("\n--- 2. Admin Creates New Exam (MATH101) ---")
    create_payload = {
        "title": "Discrete Mathematics & Logic",
        "code": "MATH101",
        "duration_mins": 15,
        "total_marks": 100,
        "pass_marks": 50,
        "description": "Propositional logic and boolean algebra quiz.",
        "questions": [
            {
                "id": "q1",
                "question": "What is the truth value of (True AND False)?",
                "type": "mcq",
                "points": 50,
                "options": [
                    {"key": "A", "text": "True"},
                    {"key": "B", "text": "False"}
                ],
                "correct": "B"
            },
            {
                "id": "q2",
                "question": "Which logical gate outputs True only when both inputs differ?",
                "type": "mcq",
                "points": 50,
                "options": [
                    {"key": "A", "text": "XOR"},
                    {"key": "B", "text": "AND"},
                    {"key": "C", "text": "NOR"}
                ],
                "correct": "A"
            }
        ]
    }
    res = http_client.post(f"{BASE_URL}/api/exams", json=create_payload, headers=HEADERS)
    assert res.status_code == 200, f"Create exam failed: {res.text}"
    created_exam = res.json()
    print(f"Created Exam: {created_exam['title']} ({created_exam['code']}) with {len(created_exam['questions'])} questions.")

    print("\n--- 3. Candidate Logs In for MATH101 ---")
    res = http_client.post(f"{BASE_URL}/api/login", json={"candidate_name": "Sarah Connor", "exam_code": "MATH101"})
    assert res.status_code == 200
    session = res.json()
    session_id = session["id"]
    print(f"Logged in candidate: {session['candidate_name']}, Session ID: {session_id}")

    print("\n--- 4. Candidate Switches Tab (Capturing Screenshot) ---")
    # Generate a realistic test screenshot (color canvas with text)
    test_img = np.zeros((300, 400, 3), dtype=np.uint8)
    cv2.putText(test_img, "Outside Browser Tab Cheat Sheet", (20, 150), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
    _, buf = cv2.imencode(".jpg", test_img)
    screenshot_b64 = "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()

    res = http_client.post(f"{BASE_URL}/api/session/{session_id}/event", json={
        "event_type": "tab_switch",
        "detail": "Candidate switched away from assessment window to external tab.",
        "frame_b64": screenshot_b64
    })
    assert res.status_code == 200, f"Event logging failed: {res.text}"
    tab_event_data = res.json()
    evidence_path = tab_event_data["evidence_path"]
    assert evidence_path is not None, "Evidence path was not created!"
    print(f"Tab switch logged! Evidence screenshot saved at: {evidence_path}")

    # Verify screenshot file actually exists on filesystem
    local_evidence_path = evidence_path.lstrip("/")
    assert os.path.exists(local_evidence_path), f"Evidence file missing on disk: {local_evidence_path}"
    file_size = os.path.getsize(local_evidence_path)
    print(f"Verified screenshot file on disk: {local_evidence_path} ({file_size} bytes)")

    print("\n--- 5. Candidate Triggers Secondary Device Detection ---")
    res = http_client.post(f"{BASE_URL}/api/session/{session_id}/event", json={
        "event_type": "secondary_device_detected",
        "detail": "Dual monitor display and external capture device detected.",
        "frame_b64": screenshot_b64
    })
    assert res.status_code == 200
    dev_data = res.json()
    assert dev_data["flagged"] is True
    assert dev_data["cheating_status"] == "cheated"
    print(f"Secondary device detected! Candidate status: FLAGGED, Cheating status: {dev_data['cheating_status']}")

    print("\n--- 6. Candidate Submits Exam Answers ---")
    # Answers: q1=B (correct), q2=A (correct) -> 100%
    res = http_client.post(f"{BASE_URL}/api/session/{session_id}/submit", json={
        "answers": {"q1": "B", "q2": "A"},
        "exam_code": "MATH101"
    })
    assert res.status_code == 200
    sub_result = res.json()
    print(f"Exam Submission Result: Score={sub_result['score']}/{sub_result['max_score']} ({sub_result['percentage']}%), Passed={sub_result['passed']}")
    print(f"Integrity Status: {sub_result['cheating_status']} (Cheated due to flagged violations)")
    assert sub_result["score"] == 100.0
    assert sub_result["cheating_status"] == "cheated"

    print("\n--- 7. Admin Inspects Session Details ---")
    res = http_client.get(f"{BASE_URL}/api/sessions/{session_id}", headers=HEADERS)
    assert res.status_code == 200
    detail = res.json()
    assert detail["session"]["cheating_status"] == "cheated"
    assert len(detail["events"]) == 2
    print(f"Admin inspection: {detail['session']['candidate_name']} recorded {len(detail['events'])} violations with captured evidence.")

    print("\n--- 8. Admin Generates Reports (HTML & PDF) ---")
    html_res = http_client.get(f"{BASE_URL}/api/sessions/{session_id}/report?format=html", headers=HEADERS)
    assert html_res.status_code == 200
    assert "ProctorLite Session Report" in html_res.text
    assert "CHEATED" in html_res.text
    print("HTML Audit Report verified successfully.")

    pdf_res = http_client.get(f"{BASE_URL}/api/sessions/{session_id}/report?format=pdf", headers=HEADERS)
    assert pdf_res.status_code == 200
    print(f"PDF Audit Report verified successfully ({len(pdf_res.content)} bytes).")

    print("\n--- 9. Cleanup Created Test Exam ---")
    del_res = http_client.delete(f"{BASE_URL}/api/exams/{created_exam['id']}", headers=HEADERS)
    assert del_res.status_code == 200
    print("Test Exam deleted successfully.")

    print("\n==========================================")
    print("ALL E2E INTEGRATION FLOWS PASSED 100%!")
    print("==========================================")

if __name__ == "__main__":
    run_e2e_test()
