import os
import json
import secrets
import asyncio
from collections import deque
from collections.abc import MutableMapping
from datetime import datetime, timezone
from typing import Dict, Set, Optional, List, Any
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Depends, Header, Query, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel

from backend.app.db import (
    init_db, create_session, end_session, get_session,
    list_sessions, add_event, get_session_events,
    create_exam, get_exam, get_exam_by_code, list_exams, delete_exam,
    submit_exam_answers, update_session_status,
    get_or_create_student, get_student_by_credentials, get_student_by_id, get_student_dashboard_data,
    reap_stale_sessions
)
from backend.app.evidence import (
    EVIDENCE_DIR, decode_base64_frame, save_evidence_image, save_screenshot_evidence,
    face_analyzer, violation_throttler, cleanup_old_evidence, release_session_detector_state
)
from backend.app.report import generate_report_html, generate_report_pdf

from backend.app.config import settings
from backend.app.core.database import init_db_models, SessionLocal
from backend.app.core.seed import seed_enterprise_data
from backend.app.core.auth import decode_token, create_access_token, hash_password
from backend.app.core.audit import log_audit_action
from backend.app.core.permissions import enforce_module_enabled, enforce_role_capability, resolve_tenant_policy
from backend.app.core.redis_client import cache_manager
from backend.app.core.retention import retention_scheduler_loop, run_retention_sweep
from backend.app.core.storage import evidence_storage
from backend.app.core.tenants import (
    CallerContext,
    build_caller_context,
    ensure_writable_context,
    resolve_tenant_context,
    resolve_user_from_token,
)
from backend.app.models.tenant import Tenant
from backend.app.models.user import User
from backend.app.routers.health import router as health_v1_router
from backend.app.routers.auth import router as auth_v1_router
from backend.app.routers.tenants import router as tenants_v1_router
from backend.app.routers.users import router as users_v1_router
from backend.app.routers.audit import router as audit_v1_router
from backend.app.routers.verification import router as verification_v1_router
from backend.app.routers.coding import router as coding_v1_router

# Event risk weight mapping
EVENT_WEIGHTS = {
    "no_face": 3.0,
    "multi_face": 5.0,
    "head_turn": 2.0,
    "tab_switch": 2.0,
    "fullscreen_exit": 3.0,
    "window_blur": 1.5,
    "copy_paste": 3.0,
    "right_click": 1.0,
    "audio_anomaly": 2.5,
    "shortcut_attempt": 2.0,
    "phone_detected": 15.0,
    "secondary_device_detected": 15.0,
    "multi_person": 10.0,
    "display_extended": 8.0,
    "virtual_camera_detected": 10.0
}

# Event severity mapping
EVENT_SEVERITY = {
    "no_face": "high",
    "multi_face": "high",
    "head_turn": "medium",
    "tab_switch": "high",
    "fullscreen_exit": "high",
    "window_blur": "medium",
    "copy_paste": "high",
    "right_click": "low",
    "audio_anomaly": "medium",
    "shortcut_attempt": "medium",
    "phone_detected": "critical",
    "secondary_device_detected": "critical",
    "multi_person": "high",
    "display_extended": "high",
    "virtual_camera_detected": "high"
}

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize unified enterprise database & default tenant data
    init_db_models()
    seed_enterprise_data()
    init_db()
    reap_stale_sessions()
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    cleanup_old_evidence()

    stop_event = asyncio.Event()
    retention_task = None
    if not os.getenv("PYTEST_CURRENT_TEST"):
        # Execute initial startup sweep off the event loop and schedule periodic free-tier cleanup
        asyncio.create_task(asyncio.to_thread(run_retention_sweep))
        retention_task = asyncio.create_task(retention_scheduler_loop(stop_event))

    try:
        yield
    finally:
        stop_event.set()
        if retention_task is not None:
            retention_task.cancel()
            try:
                await retention_task
            except asyncio.CancelledError:
                pass

app = FastAPI(title="ProctorLite Enterprise API", version="3.0.0", lifespan=lifespan)

# Mount Enterprise Routers
app.include_router(health_v1_router)
app.include_router(auth_v1_router)
app.include_router(tenants_v1_router)
app.include_router(users_v1_router)
app.include_router(audit_v1_router)
app.include_router(verification_v1_router)
app.include_router(coding_v1_router)

# CORS middleware (supports exact Vercel origin list or wildcard regex for local/dev)
_cors_origins = settings.cors_origins_list
_allow_all_cors = "*" in _cors_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=[] if _allow_all_cors else _cors_origins,
    allow_origin_regex="https?://.*" if _allow_all_cors else None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD") or getattr(settings, "admin_password", None) or "newsecretpassword123"
ALLOWED_ADMIN_PASSWORDS: Set[str] = {
    ADMIN_PASSWORD,
    settings.OWNER_PASSWORD
}
ACTIVE_ADMIN_TOKENS: deque = deque(maxlen=250)


