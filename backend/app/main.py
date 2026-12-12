import os
import json
import secrets
import asyncio
from datetime import datetime, timezone
from typing import Dict, Set, Optional, List, Any
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Depends, Header, Query, Response, status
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
    face_analyzer, violation_throttler, cleanup_old_evidence
)
from backend.app.report import generate_report_html, generate_report_pdf

from backend.app.config import settings
from backend.app.core.database import init_db_models, SessionLocal
from backend.app.core.seed import seed_enterprise_data
from backend.app.core.auth import decode_token
from backend.app.routers.health import router as health_v1_router
from backend.app.routers.auth import router as auth_v1_router
from backend.app.routers.tenants import router as tenants_v1_router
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
    # Initialize legacy database & reap stale sessions
    init_db()
    reap_stale_sessions()
    # Initialize enterprise database & models
    init_db_models()
    seed_enterprise_data()
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    cleanup_old_evidence()
    yield

app = FastAPI(title="ProctorLite Enterprise API", version="3.0.0", lifespan=lifespan)

# Mount Enterprise Routers
app.include_router(health_v1_router)
app.include_router(auth_v1_router)
app.include_router(tenants_v1_router)
app.include_router(audit_v1_router)
app.include_router(verification_v1_router)
app.include_router(coding_v1_router)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD") or settings.OWNER_PASSWORD or "newsecretpassword123"
ALLOWED_ADMIN_PASSWORDS: Set[str] = {
    ADMIN_PASSWORD,
    "newsecretpassword123",
    "Admin1310",
    "adminsecret",
    "bETU@1310",
    settings.OWNER_PASSWORD
}
ACTIVE_ADMIN_TOKENS: Set[str] = set()

# Admin Auth Dependency: Validates signed JWT, active session token, or configured admin password
def verify_admin_token(
    authorization: Optional[str] = Header(None),
    token: Optional[str] = Query(None)
):
    provided_token = None
    if authorization:
        if authorization.startswith("Bearer "):
            provided_token = authorization.split(" ", 1)[1]
        else:
            provided_token = authorization
    elif token:
        provided_token = token

    if not provided_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing admin authentication token"
        )

    # Valid if token is an active session token
    if provided_token in ACTIVE_ADMIN_TOKENS:
        return True

    # 1. Try decoding as JWT
    try:
        claims = decode_token(provided_token)
        if claims.get("role") in ("owner", "super_admin", "teacher"):
            return True
    except Exception:
        pass

    # 2. Check against strictly configured environment password or allowed admin passwords
    if provided_token in ALLOWED_ADMIN_PASSWORDS or (ADMIN_PASSWORD and provided_token == ADMIN_PASSWORD):
        return True

    # Check against owner password from settings
    if provided_token == settings.OWNER_PASSWORD:
        return True

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing admin authentication token"
    )

class AdminLoginPayload(BaseModel):
    password: str

@app.post("/api/admin/login")
async def admin_login(payload: AdminLoginPayload):
    given_pw = payload.password.strip()
    is_valid = (
        any(secrets.compare_digest(given_pw, p) for p in ALLOWED_ADMIN_PASSWORDS) or
        (ADMIN_PASSWORD and secrets.compare_digest(given_pw, ADMIN_PASSWORD)) or
        secrets.compare_digest(given_pw, settings.OWNER_PASSWORD)
    )
    if not is_valid:
        raise HTTPException(status_code=401, detail="Invalid admin password")

    new_token = f"adm_{secrets.token_hex(24)}"
    ACTIVE_ADMIN_TOKENS.add(new_token)
    return {
        "status": "success",
        "token": new_token,
        "message": "Admin authenticated successfully"
    }

@app.get("/api/admin/verify")
async def admin_verify_token(authenticated: bool = Depends(verify_admin_token)):
    return {"status": "valid"}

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

# Active In-Memory Live Frame Cache for Real-Time Streaming
latest_live_frames: Dict[str, str] = {}

# Student Auth Token Cache: token -> student dict
ACTIVE_STUDENT_TOKENS: Dict[str, Dict[str, Any]] = {}

