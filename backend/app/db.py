import sqlite3
import uuid
import os
import json
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

def get_db_path(db_path: Optional[str] = None) -> str:
    if db_path:
        return db_path
    env_path = os.getenv("DB_PATH")
    if env_path:
        return env_path
    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV"):
        vercel_dir = "/tmp/proctorlite_data"
        os.makedirs(vercel_dir, exist_ok=True)
        return os.path.join(vercel_dir, "proctorlite.db")
    return "proctorlite.db"

def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_path = get_db_path(db_path)
    parent = os.path.dirname(target_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(target_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def init_db(db_path: Optional[str] = None):
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            candidate_name TEXT NOT NULL,
            exam_code TEXT NOT NULL,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            risk_score REAL NOT NULL DEFAULT 0.0,
            score REAL,
            max_score REAL,
            percentage REAL,
            answers_json TEXT,
            cheating_status TEXT DEFAULT 'clean'
        );
        """)
        
        # Ensure new columns exist if table was created in older schema
        cursor.execute("PRAGMA table_info(sessions)")
        columns = [row["name"] for row in cursor.fetchall()]
        if "score" not in columns:
            cursor.execute("ALTER TABLE sessions ADD COLUMN score REAL")
        if "max_score" not in columns:
            cursor.execute("ALTER TABLE sessions ADD COLUMN max_score REAL")
        if "percentage" not in columns:
            cursor.execute("ALTER TABLE sessions ADD COLUMN percentage REAL")
        if "answers_json" not in columns:
            cursor.execute("ALTER TABLE sessions ADD COLUMN answers_json TEXT")
        if "cheating_status" not in columns:
            cursor.execute("ALTER TABLE sessions ADD COLUMN cheating_status TEXT DEFAULT 'clean'")
        if "student_id" not in columns:
            cursor.execute("ALTER TABLE sessions ADD COLUMN student_id TEXT")
        if "student_email" not in columns:
            cursor.execute("ALTER TABLE sessions ADD COLUMN student_email TEXT")

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            type TEXT NOT NULL,
            severity TEXT NOT NULL,
            detail TEXT,
            timestamp TEXT NOT NULL,
            evidence_path TEXT,
            FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
        );
        """)

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS exams (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            code TEXT UNIQUE NOT NULL,
            duration_mins INTEGER NOT NULL DEFAULT 30,
            total_marks INTEGER NOT NULL DEFAULT 100,
            pass_marks INTEGER NOT NULL DEFAULT 50,
            description TEXT,
            questions_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """)

        cursor.execute("PRAGMA table_info(exams)")
        exam_cols = [row["name"] for row in cursor.fetchall()]
        if "schedule_start" not in exam_cols:
            cursor.execute("ALTER TABLE exams ADD COLUMN schedule_start TEXT")
        if "schedule_end" not in exam_cols:
            cursor.execute("ALTER TABLE exams ADD COLUMN schedule_end TEXT")
        if "status" not in exam_cols:
            cursor.execute("ALTER TABLE exams ADD COLUMN status TEXT DEFAULT 'active'")

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            roll_number TEXT UNIQUE NOT NULL,
            created_at TEXT NOT NULL
        );
        """)
        conn.commit()

    # Seed default exams & students
    seed_default_exams(db_path)
    seed_default_students(db_path)

