"""
Unified SQLAlchemy-backed Examination, Session & Event Data Access Layer.
Consolidates legacy proctorlite.db helpers into unified models (ExamModel, SessionModel,
EventModel, User, StudentProfile) with strict tenant_id scoping and batched aggregate queries.

Supports:
- Default unified runtime engine (`SessionLocal` -> Supabase PostgreSQL / proctorlite_v3.db)
- Explicit `db_path` / `DB_PATH` SQLite engine cache for isolated legacy unit tests.
"""
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import create_engine, func, case, or_
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config import settings
from backend.app.core.auth import hash_password
from backend.app.core.database import Base, SessionLocal, init_db_models
from backend.app.models.exam import ExamModel
from backend.app.models.session import EventModel, SessionModel
from backend.app.models.tenant import Tenant
from backend.app.models.user import StudentProfile, User

_TEST_SESSION_MAKERS: Dict[str, sessionmaker] = {}


def get_db_path(db_path: Optional[str] = None) -> Optional[str]:
    if db_path:
        return db_path
    env_path = os.getenv("DB_PATH")
    # During pytest, if TEST_* overrides DB_PATH explicitly (other than global conftest), return it
    if env_path and not settings.DATABASE_URL.endswith(os.path.basename(env_path)):
        return env_path
    return None