# Admin Auth Dependency: Validates signed JWT, active session token, or dev admin env password
# and resolves impersonation-free CallerContext with optional Owner preview headers.
def verify_admin_token(
    authorization: Optional[str] = Header(None),
    token: Optional[str] = Query(None),
    x_preview_tenant_id: Optional[str] = Header(None, alias="X-Preview-Tenant-ID"),
    x_preview_mode: Optional[str] = Header(None, alias="X-Preview-Mode"),
) -> CallerContext:
    provided_token = None
    if authorization:
        if authorization.startswith("Bearer "):
            provided_token = authorization.split(" ", 1)[1].strip()
        else:
            provided_token = authorization.strip()
    elif token:
        provided_token = token.strip()

    with SessionLocal() as db:
        user = resolve_user_from_token(provided_token, db, active_admin_tokens=set(ACTIVE_ADMIN_TOKENS))
        if user.role not in ("owner", "super_admin", "teacher"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Administrative or instructor privileges required.",
            )
        ctx = build_caller_context(
            user,
            db,
            x_preview_tenant_id=x_preview_tenant_id,
            x_preview_mode=x_preview_mode,
        )
        # Detach cleanly so CallerContext remains safe outside SessionLocal scope
        db.expunge(user)
        return ctx

class AdminLoginPayload(BaseModel):
    password: str

@app.post("/api/admin/login")
async def admin_login(payload: AdminLoginPayload):
    given_pw = payload.password.strip()
    is_valid = (
        (ADMIN_PASSWORD and secrets.compare_digest(given_pw, ADMIN_PASSWORD)) or
        secrets.compare_digest(given_pw, settings.OWNER_PASSWORD)
    )
    if not is_valid:
        raise HTTPException(status_code=401, detail="Invalid admin password")

    # Issue a cryptographically signed JWT so /api/v1/* and /api/* share verified auth
    with SessionLocal() as db:
        owner = db.query(User).filter(User.role == "owner").first()
        if not owner:
            owner = User(
                id="sys-owner-master",
                email=settings.OWNER_EMAIL,
                password_hash=hash_password(settings.OWNER_PASSWORD),
                full_name="Platform Owner",
                role="owner",
                is_active=True,
                is_verified=True
            )
            db.add(owner)
            db.commit()
            db.refresh(owner)
        token_payload = {
            "sub": owner.id,
            "email": owner.email,
            "role": owner.role,
            "tenant_id": owner.tenant_id,
            "full_name": owner.full_name,
        }

    new_token = create_access_token(token_payload)
    ACTIVE_ADMIN_TOKENS.append(new_token)
    return {
        "status": "success",
        "token": new_token,
        "message": "Admin authenticated successfully"
    }

@app.get("/api/admin/verify")
async def admin_verify_token(ctx: CallerContext = Depends(verify_admin_token)):
    return {
        "status": "valid",
        "role": ctx.role,
        "is_preview": ctx.is_preview,
        "preview_mode": ctx.preview_mode,
        "tenant_id": ctx.effective_tenant_id,
    }