def seed_default_exams(db_path: Optional[str] = None):
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        now_iso = datetime.now(timezone.utc).isoformat()

        default_questions_cs101 = [
            {
                "id": "q1",
                "question": "What is the worst-case time complexity of the QuickSort partitioning algorithm when an inefficient pivot selection is used?",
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
                "question": "In computer vision processing, what technique is used to balance facial brightness histogram levels before feature detection?",
                "type": "mcq",
                "points": 25,
                "options": [
                    {"key": "A", "text": "Histogram Equalization (equalizeHist)"},
                    {"key": "B", "text": "Spatial Bilateral Quantization"},
                    {"key": "C", "text": "Laplacian Kernal Sharpening"},
                    {"key": "D", "text": "Sobel Gradient Truncation"}
                ],
                "correct": "A"
            },
            {
                "id": "q4",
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
            }
        ]

        default_questions_ai201 = [
            {
                "id": "q1",
                "question": "Which loss function is commonly used for multi-class classification problems?",
                "type": "mcq",
                "points": 30,
                "options": [
                    {"key": "A", "text": "Categorical Cross-Entropy"},
                    {"key": "B", "text": "Mean Squared Error"},
                    {"key": "C", "text": "Hinge Loss"},
                    {"key": "D", "text": "Huber Loss"}
                ],
                "correct": "A"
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
                    {"key": "D", "text": "Yet Other Linear Optimizer"}
                ],
                "correct": "B"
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
                    {"key": "D", "text": "Embedding Layer"}
                ],
                "correct": "C"
            }
        ]

        cursor.execute(
            """
            INSERT OR IGNORE INTO exams (id, title, code, duration_mins, total_marks, pass_marks, description, questions_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                "Computer Science & Algorithmic Principles",
                "CS101",
                30,
                100,
                50,
                "Foundational algorithms, networking idempotency, and computer vision preprocessing assessment.",
                json.dumps(default_questions_cs101),
                now_iso
            )
        )
        cursor.execute(
            """
            INSERT OR IGNORE INTO exams (id, title, code, duration_mins, total_marks, pass_marks, description, questions_json, created_at, schedule_start, schedule_end, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                "Artificial Intelligence & Machine Vision",
                "AI201",
                25,
                100,
                60,
                "Computer vision pipelines, neural network loss functions, and real-time detection architectures.",
                json.dumps(default_questions_ai201),
                now_iso,
                None,
                None,
                "active"
            )
        )

        # Seed an upcoming scheduled exam: DATA301
        default_questions_data301 = [
            {
                "id": "q1",
                "question": "Which isolation level in ANSI SQL prevents dirty reads but allows non-repeatable reads?",
                "type": "mcq",
                "points": 50,
                "options": [
                    {"key": "A", "text": "Read Uncommitted"},
                    {"key": "B", "text": "Read Committed"},
                    {"key": "C", "text": "Repeatable Read"},
                    {"key": "D", "text": "Serializable"}
                ],
                "correct": "B"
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
                    {"key": "D", "text": "Durability"}
                ],
                "correct": "A"
            }
        ]
        cursor.execute(
            """
            INSERT OR IGNORE INTO exams (id, title, code, duration_mins, total_marks, pass_marks, description, questions_json, created_at, schedule_start, schedule_end, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                "Distributed Database Systems & Cloud SQL",
                "DATA301",
                45,
                100,
                50,
                "Upcoming mid-semester evaluation on transaction isolation, CAP theorem, and distributed replication.",
                json.dumps(default_questions_data301),
                now_iso,
                "2026-10-25T14:00:00Z",
                "2026-10-25T17:00:00Z",
                "scheduled"
            )
        )

        # Seed Coding Exam: PY201
        default_questions_py201 = [
            {
                "id": "q1",
                "question": "Write a Python function `is_palindrome(s: str) -> bool` that returns True if the string is a palindrome (ignoring case and non-alphanumeric characters), and False otherwise.",
                "type": "coding",
                "points": 50,
                "language": "python",
                "starter_code": "def is_palindrome(s: str) -> bool:\n    # Write your solution here\n    pass\n",
                "test_cases": [
                    {"input": "is_palindrome('A man, a plan, a canal: Panama')", "expected": "True", "hidden": False, "points": 15},
                    {"input": "is_palindrome('race a car')", "expected": "False", "hidden": False, "points": 15},
                    {"input": "is_palindrome('')", "expected": "True", "hidden": True, "points": 10},
                    {"input": "is_palindrome('No lemon, no melon')", "expected": "True", "hidden": True, "points": 10}
                ]
            },
            {
                "id": "q2",
                "question": "Write a Python function `sum_multiples(n: int) -> int` that returns the sum of all natural numbers below n that are multiples of 3 or 5.",
                "type": "coding",
                "points": 50,
                "language": "python",
                "starter_code": "def sum_multiples(n: int) -> int:\n    # Write your solution here\n    pass\n",
                "test_cases": [
                    {"input": "sum_multiples(10)", "expected": "23", "hidden": False, "points": 15},
                    {"input": "sum_multiples(100)", "expected": "2318", "hidden": False, "points": 15},
                    {"input": "sum_multiples(1000)", "expected": "233168", "hidden": True, "points": 10},
                    {"input": "sum_multiples(0)", "expected": "0", "hidden": True, "points": 10}
                ]
            }
        ]
        cursor.execute(
            """
            INSERT OR IGNORE INTO exams (id, title, code, duration_mins, total_marks, pass_marks, description, questions_json, created_at, schedule_start, schedule_end, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                "Python & Algorithmic Problem Solving",
                "PY201",
                45,
                100,
                50,
                "Hands-on coding assessment evaluating string manipulation, algorithmic complexity, and number theory.",
                json.dumps(default_questions_py201),
                now_iso,
                now_iso,
                None,
                "active"
            )
        )
        conn.commit()

