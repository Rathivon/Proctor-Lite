from datetime import datetime, timezone
from typing import Optional, Literal, List
from fastapi import APIRouter, Depends, HTTPException, status, Request, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.auth import (
    get_current_user,
    require_roles,
    hash_password,
    generate_random_password
)
from backend.app.core.tenants import (
    CallerContext,
    enforce_tenant_isolation,
    ensure_writable_context,
    get_caller_context,
)
from backend.app.core.audit import log_audit_action
from backend.app.models.user import User, StudentProfile
from backend.app.models.tenant import Tenant

router = APIRouter(prefix="/api/v1/users", tags=["Hierarchy & User Provisioning"])


class ProvisionUserRequest(BaseModel):
    email: str
    full_name: str
    role: Literal["super_admin", "teacher", "student"]
    tenant_id: Optional[str] = None
    password: Optional[str] = None
    enrollment_id: Optional[str] = None
    department: Optional[str] = None


class ResetPasswordRequest(BaseModel):
    new_password: Optional[str] = Field(
        default=None,
        description="Optional custom password (min 8 chars). Omit to auto-generate a 10-character password."
    )


class UpdateUserStatusRequest(BaseModel):
    is_active: bool


class AssignStudentItem(BaseModel):
    email: str
    full_name: Optional[str] = ""
    enrollment_id: Optional[str] = ""
    password: Optional[str] = None


class AssignStudentsRequest(BaseModel):
    department: str
    tenant_id: Optional[str] = None
    students: List[AssignStudentItem]


def get_missing_student_fields(user: User, profile: Optional[StudentProfile]) -> List[str]:
    """Returns list of required profile fields that are missing/blank on a student account."""
    missing: List[str] = []
    if not (user.full_name or "").strip():
        missing.append("full_name")
    enroll = (profile.enrollment_id if profile else "") or ""
    if not enroll.strip() or enroll.strip().upper().startswith("UNASSIGNED-"):
        missing.append("enrollment_id")
    dept = (profile.department if profile else "") or ""
    if not dept.strip():
        missing.append("department")
    return missing


def _resolve_target_tenant_for_provision(current_user: User, requested_tenant_id: Optional[str], db: Session) -> Tenant:
    if current_user.role == "owner":
        target_tid = requested_tenant_id
        if not target_tid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="tenant_id is required when Owner provisions an institutional user."
            )
    elif current_user.role == "super_admin":
        if requested_tenant_id and requested_tenant_id != current_user.tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Institution Admins can only manage users in their own institution."
            )
        target_tid = current_user.tenant_id
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    tenant = db.query(Tenant).filter(Tenant.id == target_tid).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target institution not found.")
    return tenant


def _enforce_user_management_scope(actor: User, target_user: User) -> None:
    """
    Enforces strict top-down authority:
    - Owner can manage anyone across any institution.
    - Institution Admin (super_admin) can only manage teachers & students in their own institution.
    """
    if actor.role == "owner":
        return
    if actor.role == "super_admin":
        if target_user.tenant_id != actor.tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: cannot manage a user belonging to another institution."
            )
        if target_user.role in ("owner", "super_admin"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Institution Admins can only override Teacher and Student accounts."
            )
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")


