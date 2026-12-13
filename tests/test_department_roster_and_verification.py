import base64
import uuid
from unittest.mock import patch

import cv2
import numpy as np
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.core.database import SessionLocal
from backend.app.models.session import SessionModel
from backend.app.models.user import User

client = TestClient(app)


def _login_v1(email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _dummy_b64() -> str:
    img = np.full((240, 320, 3), (120, 140, 160), dtype=np.uint8)
    _, buf = cv2.imencode(".jpg", img)
    return "data:image/jpeg;base64," + base64.b64encode(buf).decode("utf-8")


def _cleanup_emails(emails):
    db = SessionLocal()
    try:
        for em in emails:
            db.query(SessionModel).filter(SessionModel.student_email == em.lower()).delete(synchronize_session=False)
            u = db.query(User).filter(User.email == em.lower()).first()
            if u:
                db.delete(u)
        db.commit()
    finally:
        db.close()


def test_admin_department_listing_and_assign_with_missing_details():
    apex_token = _login_v1("admin@apex.edu", "ApexAdmin2026!")
    horizon_token = _login_v1("dean@horizon.edu", "HorizonDean2026!")

    dept_name = f"Robotics-{uuid.uuid4().hex[:5]}"
    email_full = f"full.{uuid.uuid4().hex[:6]}@apex.edu"
    email_partial = f"partial.{uuid.uuid4().hex[:6]}@apex.edu"

    try:
        res_assign = client.post(
            "/api/v1/users/students/assign",
            headers={"Authorization": f"Bearer {apex_token}"},
            json={
                "department": dept_name,
                "students": [
                    {"email": email_full, "full_name": "Riya Singh", "enrollment_id": f"RB-{uuid.uuid4().hex[:5].upper()}"},
                    {"email": email_partial, "full_name": "", "enrollment_id": ""},
                ],
            },
        )
        assert res_assign.status_code == 201, res_assign.text
        data = res_assign.json()
        assert data["assigned_count"] == 2
        partial_row = next(r for r in data["results"] if r["email"] == email_partial)
        assert set(partial_row["missing_fields"]) == {"full_name", "enrollment_id"}

        # Department listing contains new department for Apex only
        dept_res = client.get("/api/v1/users/departments", headers={"Authorization": f"Bearer {apex_token}"})
        assert dept_res.status_code == 200
        assert any(d["name"] == dept_name and d["student_count"] == 2 for d in dept_res.json()["departments"])

        # Student roster filtered by department returns both Apex students
        list_res = client.get(
            f"/api/v1/users/students?department={dept_name}",
            headers={"Authorization": f"Bearer {apex_token}"},
        )
        assert list_res.status_code == 200
        emails_returned = {s["email"] for s in list_res.json()["students"]}
        assert emails_returned == {email_full, email_partial}

        # Horizon Dean must NOT see Apex department students
        h_list = client.get(
            f"/api/v1/users/students?department={dept_name}",
            headers={"Authorization": f"Bearer {horizon_token}"},
        )
        assert h_list.status_code == 200
        assert h_list.json()["total"] == 0
    finally:
        _cleanup_emails([email_full, email_partial])


def test_preassigned_missing_profile_completion_and_unassigned_verification_gate():
    apex_token = _login_v1("admin@apex.edu", "ApexAdmin2026!")
    assigned_email = f"assigned.{uuid.uuid4().hex[:6]}@apex.edu"
    unassigned_email = f"newcomer.{uuid.uuid4().hex[:6]}@gmail.com"
    completed_roll = f"ME-{uuid.uuid4().hex[:6].upper()}"

    try:
        # 1. Admin assigns email only (missing name & roll ID)
        assign_res = client.post(
            "/api/v1/users/students/assign",
            headers={"Authorization": f"Bearer {apex_token}"},
            json={
                "department": "Mechanical Engineering",
                "students": [{"email": assigned_email, "full_name": "", "enrollment_id": ""}],
            },
        )
        assert assign_res.status_code == 201

        # 2. Assigned student signs in -> prompted to complete missing details
        login_res = client.post("/api/student/login", json={"email": assigned_email, "roll_number": ""})
        assert login_res.status_code == 200, login_res.text
        login_data = login_res.json()
        assert login_data["needs_profile_completion"] is True
        assert "full_name" in login_data["missing_fields"]
        assert "enrollment_id" in login_data["missing_fields"]
        sid = login_data["student"]["id"]

        # Blocked from entering exam until missing details are filled
        blocked_res = client.post(
            "/api/login",
            json={"candidate_name": "Assigned Student", "exam_code": "CS101", "student_id": sid, "student_email": assigned_email},
        )
        assert blocked_res.status_code == 403

        # 3. Student completes missing profile details
        comp_res = client.post(
            "/api/v1/verification/complete-profile",
            json={
                "student_id": sid,
                "email": assigned_email,
                "full_name": "Karan Mehta",
                "enrollment_id": completed_roll,
                "department": "Mechanical Engineering",
            },
        )
        assert comp_res.status_code == 200, comp_res.text
        assert comp_res.json()["missing_fields"] == []
        assert comp_res.json()["can_start_exam"] is True

        # 4. Pre-assigned student performs live face check without losing approved status
        mock_anchor = {"box": [10, 10, 100, 100], "mean_intensity": 130.0, "std_intensity": 20.0, "histogram": [0.1, 0.2]}
        with patch("backend.app.routers.verification.extract_face_anchor", return_value=(True, None, mock_anchor)):
            fc_res = client.post(
                "/api/v1/verification/live-face-check",
                json={"student_id": sid, "email": assigned_email, "face_photo_base64": _dummy_b64()},
            )
        assert fc_res.status_code == 200, fc_res.text
        assert fc_res.json()["can_start_exam"] is True

        # Now exam entry succeeds!
        ok_exam = client.post(
            "/api/login",
            json={"candidate_name": "Karan Mehta", "exam_code": "CS101", "student_id": sid, "student_email": assigned_email},
        )
        assert ok_exam.status_code == 200

        # 5. Same student trying with changed Roll ID triggers re-verification (403 on /api/login)
        changed_res = client.post(
            "/api/student/login",
            json={"email": assigned_email, "roll_number": "WRONG-999", "name": "Karan Mehta"},
        )
        assert changed_res.status_code == 200
        assert changed_res.json()["credentials_changed"] is True
        assert changed_res.json()["verification_status"] == "pending"

        reverify_block = client.post(
            "/api/login",
            json={"candidate_name": "Karan Mehta", "exam_code": "CS101", "student_id": sid, "student_email": assigned_email},
        )
        assert reverify_block.status_code == 403

        # 6. Completely new / unassigned credentials are held in Verification Queue
        new_login = client.post(
            "/api/student/login",
            json={"email": unassigned_email, "roll_number": f"NEW-{uuid.uuid4().hex[:5].upper()}", "name": "New Candidate"},
        )
        assert new_login.status_code == 200
        new_data = new_login.json()
        assert new_data["is_preassigned"] is False
        assert new_data["verification_status"] == "pending"

        new_block = client.post(
            "/api/login",
            json={"candidate_name": "New Candidate", "exam_code": "CS101", "student_id": new_data["student"]["id"], "student_email": unassigned_email},
        )
        assert new_block.status_code == 403
    finally:
        _cleanup_emails([assigned_email, unassigned_email])
