import json
import uuid
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any, Literal
from fastapi import APIRouter, Depends, HTTPException, status, Request, WebSocket, WebSocketDisconnect, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.auth import get_current_user, get_optional_user, require_roles, hash_password
from backend.app.core.tenants import CallerContext, ensure_writable_context, get_caller_context, get_current_tenant, resolve_tenant_context
from backend.app.core.permissions import enforce_module_enabled, enforce_role_capability
from backend.app.core.audit import log_audit_action
from backend.app.models.user import User, StudentProfile
from backend.app.models.tenant import Tenant
from backend.app.models.class_model import AcademicClass
from backend.app.routers.users import get_missing_student_fields
from backend.app.evidence import (
    decode_base64_frame,
    extract_face_anchor,
    save_student_evidence
)

router = APIRouter(prefix="/api/v1/verification", tags=["Candidate Onboarding & Teacher Queue"])

# In-memory WebSocket manager for live student verification updates
class VerificationConnectionManager:
    def __init__(self):
        # student_id -> set of active WebSockets
        self.active_student_sockets: Dict[str, set[WebSocket]] = {}
        # teacher websockets for live queue refresh
        self.active_teacher_sockets: set[WebSocket] = set()

    async def connect_student(self, student_id: str, websocket: WebSocket):
        await websocket.accept()
        if student_id not in self.active_student_sockets:
            self.active_student_sockets[student_id] = set()
        self.active_student_sockets[student_id].add(websocket)

    def disconnect_student(self, student_id: str, websocket: WebSocket):
        if student_id in self.active_student_sockets:
            self.active_student_sockets[student_id].discard(websocket)
            if not self.active_student_sockets[student_id]:
                del self.active_student_sockets[student_id]

    async def notify_student(self, student_id: str, payload: dict):
        if student_id in self.active_student_sockets:
            dead_sockets = set()
            for ws in list(self.active_student_sockets[student_id]):
                try:
                    await ws.send_json(payload)
                except Exception:
                    dead_sockets.add(ws)
            for ws in dead_sockets:
                self.active_student_sockets[student_id].discard(ws)

    async def connect_teacher(self, websocket: WebSocket):
        await websocket.accept()
        self.active_teacher_sockets.add(websocket)

    def disconnect_teacher(self, websocket: WebSocket):
        self.active_teacher_sockets.discard(websocket)

    async def notify_teachers_queue_updated(self, payload: dict):
        dead_sockets = set()
        for ws in list(self.active_teacher_sockets):
            try:
                await ws.send_json(payload)
            except Exception:
                dead_sockets.add(ws)
        for ws in dead_sockets:
            self.active_teacher_sockets.discard(ws)

verification_ws_manager = VerificationConnectionManager()

def find_user_by_student_identifier(db: Session, identifier: Optional[str]) -> Optional[User]:
    """Helper to resolve a student User across UUID, email, roll number, or legacy proctorlite.db ID."""
    if not identifier:
        return None
    ident = str(identifier).strip()
    if not ident:
        return None

    # 1. Match User.id directly
    u = db.query(User).filter(User.id == ident).first()
    if u:
        return u

    # 2. Match User.email
    u = db.query(User).filter(User.email == ident.lower()).first()
    if u:
        return u

    # 3. Match StudentProfile enrollment_id (roll number)
    prof = db.query(StudentProfile).filter(StudentProfile.enrollment_id == ident.upper()).first()
    if prof and prof.user:
        return prof.user

    # 4. Lookup from proctorlite.db students table to find email
    try:
        from backend.app.db import get_student_by_id
        st = get_student_by_id(ident)
        if st and st.get("email"):
            u = db.query(User).filter(User.email == st["email"].lower().strip()).first()
            if u:
                return u
    except Exception:
        pass

    return None

# Pydantic Schemas
class DeviceInfoPayload(BaseModel):
    camera_label: Optional[str] = "Integrated Camera"
    microphone_label: Optional[str] = "Default Microphone"
    screen_resolution: Optional[str] = "1920x1080"
    user_agent: Optional[str] = None
    webrtc_supported: bool = True
    screen_share_supported: bool = True

class OnboardingSubmitRequest(BaseModel):
    student_id: Optional[str] = None
    email: Optional[str] = None
    full_name: Optional[str] = None
    enrollment_id: Optional[str] = None
    department: Optional[str] = None
    class_id: Optional[str] = None
    face_photo_base64: str
    id_card_photo_base64: str
    device_info: Optional[DeviceInfoPayload] = None

