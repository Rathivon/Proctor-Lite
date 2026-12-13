import os
import time
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from backend.app.config import settings
from backend.app.core.database import SessionLocal
from backend.app.core.redis_client import cache_manager
from backend.app.core.retention import run_retention_sweep
from backend.app.core.storage import evidence_storage
from backend.app.main import app
from backend.app.models.audit import AuditLog
from backend.app.models.session import EventModel, SessionModel
from backend.app.models.tenant import Tenant
from backend.app.models.user import StudentProfile, User

client = TestClient(app)


def _login(email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _get_tenant_id(slug: str) -> str:
    with SessionLocal() as db:
        t = db.query(Tenant).filter(Tenant.slug == slug).first()
        assert t is not None
        return t.id


def test_impersonation_free_preview_and_read_only_guard():
    owner_token = _login("owner@proctorlite.com", "OwnerMaster2026!")
    apex_admin_token = _login("admin@apex.edu", "ApexAdmin2026!")
    horizon_id = _get_tenant_id("horizon")
    apex_id = _get_tenant_id("apex")

    # 1. Non-owner cannot use X-Preview-Tenant-ID
    forbid = client.get(
        "/api/exams",
        headers={"Authorization": f"Bearer {apex_admin_token}", "X-Preview-Tenant-ID": horizon_id},
    )
    # Verify protected admin route strictly rejects non-owner preview header
    forbid_stats = client.get(
        "/api/stats",
        headers={"Authorization": f"Bearer {apex_admin_token}", "X-Preview-Tenant-ID": horizon_id},
    )
    assert forbid_stats.status_code == 403

    # 2. Owner Preview scopes reads strictly to Horizon while preserving identity = owner
    verify_res = client.get(
        "/api/admin/verify",
        headers={"Authorization": f"Bearer {owner_token}", "X-Preview-Tenant-ID": horizon_id},
    )
    assert verify_res.status_code == 200
    v_data = verify_res.json()
    assert v_data["role"] == "owner"
    assert v_data["is_preview"] is True
    assert v_data["preview_mode"] == "read_only"
    assert v_data["tenant_id"] == horizon_id

    horizon_exams = client.get(
        "/api/exams",
        headers={"Authorization": f"Bearer {owner_token}", "X-Preview-Tenant-ID": horizon_id},
    ).json()
    assert all(e["tenant_id"] == horizon_id for e in horizon_exams)
    assert any(e["code"] == "MATH101" for e in horizon_exams)

    apex_exams = client.get(
        "/api/exams",
        headers={"Authorization": f"Bearer {owner_token}", "X-Preview-Tenant-ID": apex_id},
    ).json()
    assert all(e["tenant_id"] == apex_id for e in apex_exams)
    assert any(e["code"] == "CS101" for e in apex_exams)

    # 3. Mutations are blocked in default Read-Only Preview (403)
    blocked_create = client.post(
        "/api/exams",
        headers={"Authorization": f"Bearer {owner_token}", "X-Preview-Tenant-ID": horizon_id},
        json={"title": "Blocked Exam", "code": f"BLK-{uuid.uuid4().hex[:4]}", "questions": []},
    )
    assert blocked_create.status_code == 403

    blocked_settings = client.put(
        f"/api/v1/tenants/{horizon_id}/settings",
        headers={"Authorization": f"Bearer {owner_token}", "X-Preview-Tenant-ID": horizon_id},
        json={"flag_threshold": 22.0},
    )
    assert blocked_settings.status_code == 403

    # 4. Authorized Owner Action succeeds and writes audit override metadata
    ok_settings = client.put(
        f"/api/v1/tenants/{horizon_id}/settings",
        headers={
            "Authorization": f"Bearer {owner_token}",
            "X-Preview-Tenant-ID": horizon_id,
            "X-Preview-Mode": "authorized_action",
        },
        json={"flag_threshold": 18.0, "screen_share_required": False},
    )
    assert ok_settings.status_code == 200, ok_settings.text
    assert ok_settings.json()["proctoring_thresholds"]["flag_threshold"] == 18.0
    assert ok_settings.json()["proctoring_thresholds"]["screen_share_required"] is False

    with SessionLocal() as db:
        audit = (
            db.query(AuditLog)
            .filter(AuditLog.action == "tenant.settings_update", AuditLog.resource_id == horizon_id)
            .order_by(AuditLog.created_at.desc())
            .first()
        )
        assert audit is not None
        assert audit.details_json.get("owner_preview_override") is True


def test_granular_permissions_and_module_enforcement():
    owner_token = _login("owner@proctorlite.com", "OwnerMaster2026!")
    teacher_token = _login("prof.sharma@apex.edu", "ApexProf2026!")
    apex_admin_token = _login("admin@apex.edu", "ApexAdmin2026!")
    apex_id = _get_tenant_id("apex")

    # Non-owner cannot alter institution permission matrix
    forbid_perm = client.put(
        f"/api/v1/tenants/{apex_id}/permissions",
        headers={"Authorization": f"Bearer {apex_admin_token}"},
        json={"modules": {"coding_module": False}},
    )
    assert forbid_perm.status_code == 403

    try:
        # Disable coding module & teacher remote actions for Apex
        upd = client.put(
            f"/api/v1/tenants/{apex_id}/permissions",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={
                "modules": {"coding_module": False},
                "teacher": {"proctoring.remote_actions": False},
            },
        )
        assert upd.status_code == 200
        assert upd.json()["modules"]["coding_module"] is False
        assert upd.json()["permissions"]["teacher"]["proctoring.remote_actions"] is False

        # Coding sandbox blocked when Apex tenant header is supplied
        code_res = client.post(
            "/api/v1/coding/run",
            headers={"X-Tenant-ID": apex_id},
            json={"code": "def solution(x): return x", "language": "python", "test_cases": []},
        )
        assert code_res.status_code == 403

        # Teacher blocked from remote proctoring pause; Admin allowed
        sess_res = client.post("/api/login", json={"candidate_name": "Perm Check", "exam_code": "CS101"})
        assert sess_res.status_code == 200
        sid = sess_res.json()["id"]

        t_pause = client.post(f"/api/session/{sid}/pause", headers={"Authorization": f"Bearer {teacher_token}"})
        assert t_pause.status_code == 403

        a_pause = client.post(f"/api/session/{sid}/pause", headers={"Authorization": f"Bearer {apex_admin_token}"})
        assert a_pause.status_code == 200
    finally:
        # Restore defaults so other tests remain clean
        client.put(
            f"/api/v1/tenants/{apex_id}/permissions",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={
                "modules": {"coding_module": True},
                "teacher": {"proctoring.remote_actions": True},
            },
        )


def test_student_own_report_auth_and_public_tenant_list():
    pub = client.get("/api/v1/tenants/public")
    assert pub.status_code == 200
    insts = pub.json()["institutions"]
    assert any(i["slug"] == "apex" for i in insts)

    login_res = client.post("/api/student/login", json={"email": "alex@example.com", "roll_number": "STU-1001"})
    assert login_res.status_code == 200
    st_token = login_res.json()["token"]
    st_id = login_res.json()["student"]["id"]

    sess_res = client.post(
        "/api/login",
        json={"candidate_name": "Alex Johnson", "exam_code": "CS101", "student_id": st_id, "student_email": "alex@example.com"},
    )
    assert sess_res.status_code == 200
    sid = sess_res.json()["id"]

    # Unauthenticated request rejected
    unauth = client.get(f"/api/student/sessions/{sid}/report")
    assert unauth.status_code == 401

    # Different student rejected
    other_res = client.post("/api/student/login", json={"email": "priya@example.com", "roll_number": "STU-1002"})
    other_token = other_res.json()["token"]
    other_rep = client.get(f"/api/student/sessions/{sid}/report", headers={"Authorization": f"Bearer {other_token}"})
    assert other_rep.status_code == 403

    # Owning student receives HTML report
    own_rep = client.get(f"/api/student/sessions/{sid}/report?token={st_token}")
    assert own_rep.status_code == 200
    assert "ProctorLite Session Report" in own_rep.text


def test_retention_sweep_and_bounded_memory_cache():
    owner_token = _login("owner@proctorlite.com", "OwnerMaster2026!")
    apex_admin_token = _login("admin@apex.edu", "ApexAdmin2026!")

    # Non-owner cannot trigger system retention sweep
    assert client.post("/api/v1/health/retention/sweep", headers={"Authorization": f"Bearer {apex_admin_token}"}).status_code == 403

    # Cache manager respects MAX_LIVE_FRAMES_RAM cap
    cap = int(settings.MAX_LIVE_FRAMES_RAM)
    for idx in range(cap + 15):
        cache_manager.set_live_frame(f"cap-test-{idx}", f"frame-{idx}")
    assert len(cache_manager.get_all_live_frames()) <= cap

    # Seed old completed session + old event + old evidence file and verify cleanup
    old_sid = str(uuid.uuid4())
    old_dt = datetime.now(timezone.utc) - timedelta(days=120)
    with SessionLocal() as db:
        apex = db.query(Tenant).filter(Tenant.slug == "apex").first()
        db.add(
            SessionModel(
                id=old_sid,
                tenant_id=apex.id,
                candidate_name="Expired Candidate",
                exam_code="CS101",
                status="completed",
                started_at=old_dt,
                ended_at=old_dt,
            )
        )
        db.flush()
        db.add(
            EventModel(
                session_id=old_sid,
                type="tab_switch",
                severity="high",
                detail="Aged test event",
                timestamp=old_dt,
            )
        )
        db.commit()

    # Create an aged file on local evidence store
    ev_path = evidence_storage.put_bytes(f"{old_sid}/aged.jpg", b"fake-jpeg")
    local_file = os.path.join(evidence_storage.evidence_dir, old_sid, "aged.jpg")
    old_mtime = time.time() - (40 * 86400)
    os.utime(local_file, (old_mtime, old_mtime))

    sweep_res = client.post("/api/v1/health/retention/sweep", headers={"Authorization": f"Bearer {owner_token}"})
    assert sweep_res.status_code == 200
    summary = sweep_res.json()
    assert summary["sessions_deleted"] >= 1
    assert summary["evidence_cleanup"]["local_deleted"] >= 1
    assert not os.path.exists(local_file)

    with SessionLocal() as db:
        assert db.query(SessionModel).filter(SessionModel.id == old_sid).first() is None


def test_clean_cloud_seed_gating(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    import sys
    monkeypatch.delitem(sys.modules, "pytest", raising=False)

    from backend.app.config import Settings
    supa_cfg = Settings(
        ENVIRONMENT="development",
        DATABASE_URL="postgresql://user:pw@aws-1-ap-northeast-2.pooler.supabase.com:5432/postgres?sslmode=require",
        SEED_SAMPLE_DATA=None,
    )
    assert supa_cfg.seed_sample_data_enabled is False

    prod_cfg = Settings(ENVIRONMENT="production", DATABASE_URL="sqlite:///./local.db", SEED_SAMPLE_DATA=None)
    assert prod_cfg.seed_sample_data_enabled is False

    docker_dev_cfg = Settings(ENVIRONMENT="development", DATABASE_URL="postgresql://u:p@db:5432/proctorlite_db", SEED_SAMPLE_DATA=True)
    assert docker_dev_cfg.seed_sample_data_enabled is True