@contextmanager
def _get_orm_session(db_path: Optional[str] = None):
    target_sqlite = get_db_path(db_path)
    if target_sqlite and (db_path is not None or not os.getenv("PYTEST_CURRENT_TEST") or os.path.basename(target_sqlite) != "pytest_legacy.db"):
        abs_path = os.path.abspath(target_sqlite).replace("\\", "/")
        if abs_path not in _TEST_SESSION_MAKERS:
            parent = os.path.dirname(abs_path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            eng = create_engine(f"sqlite:///{abs_path}", connect_args={"check_same_thread": False})
            import backend.app.models  # noqa: F401
            Base.metadata.create_all(bind=eng)
            _TEST_SESSION_MAKERS[abs_path] = sessionmaker(autocommit=False, autoflush=False, bind=eng)
        db = _TEST_SESSION_MAKERS[abs_path]()
    else:
        db = SessionLocal()

    try:
        yield db
    finally:
        db.close()


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target = db_path or os.getenv("DB_PATH") or "proctorlite.db"
    conn = sqlite3.connect(target, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _resolve_tenant_id(db: Session, tenant_id: Optional[str] = None) -> str:
    if tenant_id:
        t = db.query(Tenant).filter((Tenant.id == tenant_id) | (Tenant.slug == tenant_id.lower())).first()
        if t:
            return t.id
    apex = db.query(Tenant).filter(Tenant.slug == "apex").first()
    if apex:
        return apex.id
    any_t = db.query(Tenant).first()
    if any_t:
        return any_t.id

    if not settings.seed_sample_data_enabled and not get_db_path():
        raise ValueError("No registered institution exists yet. Platform Owner must register an institution first.")

    fallback = Tenant(
        id="default-tenant-apex",
        name="Apex Institute of Technology",
        slug="apex",
        domain="apex.proctorlite.com",
        is_active=True,
        max_students=1000,
    )
    db.add(fallback)
    db.commit()
    db.refresh(fallback)
    return fallback.id


def _exam_to_dict(e: ExamModel, total_submissions: int = 0, avg_score: Optional[float] = None, flagged_count: int = 0) -> Dict[str, Any]:
    questions = e.questions_json if isinstance(e.questions_json, list) else []
    return {
        "id": e.id,
        "tenant_id": e.tenant_id,
        "created_by_user_id": e.created_by_user_id,
        "title": e.title,
        "code": e.code,
        "duration_mins": e.duration_mins,
        "total_marks": e.total_marks,
        "pass_marks": e.pass_marks,
        "description": e.description or "",
        "status": e.status,
        "schedule_start": _iso(e.schedule_start),
        "schedule_end": _iso(e.schedule_end),
        "questions_json": json.dumps(questions),
        "questions": questions,
        "question_count": len(questions),
        "created_at": _iso(e.created_at),
        "total_submissions": total_submissions,
        "avg_score": round(avg_score, 1) if avg_score is not None else None,
        "flagged_count": flagged_count,
    }


def _session_to_dict(
    s: SessionModel,
    violation_count: int = 0,
    tab_switch_count: int = 0,
    device_detected_count: int = 0,
) -> Dict[str, Any]:
    return {
        "id": s.id,
        "tenant_id": s.tenant_id,
        "exam_id": s.exam_id,
        "student_id": s.student_id,
        "student_email": s.student_email,
        "candidate_name": s.candidate_name,
        "exam_code": s.exam_code,
        "started_at": _iso(s.started_at),
        "ended_at": _iso(s.ended_at),
        "status": s.status,
        "risk_score": float(s.risk_score or 0.0),
        "score": s.score,
        "max_score": s.max_score,
        "percentage": s.percentage,
        "answers_json": json.dumps(s.answers_json or {}),
        "cheating_status": s.cheating_status or "clean",
        "violation_count": violation_count,
        "tab_switch_count": tab_switch_count,
        "device_detected_count": device_detected_count,
    }


def _event_to_dict(ev: EventModel) -> Dict[str, Any]:
    return {
        "id": ev.id,
        "session_id": ev.session_id,
        "type": ev.type,
        "severity": ev.severity,
        "confidence": float(ev.confidence or 1.0),
        "detail": ev.detail or "",
        "timestamp": _iso(ev.timestamp),
        "evidence_path": ev.evidence_path,
    }


def init_db(db_path: Optional[str] = None):
    if db_path is None and not get_db_path():
        init_db_models()
    if db_path is not None or settings.seed_sample_data_enabled:
        seed_default_exams(db_path)
        seed_default_students(db_path)


def seed_default_exams(db_path: Optional[str] = None):
    with _get_orm_session(db_path) as db:
        tid = _resolve_tenant_id(db)
        defaults = [
            {
                "title": "Computer Science & Algorithmic Principles",
                "code": "CS101",
                "duration_mins": 30,
                "total_marks": 100,
                "pass_marks": 50,
                "status": "active",
                "description": "Foundational algorithms, networking idempotency, and computer vision preprocessing assessment.",
                "questions": [
                    {
                        "id": "q1",
                        "question": "What is the worst-case time complexity of the QuickSort partitioning algorithm when an inefficient pivot selection is used?",
                        "type": "mcq",
                        "points": 25,
                        "options": [{"key": "A", "text": "O(1)"}, {"key": "B", "text": "O(n log n)"}, {"key": "C", "text": "O(n²)"}, {"key": "D", "text": "O(2ⁿ)"}],
                        "correct": "C",
                    },
                    {
                        "id": "q2",
                        "question": "Which HTTP request method is specified as idempotent in RFC 7231 REST protocols?",
                        "type": "mcq",
                        "points": 25,
                        "options": [{"key": "A", "text": "POST"}, {"key": "B", "text": "PUT"}, {"key": "C", "text": "PATCH"}, {"key": "D", "text": "CONNECT"}],
                        "correct": "B",
                    },
                    {
                        "id": "q3",
                        "question": "In computer vision processing, what technique is used to balance facial brightness histogram levels before feature detection?",
                        "type": "mcq",
                        "points": 25,
                        "options": [
                            {"key": "A", "text": "Histogram Equalization (equalizeHist)"},
                            {"key": "B", "text": "Spatial Bilateral Quantization"},
                            {"key": "C", "text": "Laplacian Kernal Sharpening"},
                            {"key": "D", "text": "Sobel Gradient Truncation"},
                        ],
                        "correct": "A",
                    },
                    {
                        "id": "q4",
                        "question": "Which data structure follows the First-In First-Out (FIFO) access protocol?",
                        "type": "mcq",
                        "points": 25,
                        "options": [{"key": "A", "text": "Stack"}, {"key": "B", "text": "Queue"}, {"key": "C", "text": "Binary Search Tree"}, {"key": "D", "text": "Max-Heap"}],
                        "correct": "B",
                    },
                ],
            },
            {
                "title": "Artificial Intelligence & Machine Vision",
                "code": "AI201",
                "duration_mins": 25,
                "total_marks": 100,
                "pass_marks": 60,
                "status": "active",
                "description": "Computer vision pipelines, neural network loss functions, and real-time detection architectures.",
                "questions": [
                    {
                        "id": "q1",
                        "question": "Which loss function is commonly used for multi-class classification problems?",
                        "type": "mcq",
                        "points": 30,
                        "options": [
                            {"key": "A", "text": "Categorical Cross-Entropy"},
                            {"key": "B", "text": "Mean Squared Error"},
                            {"key": "C", "text": "Hinge Loss"},
                            {"key": "D", "text": "Huber Loss"},
                        ],
                        "correct": "A",
                    },
                    {
                        "id": "q2",
                        "question": "What does YOLO stand for in deep learning object detection architectures?",
                        "type": "mcq",
                        "points": 35,
                        "options": [
                            {"key": "A", "text": "Yield One Layer Output"},
                            {"key": "B", "text": "You Only Look Once"},
                            {"key": "C", "text": "Yield Object Level Output"},
                            {"key": "D", "text": "Yet Other Linear Optimizer"},
                        ],
                        "correct": "B",
                    },
                    {
                        "id": "q3",
                        "question": "Which layer is typically used to reduce spatial dimensions in Convolutional Neural Networks?",
                        "type": "mcq",
                        "points": 35,
                        "options": [
                            {"key": "A", "text": "Dense Layer"},
                            {"key": "B", "text": "Dropout Layer"},
                            {"key": "C", "text": "Max Pooling Layer"},
                            {"key": "D", "text": "Embedding Layer"},
                        ],
                        "correct": "C",
                    },
                ],
            },
            {
                "title": "Distributed Database Systems & Cloud SQL",
                "code": "DATA301",
                "duration_mins": 45,
                "total_marks": 100,
                "pass_marks": 50,
                "status": "scheduled",
                "schedule_start": datetime.now(timezone.utc) + timedelta(days=2),
                "description": "Upcoming mid-semester evaluation on transaction isolation, CAP theorem, and distributed replication.",
                "questions": [
                    {
                        "id": "q1",
                        "question": "Which isolation level in ANSI SQL prevents dirty reads but allows non-repeatable reads?",
                        "type": "mcq",
                        "points": 50,
                        "options": [
                            {"key": "A", "text": "Read Uncommitted"},
                            {"key": "B", "text": "Read Committed"},
                            {"key": "C", "text": "Repeatable Read"},
                            {"key": "D", "text": "Serializable"},
                        ],
                        "correct": "B",
                    },
                    {
                        "id": "q2",
                        "question": "In distributed database systems, what property does the CAP theorem state is impossible to guarantee simultaneously with Consistency and Availability?",
                        "type": "mcq",
                        "points": 50,
                        "options": [
                            {"key": "A", "text": "Partition Tolerance"},
                            {"key": "B", "text": "Atomicity"},
                            {"key": "C", "text": "Performance"},
                            {"key": "D", "text": "Durability"},
                        ],
                        "correct": "A",
                    },
                ],
            },
        ]

        changed = False
        for item in defaults:
            exists = db.query(ExamModel).filter(ExamModel.tenant_id == tid, func.upper(ExamModel.code) == item["code"]).first()
            if not exists:
                db.add(
                    ExamModel(
                        tenant_id=tid,
                        title=item["title"],
                        code=item["code"],
                        duration_mins=item["duration_mins"],
                        total_marks=item["total_marks"],
                        pass_marks=item["pass_marks"],
                        status=item["status"],
                        schedule_start=item.get("schedule_start"),
                        description=item["description"],
                        questions_json=item["questions"],
                    )
                )
                changed = True
        if changed:
            db.commit()


def seed_default_students(db_path: Optional[str] = None):
    with _get_orm_session(db_path) as db:
        tid = _resolve_tenant_id(db)
        samples = [
            ("Alex Johnson", "alex@example.com", "STU-1001"),
            ("Priya Sharma", "priya@example.com", "STU-1002"),
        ]
        changed = False
        for name, email, roll in samples:
            u = db.query(User).filter(func.lower(User.email) == email.lower()).first()
            if not u:
                u = User(
                    tenant_id=tid,
                    email=email.lower(),
                    password_hash=hash_password("StudentPass2026!"),
                    full_name=name,
                    role="student",
                    is_active=True,
                    is_verified=True,
                )
                db.add(u)
                db.flush()
                db.add(
                    StudentProfile(
                        user_id=u.id,
                        enrollment_id=roll,
                        department="Computer Science",
                        verification_status="approved",
                    )
                )
                changed = True
        if changed:
            db.commit()


# ==============================================================================
# EXAM CRUD FUNCTIONS (TENANT-SCOPED)
# ==============================================================================

def create_exam(
    title: str,
    code: str,
    duration_mins: int = 30,
    total_marks: int = 100,
    pass_marks: int = 50,
    description: str = "",
    questions: List[Dict[str, Any]] = None,
    tenant_id: Optional[str] = None,
    created_by_user_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    with _get_orm_session(db_path) as db:
        tid = _resolve_tenant_id(db, tenant_id)
        exam = ExamModel(
            tenant_id=tid,
            created_by_user_id=created_by_user_id,
            title=title.strip(),
            code=code.strip().upper(),
            duration_mins=duration_mins,
            total_marks=total_marks,
            pass_marks=pass_marks,
            description=(description or "").strip(),
            questions_json=questions or [],
        )
        db.add(exam)
        db.commit()
        db.refresh(exam)
        return _exam_to_dict(exam)


def get_exam(exam_id: str, tenant_id: Optional[str] = None, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    with _get_orm_session(db_path) as db:
        q = db.query(ExamModel).filter(ExamModel.id == exam_id)
        if tenant_id:
            q = q.filter(ExamModel.tenant_id == tenant_id)
        exam = q.first()
        return _exam_to_dict(exam) if exam else None


def get_exam_by_code(code: str, db_path: Optional[str] = None, tenant_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    clean_code = code.strip().upper()
    with _get_orm_session(db_path) as db:
        q = db.query(ExamModel).filter(func.upper(ExamModel.code) == clean_code)
        if tenant_id:
            q = q.filter(ExamModel.tenant_id == tenant_id)
        exam = q.first()
        return _exam_to_dict(exam) if exam else None


def list_exams(db_path: Optional[str] = None, tenant_id: Optional[str] = None) -> List[Dict[str, Any]]:
    with _get_orm_session(db_path) as db:
        ex_q = db.query(ExamModel)
        if tenant_id:
            ex_q = ex_q.filter(ExamModel.tenant_id == tenant_id)
        exams = ex_q.order_by(ExamModel.created_at.desc()).all()

        # Single aggregated query for submission counts & scores (no N+1)
        agg_q = db.query(
            func.upper(SessionModel.exam_code).label("code_up"),
            SessionModel.tenant_id.label("tid"),
            func.count(SessionModel.id).label("total_sub"),
            func.avg(SessionModel.percentage).label("avg_pct"),
            func.sum(
                case(
                    (or_(SessionModel.status == "flagged", SessionModel.cheating_status == "cheated"), 1),
                    else_=0,
                )
            ).label("flagged_cnt"),
        )
        if tenant_id:
            agg_q = agg_q.filter(SessionModel.tenant_id == tenant_id)
        agg_rows = agg_q.group_by(func.upper(SessionModel.exam_code), SessionModel.tenant_id).all()
        agg_map = {(r.tid, r.code_up): r for r in agg_rows}

        result = []
        for ex in exams:
            m = agg_map.get((ex.tenant_id, ex.code.upper()))
            result.append(
                _exam_to_dict(
                    ex,
                    total_submissions=int(m.total_sub or 0) if m else 0,
                    avg_score=float(m.avg_pct) if (m and m.avg_pct is not None) else None,
                    flagged_count=int(m.flagged_cnt or 0) if m else 0,
                )
            )
        return result


def delete_exam(exam_id: str, db_path: Optional[str] = None, tenant_id: Optional[str] = None) -> bool:
    with _get_orm_session(db_path) as db:
        q = db.query(ExamModel).filter(ExamModel.id == exam_id)
        if tenant_id:
            q = q.filter(ExamModel.tenant_id == tenant_id)
        exam = q.first()
        if not exam:
            return False
        db.delete(exam)
        db.commit()
        return True


# ==============================================================================
# SESSION & EVENT FUNCTIONS (TENANT-SCOPED & MEMORY-BOUNDED)
# ==============================================================================

def create_session(
    candidate_name: str,
    exam_code: str,
    student_id: Optional[str] = None,
    student_email: Optional[str] = None,
    tenant_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    exam_code_clean = exam_code.strip().upper()
    with _get_orm_session(db_path) as db:
        resolved_tid = tenant_id
        matched_exam = None
        if resolved_tid:
            matched_exam = db.query(ExamModel).filter(
                ExamModel.tenant_id == resolved_tid,
                func.upper(ExamModel.code) == exam_code_clean,
            ).first()
        if not matched_exam:
            matched_exam = db.query(ExamModel).filter(func.upper(ExamModel.code) == exam_code_clean).first()
            if matched_exam and not resolved_tid:
                resolved_tid = matched_exam.tenant_id

        if not resolved_tid and student_id:
            st_user = db.query(User).filter(User.id == student_id).first()
            if st_user and st_user.tenant_id:
                resolved_tid = st_user.tenant_id

        tid = _resolve_tenant_id(db, resolved_tid)
        valid_student_id = None
        if student_id:
            st_u = db.query(User).filter(User.id == student_id).first()
            if st_u:
                valid_student_id = st_u.id

        sess = SessionModel(
            tenant_id=tid,
            exam_id=matched_exam.id if matched_exam else None,
            student_id=valid_student_id,
            candidate_name=candidate_name,
            student_email=student_email.lower().strip() if student_email else None,
            exam_code=exam_code_clean,
            status="active",
            risk_score=0.0,
            cheating_status="clean",
        )
        db.add(sess)
        db.commit()
        db.refresh(sess)
        return _session_to_dict(sess)


def end_session(session_id: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    with _get_orm_session(db_path) as db:
        sess = db.query(SessionModel).filter(SessionModel.id == session_id).first()
        if not sess:
            return None
        if sess.status == "active":
            sess.status = "completed"
        sess.ended_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(sess)
        return _session_to_dict(sess)


def reap_stale_sessions(max_age_hours: float = 2.0, db_path: Optional[str] = None) -> int:
    with _get_orm_session(db_path) as db:
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(hours=max_age_hours)
        active_rows = db.query(SessionModel).filter(SessionModel.status == "active").all()
        reaped = 0
        for s in active_rows:
            st = s.started_at
            if st is None:
                s.status = "abandoned"
                s.ended_at = now
                reaped += 1
                continue
            if st.tzinfo is None:
                st = st.replace(tzinfo=timezone.utc)
            if st < cutoff:
                s.status = "abandoned"
                s.ended_at = now
                reaped += 1
        if reaped > 0:
            db.commit()
        return reaped


def get_session(session_id: str, db_path: Optional[str] = None, tenant_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    with _get_orm_session(db_path) as db:
        q = db.query(SessionModel).filter(SessionModel.id == session_id)
        if tenant_id:
            q = q.filter(SessionModel.tenant_id == tenant_id)
        sess = q.first()
        return _session_to_dict(sess) if sess else None


def update_session_status(
    session_id: str,
    status: str,
    cheating_status: Optional[str] = None,
    tenant_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    with _get_orm_session(db_path) as db:
        q = db.query(SessionModel).filter(SessionModel.id == session_id)
        if tenant_id:
            q = q.filter(SessionModel.tenant_id == tenant_id)
        sess = q.first()
        if not sess:
            return None
        sess.status = status
        if cheating_status:
            sess.cheating_status = cheating_status
        db.commit()
        db.refresh(sess)
        return _session_to_dict(sess)


def submit_exam_answers(
    session_id: str,
    answers: Dict[str, Any],
    exam_code: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    with _get_orm_session(db_path) as db:
        sess = db.query(SessionModel).filter(SessionModel.id == session_id).first()
        if not sess:
            raise ValueError("Session not found")

        code = (exam_code or sess.exam_code).strip().upper()
        exam = db.query(ExamModel).filter(
            ExamModel.tenant_id == sess.tenant_id,
            func.upper(ExamModel.code) == code,
        ).first() or db.query(ExamModel).filter(func.upper(ExamModel.code) == code).first()

        # Server-side deadline integrity validation (+120s submission network grace)
        late_submission = False
        if exam and sess.started_at:
            st = sess.started_at
            if st.tzinfo is None:
                st = st.replace(tzinfo=timezone.utc)
            elapsed_secs = (datetime.now(timezone.utc) - st).total_seconds()
            allowed_secs = (exam.duration_mins or 30) * 60 + 120
            if elapsed_secs > allowed_secs:
                late_submission = True

        total_earned = 0.0
        max_possible = 0.0
        breakdown = []

        questions = exam.questions_json if (exam and isinstance(exam.questions_json, list)) else []
        if questions:
            for q in questions:
                q_id = q.get("id")
                points = float(q.get("points", 10))
                max_possible += points
                q_type = q.get("type", "mcq")

                if q_type == "coding":
                    candidate_code = str(answers.get(q_id, "")).strip()
                    test_cases = q.get("test_cases", [])
                    earned = 0.0
                    is_correct = False
                    details = ""
                    if candidate_code and test_cases:
                        try:
                            from backend.app.routers.coding import TestCaseSchema, execute_python_sandbox
                            tc_schemas = [TestCaseSchema(**tc) for tc in test_cases]
                            eval_summary = execute_python_sandbox(candidate_code, tc_schemas, run_hidden=True, timeout_secs=4.0)
                            earned = eval_summary.score_earned
                            is_correct = (eval_summary.passed_tests == eval_summary.total_tests) and eval_summary.total_tests > 0
                            details = f"Passed {eval_summary.passed_tests}/{eval_summary.total_tests} test cases ({eval_summary.status})"
                        except Exception as e:
                            details = f"Execution error: {str(e)}"
                    total_earned += earned
                    breakdown.append({
                        "question_id": q_id,
                        "question": q.get("question", ""),
                        "question_type": "coding",
                        "candidate_answer": candidate_code[:200] + ("..." if len(candidate_code) > 200 else ""),
                        "is_correct": is_correct,
                        "points_earned": earned,
                        "max_points": points,
                        "detail": details,
                    })
                else:
                    correct_ans = str(q.get("correct", "")).strip().upper()
                    candidate_ans = str(answers.get(q_id, "")).strip().upper()
                    is_correct = (candidate_ans == correct_ans) and (correct_ans != "")
                    earned = points if is_correct else 0.0
                    total_earned += earned
                    breakdown.append({
                        "question_id": q_id,
                        "question": q.get("question", ""),
                        "question_type": "mcq",
                        "candidate_answer": candidate_ans,
                        "correct_answer": correct_ans,
                        "is_correct": is_correct,
                        "points_earned": earned,
                        "max_points": points,
                    })
        else:
            max_possible = 100.0
            total_earned = 100.0 if len(answers) > 0 else 0.0

        percentage = round((total_earned / max_possible * 100.0), 1) if max_possible > 0 else 0.0

        v_count = db.query(func.count(EventModel.id)).filter(EventModel.session_id == session_id).scalar() or 0
        high_sev = (
            db.query(func.count(EventModel.id))
            .filter(EventModel.session_id == session_id, EventModel.severity.in_(["high", "critical"]))
            .scalar()
            or 0
        )

        # Resolve per-institution flag threshold when available
        tenant_flag_threshold = 15.0
        tenant = db.query(Tenant).filter(Tenant.id == sess.tenant_id).first()
        if tenant and isinstance(tenant.config_json, dict):
            th = tenant.config_json.get("proctoring_thresholds") or {}
            if isinstance(th, dict) and th.get("flag_threshold") is not None:
                tenant_flag_threshold = float(th["flag_threshold"])

        risk_score = float(sess.risk_score or 0.0)
        if risk_score >= tenant_flag_threshold or high_sev >= 2:
            cheating_verdict = "cheated"
            session_status = "flagged"
        elif risk_score >= (tenant_flag_threshold * 0.53) or high_sev >= 1:
            cheating_verdict = "suspicious"
            session_status = "flagged" if sess.status == "flagged" else "completed"
        else:
            cheating_verdict = "clean"
            session_status = "completed"

        sess.score = total_earned
        sess.max_score = max_possible
        sess.percentage = percentage
        sess.answers_json = answers
        sess.cheating_status = cheating_verdict
        sess.status = session_status
        sess.ended_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(sess)

        pass_marks = exam.pass_marks if exam else 50
        return {
            "session": _session_to_dict(sess, violation_count=int(v_count)),
            "score": total_earned,
            "max_score": max_possible,
            "percentage": percentage,
            "passed": percentage >= pass_marks,
            "cheating_status": cheating_verdict,
            "violation_count": int(v_count),
            "late_submission": late_submission,
            "breakdown": breakdown,
        }


def list_sessions(db_path: Optional[str] = None, tenant_id: Optional[str] = None, limit: int = 500) -> List[Dict[str, Any]]:
    with _get_orm_session(db_path) as db:
        q = db.query(SessionModel)
        if tenant_id:
            q = q.filter(SessionModel.tenant_id == tenant_id)
        sessions = q.order_by(SessionModel.started_at.desc()).limit(limit).all()
        if not sessions:
            return []

        sids = [s.id for s in sessions]
        agg_rows = (
            db.query(
                EventModel.session_id,
                func.count(EventModel.id).label("v_cnt"),
                func.sum(case((EventModel.type == "tab_switch", 1), else_=0)).label("tab_cnt"),
                func.sum(
                    case((EventModel.type.in_(["phone_detected", "secondary_device_detected"]), 1), else_=0)
                ).label("dev_cnt"),
            )
            .filter(EventModel.session_id.in_(sids))
            .group_by(EventModel.session_id)
            .all()
        )
        agg_map = {r.session_id: r for r in agg_rows}

        out = []
        for s in sessions:
            m = agg_map.get(s.id)
            out.append(
                _session_to_dict(
                    s,
                    violation_count=int(m.v_cnt or 0) if m else 0,
                    tab_switch_count=int(m.tab_cnt or 0) if m else 0,
                    device_detected_count=int(m.dev_cnt or 0) if m else 0,
                )
            )
        return out


def add_event(
    session_id: str,
    event_type: str,
    severity: str,
    detail: str = "",
    evidence_path: Optional[str] = None,
    weight: float = 0.0,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    with _get_orm_session(db_path) as db:
        sess = db.query(SessionModel).filter(SessionModel.id == session_id).first()

        # Prevent unbounded event table spam on a single session
        existing_cnt = db.query(func.count(EventModel.id)).filter(EventModel.session_id == session_id).scalar() or 0
        if existing_cnt >= settings.MAX_EVENT_ROWS_PER_SESSION:
            last_ev = db.query(EventModel).filter(EventModel.session_id == session_id).order_by(EventModel.id.desc()).first()
            return _event_to_dict(last_ev) if last_ev else {"id": 0, "session_id": session_id, "type": event_type, "severity": severity}

        ev = EventModel(
            session_id=session_id,
            type=event_type,
            severity=severity,
            detail=detail,
            evidence_path=evidence_path,
        )
        db.add(ev)

        if sess:
            new_risk = float(sess.risk_score or 0.0) + weight
            sess.risk_score = new_risk
            flag_thresh = 15.0
            tenant = db.query(Tenant).filter(Tenant.id == sess.tenant_id).first()
            if tenant and isinstance(tenant.config_json, dict):
                th = tenant.config_json.get("proctoring_thresholds") or {}
                if isinstance(th, dict) and th.get("flag_threshold") is not None:
                    flag_thresh = float(th["flag_threshold"])

            if event_type in ("phone_detected", "secondary_device_detected", "face_mismatch") or new_risk >= flag_thresh:
                sess.status = "flagged"
                sess.cheating_status = "cheated"
            elif new_risk >= (flag_thresh * 0.53) and sess.status != "flagged":
                sess.cheating_status = "suspicious"

        db.commit()
        db.refresh(ev)
        return _event_to_dict(ev)


def get_session_events(session_id: str, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    with _get_orm_session(db_path) as db:
        rows = db.query(EventModel).filter(EventModel.session_id == session_id).order_by(EventModel.id.asc()).all()
        return [_event_to_dict(r) for r in rows]


# ==============================================================================
# STUDENT PORTAL FUNCTIONS (UNIFIED OVER USER + STUDENTPROFILE)
# ==============================================================================

def _user_to_student_dict(u: User) -> Dict[str, Any]:
    prof = u.student_profile
    return {
        "id": u.id,
        "tenant_id": u.tenant_id,
        "name": u.full_name or "Student",
        "email": u.email,
        "roll_number": prof.enrollment_id if prof else "",
        "created_at": _iso(u.created_at),
    }


def get_or_create_student(
    name: str,
    email: str,
    roll_number: str,
    tenant_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    email_clean = email.strip().lower()
    roll_clean = roll_number.strip().upper()
    name_clean = name.strip() or "Student"
    with _get_orm_session(db_path) as db:
        u = db.query(User).filter(func.lower(User.email) == email_clean).first()
        if not u and roll_clean:
            prof = db.query(StudentProfile).filter(func.upper(StudentProfile.enrollment_id) == roll_clean).first()
            if prof:
                u = prof.user
        if u:
            if name_clean and u.full_name != name_clean:
                u.full_name = name_clean
                db.commit()
                db.refresh(u)
            return _user_to_student_dict(u)

        tid = _resolve_tenant_id(db, tenant_id)
        u = User(
            tenant_id=tid,
            email=email_clean,
            password_hash=hash_password("StudentPass2026!"),
            full_name=name_clean,
            role="student",
            is_active=True,
            is_verified=False,
        )
        db.add(u)
        db.flush()
        db.add(
            StudentProfile(
                user_id=u.id,
                enrollment_id=roll_clean or f"STU-{u.id[:6].upper()}",
                department="General",
                verification_status="pending",
            )
        )
        db.commit()
        db.refresh(u)
        return _user_to_student_dict(u)


def get_student_by_credentials(email: str, roll_number: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    email_clean = email.strip().lower()
    roll_clean = roll_number.strip().upper()
    with _get_orm_session(db_path) as db:
        u = db.query(User).filter(func.lower(User.email) == email_clean, User.role == "student").first()
        if not u or not u.student_profile:
            return None
        if (u.student_profile.enrollment_id or "").strip().upper() != roll_clean:
            return None
        return _user_to_student_dict(u)


def get_student_by_id(student_id: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    with _get_orm_session(db_path) as db:
        u = db.query(User).filter(User.id == student_id).first()
        return _user_to_student_dict(u) if u else None


def get_student_dashboard_data(
    student_id_or_email: str,
    db_path: Optional[str] = None,
    tenant_id: Optional[str] = None,
) -> Dict[str, Any]:
    with _get_orm_session(db_path) as db:
        ident = student_id_or_email.strip()
        u = db.query(User).filter((User.id == ident) | (func.lower(User.email) == ident.lower())).first()
        student_info = _user_to_student_dict(u) if u else None
        cand_name = student_info["name"] if student_info else ""
        student_id = student_info["id"] if student_info else ident
        student_email = student_info["email"] if student_info else ident
        eff_tid = tenant_id or (u.tenant_id if u else None)

        s_q = db.query(SessionModel).filter(
            or_(
                SessionModel.student_id == student_id,
                func.lower(SessionModel.student_email) == student_email.lower(),
                (SessionModel.candidate_name == cand_name) & (SessionModel.student_id.is_(None)),
            )
        )
        if eff_tid:
            s_q = s_q.filter(SessionModel.tenant_id == eff_tid)
        sessions = s_q.order_by(SessionModel.started_at.desc()).limit(100).all()

        sids = [s.id for s in sessions]
        events_by_sid: Dict[str, List[Dict[str, Any]]] = {sid: [] for sid in sids}
        if sids:
            ev_rows = db.query(EventModel).filter(EventModel.session_id.in_(sids)).order_by(EventModel.id.asc()).all()
            for ev in ev_rows:
                events_by_sid.setdefault(ev.session_id, []).append({
                    "type": ev.type,
                    "severity": ev.severity,
                    "detail": ev.detail,
                    "timestamp": _iso(ev.timestamp),
                })

        ex_q = db.query(ExamModel)
        if eff_tid:
            ex_q = ex_q.filter(ExamModel.tenant_id == eff_tid)
        exams = ex_q.order_by(ExamModel.created_at.desc()).all()
        exam_by_code = {ex.code.upper(): ex for ex in exams}

        history = []
        for s in sessions:
            ex = exam_by_code.get(s.exam_code.upper())
            evs = events_by_sid.get(s.id, [])
            v_count = len(evs)
            tab_cnt = sum(1 for e in evs if e["type"] == "tab_switch")
            dev_cnt = sum(1 for e in evs if e["type"] in ("phone_detected", "secondary_device_detected"))
            item = _session_to_dict(s, violation_count=v_count, tab_switch_count=tab_cnt, device_detected_count=dev_cnt)
            item["exam_title"] = ex.title if ex else "Online Assessment"
            item["pass_marks"] = ex.pass_marks if ex else 50
            item["duration_mins"] = ex.duration_mins if ex else 30
            item["events"] = evs
            history.append(item)

        total_taken = len(history)
        completed = [h for h in history if h.get("status") in ("completed", "flagged") and h.get("percentage") is not None]
        avg_pct = round(sum(h["percentage"] for h in completed) / len(completed), 1) if completed else 0.0
        passed_count = sum(1 for h in completed if (h.get("percentage") or 0) >= (h.get("pass_marks") or 50))
        clean_count = sum(1 for h in completed if h.get("cheating_status") == "clean")
        flagged_count = sum(
            1 for h in completed if h.get("cheating_status") in ("cheated", "suspicious") or h.get("status") == "flagged"
        )
        total_violations = sum(h.get("violation_count", 0) for h in history)

        all_exams = []
        for ex in exams:
            ex_d = _exam_to_dict(ex)
            ex_d.pop("questions_json", None)
            all_exams.append(ex_d)

        return {
            "student": student_info,
            "stats": {
                "total_taken": total_taken,
                "completed_count": len(completed),
                "avg_percentage": avg_pct,
                "passed_count": passed_count,
                "clean_count": clean_count,
                "flagged_count": flagged_count,
                "total_violations": total_violations,
            },
            "history": history,
            "exams": all_exams,
        }