def seed_default_students(db_path: Optional[str] = None):
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        now_iso = datetime.now(timezone.utc).isoformat()
        
        # Ensure demo students exist
        demo_students = [
            ("s-alex-1001", "Alex Johnson", "alex@example.com", "STU-1001", now_iso),
            ("s-priya-1002", "Priya Sharma", "priya@example.com", "STU-1002", now_iso),
            ("s-john-1003", "John Doe", "john@example.com", "STU-1003", now_iso)
        ]
        for sid, name, email, roll, cat in demo_students:
            cursor.execute(
                "INSERT OR IGNORE INTO students (id, name, email, roll_number, created_at) VALUES (?, ?, ?, ?, ?)",
                (sid, name, email, roll, cat)
            )
        conn.commit()

        # Only seed demo history sessions on main production database, not test databases
        active_db = get_db_path(db_path)
        if os.path.basename(active_db).lower() != "proctorlite.db" or "tmp" in active_db.lower():
            return

        # Seed sample completed session for Alex Johnson if none exists
        cursor.execute("SELECT COUNT(*) as count FROM sessions WHERE student_email = 'alex@example.com'")
        if cursor.fetchone()["count"] == 0:
            alex_session_id = "demo-alex-session-1"
            cursor.execute("""
                INSERT OR IGNORE INTO sessions (
                    id, candidate_name, exam_code, started_at, ended_at, status,
                    risk_score, score, max_score, percentage, cheating_status,
                    student_id, student_email, answers_json
                ) VALUES (
                    ?, 'Alex Johnson', 'CS101', '2026-10-15T10:00:00Z', '2026-10-15T10:28:00Z', 'completed',
                    3.0, 75.0, 100.0, 75.0, 'clean',
                    's-alex-1001', 'alex@example.com', '{"q1":"C","q2":"B","q3":"A","q4":"A"}'
                )
            """, (alex_session_id,))

            cursor.execute("""
                INSERT OR IGNORE INTO events (session_id, type, severity, detail, timestamp)
                VALUES (?, 'tab_switch', 'medium', 'Brief window focus switch', '2026-10-15T10:14:22Z')
            """, (alex_session_id,))
            cursor.execute("""
                INSERT OR IGNORE INTO events (session_id, type, severity, detail, timestamp)
                VALUES (?, 'head_turn', 'low', 'Gaze momentarily averted from camera', '2026-10-15T10:19:10Z')
            """, (alex_session_id,))

        # Seed sample flagged session for Priya Sharma if none exists
        cursor.execute("SELECT COUNT(*) as count FROM sessions WHERE student_email = 'priya@example.com'")
        if cursor.fetchone()["count"] == 0:
            priya_session_id = "demo-priya-session-1"
            cursor.execute("""
                INSERT OR IGNORE INTO sessions (
                    id, candidate_name, exam_code, started_at, ended_at, status,
                    risk_score, score, max_score, percentage, cheating_status,
                    student_id, student_email, answers_json
                ) VALUES (
                    ?, 'Priya Sharma', 'AI201', '2026-10-16T14:00:00Z', '2026-10-16T14:35:00Z', 'flagged',
                    16.0, 35.0, 100.0, 35.0, 'cheated',
                    's-priya-1002', 'priya@example.com', '{"q1":"A","q2":"A","q3":"B"}'
                )
            """, (priya_session_id,))

            cursor.execute("""
                INSERT OR IGNORE INTO events (session_id, type, severity, detail, timestamp)
                VALUES (?, 'phone_detected', 'critical', 'Cell phone detected near screen', '2026-10-16T14:12:05Z')
            """, (priya_session_id,))
            cursor.execute("""
                INSERT OR IGNORE INTO events (session_id, type, severity, detail, timestamp)
                VALUES (?, 'tab_switch', 'high', 'Secondary browser window opened during exam', '2026-10-16T14:18:40Z')
            """, (priya_session_id,))
        conn.commit()

