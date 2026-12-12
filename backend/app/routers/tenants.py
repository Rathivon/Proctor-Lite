from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.auth import get_current_user, require_roles
from backend.app.core.tenants import enforce_tenant_isolation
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

@router.get("/public/{slug_or_id}")
def get_public_tenant_branding(slug_or_id: str, db: Session = Depends(get_db)):
    """
    Public endpoint: Returns tenant white-label branding (logo, colors, name)
    so the login and portal page can dynamically style themselves before authentication.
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

    return {
        "id": tenant.id,
        "name": tenant.name,
        "slug": tenant.slug,
        "domain": tenant.domain,
        "branding": tenant.config_json
    }

@router.get("", dependencies=[Depends(require_roles("owner"))])
def list_all_tenants(db: Session = Depends(get_db)):
    """Owner only: List all registered institutions and license limits."""
    tenants = db.query(Tenant).order_by(Tenant.created_at.desc()).all()
    results = []
    for t in tenants:
        results.append({
            "id": t.id,
            "name": t.name,
            "slug": t.slug,
            "domain": t.domain,
            "is_active": t.is_active,
            "max_students": t.max_students,
            "license_expires_at": t.license_expires_at,
            "branding": t.config_json,
            "user_count": len(t.users),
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
