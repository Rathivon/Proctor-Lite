from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status, Request
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.auth import get_current_user, require_roles
from backend.app.core.tenants import CallerContext, enforce_tenant_isolation, ensure_writable_context, get_caller_context
from backend.app.core.permissions import resolve_tenant_policy
from backend.app.core.audit import log_audit_action
from backend.app.models.tenant import Tenant
from backend.app.models.user import User

router = APIRouter(prefix="/api/v1/tenants", tags=["Tenants & White-Labeling"])

class TenantCreateSchema(BaseModel):
    name: str
    slug: str
    domain: Optional[str] = None
    max_students: int = 500
    config_json: Optional[Dict[str, Any]] = None

class TenantUpdateSchema(BaseModel):
    name: Optional[str] = None
    domain: Optional[str] = None
    is_active: Optional[bool] = None
    max_students: Optional[int] = None
    config_json: Optional[Dict[str, Any]] = None


class TenantPermissionsUpdateSchema(BaseModel):
    modules: Optional[Dict[str, bool]] = None
    admin: Optional[Dict[str, bool]] = None
    teacher: Optional[Dict[str, bool]] = None
    student: Optional[Dict[str, bool]] = None


class TenantSettingsUpdateSchema(BaseModel):
    flag_threshold: Optional[float] = None
    tab_weight: Optional[float] = None
    screen_share_required: Optional[bool] = None
    cooldown_seconds: Optional[float] = None


@router.get("/public")
def list_public_tenants(db: Session = Depends(get_db)):
    """Public endpoint: Returns active institutions with branding & enabled module summary for portal selection."""
    tenants = db.query(Tenant).filter(Tenant.is_active == True).order_by(Tenant.name.asc()).all()
    items = []
    for t in tenants:
        policy = resolve_tenant_policy(t.config_json)
        items.append({
            "id": t.id,
            "name": t.name,
            "slug": t.slug,
            "domain": t.domain,
            "branding": t.config_json or {},
            "modules": policy["modules"],
            "student_capabilities": policy["permissions"]["student"],
            "proctoring_thresholds": policy["proctoring_thresholds"],
        })
    return {"institutions": items}


@router.get("/public/{slug_or_id}")
def get_public_tenant_branding(slug_or_id: str, db: Session = Depends(get_db)):
    """
    Public endpoint: Returns tenant white-label branding (logo, colors, name)
    plus enabled modules & proctoring thresholds so portals configure dynamically.
    """
    tenant = db.query(Tenant).filter(
        (Tenant.slug == slug_or_id.lower()) | (Tenant.id == slug_or_id),
        Tenant.is_active == True
    ).first()
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Institution not found or inactive."
        )

    policy = resolve_tenant_policy(tenant.config_json)
    return {
        "id": tenant.id,
        "name": tenant.name,
        "slug": tenant.slug,
        "domain": tenant.domain,
        "branding": tenant.config_json,
        "modules": policy["modules"],
        "student_capabilities": policy["permissions"]["student"],
        "proctoring_thresholds": policy["proctoring_thresholds"],
    }

@router.get("", dependencies=[Depends(require_roles("owner"))])
def list_all_tenants(db: Session = Depends(get_db)):
    """Owner only: List all registered institutions, role breakdown counts, and module policy."""
    tenants = db.query(Tenant).order_by(Tenant.created_at.desc()).all()
    # Batch count users by tenant & role in one SQL query (avoids N+1)
    counts_raw = (
        db.query(User.tenant_id, User.role, func.count(User.id))
        .filter(User.tenant_id.isnot(None))
        .group_by(User.tenant_id, User.role)
        .all()
    )
    role_counts: Dict[str, Dict[str, int]] = {}
    for tid, r, cnt in counts_raw:
        role_counts.setdefault(tid, {})[r] = int(cnt)

    results = []
    for t in tenants:
        rc = role_counts.get(t.id, {})
        total_u = sum(rc.values())
        policy = resolve_tenant_policy(t.config_json)
        results.append({
            "id": t.id,
            "name": t.name,
            "slug": t.slug,
            "domain": t.domain,
            "is_active": t.is_active,
            "max_students": t.max_students,
            "license_expires_at": t.license_expires_at,
            "branding": t.config_json,
            "policy": policy,
            "user_count": total_u,
            "student_count": rc.get("student", 0),
            "admin_count": rc.get("super_admin", 0) + rc.get("teacher", 0),
            "created_at": t.created_at
        })
    return results