@router.post("", status_code=status.HTTP_201_CREATED)
def provision_user(
    payload: ProvisionUserRequest,
    request: Request,
    ctx: CallerContext = Depends(get_caller_context),
    db: Session = Depends(get_db)
):
    """
    Provisions a new Admin, Teacher, or Student with an automatically generated
    10-character password (returned once in the response, stored as Argon2id hash).
    - Owner can provision super_admin, teacher, or student in any institution (blocked in Read-Only Preview).
    - Institution Admin can provision teacher or student in their own institution only.
    """
    current_user = ctx.user
    ensure_writable_context(ctx, capability="students.assign")
    if current_user.role == "teacher":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Teachers cannot provision user accounts directly."
        )
    if current_user.role == "super_admin" and payload.role == "super_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Platform Owner can create Institution Admin accounts."
        )

    effective_requested_tid = payload.tenant_id or (ctx.effective_tenant_id if ctx.is_preview else None)
    tenant = _resolve_target_tenant_for_provision(current_user, effective_requested_tid, db)

    clean_email = payload.email.strip().lower()
    if not clean_email or "@" not in clean_email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Valid email address is required.")

    existing = db.query(User).filter(User.email == clean_email).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A user with this email already exists.")

    if payload.password is not None and payload.password.strip():
        raw_password = payload.password.strip()
        if len(raw_password) < 8:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Password must be at least 8 characters.")
    else:
        raw_password = generate_random_password(10)

    new_user = User(
        tenant_id=tenant.id,
        email=clean_email,
        password_hash=hash_password(raw_password),
        full_name=payload.full_name.strip() or clean_email.split("@")[0],
        role=payload.role,
        is_active=True,
        is_verified=(payload.role != "student")
    )
    db.add(new_user)
    db.flush()

    if payload.role == "student":
        enroll_id = (payload.enrollment_id or f"STU-{new_user.id[:6].upper()}").strip().upper()
        profile = StudentProfile(
            user_id=new_user.id,
            enrollment_id=enroll_id,
            department=payload.department or "General",
            verification_status="pending"
        )
        db.add(profile)

    db.commit()
    db.refresh(new_user)

    log_audit_action(
        db,
        action="user.provisioned",
        actor_user=current_user,
        resource_type="user",
        resource_id=new_user.id,
        details_json={
            "email": new_user.email,
            "role": new_user.role,
            "tenant_id": tenant.id,
            "auto_generated_password": not bool(payload.password and payload.password.strip()),
            **ctx.audit_extra(),
        },
        request=request
    )

    return {
        "status": "success",
        "message": f"{payload.role} account created successfully.",
        "user": {
            "id": new_user.id,
            "email": new_user.email,
            "full_name": new_user.full_name,
            "role": new_user.role,
            "tenant_id": new_user.tenant_id,
            "is_active": new_user.is_active
        },
        "generated_password": raw_password
    }


@router.post("/{user_id}/reset-password")
def override_user_password(
    user_id: str,
    payload: ResetPasswordRequest,
    request: Request,
    ctx: CallerContext = Depends(get_caller_context),
    db: Session = Depends(get_db)
):
    """
    Top-down password override:
    - Owner can override anyone's password across any institution (blocked in Read-Only Preview).
    - Institution Admin can override Teacher/Student passwords inside their own institution.
    Automatically generates a 10-character password if new_password is omitted.
    """
    current_user = ctx.user
    ensure_writable_context(ctx, capability="students.assign")
    target_user = db.query(User).filter(User.id == user_id).first()
    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user not found.")

    _enforce_user_management_scope(current_user, target_user)
    if ctx.is_preview and ctx.effective_tenant_id and target_user.tenant_id != ctx.effective_tenant_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Target user is outside previewed institution.")

    if payload.new_password is not None and payload.new_password.strip():
        raw_password = payload.new_password.strip()
        if len(raw_password) < 8:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Password must be at least 8 characters.")
    else:
        raw_password = generate_random_password(10)

    target_user.password_hash = hash_password(raw_password)
    db.commit()

    log_audit_action(
        db,
        action="user.password_override",
        actor_user=current_user,
        resource_type="user",
        resource_id=target_user.id,
        details_json={
            "target_email": target_user.email,
            "target_role": target_user.role,
            "target_tenant_id": target_user.tenant_id,
            "auto_generated_password": not bool(payload.new_password and payload.new_password.strip()),
            **ctx.audit_extra(),
        },
        request=request
    )

    return {
        "status": "success",
        "message": "Password overridden successfully. Share this one-time password securely.",
        "user_id": target_user.id,
        "email": target_user.email,
        "role": target_user.role,
        "tenant_id": target_user.tenant_id,
        "generated_password": raw_password
    }


