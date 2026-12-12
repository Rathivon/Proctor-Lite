from typing import Optional
from fastapi import Header, Request, HTTPException, status, Depends
from sqlalchemy.orm import Session
from backend.app.core.database import get_db
from backend.app.models.tenant import Tenant
from backend.app.models.user import User

def resolve_tenant_context(
    request: Request,
    db: Session = Depends(get_db),
    x_tenant_id: Optional[str] = Header(None, alias="X-Tenant-ID"),
    x_tenant_slug: Optional[str] = Header(None, alias="X-Tenant-Slug")
) -> Optional[Tenant]:
    """
    Resolves the active tenant from headers or subdomain.
    Returns the Tenant model or None if not specified (e.g. global Owner context).
    """
    # 1. Header explicit ID
    if x_tenant_id:
        tenant = db.query(Tenant).filter(Tenant.id == x_tenant_id, Tenant.is_active == True).first()
        if tenant:
            return tenant

    # 2. Header explicit Slug
    if x_tenant_slug:
        tenant = db.query(Tenant).filter(Tenant.slug == x_tenant_slug, Tenant.is_active == True).first()
        if tenant:
            return tenant

    # 3. Subdomain extraction (e.g. apex.proctorlite.com or apex.localhost:8000)
    host = request.headers.get("host", "").split(":")[0]
    parts = host.split(".")
    if len(parts) >= 2 and parts[0] not in ("localhost", "127", "www", "app", "api"):
        subdomain = parts[0].lower()
        tenant = db.query(Tenant).filter(Tenant.slug == subdomain, Tenant.is_active == True).first()
        if tenant:
            return tenant

    return None

def get_required_tenant(
    tenant: Optional[Tenant] = Depends(resolve_tenant_context)
) -> Tenant:
    """Dependency that mandates an active tenant context."""
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing or invalid tenant context. Specify via X-Tenant-ID header or subdomain."
        )
    return tenant

def enforce_tenant_isolation(
    target_tenant_id: str,
    current_user: User,
    resource_name: str = "resource"
):
    """
    Guarantees strict tenant isolation.
    Raises 403 Forbidden if a non-owner user attempts to access a resource from another tenant.
    """
    if current_user.role == "owner":
        return True  # Platform owner has multi-tenant cross-visibility

    if current_user.tenant_id != target_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access denied: cannot access {resource_name} belonging to another institution."
        )
    return True

# Alias for convenience
get_current_tenant = resolve_tenant_context