# EXAM CRUD FUNCTIONS

def create_exam(
    title: str,
    code: str,
    duration_mins: int = 30,
    total_marks: int = 100,
    pass_marks: int = 50,
    description: str = "",
    questions: Optional[List[Dict[str, Any]]] = None,
    db_path: Optional[str] = None
) -> Dict[str, Any]:
    exam_id = str(uuid.uuid4())
    code_clean = code.strip().upper()
    created_at = datetime.now(timezone.utc).isoformat()
    q_json = json.dumps(questions or [])
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO exams (id, title, code, duration_mins, total_marks, pass_marks, description, questions_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (exam_id, title.strip(), code_clean, duration_mins, total_marks, pass_marks, description.strip(), q_json, created_at)
        )
        conn.commit()
    return get_exam(exam_id, db_path)

def get_exam(exam_id: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM exams WHERE id = ?", (exam_id,))
        row = cursor.fetchone()
        if not row:
            return None
        res = dict(row)
        try:
            res["questions"] = json.loads(res.get("questions_json", "[]"))
        except Exception:
            res["questions"] = []
        return res

def get_exam_by_code(code: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    clean_code = code.strip().upper()
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM exams WHERE UPPER(code) = ?", (clean_code,))
        row = cursor.fetchone()
        if not row:
            return None
        res = dict(row)
        try:
            res["questions"] = json.loads(res.get("questions_json", "[]"))
        except Exception:
            res["questions"] = []
        return res

def list_exams(db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT e.*,
                   (SELECT COUNT(*) FROM sessions s WHERE UPPER(s.exam_code) = UPPER(e.code)) as total_submissions,
                   (SELECT AVG(s.percentage) FROM sessions s WHERE UPPER(s.exam_code) = UPPER(e.code) AND s.percentage IS NOT NULL) as avg_score,
                   (SELECT COUNT(*) FROM sessions s WHERE UPPER(s.exam_code) = UPPER(e.code) AND (s.status = 'flagged' OR s.cheating_status = 'cheated')) as flagged_count
            FROM exams e
            ORDER BY e.created_at DESC
        """)
        rows = cursor.fetchall()
        result = []
        for r in rows:
            item = dict(r)
            try:
                item["questions"] = json.loads(item.get("questions_json", "[]"))
                item["question_count"] = len(item["questions"])
            except Exception:
                item["questions"] = []
                item["question_count"] = 0
            item["avg_score"] = round(item["avg_score"], 1) if item["avg_score"] is not None else None
            result.append(item)
        return result

def delete_exam(exam_id: str, db_path: Optional[str] = None) -> bool:
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM exams WHERE id = ?", (exam_id,))
        deleted = cursor.rowcount > 0
        conn.commit()
        return deleted

# SESSION CRUD FUNCTIONS

def create_session(
    candidate_name: str,
    exam_code: str,
    student_id: Optional[str] = None,
    student_email: Optional[str] = None,
    db_path: Optional[str] = None
) -> Dict[str, Any]:
    session_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc).isoformat()
    exam_code_clean = exam_code.strip().upper()
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO sessions (id, candidate_name, exam_code, started_at, status, risk_score, cheating_status, student_id, student_email)
            VALUES (?, ?, ?, ?, 'active', 0.0, 'clean', ?, ?)
            """,
            (session_id, candidate_name, exam_code_clean, started_at, student_id, student_email)
        )
        conn.commit()
    return get_session(session_id, db_path)

def end_session(session_id: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    ended_at = datetime.now(timezone.utc).isoformat()
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT status, risk_score, cheating_status FROM sessions WHERE id = ?", (session_id,))
        row = cursor.fetchone()
        if not row:
            return None
        new_status = "completed" if row["status"] == "active" else row["status"]
        cursor.execute(
            "UPDATE sessions SET ended_at = ?, status = ? WHERE id = ?",
            (ended_at, new_status, session_id)
        )
        conn.commit()
    return get_session(session_id, db_path)

def reap_stale_sessions(max_age_hours: float = 2.0, db_path: Optional[str] = None) -> int:
    """
    Auto-closes stale abandoned sessions (started > max_age_hours ago)
    so they do not spin indefinitely on the admin live monitoring dashboard.
    """
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, started_at FROM sessions WHERE status = 'active'")
        rows = cursor.fetchall()
        now = datetime.now(timezone.utc)
        reaped_count = 0
        for r in rows:
            sid = r["id"]
            started_raw = r["started_at"]
            try:
                started_dt = datetime.fromisoformat(started_raw.replace("Z", "+00:00"))
                if (now - started_dt).total_seconds() > (max_age_hours * 3600):
                    cursor.execute(
                        "UPDATE sessions SET status = 'abandoned', ended_at = ? WHERE id = ?",
                        (now.isoformat(), sid)
                    )
                    reaped_count += 1
            except Exception:
                cursor.execute(
                    "UPDATE sessions SET status = 'abandoned', ended_at = ? WHERE id = ?",
                    (now.isoformat(), sid)
                )
                reaped_count += 1
        if reaped_count > 0:
            conn.commit()
        return reaped_count

def get_session(session_id: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM sessions WHERE id = ?", (session_id,))
        row = cursor.fetchone()
        if not row:
            return None
        return dict(row)

def update_session_status(session_id: str, status: str, cheating_status: Optional[str] = None, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        if cheating_status:
            cursor.execute("UPDATE sessions SET status = ?, cheating_status = ? WHERE id = ?", (status, cheating_status, session_id))
        else:
            cursor.execute("UPDATE sessions SET status = ? WHERE id = ?", (status, session_id))
        conn.commit()
    return get_session(session_id, db_path)

def submit_exam_answers(session_id: str, answers: Dict[str, Any], exam_code: Optional[str] = None, db_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Grades candidate's submitted answers against the exam questions.
    Computes score, percentage, and updates session with score + cheating status.
    """
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM sessions WHERE id = ?", (session_id,))
        s_row = cursor.fetchone()
        if not s_row:
            raise ValueError("Session not found")

        code = exam_code or s_row["exam_code"]
        exam = get_exam_by_code(code, db_path)
        
        total_earned = 0.0
        max_possible = 0.0
        breakdown = []

        if exam and exam.get("questions"):
            questions = exam["questions"]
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
                            from backend.app.routers.coding import execute_python_sandbox, TestCaseSchema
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
                        "detail": details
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
                        "max_points": points
                    })
        else:
            # Fallback default: 100 points
            max_possible = 100.0
            total_earned = 100.0 if len(answers) > 0 else 0.0

        percentage = round((total_earned / max_possible * 100.0), 1) if max_possible > 0 else 0.0
        
        # Determine cheating verdict based on session violations
        cursor.execute("SELECT COUNT(*) as v_count FROM events WHERE session_id = ?", (session_id,))
        v_count = cursor.fetchone()["v_count"]

        cursor.execute("SELECT COUNT(*) as high_sev FROM events WHERE session_id = ? AND severity IN ('high', 'critical')", (session_id,))
        high_sev = cursor.fetchone()["high_sev"]

        risk_score = s_row["risk_score"]
        current_status = s_row["status"]

        # Cheating rules:
        # If risk_score >= 15.0 OR high severity violations >= 2 OR phone/secondary device detected:
        if risk_score >= 15.0 or high_sev >= 2:
            cheating_verdict = "cheated"
            session_status = "flagged"
        elif risk_score >= 8.0 or high_sev >= 1:
            cheating_verdict = "suspicious"
            session_status = "flagged" if current_status == "flagged" else "completed"
        else:
            cheating_verdict = "clean"
            session_status = "completed"

        ended_at = datetime.now(timezone.utc).isoformat()
        cursor.execute("""
            UPDATE sessions
            SET score = ?, max_score = ?, percentage = ?, answers_json = ?, cheating_status = ?, status = ?, ended_at = ?
            WHERE id = ?
        """, (total_earned, max_possible, percentage, json.dumps(answers), cheating_verdict, session_status, ended_at, session_id))
        conn.commit()

        updated_session = get_session(session_id, db_path)
        return {
            "session": updated_session,
            "score": total_earned,
            "max_score": max_possible,
            "percentage": percentage,
            "passed": percentage >= (exam.get("pass_marks", 50) if exam else 50),
            "cheating_status": cheating_verdict,
            "violation_count": v_count,
            "breakdown": breakdown
        }

def list_sessions(db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT s.*, 
                   (SELECT COUNT(*) FROM events e WHERE e.session_id = s.id) as violation_count,
                   (SELECT COUNT(*) FROM events e WHERE e.session_id = s.id AND e.type = 'tab_switch') as tab_switch_count,
                   (SELECT COUNT(*) FROM events e WHERE e.session_id = s.id AND e.type IN ('phone_detected', 'secondary_device_detected')) as device_detected_count
            FROM sessions s
            ORDER BY s.started_at DESC
        """)
        rows = cursor.fetchall()
        return [dict(r) for r in rows]

def add_event(
    session_id: str,
    event_type: str,
    severity: str,
    detail: str = "",
    evidence_path: Optional[str] = None,
    weight: float = 0.0,
    db_path: Optional[str] = None
) -> Dict[str, Any]:
    timestamp = datetime.now(timezone.utc).isoformat()
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO events (session_id, type, severity, detail, timestamp, evidence_path) VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, event_type, severity, detail, timestamp, evidence_path)
        )
        
        # Update session risk score & status
        cursor.execute("SELECT risk_score, status, cheating_status FROM sessions WHERE id = ?", (session_id,))
        s_row = cursor.fetchone()
        if s_row:
            new_risk = s_row["risk_score"] + weight
            status = s_row["status"]
            cheating_status = s_row["cheating_status"] or "clean"

            # Critical events instantly flag candidate
            if event_type in ("phone_detected", "secondary_device_detected", "face_mismatch") or new_risk >= 15.0:
                status = "flagged"
                cheating_status = "cheated"
            elif new_risk >= 8.0 and status != "flagged":
                cheating_status = "suspicious"

            cursor.execute("UPDATE sessions SET risk_score = ?, status = ?, cheating_status = ? WHERE id = ?", (new_risk, status, cheating_status, session_id))
        
        event_id = cursor.lastrowid
        conn.commit()
        
        cursor.execute("SELECT * FROM events WHERE id = ?", (event_id,))
        event_row = cursor.fetchone()
        return dict(event_row)

def get_session_events(session_id: str, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM events WHERE session_id = ? ORDER BY id ASC", (session_id,))
        rows = cursor.fetchall()
        return [dict(r) for r in rows]

# STUDENT PORTAL FUNCTIONS

def get_or_create_student(name: str, email: str, roll_number: str, db_path: Optional[str] = None) -> Dict[str, Any]:
    email_clean = email.strip().lower()
    roll_clean = roll_number.strip().upper()
    name_clean = name.strip() or "Student"
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM students WHERE LOWER(email) = ? OR UPPER(roll_number) = ?", (email_clean, roll_clean))
        existing = cursor.fetchone()
        if existing:
            # Update name if provided and wasn't set
            if name_clean and existing["name"] != name_clean:
                cursor.execute("UPDATE students SET name = ? WHERE id = ?", (name_clean, existing["id"]))
                conn.commit()
                cursor.execute("SELECT * FROM students WHERE id = ?", (existing["id"],))
                return dict(cursor.fetchone())
            return dict(existing)

        new_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc).isoformat()
        cursor.execute(
            "INSERT INTO students (id, name, email, roll_number, created_at) VALUES (?, ?, ?, ?, ?)",
            (new_id, name_clean, email_clean, roll_clean, created_at)
        )
        conn.commit()
        cursor.execute("SELECT * FROM students WHERE id = ?", (new_id,))
        return dict(cursor.fetchone())

def get_student_by_credentials(email: str, roll_number: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    email_clean = email.strip().lower()
    roll_clean = roll_number.strip().upper()
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM students WHERE LOWER(email) = ? AND UPPER(roll_number) = ?",
            (email_clean, roll_clean)
        )
        row = cursor.fetchone()
        if row:
            return dict(row)
        return None

def get_student_by_id(student_id: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM students WHERE id = ?", (student_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

def get_student_dashboard_data(student_id_or_email: str, db_path: Optional[str] = None) -> Dict[str, Any]:
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        # Find student record
        cursor.execute(
            "SELECT * FROM students WHERE id = ? OR LOWER(email) = ?",
            (student_id_or_email, student_id_or_email.lower())
        )
        s_row = cursor.fetchone()
        student_info = dict(s_row) if s_row else None
        
        cand_name = student_info["name"] if student_info else ""
        student_id = student_info["id"] if student_info else student_id_or_email
        student_email = student_info["email"] if student_info else student_id_or_email

        # Find historical sessions
        cursor.execute("""
            SELECT s.*, e.title as exam_title, e.pass_marks, e.duration_mins,
                   (SELECT COUNT(*) FROM events ev WHERE ev.session_id = s.id) as violation_count,
                   (SELECT COUNT(*) FROM events ev WHERE ev.session_id = s.id AND ev.type = 'tab_switch') as tab_switch_count,
                   (SELECT COUNT(*) FROM events ev WHERE ev.session_id = s.id AND ev.type IN ('phone_detected', 'secondary_device_detected')) as device_detected_count
            FROM sessions s
            LEFT JOIN exams e ON UPPER(s.exam_code) = UPPER(e.code)
            WHERE s.student_id = ? OR LOWER(s.student_email) = ? OR (s.candidate_name = ? AND s.student_id IS NULL)
            ORDER BY s.started_at DESC
        """, (student_id, student_email.lower(), cand_name))
        session_rows = cursor.fetchall()
        history = []
        for sr in session_rows:
            item = dict(sr)
            # Fetch events for this session
            cursor.execute("SELECT type, severity, detail, timestamp FROM events WHERE session_id = ? ORDER BY id ASC", (item["id"],))
            item["events"] = [dict(ev) for ev in cursor.fetchall()]
            history.append(item)

        # Statistics computation
        total_taken = len(history)
        completed = [h for h in history if h.get("status") in ("completed", "flagged") and h.get("percentage") is not None]
        avg_pct = round(sum(h["percentage"] for h in completed) / len(completed), 1) if completed else 0.0
        passed_count = sum(1 for h in completed if (h.get("percentage") or 0) >= (h.get("pass_marks") or 50))
        clean_count = sum(1 for h in completed if h.get("cheating_status") == "clean")
        flagged_count = sum(1 for h in completed if h.get("cheating_status") in ("cheated", "suspicious") or h.get("status") == "flagged")
        total_violations = sum(h.get("violation_count", 0) for h in history)

        # Retrieve all exams available/scheduled
        cursor.execute("SELECT * FROM exams ORDER BY created_at DESC")
        exams_raw = cursor.fetchall()
        all_exams = []
        for er in exams_raw:
            ex = dict(er)
            try:
                ex["questions"] = json.loads(ex.get("questions_json", "[]"))
                ex["question_count"] = len(ex["questions"])
            except Exception:
                ex["questions"] = []
                ex["question_count"] = 0
            ex.pop("questions_json", None)
            all_exams.append(ex)

        return {
            "student": student_info,
            "stats": {
                "total_taken": total_taken,
                "completed_count": len(completed),
                "avg_percentage": avg_pct,
                "passed_count": passed_count,
                "clean_count": clean_count,
                "flagged_count": flagged_count,
                "total_violations": total_violations
            },
            "history": history,
            "exams": all_exams
        }