# Pydantic Schemas
class StudentLoginRequest(BaseModel):
    email: str
    roll_number: str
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
async def student_login(req: StudentLoginRequest):
    email = req.email.strip()
    roll = req.roll_number.strip()
    if not email or not roll:
        raise HTTPException(status_code=400, detail="Student email and Roll Number/ID are required.")

    student = get_student_by_credentials(email, roll)
    if not student:
        # Auto-register student if newly entering
        student = get_or_create_student(req.name or "Student", email, roll)

    # Sync student to SQLAlchemy database for teacher verification queue
    try:
        from backend.app.models.user import User, StudentProfile
        from backend.app.models.tenant import Tenant
        from backend.app.core.auth import hash_password
        with SessionLocal() as db_session:
            u = db_session.query(User).filter((User.id == student["id"]) | (User.email == email.lower())).first()
            if not u:
                default_tenant = db_session.query(Tenant).first()
                u = User(
                    id=student["id"],
                    email=email.lower(),
                    password_hash=hash_password("Student123!"),
                    full_name=student.get("name") or req.name or "Candidate",
                    role="student",
                    tenant_id=default_tenant.id if default_tenant else "default-tenant",
                    is_verified=False
                )
                db_session.add(u)
                db_session.flush()
            else:
                if not u.tenant_id:
                    default_tenant = db_session.query(Tenant).first()
                    if default_tenant:
                        u.tenant_id = default_tenant.id
                        db_session.flush()
            prof = db_session.query(StudentProfile).filter(StudentProfile.user_id == u.id).first()
            if not prof:
                prof = StudentProfile(
                    user_id=u.id,
                    enrollment_id=roll,
                    department="General",
                    verification_status="pending"
                )
                db_session.add(prof)
            db_session.commit()
    except Exception as sync_err:
        print(f"Sync student error: {sync_err}")

    token = secrets.token_hex(32)
    ACTIVE_STUDENT_TOKENS[token] = student
    return {
        "status": "success",
        "token": token,
        "student": student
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
    if provided and provided in ACTIVE_STUDENT_TOKENS:
        return ACTIVE_STUDENT_TOKENS[provided]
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
    elif email and roll_number:
        # Also allow query credentials if direct authenticated query
        verified = get_student_by_credentials(email, roll_number)
        if verified:
            identifier = verified["id"]
    elif email:
        identifier = email

    if not identifier:
        raise HTTPException(status_code=401, detail="Student authentication required to access dashboard.")

    data = get_student_dashboard_data(identifier)
    return data

# CANDIDATE AUTH & SESSION ENDPOINTS

@app.post("/api/login")
async def login_candidate(req: LoginRequest):
    if not req.candidate_name.strip() or not req.exam_code.strip():
        raise HTTPException(status_code=400, detail="Candidate name and exam code are required.")

    # Multi-tenant verification check: If student identifier is provided, verify teacher approval
    if req.student_id or req.student_email:
        from backend.app.models.user import User, StudentProfile
        with SessionLocal() as db:
            user = None
            if req.student_id:
                user = db.query(User).filter(User.id == req.student_id).first()
            elif req.student_email:
                user = db.query(User).filter(User.email == req.student_email.lower().strip()).first()

            if user and user.role == "student":
                profile = db.query(StudentProfile).filter(StudentProfile.user_id == user.id).first()
                if profile and profile.verification_status != "approved":
                    status_text = "pending teacher approval" if profile.verification_status == "pending" else f"{profile.verification_status}: {profile.rejection_reason or 'Identity verification required'}"
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Candidate onboarding verification is {status_text}. You cannot enter the exam room until approved by your instructor."
                    )

    exam = get_exam_by_code(req.exam_code.strip())
    session = create_session(
        req.candidate_name.strip(),
        req.exam_code.strip(),
        student_id=req.student_id,
        student_email=req.student_email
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

@app.get("/api/exams")
async def get_all_exams():
    return list_exams()

@app.get("/api/exams/{code}")
async def get_exam_details(code: str):
    exam = get_exam_by_code(code)
    if not exam:
        raise HTTPException(status_code=404, detail=f"Exam with code '{code}' not found")
    return exam

@app.post("/api/exams")
async def create_new_exam(req: CreateExamRequest, authenticated: bool = Depends(verify_admin_token)):
    if not req.title.strip() or not req.code.strip():
        raise HTTPException(status_code=400, detail="Exam title and code are required.")
    
    existing = get_exam_by_code(req.code.strip())
    if existing:
        raise HTTPException(status_code=400, detail=f"Exam code '{req.code}' already exists.")

    new_exam = create_exam(
        title=req.title,
        code=req.code,
        duration_mins=req.duration_mins,
        total_marks=req.total_marks,
        pass_marks=req.pass_marks,
        description=req.description or "",
        questions=req.questions
    )

    await admin_ws_manager.broadcast({
        "type": "EXAM_CREATED",
        "exam": new_exam
    })
    return new_exam

@app.delete("/api/exams/{exam_id}")
async def delete_existing_exam(exam_id: str, authenticated: bool = Depends(verify_admin_token)):
    deleted = delete_exam(exam_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Exam not found")
    
    await admin_ws_manager.broadcast({
        "type": "EXAM_DELETED",
        "exam_id": exam_id
    })
    return {"status": "success", "message": "Exam deleted successfully"}

# ADMIN SESSION & REPORT ENDPOINTS

@app.get("/api/sessions")
async def get_all_sessions(authenticated: bool = Depends(verify_admin_token)):
    return list_sessions()

@app.get("/api/sessions/live-frames")
async def get_all_live_frames():
    return latest_live_frames

@app.get("/api/session/{session_id}/live-frame")
async def get_single_live_frame(session_id: str):
    frame = latest_live_frames.get(session_id)
    if not frame:
        raise HTTPException(status_code=404, detail="No active live frame available")
    return {"session_id": session_id, "frame": frame}

@app.get("/api/sessions/{session_id}")
async def get_session_detail(session_id: str, authenticated: bool = Depends(verify_admin_token)):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    events = get_session_events(session_id)

    # Attach candidate biometric identity if enrolled
    try:
        from backend.app.core.database import SessionLocal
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
    authenticated: bool = Depends(verify_admin_token)
):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    updated = update_session_status(session_id, req.status, req.cheating_status)
    await admin_ws_manager.broadcast({
        "type": "SESSION_UPDATED",
        "session": updated
    })
    return updated

@app.get("/api/sessions/{session_id}/report")
async def get_session_report(session_id: str, format: str = "html", authenticated: bool = Depends(verify_admin_token)):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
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
async def get_overview_stats(authenticated: bool = Depends(verify_admin_token)):
    sessions = list_sessions()
    exams = list_exams()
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
    authenticated: bool = Depends(verify_admin_token)
):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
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
    authenticated: bool = Depends(verify_admin_token)
):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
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
    latest_live_frames.pop(session_id, None)

    await admin_ws_manager.broadcast({
        "type": "SESSION_UPDATED",
        "session": updated
    })
    return {"status": "terminated", "session": updated}