@router.patch("/{user_id}/status")
def update_user_status(
    user_id: str,
    payload: UpdateUserStatusRequest,
    request: Request,
    ctx: CallerContext = Depends(get_caller_context),
    db: Session = Depends(get_db)
):
    """Activates or suspends a user account under strict Owner > Admin hierarchy."""
    current_user = ctx.user
    ensure_writable_context(ctx, capability="students.assign")
    target_user = db.query(User).filter(User.id == user_id).first()
    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user not found.")
    if target_user.id == current_user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot deactivate your own account.")

    _enforce_user_management_scope(current_user, target_user)

    target_user.is_active = payload.is_active
    db.commit()

    log_audit_action(
        db,
        action="user.status_updated",
        actor_user=current_user,
        resource_type="user",
        resource_id=target_user.id,
        details_json={"is_active": target_user.is_active, "target_email": target_user.email, **ctx.audit_extra()},
        request=request
    )

    return {
        "status": "success",
        "user_id": target_user.id,
        "is_active": target_user.is_active
    }


def _resolve_read_tenant_id(ctx: CallerContext, requested_tenant_id: Optional[str]) -> Optional[str]:
    if ctx.is_preview:
        return ctx.effective_tenant_id
    if ctx.is_owner:
        return requested_tenant_id or None
    return ctx.user.tenant_id


@router.get("/departments")
def list_departments(
    tenant_id: Optional[str] = Query(None),
    ctx: CallerContext = Depends(get_caller_context),
    db: Session = Depends(get_db)
):
    """Lists distinct student departments and student counts scoped to the caller's institution."""
    scoped_tid = _resolve_read_tenant_id(ctx, tenant_id)
    query = db.query(StudentProfile).join(User, StudentProfile.user_id == User.id).filter(User.role == "student")
    if scoped_tid:
        query = query.filter(User.tenant_id == scoped_tid)

    counts: dict[str, int] = {}
    for prof in query.all():
        dept = (prof.department or "").strip() or "Unassigned"
        counts[dept] = counts.get(dept, 0) + 1

    departments = [
        {"name": name, "student_count": count}
        for name, count in sorted(counts.items(), key=lambda kv: kv[0].lower())
    ]
    return {"departments": departments, "total_students": sum(counts.values())}


@router.get("/students")
def list_department_students(
    department: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    tenant_id: Optional[str] = Query(None),
    ctx: CallerContext = Depends(get_caller_context),
    db: Session = Depends(get_db)
):
    """Lists students in the institution filtered by department and optional search query."""
    scoped_tid = _resolve_read_tenant_id(ctx, tenant_id)
    query = (
        db.query(User, StudentProfile)
        .outerjoin(StudentProfile, StudentProfile.user_id == User.id)
        .filter(User.role == "student")
    )
    if scoped_tid:
        query = query.filter(User.tenant_id == scoped_tid)

    dept_filter = (department or "").strip()
    if dept_filter and dept_filter.lower() != "all":
        if dept_filter.lower() == "unassigned":
            query = query.filter((StudentProfile.department == None) | (StudentProfile.department == ""))
        else:
            query = query.filter(StudentProfile.department == dept_filter)

    search_q = (search or "").strip().lower()
    items = []
    for u, prof in query.order_by(User.created_at.desc()).all():
        enroll = prof.enrollment_id if prof else ""
        dept = prof.department if prof else ""
        if search_q:
            haystack = f"{u.full_name or ''} {u.email or ''} {enroll or ''} {dept or ''}".lower()
            if search_q not in haystack:
                continue
        missing = get_missing_student_fields(u, prof)
        items.append({
            "id": u.id,
            "email": u.email,
            "full_name": u.full_name or "",
            "enrollment_id": enroll or "",
            "department": dept or "",
            "is_active": u.is_active,
            "is_verified": u.is_verified,
            "verification_status": prof.verification_status if prof else "pending",
            "missing_fields": missing,
            "created_at": u.created_at.isoformat() if u.created_at else None,
        })

    return {"total": len(items), "department": dept_filter or "all", "students": items}