# Active Admin WebSockets Connection Manager
class AdminWebSocketManager:
    def __init__(self):
        self.active_connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.add(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        dead_sockets = set()
        for connection in list(self.active_connections):
            try:
                await connection.send_json(message)
            except Exception:
                dead_sockets.add(connection)
        for ws in dead_sockets:
            if ws in self.active_connections:
                self.active_connections.remove(ws)

admin_ws_manager = AdminWebSocketManager()

# Bounded Live Frame & Student Token Stores (Upstash Redis with capped RAM fallback)
# Preserved as lightweight dict-like proxy backed by cache_manager for 512 MB RAM safety.
class _LiveFramesProxy(MutableMapping):
    def __getitem__(self, key: str) -> str:
        val = cache_manager.get_live_frame(key)
        if val is None:
            raise KeyError(key)
        return val

    def __setitem__(self, key: str, value: str) -> None:
        cache_manager.set_live_frame(key, value)

    def __delitem__(self, key: str) -> None:
        if cache_manager.get_live_frame(key) is None:
            raise KeyError(key)
        cache_manager.delete_live_frame(key)

    def __iter__(self):
        return iter(cache_manager.get_all_live_frames())

    def __len__(self) -> int:
        return len(cache_manager.get_all_live_frames())


latest_live_frames = _LiveFramesProxy()

# Pydantic Schemas
class StudentLoginRequest(BaseModel):
    email: str
    roll_number: Optional[str] = ""
    name: Optional[str] = None

class LoginRequest(BaseModel):
    candidate_name: str
    exam_code: str
    student_id: Optional[str] = None
    student_email: Optional[str] = None

class ClientEventRequest(BaseModel):
    event_type: str
    detail: Optional[str] = ""
    frame_b64: Optional[str] = None

class CreateExamRequest(BaseModel):
    title: str
    code: str
    duration_mins: int = 30
    total_marks: int = 100
    pass_marks: int = 50
    description: Optional[str] = ""
    questions: List[Dict[str, Any]]

class SubmitExamRequest(BaseModel):
    answers: Dict[str, Any]
    exam_code: Optional[str] = None

class UpdateSessionStatusRequest(BaseModel):
    status: str
    cheating_status: Optional[str] = None

# STUDENT AUTH & DASHBOARD ENDPOINTS

@app.post("/api/student/login")
async def student_login(
    req: StudentLoginRequest,
    resolved_tenant: Optional[Tenant] = Depends(resolve_tenant_context),
):
    email = req.email.strip().lower()
    roll = (req.roll_number or "").strip().upper()
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="A valid student email is required.")

    from backend.app.models.user import User, StudentProfile
    from backend.app.routers.users import get_missing_student_fields

    credentials_changed = False
    missing_fields: List[str] = []
    verification_status = "pending"
    is_preassigned = False
    student: Optional[Dict[str, Any]] = None

    with SessionLocal() as db_session:
        u = db_session.query(User).filter(User.email == email).first()

        if u:
            if not u.is_active:
                raise HTTPException(status_code=403, detail="Your student account is suspended. Contact your institution admin.")

            prof = db_session.query(StudentProfile).filter(StudentProfile.user_id == u.id).first()
            if not prof:
                prof = StudentProfile(
                    user_id=u.id,
                    enrollment_id=roll,
                    department="General",
                    verification_status="pending"
                )
                db_session.add(prof)
                db_session.flush()

            existing_roll = (prof.enrollment_id or "").strip().upper()
            if existing_roll and not existing_roll.startswith("UNASSIGNED-") and roll and roll != existing_roll:
                # Student attempted entry with changed credentials -> require instructor verification
                credentials_changed = True
                prof.verification_status = "pending"
                prof.rejection_reason = f"New Roll ID ({roll}) does not match assigned Roll ID ({existing_roll}). Re-verification required."
                u.is_verified = False

            missing_fields = get_missing_student_fields(u, prof)
            verification_status = prof.verification_status
            is_preassigned = (prof.verification_status == "approved") and u.is_verified and not credentials_changed

            db_session.commit()
            db_session.refresh(u)
            db_session.refresh(prof)

            effective_roll = prof.enrollment_id or roll
            student = {
                "id": u.id,
                "tenant_id": u.tenant_id,
                "name": u.full_name or "",
                "email": u.email,
                "roll_number": effective_roll or ""
            }
        else:
            # Brand-new / unassigned credentials -> requires Roll ID and full verification queue approval
            if not roll:
                raise HTTPException(status_code=400, detail="Student email and Roll Number/ID are required for new credentials.")

            active_tenant = (
                resolved_tenant
                or db_session.query(Tenant).filter(Tenant.slug == "apex").first()
                or db_session.query(Tenant).first()
            )
            if active_tenant is not None:
                enforce_role_capability(active_tenant.config_json, "student", "portal.unassigned_entry")

            target_tid = active_tenant.id if active_tenant else None
            u = User(
                email=email,
                password_hash=hash_password("Student123!"),
                full_name=(req.name or "Candidate").strip(),
                role="student",
                tenant_id=target_tid,
                is_verified=False
            )
            db_session.add(u)
            db_session.flush()
            prof = StudentProfile(
                user_id=u.id,
                enrollment_id=roll,
                department="General",
                verification_status="pending"
            )
            db_session.add(prof)
            db_session.commit()
            db_session.refresh(u)

            student = {
                "id": u.id,
                "tenant_id": u.tenant_id,
                "name": u.full_name or "Candidate",
                "email": u.email,
                "roll_number": roll,
            }
            verification_status = "pending"
            is_preassigned = False
            missing_fields = get_missing_student_fields(u, prof)

    token = secrets.token_hex(32)
    cache_manager.set_student_token(token, student)
    return {
        "status": "success",
        "token": token,
        "student": student,
        "verification_status": verification_status,
        "is_preassigned": is_preassigned,
        "needs_profile_completion": len(missing_fields) > 0,
        "missing_fields": missing_fields,
        "credentials_changed": credentials_changed,
    }

def get_current_student(
    authorization: Optional[str] = Header(None),
    token: Optional[str] = Query(None)
) -> Optional[Dict[str, Any]]:
    provided = None
    if authorization and authorization.startswith("Bearer "):
        provided = authorization.split(" ", 1)[1]
    elif token:
        provided = token
    if provided:
        cached = cache_manager.get_student_token(provided)
        if cached:
            return cached
        try:
            claims = decode_token(provided)
            if claims.get("sub"):
                return {
                    "id": claims["sub"],
                    "email": claims.get("email"),
                    "name": claims.get("full_name", "Candidate"),
                    "tenant_id": claims.get("tenant_id"),
                }
        except Exception:
            pass
    return None

@app.get("/api/student/me")
async def get_student_profile(authorization: Optional[str] = Header(None), token: Optional[str] = Query(None)):
    student = get_current_student(authorization, token)
    if not student:
        raise HTTPException(status_code=401, detail="Unauthorized or expired student session.")
    return student

@app.get("/api/student/dashboard")
async def get_student_dashboard(
    authorization: Optional[str] = Header(None),
    token: Optional[str] = Query(None),
    email: Optional[str] = Query(None),
    roll_number: Optional[str] = Query(None)
):
    student = get_current_student(authorization, token)
    identifier = None
    if student:
        identifier = student["id"]
    elif not settings.is_production and email and roll_number:
        # Query credentials fallback restricted strictly to non-production dev mode
        verified = get_student_by_credentials(email, roll_number)
        if verified:
            identifier = verified["id"]
    elif not settings.is_production and email:
        identifier = email

    if not identifier:
        raise HTTPException(status_code=401, detail="Student authentication required to access dashboard.")

    data = get_student_dashboard_data(identifier)
    return data


