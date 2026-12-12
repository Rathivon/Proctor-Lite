
import pytest
import base64
import cv2
import numpy as np
from unittest.mock import patch
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.core.auth import create_access_token
from backend.app.core.database import SessionLocal
from backend.app.models.user import User, StudentProfile

client = TestClient(app)

def create_dummy_base64_image(color=(128, 128, 128)):
    img = np.full((480, 640, 3), color, dtype=np.uint8)
    _, buffer = cv2.imencode(".jpg", img)
    return "data:image/jpeg;base64," + base64.b64encode(buffer).decode("utf-8")

def test_face_detection_rejection_when_no_face():
    """Verify that submitting an image without a human face is rejected with 422."""
    blank_b64 = create_dummy_base64_image((0, 0, 0)) # pure black image, no face
    
    with SessionLocal() as db:
        student = db.query(User).filter(User.role == "student").first()
        assert student is not None
        student_id = student.id

    res = client.post("/api/v1/verification/submit", json={
        "student_id": student_id,
        "face_photo_base64": blank_b64,
        "id_card_photo_base64": blank_b64
    })
    
    assert res.status_code == 422
    assert "No face detected" in res.json()["detail"]

def test_student_onboarding_submission_flow():
    """Verify successful student onboarding submission with valid biometric anchor."""
    img_b64 = create_dummy_base64_image((120, 150, 180))
    
    mock_anchor = {
        "box": [120, 80, 200, 200],
        "mean_intensity": 142.5,
        "std_intensity": 38.2,
        "histogram": [0.03, 0.05, 0.08]
    }

    with SessionLocal() as db:
        student = db.query(User).filter(User.email == "alex.j@apex.edu").first()
        student_id = student.id

    with patch("backend.app.routers.verification.extract_face_anchor", return_value=(True, None, mock_anchor)):
        res = client.post("/api/v1/verification/submit", json={
            "student_id": student_id,
            "enrollment_id": "APEX-2026-CS-042",
            "department": "Computer Science & Engineering",
            "face_photo_base64": img_b64,
            "id_card_photo_base64": img_b64,
            "device_info": {
                "camera_label": "Logitech C920 HD Pro",
                "microphone_label": "Realtek High Definition Audio",
                "screen_resolution": "1920x1080",
                "webrtc_supported": True,
                "screen_share_supported": True
            }
        })
        
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "success"
        assert data["verification_status"] == "pending"
        assert "/evidence/students/" in data["photo_url"]
        assert "/evidence/students/" in data["id_card_url"]

    # Verify student status endpoint
    status_res = client.get(f"/api/v1/verification/status?student_id={student_id}")
    assert status_res.status_code == 200
    status_data = status_res.json()
    assert status_data["verification_status"] == "pending"
    assert status_data["can_start_exam"] is False

def test_teacher_queue_and_tenant_isolation():
    """Verify teachers only see students from their own institution in verification queue."""
    with SessionLocal() as db:
        apex_teacher = db.query(User).filter(User.email == "prof.sharma@apex.edu").first()
        horizon_admin = db.query(User).filter(User.email == "dean@horizon.edu").first()

    # Apex Teacher token
    apex_token = create_access_token({
        "sub": apex_teacher.id,
        "email": apex_teacher.email,
        "role": apex_teacher.role,
        "tenant_id": apex_teacher.tenant_id
    })
    
    # Horizon Admin token
    horizon_token = create_access_token({
        "sub": horizon_admin.id,
        "email": horizon_admin.email,
        "role": horizon_admin.role,
        "tenant_id": horizon_admin.tenant_id
    })

    # Apex Teacher queries queue
    apex_res = client.get("/api/v1/verification/queue", headers={"Authorization": f"Bearer {apex_token}"})
    assert apex_res.status_code == 200
    apex_queue = apex_res.json()["queue"]
    assert any(item["email"] == "alex.j@apex.edu" for item in apex_queue)

    # Horizon Admin queries queue -> Must NOT see Apex students (IDOR isolation)
    horizon_res = client.get("/api/v1/verification/queue", headers={"Authorization": f"Bearer {horizon_token}"})
    assert horizon_res.status_code == 200
    horizon_queue = horizon_res.json()["queue"]
    assert not any(item["email"] == "alex.j@apex.edu" for item in horizon_queue)

def test_teacher_rejection_and_reupload_flow():
    """Verify teacher can reject verification with a specific reason."""
    with SessionLocal() as db:
        apex_teacher = db.query(User).filter(User.email == "prof.sharma@apex.edu").first()
        student = db.query(User).filter(User.email == "alex.j@apex.edu").first()
        student_id = student.id

    teacher_token = create_access_token({
        "sub": apex_teacher.id,
        "email": apex_teacher.email,
        "role": apex_teacher.role,
        "tenant_id": apex_teacher.tenant_id
    })

    # Teacher rejects with reason
    review_res = client.post(
        f"/api/v1/verification/{student_id}/review",
        headers={"Authorization": f"Bearer {teacher_token}"},
        json={
            "decision": "rejected",
            "rejection_reason": "Student ID card barcode is unreadable and obscured by glare."
        }
    )
    assert review_res.status_code == 200
    assert review_res.json()["decision"] == "rejected"
    assert review_res.json()["is_verified"] is False

    # Check student status reflects rejection
    status_res = client.get(f"/api/v1/verification/status?student_id={student_id}")
    assert status_res.status_code == 200
    assert status_res.json()["verification_status"] == "rejected"
    assert "barcode is unreadable" in status_res.json()["rejection_reason"]
    assert status_res.json()["can_start_exam"] is False

def test_unapproved_student_blocked_from_exam():
    """Verify unapproved student cannot start an exam session."""
    with SessionLocal() as db:
        student = db.query(User).filter(User.email == "alex.j@apex.edu").first()
        student_id = student.id

    # Try entering exam room while rejected
    blocked_res = client.post("/api/login", json={
        "candidate_name": "Alex Johnson",
        "exam_code": "CS101",
        "student_id": student_id,
        "student_email": "alex.j@apex.edu"
    })
    assert blocked_res.status_code == 403
    assert "verification is rejected" in blocked_res.json()["detail"].lower()

def test_teacher_approval_unblocks_student():
    """Verify teacher approval unblocks the student for immediate exam entrance."""
    with SessionLocal() as db:
        apex_teacher = db.query(User).filter(User.email == "prof.sharma@apex.edu").first()
        student = db.query(User).filter(User.email == "alex.j@apex.edu").first()
        student_id = student.id

    teacher_token = create_access_token({
        "sub": apex_teacher.id,
        "email": apex_teacher.email,
        "role": apex_teacher.role,
        "tenant_id": apex_teacher.tenant_id
    })

    # Teacher Approves Student
    review_res = client.post(
        f"/api/v1/verification/{student_id}/review",
        headers={"Authorization": f"Bearer {teacher_token}"},
        json={"decision": "approved"}
    )
    assert review_res.status_code == 200
    assert review_res.json()["decision"] == "approved"
    assert review_res.json()["is_verified"] is True

    # Check status endpoint
    status_res = client.get(f"/api/v1/verification/status?student_id={student_id}")
    assert status_res.status_code == 200
    assert status_res.json()["verification_status"] == "approved"
    assert status_res.json()["can_start_exam"] is True

    # Candidate starts exam session now -> Allowed!
    entry_res = client.post("/api/login", json={
        "candidate_name": "Alex Johnson",
        "exam_code": "CS101",
        "student_id": student_id,
        "student_email": "alex.j@apex.edu"
    })
    assert entry_res.status_code == 200
    assert "id" in entry_res.json()
