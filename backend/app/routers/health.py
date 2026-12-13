from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text
from backend.app.config import settings
from backend.app.core.auth import require_roles
from backend.app.core.database import get_db
from backend.app.core.redis_client import cache_manager
from backend.app.core.retention import run_retention_sweep
from backend.app.core.storage import evidence_storage
from backend.app.models.user import User

router = APIRouter(prefix="/api/v1/health", tags=["System Health"])


@router.get("")
def check_health(db: Session = Depends(get_db)):
    """System liveness and readiness probe for Docker and Kubernetes."""
    db_status = "connected"
    try:
        db.execute(text("SELECT 1"))
    except Exception as e:
        db_status = f"unhealthy: {str(e)}"

    return {
        "status": "healthy" if db_status == "connected" else "degraded",
        "app_name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.ENVIRONMENT,
        "database": db_status,
        "redis": cache_manager.ping_status(),
        "storage": "s3_r2" if evidence_storage.is_s3_enabled else "local",
    }


@router.get("/retention")
def get_retention_policy(current_user: User = Depends(require_roles("owner"))):
    """Owner only: Returns active free-tier auto-deletion & memory caps."""
    return {
        "retention_days": {
            "events": settings.RETENTION_DAYS_EVENTS,
            "sessions": settings.RETENTION_DAYS_SESSIONS,
            "audit_logs": settings.RETENTION_DAYS_AUDIT_LOGS,
            "evidence_objects": settings.RETENTION_DAYS_EVIDENCE,
            "rejected_verifications": settings.RETENTION_DAYS_REJECTED_VERIFICATION,
        },
        "sweep_interval_minutes": settings.RETENTION_INTERVAL_MINUTES,
        "memory_caps": {
            "live_frame_ttl_seconds": settings.LIVE_FRAME_TTL_SECONDS,
            "max_live_frames_ram": settings.MAX_LIVE_FRAMES_RAM,
            "max_events_per_session": settings.MAX_EVENT_ROWS_PER_SESSION,
        },
    }


@router.post("/retention/sweep")
def trigger_retention_sweep(
    current_user: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
):
    """Owner only: Runs an immediate storage, DB, Redis, and RAM cleanup sweep."""
    return run_retention_sweep(db=db)