@app.get("/api/student/sessions/{session_id}/report")
async def get_student_own_report(
    session_id: str,
    format: str = "html",
    authorization: Optional[str] = Header(None),
    token: Optional[str] = Query(None),
):
    """Authenticated student report download (replaces broken static token link)."""
    student = get_current_student(authorization, token)
    if not student:
        raise HTTPException(status_code=401, detail="Student authentication required to view session report.")

    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")

    stu_id = str(student.get("id") or "")
    stu_email = str(student.get("email") or "").lower().strip()
    sess_email = str(session.get("student_email") or "").lower().strip()
    if session.get("student_id") != stu_id and (not stu_email or sess_email != stu_email):
        raise HTTPException(status_code=403, detail="Access denied: report belongs to another student.")

    with SessionLocal() as db:
        tenant = db.query(Tenant).filter(Tenant.id == session.get("tenant_id")).first()
        if tenant is not None:
            enforce_role_capability(tenant.config_json, "student", "portal.reports")

    events = get_session_events(session_id)
    if format == "pdf":
        pdf_bytes, media_type = generate_report_pdf(session, events, base_dir=".")
        filename = f"report_{session_id}.pdf" if media_type == "application/pdf" else f"report_{session_id}.html"
        return Response(
            content=pdf_bytes,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    html_content = generate_report_html(session, events, base_dir=".")
    return HTMLResponse(content=html_content)


# CANDIDATE AUTH & SESSION ENDPOINTS

@app.post("/api/login")
async def login_candidate(
    req: LoginRequest,
    resolved_tenant: Optional[Tenant] = Depends(resolve_tenant_context),
):
    if not req.candidate_name.strip() or not req.exam_code.strip():
        raise HTTPException(status_code=400, detail="Candidate name and exam code are required.")

    student_tenant_id: Optional[str] = resolved_tenant.id if resolved_tenant else None

    # Multi-tenant verification check: If student identifier is provided, verify teacher approval & complete profile
    if req.student_id or req.student_email:
        from backend.app.models.user import User, StudentProfile
        from backend.app.routers.users import get_missing_student_fields
        with SessionLocal() as db:
            user = None
            if req.student_id:
                user = db.query(User).filter(User.id == req.student_id).first()
            elif req.student_email:
                user = db.query(User).filter(User.email == req.student_email.lower().strip()).first()

            if user and user.role == "student":
                if not user.is_active:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Your student account is suspended."
                    )
                if user.tenant_id:
                    student_tenant_id = user.tenant_id
                profile = db.query(StudentProfile).filter(StudentProfile.user_id == user.id).first()
                if profile and profile.verification_status != "approved":
                    status_text = "pending teacher approval" if profile.verification_status == "pending" else f"{profile.verification_status}: {profile.rejection_reason or 'Identity verification required'}"
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Candidate onboarding verification is {status_text}. You cannot enter the exam room until approved by your instructor."
                    )
                missing_fields = get_missing_student_fields(user, profile)
                if missing_fields:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Please complete your student profile details before entering the exam ({', '.join(missing_fields)})."
                    )

    exam = get_exam_by_code(req.exam_code.strip(), tenant_id=student_tenant_id) or get_exam_by_code(req.exam_code.strip())
    effective_tid = student_tenant_id or (exam.get("tenant_id") if exam else None)
    session = create_session(
        req.candidate_name.strip(),
        req.exam_code.strip(),
        student_id=req.student_id,
        student_email=req.student_email,
        tenant_id=effective_tid,
    )
    
    # Notify admins asynchronously
    await admin_ws_manager.broadcast({
        "type": "SESSION_CREATED",
        "session": session,
        "exam": exam
    })
    return session

@app.post("/api/session/{session_id}/end")
async def end_candidate_session(session_id: str):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    updated = end_session(session_id)
    cache_manager.delete_live_frame(session_id)
    release_session_detector_state(session_id)

    await admin_ws_manager.broadcast({
        "type": "SESSION_ENDED",
        "session": updated
    })
    return updated

@app.post("/api/session/{session_id}/submit")
async def submit_candidate_exam(session_id: str, req: SubmitExamRequest):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    result = submit_exam_answers(session_id, req.answers, req.exam_code)
    cache_manager.delete_live_frame(session_id)
    release_session_detector_state(session_id)

    await admin_ws_manager.broadcast({
        "type": "EXAM_SUBMITTED",
        "session_id": session_id,
        "session": result["session"],
        "score": result["score"],
        "percentage": result["percentage"],
        "cheating_status": result["cheating_status"]
    })
    return result

@app.post("/api/session/{session_id}/event")
async def log_client_event(session_id: str, req: ClientEventRequest):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    ev_type = req.event_type
    severity = EVENT_SEVERITY.get(ev_type, "low")
    weight = EVENT_WEIGHTS.get(ev_type, 1.0)

    # Save screenshot evidence if frame_b64 is supplied (e.g. for tab_switch or secondary device)
    evidence_path = None
    if req.frame_b64:
        evidence_path = save_screenshot_evidence(session_id, req.frame_b64, ev_type)

    event = add_event(
        session_id=session_id,
        event_type=ev_type,
        severity=severity,
        detail=req.detail or f"Client event: {ev_type}",
        evidence_path=evidence_path,
        weight=weight
    )

    updated_session = get_session(session_id)

    # Broadcast to admin socket
    await admin_ws_manager.broadcast({
        "type": "NEW_VIOLATION",
        "session_id": session_id,
        "session": updated_session,
        "event": event
    })

    return {
        "status": "success",
        "event": event,
        "risk_score": updated_session["risk_score"],
        "flagged": updated_session["status"] == "flagged",
        "cheating_status": updated_session.get("cheating_status", "clean"),
        "evidence_path": evidence_path
    }