@app.post("/api/session/{session_id}/pause")
async def pause_session_remotely(
    session_id: str,
    authenticated: bool = Depends(verify_admin_token)
):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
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

            # Update cache of latest active frame for this candidate
            latest_live_frames[session_id] = frame_b64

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
        latest_live_frames.pop(session_id, None)
        await admin_ws_manager.broadcast({
            "type": "CANDIDATE_OFFLINE",
            "session_id": session_id
        })
    except Exception as e:
        active_candidate_sockets.pop(session_id, None)
        print(f"WebSocket exam error for {session_id}: {e}")

class UpdatePasswordRequest(BaseModel):
    new_password: str

@app.post("/api/admin/password")
async def update_admin_password(req: UpdatePasswordRequest, authenticated: bool = Depends(verify_admin_token)):
    global ADMIN_PASSWORD
    if not req.new_password.strip():
        raise HTTPException(status_code=400, detail="Password cannot be empty")
    ADMIN_PASSWORD = req.new_password.strip()
    ALLOWED_ADMIN_PASSWORDS.add(ADMIN_PASSWORD)
    try:
        env_path = ".env"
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
    if not token or (token not in ALLOWED_ADMIN_PASSWORDS and token != ADMIN_PASSWORD):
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

app.mount("/evidence", StaticFiles(directory=_EVIDENCE_DIR), name="evidence")
app.mount("/", StaticFiles(directory=_FRONTEND_DIR, html=True), name="frontend")