class VerificationReviewRequest(BaseModel):
    decision: Literal["approved", "rejected", "reupload"]
    rejection_reason: Optional[str] = None


class CompleteProfileRequest(BaseModel):
    student_id: Optional[str] = None
    email: Optional[str] = None
    full_name: str
    enrollment_id: str
    department: Optional[str] = None


class LiveFaceCheckRequest(BaseModel):
    student_id: Optional[str] = None
    email: Optional[str] = None
    face_photo_base64: str
    device_info: Optional[DeviceInfoPayload] = None

# 1. Student Submission Endpoint
@router.post("/submit")
async def submit_onboarding_verification(
    payload: OnboardingSubmitRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
    resolved_tenant: Optional[Tenant] = Depends(resolve_tenant_context),
):
    """
    Candidate submits webcam face photo, ID card photo, and device check information.
    Validates face presence, extracts biometric anchor, and queues candidate for teacher review.
    """
    # Resolve target student (Auto-create if not yet registered)
    target_user: Optional[User] = None
    if current_user and current_user.role == "student":
        target_user = current_user
    elif payload.student_id:
        target_user = find_user_by_student_identifier(db, payload.student_id)
    if not target_user and payload.email:
        target_user = find_user_by_student_identifier(db, payload.email)
    if not target_user and payload.enrollment_id:
        target_user = find_user_by_student_identifier(db, payload.enrollment_id)

    active_tenant = resolved_tenant or db.query(Tenant).filter(Tenant.slug == "apex").first() or db.query(Tenant).first()
    if active_tenant is not None:
        enforce_module_enabled(active_tenant.config_json, "verification_queue")
        if not target_user:
            enforce_role_capability(active_tenant.config_json, "student", "portal.unassigned_entry")
    tenant_id = active_tenant.id if active_tenant else "default-tenant"

    if not target_user:
        # Auto-create candidate in Enterprise DB
        new_id = payload.student_id or str(uuid.uuid4())
        candidate_email = (payload.email or f"student_{new_id[:8]}@proctorlite.com").lower().strip()
        target_user = User(
            id=new_id,
            email=candidate_email,
            password_hash=hash_password("Student123!"),
            full_name=payload.full_name or "Candidate",
            role="student",
            tenant_id=tenant_id,
            is_verified=False
        )
        db.add(target_user)
        db.flush()
    else:
        # Ensure tenant_id is linked to the active institutional tenant
        if not target_user.tenant_id:
            target_user.tenant_id = tenant_id
            db.flush()

    profile = db.query(StudentProfile).filter(StudentProfile.user_id == target_user.id).first()
    if not profile:
        profile = StudentProfile(
            user_id=target_user.id,
            enrollment_id=payload.enrollment_id or f"ENR-{target_user.id[:8].upper()}",
            department=payload.department or "General"
        )
        db.add(profile)
        db.flush()

    # Step 1: Decode Face Photo
    face_frame = decode_base64_frame(payload.face_photo_base64)
    if face_frame is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No face detected: Unable to decode image frame."
        )

    # Step 2: Extract Facial Anchor
    valid_face, error_msg, extracted_anchor = extract_face_anchor(face_frame)
    if not valid_face:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Face verification failed: {error_msg}"
        )
    anchor_metadata = extracted_anchor

    # Step 3: Save Evidence Images (Face Photo & ID Card)
    face_photo_path = save_student_evidence(target_user.id, payload.face_photo_base64, "face")
    id_card_path = save_student_evidence(target_user.id, payload.id_card_photo_base64, "id_card")

    if not face_photo_path:
        face_photo_path = f"/evidence/{target_user.id}/face.jpg"
    if not id_card_path:
        id_card_path = f"/evidence/{target_user.id}/id_card.jpg"

    # Step 4: Update Student Profile
    profile.photo_url = face_photo_path
    profile.id_card_url = id_card_path
    profile.face_encoding_json = json.dumps(anchor_metadata) if anchor_metadata else None
    if payload.device_info:
        profile.device_info_json = json.dumps(payload.device_info.model_dump())
    if payload.enrollment_id:
        profile.enrollment_id = payload.enrollment_id
    if payload.department:
        profile.department = payload.department
    if payload.class_id:
        profile.class_id = payload.class_id

    profile.verification_status = "pending"
    profile.rejection_reason = None
    target_user.is_verified = False

    db.commit()
    db.refresh(profile)

    # Step 5: Audit Log
    log_audit_action(
        db,
        action="verification.submitted",
        actor_user=target_user,
        resource_type="student_profile",
        resource_id=profile.id,
        details_json={
            "enrollment_id": profile.enrollment_id,
            "verification_status": "pending",
            "has_anchor": bool(anchor_metadata)
        },
        request=request
    )

    # Step 6: Notify Teacher Queue WebSockets
    await verification_ws_manager.notify_teachers_queue_updated({
        "event": "new_verification_submission",
        "student_id": target_user.id,
        "full_name": target_user.full_name,
        "enrollment_id": profile.enrollment_id,
        "tenant_id": target_user.tenant_id
    })

    return {
        "status": "success",
        "message": "Onboarding submitted successfully. Your verification is now pending teacher review.",
        "student_id": target_user.id,
        "verification_status": profile.verification_status,
        "photo_url": profile.photo_url,
        "id_card_url": profile.id_card_url
    }