# EXAM MANAGEMENT ENDPOINTS

def _scoped_tenant_for_ctx(ctx: CallerContext) -> Optional[str]:
    """Returns tenant_id to enforce on scoped reads/writes (None only for global non-preview Owner)."""
    if ctx.is_preview:
        return ctx.effective_tenant_id
    if ctx.is_owner:
        return None
    return ctx.effective_tenant_id


def _enforce_session_tenant(ctx: CallerContext, session: Dict[str, Any]) -> None:
    scoped_tid = _scoped_tenant_for_ctx(ctx)
    if scoped_tid and session.get("tenant_id") and session.get("tenant_id") != scoped_tid:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: session belongs to another institution.",
        )


@app.get("/api/exams")
async def get_all_exams(
    resolved_tenant: Optional[Tenant] = Depends(resolve_tenant_context),
    x_preview_tenant_id: Optional[str] = Header(None, alias="X-Preview-Tenant-ID"),
    authorization: Optional[str] = Header(None),
):
    scoped_tid = resolved_tenant.id if resolved_tenant else None
    if not scoped_tid and x_preview_tenant_id and authorization:
        with SessionLocal() as db:
            try:
                user = resolve_user_from_token(authorization.split(" ", 1)[-1].strip(), db, active_admin_tokens=set(ACTIVE_ADMIN_TOKENS))
                ctx = build_caller_context(user, db, x_preview_tenant_id=x_preview_tenant_id)
                scoped_tid = ctx.effective_tenant_id
            except Exception:
                pass
    elif not scoped_tid and authorization:
        with SessionLocal() as db:
            try:
                user = resolve_user_from_token(authorization.split(" ", 1)[-1].strip(), db, active_admin_tokens=set(ACTIVE_ADMIN_TOKENS))
                if user.role != "owner":
                    scoped_tid = user.tenant_id
            except Exception:
                pass
    return list_exams(tenant_id=scoped_tid)

@app.get("/api/exams/{code}")
async def get_exam_details(
    code: str,
    resolved_tenant: Optional[Tenant] = Depends(resolve_tenant_context),
):
    exam = get_exam_by_code(code, tenant_id=resolved_tenant.id if resolved_tenant else None)
    if not exam and resolved_tenant is not None:
        exam = get_exam_by_code(code)
    if not exam:
        raise HTTPException(status_code=404, detail=f"Exam with code '{code}' not found")
    return exam

@app.post("/api/exams")
async def create_new_exam(
    req: CreateExamRequest,
    request: Request,
    ctx: CallerContext = Depends(verify_admin_token),
):
    ensure_writable_context(ctx, capability="exams.manage")
    if not req.title.strip() or not req.code.strip():
        raise HTTPException(status_code=400, detail="Exam title and code are required.")

    target_tid = _scoped_tenant_for_ctx(ctx)
    existing = get_exam_by_code(req.code.strip(), tenant_id=target_tid)
    if existing:
        raise HTTPException(status_code=400, detail=f"Exam code '{req.code}' already exists.")

    new_exam = create_exam(
        title=req.title,
        code=req.code,
        duration_mins=req.duration_mins,
        total_marks=req.total_marks,
        pass_marks=req.pass_marks,
        description=req.description or "",
        questions=req.questions,
        tenant_id=target_tid,
        created_by_user_id=ctx.user.id,
    )

    with SessionLocal() as db:
        log_audit_action(
            db,
            action="exam.created",
            actor_user=ctx.user,
            resource_type="exam",
            resource_id=new_exam["id"],
            details_json={"code": new_exam["code"], "tenant_id": new_exam["tenant_id"], **ctx.audit_extra()},
            request=request,
        )

    await admin_ws_manager.broadcast({
        "type": "EXAM_CREATED",
        "exam": new_exam
    })
    return new_exam

@app.delete("/api/exams/{exam_id}")
async def delete_existing_exam(
    exam_id: str,
    request: Request,
    ctx: CallerContext = Depends(verify_admin_token),
):
    ensure_writable_context(ctx, capability="exams.manage")
    scoped_tid = _scoped_tenant_for_ctx(ctx)
    exam = get_exam(exam_id)
    if not exam:
        raise HTTPException(status_code=404, detail="Exam not found")
    if scoped_tid and exam.get("tenant_id") and exam.get("tenant_id") != scoped_tid:
        raise HTTPException(status_code=403, detail="Access denied: exam belongs to another institution.")

    deleted = delete_exam(exam_id, tenant_id=scoped_tid)
    if not deleted:
        raise HTTPException(status_code=404, detail="Exam not found")

    with SessionLocal() as db:
        log_audit_action(
            db,
            action="exam.deleted",
            actor_user=ctx.user,
            resource_type="exam",
            resource_id=exam_id,
            details_json={"code": exam.get("code"), "tenant_id": exam.get("tenant_id"), **ctx.audit_extra()},
            request=request,
        )

    await admin_ws_manager.broadcast({
        "type": "EXAM_DELETED",
        "exam_id": exam_id
    })
    return {"status": "success", "message": "Exam deleted successfully"}

# ADMIN SESSION & REPORT ENDPOINTS

