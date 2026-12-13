import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.config import settings
from backend.app.core.database import SessionLocal
from backend.app.models.tenant import Tenant
from backend.app.models.user import User

client = TestClient(app)


def login_v1(email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, f"Login failed for {email}: {res.text}"
    return res.json()["access_token"]


def test_forged_adm_prefix_and_static_passwords_rejected():
    """Verify the adm_ prefix bypass and hardcoded static passwords are rejected (401)."""
    for bad_token in ("adm_hacker_bypass", "adm_12345", "Admin1310", "adminsecret", "bETU@1310"):
        headers = {"Authorization": f"Bearer {bad_token}"}
        assert client.get("/api/v1/tenants", headers=headers).status_code == 401
        assert client.get("/api/v1/verification/queue", headers=headers).status_code == 401
        assert client.get("/api/sessions", headers=headers).status_code == 401


def test_admin_login_issues_signed_jwt():
    """Verify /api/admin/login issues a real signed JWT usable across v1 and legacy routes."""
    pw = settings.OWNER_PASSWORD
    res = client.post("/api/admin/login", json={"password": pw})
    assert res.status_code == 200
    token = res.json()["token"]
    assert not token.startswith("adm_")
    # Real JWT has 3 dot-separated base64 segments
    assert token.count(".") == 2

    assert client.get("/api/v1/tenants", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert client.get("/api/stats", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_production_mode_blocks_raw_password_bearer_and_unauth_dashboard(monkeypatch):
    """In production mode, raw password Bearer tokens and unauthenticated dashboard queries are rejected."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")

    # Raw password Bearer token must fail in production
    res_raw = client.get("/api/v1/tenants", headers={"Authorization": f"Bearer {settings.OWNER_PASSWORD}"})
    assert res_raw.status_code == 401

    res_legacy = client.get("/api/sessions", headers={"Authorization": f"Bearer {settings.OWNER_PASSWORD}"})
    assert res_legacy.status_code == 401

    # Query-only student dashboard access must fail in production without Bearer token
    res_dash = client.get("/api/student/dashboard?email=alex@example.com&roll_number=STU-1001")
    assert res_dash.status_code == 401

    # Valid signed JWT still works in production
    owner_jwt = login_v1("owner@proctorlite.com", "OwnerMaster2026!")
    assert client.get("/api/v1/tenants", headers={"Authorization": f"Bearer {owner_jwt}"}).status_code == 200


def test_owner_only_institution_creation_and_approval():
    """Only Platform Owner can create, approve, or suspend institutions."""
    owner_jwt = login_v1("owner@proctorlite.com", "OwnerMaster2026!")
    apex_admin_jwt = login_v1("admin@apex.edu", "ApexAdmin2026!")
    teacher_jwt = login_v1("prof.sharma@apex.edu", "ApexProf2026!")

    slug = f"uni-{uuid.uuid4().hex[:6]}"
    create_payload = {"name": f"Test University {slug}", "slug": slug, "max_students": 250}

    # Non-owners cannot create institutions
    assert client.post("/api/v1/tenants", json=create_payload, headers={"Authorization": f"Bearer {apex_admin_jwt}"}).status_code == 403
    assert client.post("/api/v1/tenants", json=create_payload, headers={"Authorization": f"Bearer {teacher_jwt}"}).status_code == 403

    # Owner creates institution
    res_create = client.post("/api/v1/tenants", json=create_payload, headers={"Authorization": f"Bearer {owner_jwt}"})
    assert res_create.status_code == 200
    tid = res_create.json()["tenant"]["id"]

    try:
        # Non-owners cannot suspend or approve
        assert client.post(f"/api/v1/tenants/{tid}/suspend", headers={"Authorization": f"Bearer {apex_admin_jwt}"}).status_code == 403
        assert client.post(f"/api/v1/tenants/{tid}/approve", headers={"Authorization": f"Bearer {apex_admin_jwt}"}).status_code == 403

        # Owner suspends and re-approves
        res_susp = client.post(f"/api/v1/tenants/{tid}/suspend", headers={"Authorization": f"Bearer {owner_jwt}"})
        assert res_susp.status_code == 200
        assert res_susp.json()["is_active"] is False

        res_app = client.post(f"/api/v1/tenants/{tid}/approve", headers={"Authorization": f"Bearer {owner_jwt}"})
        assert res_app.status_code == 200
        assert res_app.json()["is_active"] is True
    finally:
        db = SessionLocal()
        try:
            tenant = db.query(Tenant).filter(Tenant.id == tid).first()
            if tenant:
                db.delete(tenant)
                db.commit()
        finally:
            db.close()


def test_10_char_password_provisioning_and_top_down_override():
    """
    Verify:
    1. Auto 10-char password generation when provisioning Admin/Teacher/Student
    2. Owner can override anyone across institutions
    3. Institution Admin can override Teachers/Students in OWN institution only (403 across tenants or on Admin/Owner)
    """
    owner_jwt = login_v1("owner@proctorlite.com", "OwnerMaster2026!")
    apex_admin_jwt = login_v1("admin@apex.edu", "ApexAdmin2026!")
    horizon_admin_jwt = login_v1("dean@horizon.edu", "HorizonDean2026!")

    tenants = client.get("/api/v1/tenants", headers={"Authorization": f"Bearer {owner_jwt}"}).json()
    apex_id = next(t["id"] for t in tenants if t["slug"] == "apex")
    horizon_id = next(t["id"] for t in tenants if t["slug"] == "horizon")

    admin_email = f"admin.{uuid.uuid4().hex[:6]}@apex.edu"
    teacher_email = f"prof.{uuid.uuid4().hex[:6]}@apex.edu"
    try:
        # 1. Owner creates a new Institution Admin for Apex with auto-generated 10-char password
        res_new_admin = client.post(
            "/api/v1/users",
            json={"email": admin_email, "full_name": "New Apex Admin", "role": "super_admin", "tenant_id": apex_id},
            headers={"Authorization": f"Bearer {owner_jwt}"}
        )
        assert res_new_admin.status_code == 201
        new_admin_id = res_new_admin.json()["user"]["id"]
        admin_gen_pw = res_new_admin.json()["generated_password"]
        assert len(admin_gen_pw) == 10
        # Login works with the generated 10-char password
        _ = login_v1(admin_email, admin_gen_pw)

        # 2. Apex Admin CANNOT create another super_admin or provision into Horizon
        assert client.post(
            "/api/v1/users",
            json={"email": f"bad.{uuid.uuid4().hex[:6]}@apex.edu", "full_name": "Bad Admin", "role": "super_admin"},
            headers={"Authorization": f"Bearer {apex_admin_jwt}"}
        ).status_code == 403

        assert client.post(
            "/api/v1/users",
            json={"email": f"cross.{uuid.uuid4().hex[:6]}@horizon.edu", "full_name": "Cross", "role": "teacher", "tenant_id": horizon_id},
            headers={"Authorization": f"Bearer {apex_admin_jwt}"}
        ).status_code == 403

        # 3. Apex Admin creates a Teacher in Apex -> gets 10-char password
        res_teacher = client.post(
            "/api/v1/users",
            json={"email": teacher_email, "full_name": "Dr. Phase One", "role": "teacher"},
            headers={"Authorization": f"Bearer {apex_admin_jwt}"}
        )
        assert res_teacher.status_code == 201
        teacher_id = res_teacher.json()["user"]["id"]
        teacher_pw1 = res_teacher.json()["generated_password"]
        assert len(teacher_pw1) == 10
        _ = login_v1(teacher_email, teacher_pw1)

        # 4. Apex Admin overrides Teacher's password -> old password fails, new 10-char password works
        res_reset = client.post(
            f"/api/v1/users/{teacher_id}/reset-password",
            json={},
            headers={"Authorization": f"Bearer {apex_admin_jwt}"}
        )
        assert res_reset.status_code == 200
        teacher_pw2 = res_reset.json()["generated_password"]
        assert len(teacher_pw2) == 10
        assert teacher_pw2 != teacher_pw1
        assert client.post("/api/v1/auth/login", json={"email": teacher_email, "password": teacher_pw1}).status_code == 401
        _ = login_v1(teacher_email, teacher_pw2)

        # 5. Cross-institution override blocked (Horizon Dean cannot reset Apex Teacher -> 403)
        assert client.post(
            f"/api/v1/users/{teacher_id}/reset-password",
            json={},
            headers={"Authorization": f"Bearer {horizon_admin_jwt}"}
        ).status_code == 403

        # 6. Institution Admin cannot override another super_admin -> 403
        assert client.post(
            f"/api/v1/users/{new_admin_id}/reset-password",
            json={},
            headers={"Authorization": f"Bearer {apex_admin_jwt}"}
        ).status_code == 403

        # 7. Owner CAN override Apex Admin's password globally -> new 10-char password works
        res_owner_override = client.post(
            f"/api/v1/users/{new_admin_id}/reset-password",
            json={},
            headers={"Authorization": f"Bearer {owner_jwt}"}
        )
        assert res_owner_override.status_code == 200
        admin_pw2 = res_owner_override.json()["generated_password"]
        assert len(admin_pw2) == 10
        _ = login_v1(admin_email, admin_pw2)

        # 8. Hierarchy endpoint checks
        res_h = client.get(f"/api/v1/tenants/{apex_id}/hierarchy", headers={"Authorization": f"Bearer {apex_admin_jwt}"})
        assert res_h.status_code == 200
        h_data = res_h.json()
        assert any(t["email"] == teacher_email for t in h_data["teachers"])
        assert any(a["email"] == admin_email for a in h_data["admins"])

        # Horizon Dean cannot inspect Apex hierarchy -> 403
        assert client.get(f"/api/v1/tenants/{apex_id}/hierarchy", headers={"Authorization": f"Bearer {horizon_admin_jwt}"}).status_code == 403
    finally:
        db = SessionLocal()
        try:
            for email in (admin_email, teacher_email):
                u = db.query(User).filter(User.email == email).first()
                if u:
                    db.delete(u)
            db.commit()
        finally:
            db.close()


def test_authenticated_change_own_password():
    """Verify POST /api/v1/auth/change-password checks current password, length, and persists new hash."""
    owner_jwt = login_v1("owner@proctorlite.com", "OwnerMaster2026!")
    tenants = client.get("/api/v1/tenants", headers={"Authorization": f"Bearer {owner_jwt}"}).json()
    apex_id = next(t["id"] for t in tenants if t["slug"] == "apex")

    temp_email = f"pwtest.{uuid.uuid4().hex[:6]}@apex.edu"
    res_create = client.post(
        "/api/v1/users",
        json={"email": temp_email, "full_name": "PW Change User", "role": "teacher", "tenant_id": apex_id},
        headers={"Authorization": f"Bearer {owner_jwt}"}
    )
    assert res_create.status_code == 201
    initial_pw = res_create.json()["generated_password"]

    try:
        user_jwt = login_v1(temp_email, initial_pw)

        # Wrong current password -> 401
        res_wrong = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "WrongPassword99", "new_password": "NewValidPass2026!"},
            headers={"Authorization": f"Bearer {user_jwt}"}
        )
        assert res_wrong.status_code == 401

        # Too short new password -> 400
        res_short = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": initial_pw, "new_password": "short"},
            headers={"Authorization": f"Bearer {user_jwt}"}
        )
        assert res_short.status_code == 400

        # Valid change -> 200, old password stops working, new password works
        new_pw = "UpdatedPass2026!"
        res_ok = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": initial_pw, "new_password": new_pw},
            headers={"Authorization": f"Bearer {user_jwt}"}
        )
        assert res_ok.status_code == 200
        assert res_ok.json()["status"] == "success"

        assert client.post("/api/v1/auth/login", json={"email": temp_email, "password": initial_pw}).status_code == 401
        _ = login_v1(temp_email, new_pw)
    finally:
        db = SessionLocal()
        try:
            u = db.query(User).filter(User.email == temp_email).first()
            if u:
                db.delete(u)
            db.commit()
        finally:
            db.close()
