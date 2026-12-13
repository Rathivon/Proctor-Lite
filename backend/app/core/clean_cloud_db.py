"""
Utility script to reset cloud database to a clean production baseline:
Removes sample demo tenants (apex, horizon), demo users, exams, sessions, events,
and leaves ONLY the Platform Owner bootstrap account cleanly intact.
"""
from backend.app.core.database import SessionLocal, init_db_models
from backend.app.core.seed import seed_enterprise_data
from backend.app.models.audit import AuditLog
from backend.app.models.class_model import AcademicClass, ClassTeacher
from backend.app.models.exam import ExamModel
from backend.app.models.session import EventModel, SessionModel
from backend.app.models.tenant import Tenant
from backend.app.models.user import StudentProfile, User


def reset_to_clean_cloud_baseline() -> dict:
    init_db_models()
    with SessionLocal() as db:
        events_del = db.query(EventModel).delete(synchronize_session=False)
        sessions_del = db.query(SessionModel).delete(synchronize_session=False)
        exams_del = db.query(ExamModel).delete(synchronize_session=False)
        ct_del = db.query(ClassTeacher).delete(synchronize_session=False)
        profiles_del = db.query(StudentProfile).delete(synchronize_session=False)
        classes_del = db.query(AcademicClass).delete(synchronize_session=False)
        audit_del = db.query(AuditLog).delete(synchronize_session=False)
        users_del = db.query(User).filter(User.role != "owner").delete(synchronize_session=False)
        tenants_del = db.query(Tenant).delete(synchronize_session=False)
        db.commit()

    # Ensure Platform Owner exists cleanly (with sample seeding skipped when on Supabase/prod)
    seed_enterprise_data()

    with SessionLocal() as db:
        owners = db.query(User).filter(User.role == "owner").count()
        tenants = db.query(Tenant).count()
        return {
            "deleted": {
                "tenants": tenants_del,
                "users": users_del,
                "exams": exams_del,
                "sessions": sessions_del,
                "events": events_del,
                "profiles": profiles_del,
                "classes": classes_del,
                "class_teachers": ct_del,
                "audit_logs": audit_del,
            },
            "remaining": {"owners": owners, "tenants": tenants},
        }


if __name__ == "__main__":
    print(reset_to_clean_cloud_baseline())