@router.post("/students/assign", status_code=status.HTTP_201_CREATED)
def assign_students_to_department(
    payload: AssignStudentsRequest,
    request: Request,
    ctx: CallerContext = Depends(get_caller_context),
    db: Session = Depends(get_db)
):
    """
    Assigns one or more students (by email, optional name & roll ID) to a department.
    Assigned students are pre-approved for exam entry (live face check only); any missing
    details (blank name/roll ID) are flagged so the student must fill them on login.
    """
    current_user = ctx.user
    ensure_writable_context(ctx, capability="students.assign", module_key="department_roster")

    clean_dept = payload.department.strip()
    if not clean_dept:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Department name is required.")
    if not payload.students:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="At least one student entry is required.")

    effective_requested_tid = payload.tenant_id or (ctx.effective_tenant_id if ctx.is_preview else None)
    tenant = _resolve_target_tenant_for_provision(current_user, effective_requested_tid, db)
    now_utc = datetime.now(timezone.utc)
    results = []
    errors = []

    for entry in payload.students:
        clean_email = (entry.email or "").strip().lower()
        if not clean_email or "@" not in clean_email:
            errors.append({"email": entry.email, "error": "Invalid email address"})
            continue

        clean_name = (entry.full_name or "").strip()
        clean_roll = (entry.enrollment_id or "").strip().upper()

        existing = db.query(User).filter(User.email == clean_email).first()
        if existing:
            if existing.role != "student":
                errors.append({"email": clean_email, "error": f"Account already exists with role '{existing.role}'"})
                continue
            if existing.tenant_id and existing.tenant_id != tenant.id:
                errors.append({"email": clean_email, "error": "Email belongs to a different institution"})
                continue

            existing.tenant_id = tenant.id
            if clean_name:
                existing.full_name = clean_name
            existing.is_verified = True
            existing.is_active = True

            prof = db.query(StudentProfile).filter(StudentProfile.user_id == existing.id).first()
            if not prof:
                prof = StudentProfile(user_id=existing.id, enrollment_id=clean_roll, department=clean_dept)
                db.add(prof)
            else:
                prof.department = clean_dept
                if clean_roll:
                    prof.enrollment_id = clean_roll
            prof.verification_status = "approved"
            prof.verified_by_user_id = current_user.id
            prof.verified_at = now_utc
            prof.rejection_reason = None
            db.flush()

            missing = get_missing_student_fields(existing, prof)
            results.append({
                "id": existing.id,
                "email": existing.email,
                "full_name": existing.full_name,
                "enrollment_id": prof.enrollment_id,
                "department": prof.department,
                "verification_status": prof.verification_status,
                "missing_fields": missing,
                "generated_password": None,
                "created": False,
            })
        else:
            if entry.password and entry.password.strip():
                raw_pw = entry.password.strip()
                if len(raw_pw) < 8:
                    errors.append({"email": clean_email, "error": "Password must be at least 8 characters"})
                    continue
            else:
                raw_pw = generate_random_password(10)

            new_user = User(
                tenant_id=tenant.id,
                email=clean_email,
                password_hash=hash_password(raw_pw),
                full_name=clean_name,
                role="student",
                is_active=True,
                is_verified=True,
            )
            db.add(new_user)
            db.flush()

            prof = StudentProfile(
                user_id=new_user.id,
                enrollment_id=clean_roll,
                department=clean_dept,
                verification_status="approved",
                verified_by_user_id=current_user.id,
                verified_at=now_utc,
            )
            db.add(prof)
            db.flush()

            missing = get_missing_student_fields(new_user, prof)
            results.append({
                "id": new_user.id,
                "email": new_user.email,
                "full_name": new_user.full_name,
                "enrollment_id": prof.enrollment_id,
                "department": prof.department,
                "verification_status": prof.verification_status,
                "missing_fields": missing,
                "generated_password": raw_pw,
                "created": True,
            })

            # Sync into legacy students table when roll ID is available
            if clean_roll:
                try:
                    from backend.app.db import get_or_create_student
                    get_or_create_student(clean_name or clean_email.split("@")[0], clean_email, clean_roll)
                except Exception:
                    pass

    db.commit()

    log_audit_action(
        db,
        action="students.assigned",
        actor_user=current_user,
        resource_type="tenant",
        resource_id=tenant.id,
        details_json={"department": clean_dept, "assigned_count": len(results), "error_count": len(errors), **ctx.audit_extra()},
        request=request
    )

    return {
        "status": "success",
        "department": clean_dept,
        "assigned_count": len(results),
        "error_count": len(errors),
        "results": results,
        "errors": errors,
    }
