import pytest
from fastapi.testclient import TestClient
from backend.app.main import app

client = TestClient(app)

def get_token(email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, f"Login failed for {email}: {res.text}"
    return res.json()["access_token"]

def test_rbac_tenant_listing():
    """Verify that only the Platform Owner can list all tenants."""
    owner_token = get_token("owner@proctorlite.com", "OwnerMaster2026!")
    teacher_token = get_token("prof.sharma@apex.edu", "ApexProf2026!")
    student_token = get_token("alex.j@apex.edu", "StudentPass2026!")

    # 1. Owner can list tenants
    res_owner = client.get("/api/v1/tenants", headers={"Authorization": f"Bearer {owner_token}"})
    assert res_owner.status_code == 200
    tenants = res_owner.json()
    slugs = [t["slug"] for t in tenants]
    assert "apex" in slugs
    assert "horizon" in slugs

    # 2. Teacher cannot list tenants (403 Forbidden)
    res_teacher = client.get("/api/v1/tenants", headers={"Authorization": f"Bearer {teacher_token}"})
    assert res_teacher.status_code == 403
    assert "Access denied" in res_teacher.json()["detail"]

    # 3. Student cannot list tenants (403 Forbidden)
    res_student = client.get("/api/v1/tenants", headers={"Authorization": f"Bearer {student_token}"})
    assert res_student.status_code == 403

def test_tenant_data_isolation_idor():
    """Verify that an admin from University A cannot access or modify University B's tenant."""
    apex_token = get_token("admin@apex.edu", "ApexAdmin2026!")
    horizon_token = get_token("dean@horizon.edu", "HorizonDean2026!")
    owner_token = get_token("owner@proctorlite.com", "OwnerMaster2026!")

    # Get Apex and Horizon IDs via Owner
    tenants = client.get("/api/v1/tenants", headers={"Authorization": f"Bearer {owner_token}"}).json()
    apex_id = next(t["id"] for t in tenants if t["slug"] == "apex")
    horizon_id = next(t["id"] for t in tenants if t["slug"] == "horizon")

    # 1. Apex SuperAdmin can access Apex tenant details
    res_apex_own = client.get(f"/api/v1/tenants/{apex_id}", headers={"Authorization": f"Bearer {apex_token}"})
    assert res_apex_own.status_code == 200
    assert res_apex_own.json()["slug"] == "apex"

    # 2. Apex SuperAdmin ATTEMPTS TO ACCESS Horizon details (Cross-Tenant IDOR Attack) -> 403 FORBIDDEN!
    res_apex_cross = client.get(f"/api/v1/tenants/{horizon_id}", headers={"Authorization": f"Bearer {apex_token}"})
    assert res_apex_cross.status_code == 403
    assert "cannot access tenant settings belonging to another institution" in res_apex_cross.json()["detail"]

    # 3. Apex SuperAdmin ATTEMPTS TO MODIFY Horizon branding -> 403 FORBIDDEN!
    res_hack = client.put(
        f"/api/v1/tenants/{horizon_id}",
        json={"name": "Hacked University"},
        headers={"Authorization": f"Bearer {apex_token}"}
    )
    assert res_hack.status_code == 403

def test_audit_logging_trail():
    """Verify that sensitive actions are recorded in the append-only audit trail."""
    owner_token = get_token("owner@proctorlite.com", "OwnerMaster2026!")

    # 1. Query audit logs via owner
    res_logs = client.get("/api/v1/audit-logs", headers={"Authorization": f"Bearer {owner_token}"})
    assert res_logs.status_code == 200
    logs = res_logs.json()
    assert len(logs) > 0
    actions = [l["action"] for l in logs]
    assert any("auth.login_success" in a for a in actions)

    # 2. Check tenant scoping: Horizon Dean only sees Horizon audit events
    horizon_token = get_token("dean@horizon.edu", "HorizonDean2026!")
    res_h_logs = client.get("/api/v1/audit-logs", headers={"Authorization": f"Bearer {horizon_token}"})
    assert res_h_logs.status_code == 200
    h_logs = res_h_logs.json()
    for l in h_logs:
        if l["tenant_id"]:
            # All logged tenant events must be for Horizon
            tenants = client.get("/api/v1/tenants", headers={"Authorization": f"Bearer {owner_token}"}).json()
            horizon_id = next(t["id"] for t in tenants if t["slug"] == "horizon")
            assert l["tenant_id"] == horizon_id
