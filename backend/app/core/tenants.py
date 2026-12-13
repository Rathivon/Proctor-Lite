import os
import secrets
from dataclasses import dataclass
from typing import Optional
from fastapi import Header, Request, HTTPException, status, Depends, Query
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.core.database import get_db
from backend.app.core.auth import (
    decode_token,
    _is_dev_legacy_admin_credential,
    _get_or_bootstrap_owner,
)
from backend.app.core.permissions import enforce_role_capability, enforce_module_enabled
from backend.app.models.tenant import Tenant
from backend.app.models.user import User


@dataclass
class CallerContext:
    """
    Represents an authenticated caller with optional Owner institutional preview scope.
    Preview Mode NEVER replaces the Owner's role or mints admin tokens.
    """
    user: User
    role: str
    effective_tenant_id: Optional[str]
    is_preview: bool = False
    preview_mode: str = "read_only"  # "read_only" | "authorized_action"
    tenant_config: Optional[dict] = None

    @property
    def is_owner(self) -> bool:
        return self.role == "owner"

    @property
    def is_read_only_preview(self) -> bool:
        return self.is_preview and self.preview_mode != "authorized_action"

    def audit_extra(self) -> dict:
        if not self.is_preview:
            return {}
        return {
            "owner_preview_override": True,
            "preview_tenant_id": self.effective_tenant_id,
            "preview_mode": self.preview_mode,
        }


def resolve_tenant_context(
    request: Request,
    db: Session = Depends(get_db),
    x_tenant_id: Optional[str] = Header(None, alias="X-Tenant-ID"),
    x_tenant_slug: Optional[str] = Header(None, alias="X-Tenant-Slug"),
) -> Optional[Tenant]:
    """Resolves active tenant from headers or subdomain."""
    if x_tenant_id:
        tenant = db.query(Tenant).filter(Tenant.id == x_tenant_id, Tenant.is_active == True).first()
        if tenant:
            return tenant

    if x_tenant_slug:
        tenant = db.query(Tenant).filter(Tenant.slug == x_tenant_slug.lower(), Tenant.is_active == True).first()
        if tenant:
            return tenant

    host = request.headers.get("host", "").split(":")[0]
    parts = host.split(".")
    if len(parts) >= 2 and parts[0] not in ("localhost", "127", "www", "app", "api"):
        subdomain = parts[0].lower()
        tenant = db.query(Tenant).filter(Tenant.slug == subdomain, Tenant.is_active == True).first()
        if tenant:
            return tenant

    return None


def get_required_tenant(tenant: Optional[Tenant] = Depends(resolve_tenant_context)) -> Tenant:
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing or invalid tenant context. Specify via X-Tenant-ID header or subdomain.",
        )
    return tenant


def enforce_tenant_isolation(
    target_tenant_id: Optional[str],
    current_user: User,
    resource_name: str = "resource",
    preview_tenant_id: Optional[str] = None,
):
    """
    Guarantees strict tenant isolation.
    - Non-owner callers are strictly locked to their own tenant_id.
    - Owner in preview mode is scoped to preview_tenant_id if provided.
    """
    if current_user.role == "owner":
        if preview_tenant_id and target_tenant_id and target_tenant_id != preview_tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Preview scope violation: cannot access {resource_name} outside previewed institution.",
            )
        return True

    if current_user.tenant_id != target_tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access denied: cannot access {resource_name} belonging to another institution.",
        )
    return True


def _extract_bearer_token(authorization: Optional[str], token_query: Optional[str]) -> Optional[str]:
    if authorization:
        return authorization.split(" ", 1)[1].strip() if authorization.startswith("Bearer ") else authorization.strip()
    if token_query:
        return token_query.strip()
    return None


def resolve_user_from_token(provided_token: Optional[str], db: Session, active_admin_tokens: Optional[set] = None) -> User:
    if not provided_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing authentication token")

    # 1. Cryptographically signed JWT
    try:
        claims = decode_token(provided_token)
        if claims.get("type") in (None, "access") and claims.get("sub"):
            user = db.query(User).filter(User.id == claims["sub"]).first()
            if user and user.is_active:
                return user
    except HTTPException:
        pass
    except Exception:
        pass

    # 2. Legacy in-session issued token cache fallback (dev/tests)
    if active_admin_tokens and provided_token in active_admin_tokens:
        return _get_or_bootstrap_owner(db)

    # 3. Non-production configured admin/owner env password compatibility
    if _is_dev_legacy_admin_credential(provided_token):
        return _get_or_bootstrap_owner(db)

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing authentication token")


def build_caller_context(
    user: User,
    db: Session,
    x_preview_tenant_id: Optional[str] = None,
    x_preview_mode: Optional[str] = None,
) -> CallerContext:
    """Resolves CallerContext while enforcing Impersonation-Free Preview boundaries."""
    preview_tid = (x_preview_tenant_id or "").strip() or None
    raw_mode = (x_preview_mode or "read_only").strip().lower()
    if raw_mode not in ("read_only", "authorized_action"):
        raw_mode = "read_only"

    if preview_tid:
        if user.role != "owner":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Platform Owner can activate Institutional Preview Mode.",
            )
        tenant = db.query(Tenant).filter((Tenant.id == preview_tid) | (Tenant.slug == preview_tid.lower())).first()
        if not tenant:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Preview institution not found.")
        return CallerContext(
            user=user,
            role=user.role,
            effective_tenant_id=tenant.id,
            is_preview=True,
            preview_mode=raw_mode,
            tenant_config=tenant.config_json or {},
        )

    tenant_cfg = None
    if user.tenant_id:
        tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
        if tenant:
            tenant_cfg = tenant.config_json or {}

    return CallerContext(
        user=user,
        role=user.role,
        effective_tenant_id=user.tenant_id,
        is_preview=False,
        preview_mode="authorized_action",
        tenant_config=tenant_cfg,
    )


def get_caller_context(
    authorization: Optional[str] = Header(None),
    token: Optional[str] = Query(None),
    x_preview_tenant_id: Optional[str] = Header(None, alias="X-Preview-Tenant-ID"),
    x_preview_mode: Optional[str] = Header(None, alias="X-Preview-Mode"),
    db: Session = Depends(get_db),
) -> CallerContext:
    provided = _extract_bearer_token(authorization, token)
    user = resolve_user_from_token(provided, db)
    if user.role not in ("owner", "super_admin", "teacher"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrative or instructor privileges required.")
    return build_caller_context(user, db, x_preview_tenant_id=x_preview_tenant_id, x_preview_mode=x_preview_mode)


def ensure_writable_context(ctx: CallerContext, capability: Optional[str] = None, module_key: Optional[str] = None) -> None:
    """Blocks mutating actions during Read-Only Preview and enforces institution capabilities/modules."""
    if ctx.is_read_only_preview:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Read-Only Institutional Preview active. Enable 'Authorized Owner Action' mode to perform modifications.",
        )
    if module_key and ctx.tenant_config is not None:
        enforce_module_enabled(ctx.tenant_config, module_key)
    if capability:
        if ctx.is_owner:
            # In Owner Authorized Action preview, still respect disabled tenant modules if checked above,
            # while Owner retains governance authority.
            return
        enforce_role_capability(ctx.tenant_config, ctx.role, capability)


# Alias for convenience
get_current_tenant = resolve_tenant_context