@router.post("", dependencies=[Depends(require_roles("owner"))])
def create_tenant(payload: TenantCreateSchema, request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Owner only: Register a new institution client with white-label parameters."""
    existing = db.query(Tenant).filter(Tenant.slug == payload.slug.lower()).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tenant slug already in use.")

    new_tenant = Tenant(
        name=payload.name,
        slug=payload.slug.lower(),
        domain=payload.domain,
        max_students=payload.max_students,
        config_json=payload.config_json or {}
    )

    db.add(new_tenant)
    db.commit()
    db.refresh(new_tenant)

    log_audit_action(
        db, action="tenant.create",
        actor_user=current_user,
        resource_type="tenant",
        resource_id=new_tenant.id,
        details_json={"name": new_tenant.name, "slug": new_tenant.slug},
        request=request
    )

    return {
        "message": "Tenant created successfully",
        "tenant": {
            "id": new_tenant.id,
            "name": new_tenant.name,
            "slug": new_tenant.slug,
            "config": new_tenant.config_json
        }
    }

@router.get("/{tenant_id}")
def get_tenant_details(tenant_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Gets tenant details with strict isolation (Owner or SuperAdmin of that tenant)."""
    enforce_tenant_isolation(tenant_id, current_user, "tenant settings")
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found.")

    return {
        "id": tenant.id,
        "name": tenant.name,
        "slug": tenant.slug,
        "domain": tenant.domain,
        "is_active": tenant.is_active,
        "max_students": tenant.max_students,
        "license_expires_at": tenant.license_expires_at,
        "branding": tenant.config_json
    }

@router.put("/{tenant_id}")
def update_tenant(
    tenant_id: str,
    payload: TenantUpdateSchema,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Updates institution branding/config with strict isolation."""
    enforce_tenant_isolation(tenant_id, current_user, "tenant settings")
    
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found.")

    # Only owner can change max_students or is_active
    if payload.max_students is not None and current_user.role != "owner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only Platform Owner can adjust license limits.")

    if payload.name: tenant.name = payload.name
    if payload.domain: tenant.domain = payload.domain
    if payload.is_active is not None and current_user.role == "owner": tenant.is_active = payload.is_active
    if payload.max_students is not None and current_user.role == "owner": tenant.max_students = payload.max_students
    if payload.config_json:
        # Merge branding config
        current_config = dict(tenant.config_json or {})
        current_config.update(payload.config_json)
        tenant.config_json = current_config

    db.commit()
    db.refresh(tenant)

    log_audit_action(
        db, action="tenant.update",
        actor_user=current_user,
        resource_type="tenant",
        resource_id=tenant.id,
        details_json={"updated_fields": list(payload.model_dump(exclude_unset=True).keys())},
        request=request
    )

    return {"message": "Tenant updated successfully", "tenant": {"id": tenant.id, "branding": tenant.config_json}}


@router.post("/{tenant_id}/approve", dependencies=[Depends(require_roles("owner"))])
def approve_tenant(
    tenant_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Owner only: Approves and activates an institution."""
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Institution not found.")

    tenant.is_active = True
    db.commit()
    db.refresh(tenant)

    log_audit_action(
        db, action="tenant.approve",
        actor_user=current_user,
        resource_type="tenant",
        resource_id=tenant.id,
        details_json={"name": tenant.name, "slug": tenant.slug},
        request=request
    )

    return {"status": "success", "message": f"{tenant.name} approved and activated.", "is_active": tenant.is_active}


@router.post("/{tenant_id}/suspend", dependencies=[Depends(require_roles("owner"))])
def suspend_tenant(
    tenant_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Owner only: Suspends an institution."""
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Institution not found.")

    tenant.is_active = False
    db.commit()
    db.refresh(tenant)

    log_audit_action(
        db, action="tenant.suspend",
        actor_user=current_user,
        resource_type="tenant",
        resource_id=tenant.id,
        details_json={"name": tenant.name, "slug": tenant.slug},
        request=request
    )

    return {"status": "success", "message": f"{tenant.name} suspended.", "is_active": tenant.is_active}


@router.get("/{tenant_id}/hierarchy")
def get_tenant_hierarchy(
    tenant_id: str,
    current_user: User = Depends(require_roles("owner", "super_admin")),
    db: Session = Depends(get_db)
):
    """
    Returns an institution's organizational hierarchy (Admins -> Teachers -> Students).
    Owner can inspect any institution; Institution Admin can inspect only their own.
    """
    enforce_tenant_isolation(tenant_id, current_user, "institution hierarchy")
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Institution not found.")

    users = db.query(User).filter(User.tenant_id == tenant.id).order_by(User.created_at.desc()).all()
    admins, teachers, students = [], [], []
    for u in users:
        item = {
            "id": u.id,
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role,
            "is_active": u.is_active,
            "is_verified": u.is_verified,
            "created_at": u.created_at.isoformat() if u.created_at else None,
        }
        if u.role == "super_admin":
            admins.append(item)
        elif u.role == "teacher":
            teachers.append(item)
        elif u.role == "student":
            item["enrollment_id"] = u.student_profile.enrollment_id if u.student_profile else None
            item["verification_status"] = u.student_profile.verification_status if u.student_profile else "pending"
            students.append(item)

    return {
        "tenant": {
            "id": tenant.id,
            "name": tenant.name,
            "slug": tenant.slug,
            "is_active": tenant.is_active,
            "max_students": tenant.max_students
        },
        "counts": {
            "admins": len(admins),
            "teachers": len(teachers),
            "students": len(students)
        },
        "admins": admins,
        "teachers": teachers,
        "students": students
    }


@router.get("/{tenant_id}/permissions")
def get_tenant_permissions(
    tenant_id: str,
    current_user: User = Depends(require_roles("owner", "super_admin", "teacher")),
    db: Session = Depends(get_db),
):
    """Returns resolved institution modules, role capabilities, and proctoring thresholds."""
    enforce_tenant_isolation(tenant_id, current_user, "institution permissions")
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Institution not found.")
    return {
        "tenant_id": tenant.id,
        "name": tenant.name,
        "slug": tenant.slug,
        "is_active": tenant.is_active,
        **resolve_tenant_policy(tenant.config_json),
    }


@router.put("/{tenant_id}/permissions", dependencies=[Depends(require_roles("owner"))])
def update_tenant_permissions(
    tenant_id: str,
    payload: TenantPermissionsUpdateSchema,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Owner only: Updates institution module toggles and Admin/Teacher/Student capabilities."""
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Institution not found.")

    current_policy = resolve_tenant_policy(tenant.config_json)
    cfg = dict(tenant.config_json or {})

    if payload.modules is not None:
        modules = dict(current_policy["modules"])
        for k, v in payload.modules.items():
            if k in modules:
                modules[k] = bool(v)
        cfg["modules"] = modules
        # Keep legacy feature_flags in sync
        cfg["feature_flags"] = {
            "live_video": modules["live_monitoring"],
            "coding_module": modules["coding_module"],
            "screen_share": modules["screen_share_capture"],
            "record_sessions": modules["audit_reports"],
        }

    perms = dict(current_policy["permissions"])
    if payload.admin is not None:
        perms["admin"] = {k: bool(payload.admin.get(k, v)) for k, v in perms["admin"].items()}
    if payload.teacher is not None:
        perms["teacher"] = {k: bool(payload.teacher.get(k, v)) for k, v in perms["teacher"].items()}
    if payload.student is not None:
        perms["student"] = {k: bool(payload.student.get(k, v)) for k, v in perms["student"].items()}
    cfg["permissions"] = perms

    tenant.config_json = cfg
    db.commit()
    db.refresh(tenant)

    log_audit_action(
        db,
        action="tenant.permissions_update",
        actor_user=current_user,
        resource_type="tenant",
        resource_id=tenant.id,
        details_json={"modules": cfg.get("modules"), "permissions": cfg.get("permissions")},
        request=request,
    )

    return {
        "status": "success",
        "tenant_id": tenant.id,
        **resolve_tenant_policy(tenant.config_json),
    }


@router.get("/{tenant_id}/settings")
def get_tenant_settings(
    tenant_id: str,
    ctx: CallerContext = Depends(get_caller_context),
    db: Session = Depends(get_db),
):
    enforce_tenant_isolation(
        tenant_id,
        ctx.user,
        "institution settings",
        preview_tenant_id=ctx.effective_tenant_id if ctx.is_preview else None,
    )
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Institution not found.")
    policy = resolve_tenant_policy(tenant.config_json)
    return {
        "tenant_id": tenant.id,
        "proctoring_thresholds": policy["proctoring_thresholds"],
        "modules": policy["modules"],
    }


@router.put("/{tenant_id}/settings")
def update_tenant_settings(
    tenant_id: str,
    payload: TenantSettingsUpdateSchema,
    request: Request,
    ctx: CallerContext = Depends(get_caller_context),
    db: Session = Depends(get_db),
):
    """Persists institution proctoring thresholds & screen-share rule under RBAC + preview safety."""
    enforce_tenant_isolation(
        tenant_id,
        ctx.user,
        "institution settings",
        preview_tenant_id=ctx.effective_tenant_id if ctx.is_preview else None,
    )
    ensure_writable_context(ctx, capability="settings.manage")

    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Institution not found.")

    policy = resolve_tenant_policy(tenant.config_json)
    thresholds = dict(policy["proctoring_thresholds"])
    if payload.flag_threshold is not None:
        thresholds["flag_threshold"] = max(1.0, float(payload.flag_threshold))
    if payload.tab_weight is not None:
        thresholds["tab_weight"] = max(0.5, float(payload.tab_weight))
    if payload.screen_share_required is not None:
        thresholds["screen_share_required"] = bool(payload.screen_share_required)
    if payload.cooldown_seconds is not None:
        thresholds["cooldown_seconds"] = max(1.0, float(payload.cooldown_seconds))

    cfg = dict(tenant.config_json or {})
    cfg["proctoring_thresholds"] = thresholds
    tenant.config_json = cfg
    db.commit()
    db.refresh(tenant)

    log_audit_action(
        db,
        action="tenant.settings_update",
        actor_user=ctx.user,
        resource_type="tenant",
        resource_id=tenant.id,
        details_json={"proctoring_thresholds": thresholds, **ctx.audit_extra()},
        request=request,
    )

    return {"status": "success", "tenant_id": tenant.id, "proctoring_thresholds": thresholds}
