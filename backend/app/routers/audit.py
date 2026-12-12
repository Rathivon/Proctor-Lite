from typing import Optional, List
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from backend.app.core.database import get_db
from backend.app.core.auth import require_roles
from backend.app.models.user import User
from backend.app.models.audit import AuditLog

router = APIRouter(prefix="/api/v1/audit-logs", tags=["Audit & Compliance"])

@router.get("", dependencies=[Depends(require_roles("owner", "super_admin"))])
def get_audit_trail(
    limit: int = Query(50, ge=1, le=200),
    action: Optional[str] = Query(None),
    current_user: User = Depends(require_roles("owner", "super_admin")),
    db: Session = Depends(get_db)
):
    """
    Returns immutable audit trail entries.
    SuperAdmins see only their institution's audit logs.
    Platform Owner sees all cross-institution events.
    """
    query = db.query(AuditLog)

    if current_user.role != "owner":
        query = query.filter(AuditLog.tenant_id == current_user.tenant_id)

    if action:
        query = query.filter(AuditLog.action == action)

    logs = query.order_by(AuditLog.created_at.desc()).limit(limit).all()

    results = []
    for log in logs:
        results.append({
            "id": log.id,
            "tenant_id": log.tenant_id,
            "actor_user_id": log.actor_user_id,
            "actor_role": log.actor_role,
            "actor_email": log.actor_email,
            "action": log.action,
            "resource_type": log.resource_type,
            "resource_id": log.resource_id,
            "ip_address": log.ip_address,
            "details": log.details_json,
            "created_at": log.created_at
        })
    return results