@app.get("/api/sessions")
async def get_all_sessions(ctx: CallerContext = Depends(verify_admin_token)):
    return list_sessions(tenant_id=_scoped_tenant_for_ctx(ctx))

@app.get("/api/sessions/live-frames")
async def get_all_live_frames(
    authorization: Optional[str] = Header(None),
    x_preview_tenant_id: Optional[str] = Header(None, alias="X-Preview-Tenant-ID"),
):
    scoped_tid = None
    if authorization:
        with SessionLocal() as db:
            try:
                user = resolve_user_from_token(authorization.split(" ", 1)[-1].strip(), db, active_admin_tokens=set(ACTIVE_ADMIN_TOKENS))
                ctx = build_caller_context(user, db, x_preview_tenant_id=x_preview_tenant_id)
                scoped_tid = _scoped_tenant_for_ctx(ctx)
            except Exception:
                pass
    return cache_manager.get_all_live_frames(tenant_id=scoped_tid)

@app.get("/api/session/{session_id}/live-frame")
async def get_single_live_frame(session_id: str):
    frame = cache_manager.get_live_frame(session_id)
    if not frame:
        raise HTTPException(status_code=404, detail="No active live frame available")
    return {"session_id": session_id, "frame": frame}

@app.get("/api/sessions/{session_id}")
async def get_session_detail(session_id: str, ctx: CallerContext = Depends(verify_admin_token)):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    _enforce_session_tenant(ctx, session)
    events = get_session_events(session_id)

    # Attach candidate biometric identity if enrolled
    try:
        from backend.app.models.user import User, StudentProfile
        with SessionLocal() as db_session:
            stu_id = session.get("student_id")
            stu_email = session.get("student_email")
            user = None
            if stu_id:
                user = db_session.query(User).filter(User.id == stu_id).first()
            if not user and stu_email:
                user = db_session.query(User).filter(User.email == stu_email.lower().strip()).first()
            if user and user.student_profile:
                prof = user.student_profile
                session["photo_url"] = prof.photo_url
                session["id_card_url"] = prof.id_card_url
                session["enrollment_id"] = prof.enrollment_id
                session["verification_status"] = prof.verification_status
    except Exception:
        pass

    return {
        "session": session,
        "events": events
    }

@app.post("/api/session/{session_id}/status")
async def update_session_admin_status(
    session_id: str,
    req: UpdateSessionStatusRequest,
    request: Request,
    ctx: CallerContext = Depends(verify_admin_token)
):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    _enforce_session_tenant(ctx, session)
    ensure_writable_context(ctx, capability="proctoring.override_verdict")

    updated = update_session_status(session_id, req.status, req.cheating_status)
    with SessionLocal() as db:
        log_audit_action(
            db,
            action="session.verdict_override",
            actor_user=ctx.user,
            resource_type="session",
            resource_id=session_id,
            details_json={"status": req.status, "cheating_status": req.cheating_status, **ctx.audit_extra()},
            request=request,
        )

    await admin_ws_manager.broadcast({
        "type": "SESSION_UPDATED",
        "session": updated
    })
    return updated

@app.get("/api/sessions/{session_id}/report")
async def get_session_report(session_id: str, format: str = "html", ctx: CallerContext = Depends(verify_admin_token)):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    _enforce_session_tenant(ctx, session)
    if ctx.tenant_config is not None and not ctx.is_owner:
        enforce_role_capability(ctx.tenant_config, ctx.role, "reports.export")
    elif ctx.is_preview and ctx.tenant_config is not None:
        enforce_module_enabled(ctx.tenant_config, "audit_reports")
    events = get_session_events(session_id)

    if format == "pdf":
        pdf_bytes, media_type = generate_report_pdf(session, events, base_dir=".")
        filename = f"report_{session_id}.pdf" if media_type == "application/pdf" else f"report_{session_id}.html"
        return Response(
            content=pdf_bytes,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'}
        )
    else:
        html_content = generate_report_html(session, events, base_dir=".")
        return HTMLResponse(content=html_content)

@app.get("/api/stats")
async def get_overview_stats(ctx: CallerContext = Depends(verify_admin_token)):
    scoped_tid = _scoped_tenant_for_ctx(ctx)
    sessions = list_sessions(tenant_id=scoped_tid)
    exams = list_exams(tenant_id=scoped_tid)
    total = len(sessions)
    active = sum(1 for s in sessions if s.get("status") == "active")
    flagged = sum(1 for s in sessions if s.get("status") == "flagged" or s.get("cheating_status") == "cheated")
    completed = sum(1 for s in sessions if s.get("status") == "completed")
    avg_risk = (sum(s.get("risk_score", 0.0) for s in sessions) / total) if total > 0 else 0.0
    
    scores = [s.get("percentage") for s in sessions if s.get("percentage") is not None]
    avg_score = round(sum(scores) / len(scores), 1) if scores else 0.0

    return {
        "total_sessions": total,
        "active_sessions": active,
        "flagged_sessions": flagged,
        "completed_sessions": completed,
        "average_risk_score": round(avg_risk, 2),
        "total_exams": len(exams),
        "average_exam_score": avg_score
    }

# WEBSOCKET ENDPOINTS & REMOTE PROCTORING ENGINE

active_candidate_sockets: Dict[str, WebSocket] = {}

class ProctorMessageRequest(BaseModel):
    message: str

