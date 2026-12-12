from typing import Optional, Dict, Any
from fastapi import Request
from sqlalchemy.orm import Session
from backend.app.models.audit import AuditLog
from backend.app.models.user import User

def log_audit_action(
    db: Session,
    action: str,
    actor_user: Optional[User] = None,
    actor_email: Optional[str] = None,
    actor_role: Optional[str] = None,
    tenant_id: Optional[str] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    details_json: Optional[Dict[str, Any]] = None,
    request: Optional[Request] = None
) -> AuditLog:
    """
    Writes an append-only, immutable audit log entry.
    Tracks security-sensitive events (logins, role changes, flags, exam creation).
    """
    ip_addr = None
    if request:
        # Check forwarded header if behind reverse proxy/load balancer
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            ip_addr = forwarded.split(",")[0].strip()
        elif request.client:
            ip_addr = request.client.host

    resolved_tenant = tenant_id or (actor_user.tenant_id if actor_user else None)
    resolved_email = actor_email or (actor_user.email if actor_user else None)
    resolved_role = actor_role or (actor_user.role if actor_user else "anonymous")

    audit_entry = AuditLog(
        tenant_id=resolved_tenant,
        actor_user_id=actor_user.id if actor_user else None,
        actor_role=resolved_role,
        actor_email=resolved_email,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_addr,
        details_json=details_json or {}
    )

    db.add(audit_entry)
    db.commit()
    db.refresh(audit_entry)
    return audit_entry