# 2. Student Verification Status Check
@router.get("/status")
def get_verification_status(
    student_id: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user)
):
    """
    Check the current verification status for a student.
    Can be polled by student waiting room or queried by frontend.
    """
    target_user_id = None
    if current_user and current_user.role == "student":
        target_user_id = current_user.id
    elif student_id:
        target_user_id = student_id
    elif current_user:
        target_user_id = current_user.id

    if not target_user_id:
        raise HTTPException(status_code=400, detail="Student ID required to check status.")

    user = find_user_by_student_identifier(db, target_user_id)

    if not user:
        return {
            "student_id": target_user_id,
            "full_name": "Candidate",
            "email": "",
            "enrollment_id": None,
            "verification_status": "pending",
            "can_start_exam": False,
            "rejection_reason": None,
            "verified_at": None,
            "photo_url": None,
            "id_card_url": None
        }

    profile = db.query(StudentProfile).filter(StudentProfile.user_id == user.id).first()
    status_val = profile.verification_status if profile else "pending"
    missing_fields = get_missing_student_fields(user, profile)
    is_preassigned = (status_val == "approved") and user.is_verified
    can_start_exam = is_preassigned and len(missing_fields) == 0

    return {
        "student_id": user.id,
        "full_name": user.full_name or "",
        "email": user.email,
        "enrollment_id": profile.enrollment_id if profile else None,
        "department": profile.department if profile else None,
        "verification_status": status_val,
        "is_preassigned": is_preassigned,
        "missing_fields": missing_fields,
        "can_start_exam": can_start_exam,
        "rejection_reason": profile.rejection_reason if profile else None,
        "verified_at": profile.verified_at.isoformat() if profile and profile.verified_at else None,
        "photo_url": profile.photo_url if profile else None,
        "id_card_url": profile.id_card_url if profile else None
    }


@router.post("/complete-profile")
def complete_assigned_student_profile(
    payload: CompleteProfileRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user)
):
    """
    Allows an assigned student whose profile has missing fields (e.g. blank name/roll ID)
    to fill those required details before live face verification and exam entry.
    """
    clean_name = payload.full_name.strip()
    clean_roll = payload.enrollment_id.strip().upper()
    if not clean_name or not clean_roll:
        raise HTTPException(status_code=400, detail="Full name and Roll Number / Enrollment ID are required.")

    target_user: Optional[User] = None
    if current_user and current_user.role == "student":
        target_user = current_user
    elif payload.student_id:
        target_user = find_user_by_student_identifier(db, payload.student_id)
    if not target_user and payload.email:
        target_user = find_user_by_student_identifier(db, payload.email)

    if not target_user or target_user.role != "student":
        raise HTTPException(status_code=404, detail="Student account not found.")

    profile = db.query(StudentProfile).filter(StudentProfile.user_id == target_user.id).first()
    if not profile:
        profile = StudentProfile(
            user_id=target_user.id,
            enrollment_id=clean_roll,
            department=(payload.department or "").strip() or "General",
            verification_status="pending"
        )
        db.add(profile)
    else:
        profile.enrollment_id = clean_roll
        if payload.department and payload.department.strip():
            profile.department = payload.department.strip()

    target_user.full_name = clean_name
    db.commit()
    db.refresh(target_user)
    db.refresh(profile)

    # Sync completed profile into legacy students table
    try:
        from backend.app.db import get_or_create_student
        get_or_create_student(clean_name, target_user.email, clean_roll)
    except Exception:
        pass

    missing = get_missing_student_fields(target_user, profile)
    can_start = (profile.verification_status == "approved") and target_user.is_verified and len(missing) == 0

    log_audit_action(
        db,
        action="verification.profile_completed",
        actor_user=target_user,
        resource_type="student_profile",
        resource_id=profile.id,
        details_json={"enrollment_id": clean_roll, "department": profile.department},
        request=request
    )

    return {
        "status": "success",
        "student_id": target_user.id,
        "full_name": target_user.full_name,
        "enrollment_id": profile.enrollment_id,
        "department": profile.department,
        "verification_status": profile.verification_status,
        "missing_fields": missing,
        "can_start_exam": can_start,
    }