class ProctorTerminateRequest(BaseModel):
    reason: str = "Exam terminated remotely by proctor."

@app.post("/api/session/{session_id}/message")
async def send_proctor_message(
    session_id: str,
    req: ProctorMessageRequest,
    ctx: CallerContext = Depends(verify_admin_token)
):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    _enforce_session_tenant(ctx, session)
    ensure_writable_context(ctx, capability="proctoring.remote_actions", module_key="live_monitoring")

    ws = active_candidate_sockets.get(session_id)
    if ws:
        try:
            await ws.send_json({
                "type": "PROCTOR_MESSAGE",
                "message": req.message,
                "timestamp": datetime.now(timezone.utc).isoformat()
            })
        except Exception:
            pass

    return {"status": "sent", "session_id": session_id, "message": req.message}

@app.post("/api/session/{session_id}/terminate")
async def terminate_session_remotely(
    session_id: str,
    req: ProctorTerminateRequest,
    request: Request,
    ctx: CallerContext = Depends(verify_admin_token)
):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    _enforce_session_tenant(ctx, session)
    ensure_writable_context(ctx, capability="proctoring.remote_actions", module_key="live_monitoring")

    updated = update_session_status(session_id, "flagged", "cheated")
    ws = active_candidate_sockets.get(session_id)
    if ws:
        try:
            await ws.send_json({
                "type": "EXAM_TERMINATED",
                "reason": req.reason,
                "risk_score": updated["risk_score"]
            })
            await ws.close(code=4003, reason="Terminated by proctor")
        except Exception:
            pass

    active_candidate_sockets.pop(session_id, None)
    cache_manager.delete_live_frame(session_id)
    release_session_detector_state(session_id)

    with SessionLocal() as db:
        log_audit_action(
            db,
            action="session.terminated",
            actor_user=ctx.user,
            resource_type="session",
            resource_id=session_id,
            details_json={"reason": req.reason, **ctx.audit_extra()},
            request=request,
        )

    await admin_ws_manager.broadcast({
        "type": "SESSION_UPDATED",
        "session": updated
    })
    return {"status": "terminated", "session": updated}

@app.post("/api/session/{session_id}/pause")
async def pause_session_remotely(
    session_id: str,
    ctx: CallerContext = Depends(verify_admin_token)
):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    _enforce_session_tenant(ctx, session)
    ensure_writable_context(ctx, capability="proctoring.remote_actions", module_key="live_monitoring")

    ws = active_candidate_sockets.get(session_id)
    if ws:
        try:
            await ws.send_json({
                "type": "EXAM_PAUSED",
                "message": "Your assessment has been paused by the proctor for integrity review."
            })
        except Exception:
            pass
    return {"status": "paused", "session_id": session_id}

@app.websocket("/ws/exam/{session_id}")
async def websocket_exam(websocket: WebSocket, session_id: str):
    await websocket.accept()
    session = get_session(session_id)
    if not session:
        await websocket.close(code=4004, reason="Session not found")
        return

    active_candidate_sockets[session_id] = websocket

    # Try to load enrolled biometric anchor for this student
    anchor_data = None
    student_id = session.get("student_id")
    if student_id:
        try:
            from backend.app.models.user import StudentProfile
            with SessionLocal() as db_session:
                prof = db_session.query(StudentProfile).filter(
                    (StudentProfile.user_id == student_id) | (StudentProfile.id == student_id)
                ).first()
                if prof and prof.face_encoding_json:
                    anchor_data = json.loads(prof.face_encoding_json)
        except Exception:
            pass

    try:
        while True:
            data_str = await websocket.receive_text()
            frame_b64 = None
            audio_level = 0.0

            try:
                msg = json.loads(data_str)
                frame_b64 = msg.get("frame")
                audio_level = float(msg.get("audio_level", 0.0))
            except Exception:
                frame_b64 = data_str

            if not frame_b64:
                continue

            # Update bounded TTL live frame cache (Upstash Redis + capped RAM fallback)
            cache_manager.set_live_frame(session_id, frame_b64, tenant_id=session.get("tenant_id"))

            # Broadcast live frame directly to all monitoring admins
            await admin_ws_manager.broadcast({
                "type": "CANDIDATE_FRAME",
                "session_id": session_id,
                "frame": frame_b64,
                "audio_level": audio_level
            })

            frame = decode_base64_frame(frame_b64)
            if frame is None:
                continue

            # 1. Audio telemetry spike processing disabled (audio feature decommissioned)
            if False and audio_level > 0.85:
                if violation_throttler.should_record(session_id, "audio_anomaly", cooldown_secs=8.0):
                    ev_type = "audio_anomaly"
                    severity = "medium"
                    weight = 3.0
                    detail = f"High ambient noise / speech volume spike ({audio_level:.2f})"
                    ev_path = save_evidence_image(session_id, frame, ev_type)
                    event = add_event(session_id=session_id, event_type=ev_type, severity=severity, detail=detail, evidence_path=ev_path, weight=weight)
                    updated_session = get_session(session_id)
                    await websocket.send_json({
                        "type": "WARNING",
                        "event_type": ev_type,
                        "detail": detail,
                        "risk_score": updated_session["risk_score"],
                        "flagged": updated_session["status"] == "flagged",
                        "cheating_status": updated_session.get("cheating_status", "clean")
                    })
                    await admin_ws_manager.broadcast({
                        "type": "NEW_VIOLATION",
                        "session_id": session_id,
                        "session": updated_session,
                        "event": event
                    })

            # 2. Run Haar face analyzer & PhoneDetector with enrolled biometric anchor
            violations = face_analyzer.analyze_frame(session_id, frame, anchor_data=anchor_data)
            
            for ev_type, severity, weight, detail in violations:
                # Deduplicate repeated alerts within cooldown window
                if not violation_throttler.should_record(session_id, ev_type, cooldown_secs=8.0):
                    continue

                # Save evidence image frame
                evidence_path = save_evidence_image(session_id, frame, ev_type)

                # Add event to DB
                event = add_event(
                    session_id=session_id,
                    event_type=ev_type,
                    severity=severity,
                    detail=detail,
                    evidence_path=evidence_path,
                    weight=weight
                )

                updated_session = get_session(session_id)

                # Send feedback warning back to candidate
                await websocket.send_json({
                    "type": "WARNING",
                    "event_type": ev_type,
                    "detail": detail,
                    "risk_score": updated_session["risk_score"],
                    "flagged": updated_session["status"] == "flagged",
                    "cheating_status": updated_session.get("cheating_status", "clean")
                })

                # Broadcast to admin dashboard
                await admin_ws_manager.broadcast({
                    "type": "NEW_VIOLATION",
                    "session_id": session_id,
                    "session": updated_session,
                    "event": event
                })

    except WebSocketDisconnect:
        active_candidate_sockets.pop(session_id, None)
        cache_manager.delete_live_frame(session_id)
        release_session_detector_state(session_id)
        await admin_ws_manager.broadcast({
            "type": "CANDIDATE_OFFLINE",
            "session_id": session_id
        })
    except Exception as e:
        active_candidate_sockets.pop(session_id, None)
        cache_manager.delete_live_frame(session_id)
        release_session_detector_state(session_id)
        print(f"WebSocket exam error for {session_id}: {e}")

