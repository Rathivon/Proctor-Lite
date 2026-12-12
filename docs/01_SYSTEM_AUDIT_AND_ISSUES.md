# ProctorLite — Complete Workspace Audit & Issue Register (Plain-English Guide)

**Prepared:** December 12, 2026  
**Scope:** Full read-only audit of `proctorlite/` (no code modified yet)

---

## 1. What ProctorLite Currently Is (In Simple Words)

Think of ProctorLite right now as **two cars welded together**:

1. **Car #1 — The Working Prototype Engine (`v2`):**
   - Uses a single local database file (`proctorlite.db` via raw SQL in `backend/app/db.py`).
   - Handles **Exams, Questions, Student Login, Live Exam Sessions, Tab-Switch Strikes (7 max), Evidence Photos, and HTML/PDF Reports**.
   - Runs **OpenCV Haar Cascades** (face presence/count + histogram match) and **YOLOv8n** (`yolov8n.pt`, phone detection) in `backend/app/evidence.py`.

2. **Car #2 — The Half-Wired Enterprise Upgrade (`v3`):**
   - Uses a second database file (`proctorlite_v3.db` via SQLAlchemy in `backend/app/core/database.py` and `backend/app/models/`).
   - Adds **Multi-Tenancy (multiple schools/universities)**, **White-Label Branding (`owner.html`)**, **Student ID + Face Verification Queue (`verification.py`)**, **Audit Logs**, and the **Python Coding Sandbox (`coding.py`)**.

Because Car #1 and Car #2 were built across phases without merging their engines completely, several critical mismatches exist.

---

## 2. Exact Workspace Map

| Folder / File | What It Does | Current Health |
| :--- | :--- | :--- |
| `frontend/index.html` | Student onboarding, camera check, ID upload, waiting room | Working, but has a hardcoded `"Developer Bypass"` button sending `Bearer Admin1310` |
| `frontend/exam.html` + `app.js` | Exam screen, 7-strike tab detector, webcam feed, coding runner, submission | Working locally; timer (`30:00`) is browser-only, not enforced by server |
| `frontend/student_dashboard.html` + `.js` | Student past exams, scores, violation list, report download | Working, but dashboard query endpoint allows lookup with just email + roll number |
| `frontend/admin.html` + `admin.js` | Live monitoring grid, verification queue, exam builder, reports | Working locally, but defaults auth token to hardcoded `'Admin1310'` |
| `frontend/owner.html` | Multi-school management & live branding customizer | **Broken auth:** defaults token to `'OwnerSecret2026!'` while backend expects `'OwnerMaster2026!'` -> falls back to fake demo tenant |
| `backend/app/main.py` | Main FastAPI app + WebSockets + static file host | Works on single process (`localhost:5000`), stores tokens/WebSockets/live frames in RAM |
| `backend/app/admin_main.py` | Old second server (`port 8001`) | Legacy duplicate of admin endpoints; disconnected from `main.py` RAM |
| `backend/app/db.py` | Raw SQLite (`proctorlite.db`) for exams/sessions/events | Completely ignores `DATABASE_URL` (PostgreSQL) |
| `backend/app/core/` + `models/` | SQLAlchemy (`proctorlite_v3.db`) for tenants/users/verification/audit | `exams_v3` & `sessions_v3` tables exist but are NOT used by live exams! |
| `backend/app/detectors/` + `scoring.py` | MediaPipe FaceLandmarker (`face.py`), head pose (`pose.py`), iris gaze (`gaze.py`), `SessionScorer` (`scoring.py`) | **Disconnected:** Only tested in unit tests (`test_scoring.py`) & `scratch/`; NOT wired into `/ws/exam/{session_id}` |
| `backend/app/routers/coding.py` | Runs Python code questions via `subprocess` + AST filter | Works for demos, **unsafe** against malicious code on a shared public server |
| `tests/` | 45 pytest unit & integration tests | All 45 currently pass locally |

---

## 3. Issues Found vs. Intended Design

### Critical Security Issues (Must Fix Before Public Showcase)
1. **Authentication Bypass (`backend/app/core/auth.py`):**
   - Any request with `Authorization: Bearer adm_anything` is accepted as **Platform Owner** without verifying if that token was actually issued!
   - Static fallback passwords (`Admin1310`, `adminsecret`, `bETU@1310`, `newsecretpassword123`) are hardcoded in `auth.py`, `main.py`, and `admin_main.py`.
   - `SECRET_KEY` has a hardcoded default in `config.py`.
2. **Client-Side Bypass (`frontend/index.html`):**
   - The `"Developer Bypass: Instant Auto-Approve"` button calls `/api/v1/verification/.../review` directly from the student's browser using `Bearer Admin1310`. Anyone inspecting browser DevTools can auto-approve themselves and obtain admin credentials!
3. **Broken Owner Auth (`frontend/owner.html`):**
   - `owner.html` sends `'OwnerSecret2026!'`, gets `401 Unauthorized`, and silently renders fake data (`Global University of Technology`).
4. **Weak Student Auth (`backend/app/main.py`):**
   - `/api/student/login` logs in or creates any student using only email + roll number (no password, magic link, or OTP), and `/api/student/dashboard` accepts `email` + `roll_number` in the URL query string.

### Architectural & Functional Gaps
5. **Split Databases (`proctorlite.db` vs `proctorlite_v3.db`):**
   - Multi-tenant isolation (`tenant_id`) does **not** isolate exams, sessions, or reports because `db.py` doesn't have `tenant_id` columns on `exams` or `sessions`.
   - Switching `DATABASE_URL` to PostgreSQL leaves half the app stuck on local SQLite.
6. **In-Memory State Breaks Scaling:**
   - `ACTIVE_ADMIN_TOKENS`, `ACTIVE_STUDENT_TOKENS`, `latest_live_frames`, `active_candidate_sockets`, `admin_ws_manager`, `VerificationConnectionManager`, and `violation_throttler` live in Python memory. More than 1 server worker or serverless instance breaks live monitoring and logins.
7. **Local Disk Evidence Storage:**
   - Saving `.jpg` images to `./evidence/` fails across containers/serverless instances unless backed by S3/MinIO/Cloudflare R2.
8. **AI Detectors Disconnected + Heavy Server Cost:**
   - `MediaPipe` (`face.py`), `pose.py`, `gaze.py`, and `SessionScorer` (`scoring.py`) aren't connected to the live WebSocket handler in `main.py`.
   - Running YOLO + OpenCV on server CPUs for every webcam frame doesn't scale for free; moving face/gaze checks to the browser cuts server CPU/bandwidth drastically.
9. **Server-Side Coding Sandbox Risk:**
   - Running untrusted candidate Python via `subprocess` in `coding.py` inside the API container can be abused on a public URL.
10. **Exam Timer & Anti-Tampering Gaps:**
    - The 30-minute timer (`app.js`) runs purely in browser JS; server does not reject late submissions past `started_at + duration_mins`.
    - Audio proctoring was intentionally decommissioned per project decision, so `ui-ux-enhancement.md` / `owner.html` audio toggles should be cleaned up to match.