@router.post("/live-face-check")
def preassigned_live_face_check(
    payload: LiveFaceCheckRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user)
):
    """
    Lightweight live webcam face check for pre-assigned/approved students.
    Captures & verifies live face anchor without downgrading approved status back to pending.
    """
    target_user: Optional[User] = None
    if current_user and current_user.role == "student":
        target_user = current_user
    elif payload.student_id:
        target_user = find_user_by_student_identifier(db, payload.student_id)
    if not target_user and payload.email:
        target_user = find_user_by_student_identifier(db, payload.email)

    if not target_user:
        raise HTTPException(status_code=404, detail="Student account not found.")

    profile = db.query(StudentProfile).filter(StudentProfile.user_id == target_user.id).first()
    if not profile or profile.verification_status != "approved" or not target_user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Full identity & ID verification is required for unassigned or unapproved credentials."
        )

    missing = get_missing_student_fields(target_user, profile)
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Please complete missing profile details first: {', '.join(missing)}"
        )

    face_frame = decode_base64_frame(payload.face_photo_base64)
    if face_frame is None:
        raise HTTPException(status_code=422, detail="No face detected: Unable to decode webcam frame.")

    valid_face, error_msg, extracted_anchor = extract_face_anchor(face_frame)
    if not valid_face:
        raise HTTPException(status_code=422, detail=f"Live face check failed: {error_msg}")

    face_photo_path = save_student_evidence(target_user.id, payload.face_photo_base64, "face")
    if face_photo_path:
        profile.photo_url = face_photo_path
    profile.face_encoding_json = json.dumps(extracted_anchor) if extracted_anchor else profile.face_encoding_json
    if payload.device_info:
        profile.device_info_json = json.dumps(payload.device_info.model_dump())

    db.commit()

    log_audit_action(
        db,
        action="verification.live_face_check",
        actor_user=target_user,
        resource_type="student_profile",
        resource_id=profile.id,
        details_json={"has_anchor": bool(extracted_anchor)},
        request=request
    )

    return {
        "status": "success",
        "student_id": target_user.id,
        "verification_status": profile.verification_status,
        "can_start_exam": True,
        "photo_url": profile.photo_url,
    }

# 3. Teacher Verification Queue
@router.get("/queue")
def get_verification_queue(
    filter_status: str = Query("pending", alias="status"),
    class_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: CallerContext = Depends(get_caller_context)
):
    """
    Returns pending candidate verification items filtered by the caller's tenant (or Owner preview tenant).
    Strictly isolated per tenant to prevent cross-institutional data leakage.
    """
    current_user = ctx.user
    if ctx.tenant_config is not None:
        enforce_module_enabled(ctx.tenant_config, "verification_queue")
    base_query = db.query(StudentProfile).join(User, StudentProfile.user_id == User.id)

    # Multi-tenant scoping: Only non-preview Owner sees cross-institutional records.
    if ctx.is_preview and ctx.effective_tenant_id:
        base_query = base_query.filter(
            (User.tenant_id == ctx.effective_tenant_id) | (User.tenant_id == None)
        )
    elif current_user.role != "owner":
        base_query = base_query.filter(
            (User.tenant_id == current_user.tenant_id) | (User.tenant_id == None)
        )

    total_count = base_query.count()
    pending_count = base_query.filter(StudentProfile.verification_status == "pending").count()
    approved_count = base_query.filter(StudentProfile.verification_status == "approved").count()
    rejected_count = base_query.filter(StudentProfile.verification_status.in_(["rejected", "reupload"])).count()

    query = base_query
    if filter_status != "all":
        query = query.filter(StudentProfile.verification_status == filter_status)

    if class_id:
        query = query.filter(StudentProfile.class_id == class_id)

    profiles = query.order_by(StudentProfile.id.desc()).all()

    results = []
    for p in profiles:
        u = p.user
        cls_name = p.academic_class.name if p.academic_class else "Default Section"
        results.append({
            "student_id": u.id,
            "profile_id": p.id,
            "full_name": u.full_name or "Candidate",
            "email": u.email,
            "enrollment_id": p.enrollment_id,
            "department": p.department,
            "class_id": p.class_id,
            "class_name": cls_name,
            "photo_url": p.photo_url,
            "id_card_url": p.id_card_url,
            "verification_status": p.verification_status,
            "rejection_reason": p.rejection_reason,
            "device_info": json.loads(p.device_info_json) if p.device_info_json else None,
            "verified_at": p.verified_at.isoformat() if p.verified_at else None
        })

    return {
        "total": len(results),
        "status_filter": filter_status,
        "queue": results,
        "metrics": {
            "pending": pending_count,
            "approved": approved_count,
            "rejected": rejected_count,
            "total": total_count
        }
    }