class UpdatePasswordRequest(BaseModel):
    new_password: str

@app.post("/api/admin/password")
async def update_admin_password(req: UpdatePasswordRequest, ctx: CallerContext = Depends(verify_admin_token)):
    ensure_writable_context(ctx, capability="settings.manage")
    if ctx.role == "teacher":
        raise HTTPException(status_code=403, detail="Teachers cannot modify institution admin password settings.")
    global ADMIN_PASSWORD
    clean_pw = req.new_password.strip()
    if len(clean_pw) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    ADMIN_PASSWORD = clean_pw
    ALLOWED_ADMIN_PASSWORDS.add(ADMIN_PASSWORD)
    if not os.getenv("PYTEST_CURRENT_TEST") and not settings.is_production:
        try:
            env_path = os.path.join(_BASE_DIR, ".env")
            lines = []
            if os.path.exists(env_path):
                with open(env_path, "r", encoding="utf-8") as f:
                    lines = f.readlines()
            found = False
            with open(env_path, "w", encoding="utf-8") as f:
                for line in lines:
                    if line.startswith("ADMIN_PASSWORD="):
                        f.write(f"ADMIN_PASSWORD={ADMIN_PASSWORD}\n")
                        found = True
                    else:
                        f.write(line)
                if not found:
                    f.write(f"ADMIN_PASSWORD={ADMIN_PASSWORD}\n")
        except Exception as e:
            print(f"Error persisting .env: {e}")
    return {"status": "success", "message": "Admin password updated successfully"}

@app.websocket("/ws/admin")
async def websocket_admin(websocket: WebSocket, token: Optional[str] = Query(None)):
    authorized = False
    if token:
        try:
            claims = decode_token(token)
            if claims.get("role") in ("owner", "super_admin", "teacher"):
                authorized = True
        except Exception:
            pass
        if not authorized and token in ACTIVE_ADMIN_TOKENS:
            authorized = True
        if not authorized and not settings.is_production and (
            (ADMIN_PASSWORD and secrets.compare_digest(token, ADMIN_PASSWORD)) or
            secrets.compare_digest(token, settings.OWNER_PASSWORD)
        ):
            authorized = True

    if not authorized:
        await websocket.close(code=4001, reason="Unauthorized admin token")
        return

    await admin_ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        admin_ws_manager.disconnect(websocket)



# Mount Static Files
_BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_EVIDENCE_DIR = EVIDENCE_DIR
_FRONTEND_DIR = os.path.join(_BASE_DIR, "frontend")
os.makedirs(_EVIDENCE_DIR, exist_ok=True)
if not os.path.isdir(_FRONTEND_DIR):
    os.makedirs(_FRONTEND_DIR, exist_ok=True)

@app.get("/evidence/{subpath:path}")
async def serve_evidence_object(subpath: str):
    """Serves evidence images seamlessly from local disk or Cloudflare R2 private bucket."""
    if ".." in subpath:
        raise HTTPException(status_code=400, detail="Invalid evidence path")
    raw = evidence_storage.get_bytes(subpath)
    if raw is None:
        raise HTTPException(status_code=404, detail="Evidence object not found")
    return Response(
        content=raw,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=300"},
    )


app.mount("/evidence", StaticFiles(directory=_EVIDENCE_DIR), name="evidence")
app.mount("/", StaticFiles(directory=_FRONTEND_DIR, html=True), name="frontend")
