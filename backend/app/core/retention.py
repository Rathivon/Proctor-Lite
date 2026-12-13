"""
Free-Tier Storage, Database, Cache & RAM Auto-Retention Engine.
Automatically purges expired events, sessions, rejected onboarding captures,
old audit logs, and Cloudflare R2 / local evidence files on a configurable schedule
so PostgreSQL (500 MB), R2 (10 GB), Upstash Redis, and Render RAM (512 MB) never overflow.
"""
import asyncio
import gc
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.core.database import SessionLocal
from backend.app.core.redis_client import cache_manager
from backend.app.core.storage import evidence_storage
from backend.app.models.audit import AuditLog
from backend.app.models.session import EventModel, SessionModel
from backend.app.models.user import StudentProfile


def run_retention_sweep(db: Optional[Session] = None) -> Dict[str, Any]:
    """
    Executes one idempotent cleanup pass across:
    1. Supabase/SQLite rows (`events_v3`, `sessions_v3`, rejected `student_profiles`, `audit_logs`)
    2. Cloudflare R2 & local `evidence/` objects
    3. Bounded in-memory caches + GC
    """
    own_session = db is None
    if own_session:
        db = SessionLocal()

    now = datetime.now(timezone.utc)
    summary: Dict[str, Any] = {
        "executed_at": now.isoformat(),
        "stale_sessions_reaped": 0,
        "events_deleted": 0,
        "sessions_deleted": 0,
        "rejected_profiles_cleared": 0,
        "audit_logs_deleted": 0,
        "evidence_cleanup": {"local_deleted": 0, "s3_deleted": 0},
        "student_evidence_cleanup": {"local_deleted": 0, "s3_deleted": 0},
        "cache_pruned": {},
    }

    try:
        # 1. Mark stale active sessions (> 4 hours idle) as abandoned
        stale_cutoff = now - timedelta(hours=4)
        stale_rows = db.query(SessionModel).filter(
            SessionModel.status == "active",
            SessionModel.started_at < stale_cutoff,
        ).all()
        for s in stale_rows:
            s.status = "abandoned"
            s.ended_at = now
        summary["stale_sessions_reaped"] = len(stale_rows)

        # 2. Purge granular proctoring event telemetry older than RETENTION_DAYS_EVENTS
        events_cutoff = now - timedelta(days=max(1, int(settings.RETENTION_DAYS_EVENTS)))
        summary["events_deleted"] = int(
            db.query(EventModel)
            .filter(EventModel.timestamp < events_cutoff)
            .delete(synchronize_session=False)
            or 0
        )

        # 3. Purge finished exam sessions older than RETENTION_DAYS_SESSIONS
        sessions_cutoff = now - timedelta(days=max(1, int(settings.RETENTION_DAYS_SESSIONS)))
        summary["sessions_deleted"] = int(
            db.query(SessionModel)
            .filter(SessionModel.status != "active", SessionModel.started_at < sessions_cutoff)
            .delete(synchronize_session=False)
            or 0
        )

        # 4. Clear stale rejected/abandoned verification uploads past RETENTION_DAYS_REJECTED_VERIFICATION
        # Note: approved student profiles retain metadata unless deleted; rejected captures purge paths.
        rejected_profiles = db.query(StudentProfile).filter(
            StudentProfile.verification_status.in_(["rejected", "reupload"]),
            (StudentProfile.photo_url.isnot(None)) | (StudentProfile.id_card_url.isnot(None)),
        ).all()
        rejected_cutoff = now - timedelta(days=max(1, int(settings.RETENTION_DAYS_REJECTED_VERIFICATION)))
        cleared_profiles = 0
        for prof in rejected_profiles:
            ref_dt = prof.verified_at or (prof.user.updated_at if prof.user else None)
            if ref_dt is not None:
                if ref_dt.tzinfo is None:
                    ref_dt = ref_dt.replace(tzinfo=timezone.utc)
                if ref_dt < rejected_cutoff:
                    prof.photo_url = None
                    prof.id_card_url = None
                    cleared_profiles += 1
        summary["rejected_profiles_cleared"] = cleared_profiles

        # 5. Purge old audit logs past RETENTION_DAYS_AUDIT_LOGS
        audit_cutoff = now - timedelta(days=max(7, int(settings.RETENTION_DAYS_AUDIT_LOGS)))
        summary["audit_logs_deleted"] = int(
            db.query(AuditLog)
            .filter(AuditLog.created_at < audit_cutoff)
            .delete(synchronize_session=False)
            or 0
        )

        db.commit()
    except Exception:
        db.rollback()
    finally:
        if own_session:
            db.close()

    # 6. Cloudflare R2 & local disk evidence object purge
    summary["evidence_cleanup"] = evidence_storage.cleanup_old_objects(
        days=max(1, int(settings.RETENTION_DAYS_EVIDENCE))
    )
    summary["student_evidence_cleanup"] = evidence_storage.cleanup_old_objects(
        days=max(1, int(settings.RETENTION_DAYS_REJECTED_VERIFICATION)),
        prefix="students",
    )

    # 7. RAM cache sweep & lightweight garbage collection
    summary["cache_pruned"] = cache_manager.prune_expired_memory()
    if any([
        summary["events_deleted"],
        summary["sessions_deleted"],
        summary["evidence_cleanup"].get("local_deleted", 0),
        summary["evidence_cleanup"].get("s3_deleted", 0),
    ]):
        gc.collect()

    return summary


async def retention_scheduler_loop(stop_event: asyncio.Event) -> None:
    """Periodic asyncio loop running retention sweeps on the configured interval."""
    interval_secs = max(300, int(settings.RETENTION_INTERVAL_MINUTES) * 60)
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_secs)
        except asyncio.TimeoutError:
            try:
                await asyncio.to_thread(run_retention_sweep)
            except Exception as e:
                print(f"[WARN] Scheduled retention sweep error: {e}")