# 4. Teacher Decision Endpoint (Approve / Reject / Request Re-upload)
@router.post("/{student_id}/review")
async def review_student_verification(
    student_id: str,
    payload: VerificationReviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    ctx: CallerContext = Depends(get_caller_context)
):
    """
    Teacher reviews student onboarding photos and approves, rejects, or requests re-capture.
    Respects institution permissions and blocks mutations during Read-Only Preview Mode.
    """
    current_user = ctx.user
    ensure_writable_context(ctx, capability="verification.review", module_key="verification_queue")

    user = find_user_by_student_identifier(db, student_id)
    if not user:
        raise HTTPException(status_code=404, detail="Student not found.")

    scoped_tid = ctx.effective_tenant_id or current_user.tenant_id
    # Assign tenant to candidate if unassigned
    if not user.tenant_id and scoped_tid:
        user.tenant_id = scoped_tid
        db.flush()

    # Prevent cross-tenant IDOR access (including Owner Preview bounds)
    if ctx.is_preview and ctx.effective_tenant_id and user.tenant_id and user.tenant_id != ctx.effective_tenant_id:
        raise HTTPException(status_code=403, detail="Preview scope violation: Student belongs to another institution.")
    if current_user.role != "owner" and user.tenant_id and current_user.tenant_id and user.tenant_id != current_user.tenant_id:
        raise HTTPException(status_code=403, detail="Access denied: Student belongs to another institution.")

    profile = db.query(StudentProfile).filter(StudentProfile.user_id == user.id).first()
    if not profile:
        raise HTTPException(status_code=404, detail="Student verification profile not found.")

    profile.verification_status = payload.decision
    profile.verified_by_user_id = current_user.id

    if payload.decision == "approved":
        profile.verified_at = datetime.now(timezone.utc)
        profile.rejection_reason = None
        user.is_verified = True
    else:
        profile.verified_at = None
        profile.rejection_reason = payload.rejection_reason or ("Verification was rejected by instructor." if payload.decision == "rejected" else "Please re-capture clear photos of your ID and face.")
        user.is_verified = False

    db.commit()
    db.refresh(profile)

    # Audit Logging
    log_audit_action(
        db,
        action=f"verification.{payload.decision}",
        actor_user=current_user,
        resource_type="student_profile",
        resource_id=profile.id,
        details_json={
            "student_id": user.id,
            "decision": payload.decision,
            "reason": profile.rejection_reason,
            **ctx.audit_extra(),
        },
        request=request
    )

    # Real-Time WebSocket Notification to Student
    await verification_ws_manager.notify_student(user.id, {
        "event": "verification_decision",
        "student_id": user.id,
        "decision": payload.decision,
        "can_start_exam": user.is_verified,
        "reason": profile.rejection_reason,
        "reviewed_by": current_user.full_name
    })

    return {
        "status": "success",
        "student_id": user.id,
        "decision": payload.decision,
        "is_verified": user.is_verified,
        "rejection_reason": profile.rejection_reason
    }

# 5. Live WebSocket Connection for Candidate Waiting Room
@router.websocket("/ws/{student_id}")
async def student_verification_websocket(websocket: WebSocket, student_id: str):
    await verification_ws_manager.connect_student(student_id, websocket)
    try:
        while True:
            # Keep socket alive and respond to client heartbeats
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        verification_ws_manager.disconnect_student(student_id, websocket)
    except Exception:
        verification_ws_manager.disconnect_student(student_id, websocket)

# 6. Live WebSocket Connection for Teacher Queue Auto-Refresh
@router.websocket("/ws/queue/live")
async def teacher_queue_websocket(websocket: WebSocket):
    await verification_ws_manager.connect_teacher(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        verification_ws_manager.disconnect_teacher(websocket)
    except Exception:
        verification_ws_manager.disconnect_teacher(websocket)
