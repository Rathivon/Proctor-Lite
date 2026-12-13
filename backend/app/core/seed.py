import os
import sys
sys.path.insert(0, os.path.abspath("."))
import json
from datetime import datetime, timezone, timedelta
from sqlalchemy.orm import Session
from backend.app.config import settings
from backend.app.core.database import SessionLocal, init_db_models
from backend.app.core.auth import hash_password
from backend.app.models.tenant import Tenant
from backend.app.models.user import User, StudentProfile
from backend.app.models.class_model import AcademicClass, ClassTeacher
from backend.app.models.exam import ExamModel
from backend.app.models.session import SessionModel, EventModel
from backend.app.models.audit import AuditLog

def seed_enterprise_data(db: Session = None):
    """
    Bootstraps Platform Owner cleanly. Demo universities (Apex & Horizon), demo staff,
    and sample exams are seeded ONLY when settings.seed_sample_data_enabled is True
    (local SQLite / Docker Compose dev / pytest), keeping cloud Supabase clean.
    """
    init_db_models()
    close_session = False
    if db is None:
        db = SessionLocal()
        close_session = True

    try:
        # Check if already seeded
        owner = db.query(User).filter(User.role == "owner").first()
        if not owner:
            print("[*] Bootstrapping Platform Owner account...")
            owner = User(
                email=settings.OWNER_EMAIL,
                password_hash=hash_password(settings.OWNER_PASSWORD),
                full_name="Platform Owner",
                role="owner",
                is_active=True,
                is_verified=True
            )
            db.add(owner)
            db.flush()

        if not settings.seed_sample_data_enabled:
            db.commit()
            print("[INFO] Cloud/Production clean mode: Owner account ready (sample demo institutions skipped).")
            return

        existing_tenant = db.query(Tenant).first()
        if existing_tenant:
            db.commit()
            print("[INFO] Enterprise sample data already present. Skipping duplicate seeding.")
            return

        # =====================================================================
        # TENANT 1: Apex Institute of Technology
        # =====================================================================
        print("[*] Seeding Tenant 1: Apex Institute of Technology...")
        tenant_apex = Tenant(
            name="Apex Institute of Technology",
            slug="apex",
            domain="apex.proctorlite.com",
            is_active=True,
            max_students=1000,
            license_expires_at=datetime.now(timezone.utc) + timedelta(days=365),
            config_json={
                "institution_name": "Apex Institute of Technology",
                "institution_code": "APEX",
                "logo_url": "https://images.unsplash.com/photo-1592280771190-3e2e4d571952?w=120&auto=format&fit=crop&q=80",
                "primary_color": "#4f46e5",
                "secondary_color": "#38bdf8",
                "accent_font": "Outfit",
                "feature_flags": {
                    "live_video": True,
                    "coding_module": True,
                    "screen_share": True,
                    "record_sessions": True
                },
                "proctoring_thresholds": {
                    "flag_threshold": 15.0,
                    "phone_confirmation_frames": 3,
                    "cooldown_seconds": 10.0
                }
            }
        )
        db.add(tenant_apex)
        db.flush()

        # Apex SuperAdmin
        apex_admin = User(
            tenant_id=tenant_apex.id,
            email="admin@apex.edu",
            password_hash=hash_password("ApexAdmin2026!"),
            full_name="Dr. Alistair Vance (Dean)",
            role="super_admin",
            is_active=True,
            is_verified=True
        )
        db.add(apex_admin)

        # Apex Teacher
        apex_teacher = User(
            tenant_id=tenant_apex.id,
            email="prof.sharma@apex.edu",
            password_hash=hash_password("ApexProf2026!"),
            full_name="Prof. Rajesh Sharma",
            role="teacher",
            is_active=True,
            is_verified=True
        )
        db.add(apex_teacher)
        db.flush()

        # Apex Class
        apex_class = AcademicClass(
            tenant_id=tenant_apex.id,
            name="Computer Science & AI Batch 2026",
            code="CS-2026-A",
            department="Computer Science"
        )
        db.add(apex_class)
        db.flush()

        # Assign Class to Teacher
        assignment = ClassTeacher(
            class_id=apex_class.id,
            teacher_user_id=apex_teacher.id
        )
        db.add(assignment)

        # Apex Students
        apex_students_data = [
            ("alex.j@apex.edu", "Alex Johnson", "STU-1001", "approved"),
            ("alex@example.com", "Alex Johnson", "STU-1001", "approved"),
            ("priya.s@apex.edu", "Priya Sharma", "STU-1002", "approved"),
            ("priya@example.com", "Priya Sharma", "STU-1002", "approved"),
            ("aarav.p@apex.edu", "Aarav Patel", "STU-1003", "pending"),
            ("meera.n@apex.edu", "Meera Nair", "STU-1004", "approved")
        ]

        for email, name, roll, v_status in apex_students_data:
            stu_user = User(
                tenant_id=tenant_apex.id,
                email=email,
                password_hash=hash_password("StudentPass2026!"),
                full_name=name,
                role="student",
                is_active=True,
                is_verified=(v_status == "approved")
            )
            db.add(stu_user)
            db.flush()

            stu_prof = StudentProfile(
                user_id=stu_user.id,
                enrollment_id=roll,
                department="Computer Science",
                class_id=apex_class.id,
                verification_status=v_status,
                verified_by_user_id=apex_teacher.id if v_status == "approved" else None,
                verified_at=datetime.now(timezone.utc) if v_status == "approved" else None
            )
            db.add(stu_prof)

        # Apex Exams
        exam_cs101 = ExamModel(
            tenant_id=tenant_apex.id,
            created_by_user_id=apex_teacher.id,
            title="Data Structures & Algorithms Final Assessment",
            code="CS101",
            duration_mins=30,
            total_marks=100,
            pass_marks=50,
            status="active",
            schedule_start=datetime.now(timezone.utc) - timedelta(days=1),
            schedule_end=datetime.now(timezone.utc) + timedelta(days=30),
            description="Comprehensive algorithms, complexity analysis, and tree structures evaluation.",
            questions_json=[
                {
                    "id": "q1",
                    "question": "What is the worst-case time complexity of QuickSort partitioning with poor pivot selection?",
                    "type": "mcq",
                    "points": 25,
                    "options": [
                        {"key": "A", "text": "O(1)"},
                        {"key": "B", "text": "O(n log n)"},
                        {"key": "C", "text": "O(n²)"},
                        {"key": "D", "text": "O(2ⁿ)"}
                    ],
                    "correct": "C"
                },
                {
                    "id": "q2",
                    "question": "Which HTTP request method is specified as idempotent in RFC 7231 REST protocols?",
                    "type": "mcq",
                    "points": 25,
                    "options": [
                        {"key": "A", "text": "POST"},
                        {"key": "B", "text": "PUT"},
                        {"key": "C", "text": "PATCH"},
                        {"key": "D", "text": "CONNECT"}
                    ],
                    "correct": "B"
                },
                {
                    "id": "q3",
                    "question": "Which data structure follows the First-In First-Out (FIFO) access protocol?",
                    "type": "mcq",
                    "points": 25,
                    "options": [
                        {"key": "A", "text": "Stack"},
                        {"key": "B", "text": "Queue"},
                        {"key": "C", "text": "Binary Search Tree"},
                        {"key": "D", "text": "Max-Heap"}
                    ],
                    "correct": "B"
                },
                {
                    "id": "q4",
                    "question": "In computer vision processing, what technique balances facial brightness histogram levels before feature detection?",
                    "type": "mcq",
                    "points": 25,
                    "options": [
                        {"key": "A", "text": "Histogram Equalization (equalizeHist)"},
                        {"key": "B", "text": "Spatial Bilateral Quantization"},
                        {"key": "C", "text": "Laplacian Kernal Sharpening"},
                        {"key": "D", "text": "Sobel Gradient Truncation"}
                    ],
                    "correct": "A"
                }
            ]
        )
        db.add(exam_cs101)

        # =====================================================================
        # TENANT 2: Horizon State University
        # =====================================================================
        print("[*] Seeding Tenant 2: Horizon State University...")
        tenant_horizon = Tenant(
            name="Horizon State University",
            slug="horizon",
            domain="horizon.proctorlite.com",
            is_active=True,
            max_students=800,
            license_expires_at=datetime.now(timezone.utc) + timedelta(days=180),
            config_json={
                "institution_name": "Horizon State University",
                "institution_code": "HORIZON",
                "logo_url": "https://images.unsplash.com/photo-1562774053-701939374585?w=120&auto=format&fit=crop&q=80",
                "primary_color": "#0284c7",
                "secondary_color": "#10b981",
                "accent_font": "Inter",
                "feature_flags": {
                    "live_video": True,
                    "coding_module": False,
                    "screen_share": True,
                    "record_sessions": False
                }
            }
        )
        db.add(tenant_horizon)
        db.flush()

        # Horizon SuperAdmin
        horizon_admin = User(
            tenant_id=tenant_horizon.id,
            email="dean@horizon.edu",
            password_hash=hash_password("HorizonDean2026!"),
            full_name="Dean Eleanor Sterling",
            role="super_admin",
            is_active=True,
            is_verified=True
        )
        db.add(horizon_admin)

        # Horizon Teacher
        horizon_teacher = User(
            tenant_id=tenant_horizon.id,
            email="dr.miller@horizon.edu",
            password_hash=hash_password("HorizonMiller2026!"),
            full_name="Dr. Marcus Miller",
            role="teacher",
            is_active=True,
            is_verified=True
        )
        db.add(horizon_teacher)
        db.flush()

        # Horizon Student
        horizon_student = User(
            tenant_id=tenant_horizon.id,
            email="sarah.c@horizon.edu",
            password_hash=hash_password("StudentPass2026!"),
            full_name="Sarah Connor",
            role="student",
            is_active=True,
            is_verified=True
        )
        db.add(horizon_student)
        db.flush()

        horizon_prof = StudentProfile(
            user_id=horizon_student.id,
            enrollment_id="HOR-5001",
            department="Engineering Mathematics",
            verification_status="approved",
            verified_by_user_id=horizon_teacher.id,
            verified_at=datetime.now(timezone.utc)
        )
        db.add(horizon_prof)

        # Horizon Exam
        exam_math101 = ExamModel(
            tenant_id=tenant_horizon.id,
            created_by_user_id=horizon_teacher.id,
            title="Discrete Mathematics & Logic Midterm",
            code="MATH101",
            duration_mins=45,
            total_marks=100,
            pass_marks=50,
            status="active",
            description="Boolean logic, truth tables, and predicate calculus.",
            questions_json=[
                {
                    "id": "q1",
                    "question": "What is the truth value of (True AND False)?",
                    "type": "mcq",
                    "points": 50,
                    "options": [
                        {"key": "A", "text": "True"},
                        {"key": "B", "text": "False"}
                    ],
                    "correct": "B"
                },
                {
                    "id": "q2",
                    "question": "Which logical gate outputs True only when both inputs differ?",
                    "type": "mcq",
                    "points": 50,
                    "options": [
                        {"key": "A", "text": "XOR"},
                        {"key": "B", "text": "AND"},
                        {"key": "C", "text": "NOR"}
                    ],
                    "correct": "A"
                }
            ]
        )
        db.add(exam_math101)

        # Initial Audit Log
        audit = AuditLog(
            tenant_id=None,
            actor_user_id=owner.id,
            actor_role="owner",
            actor_email=owner.email,
            action="system.bootstrap",
            resource_type="system",
            resource_id="init",
            details_json={"message": "System bootstrapped with multi-tenant university seed data."}
        )
        db.add(audit)

        db.commit()
        print("[SUCCESS] Enterprise multi-tenant database initialized and seeded successfully!")

    except Exception as e:
        db.rollback()
        print(f"[ERROR] Seeding failed: {e}")
        raise e
    finally:
        if close_session:
            db.close()

if __name__ == "__main__":
    seed_enterprise_data()
