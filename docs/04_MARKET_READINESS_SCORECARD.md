# ProctorLite — Market-Scale Readiness Scorecard & Baseline Assessment

**Timestamp:** `2026-12-12T22:15:29+05:30` (December 12, 2026, 10:15 PM IST)  
**Baseline Commit:** `f5e98aa` (local `main` branch, 45/45 `pytest` tests passing locally)  
**Assessor Persona:** Senior Full-Stack Architect  
**Benchmark Comparison:** Commercial proctoring SaaS platforms (Mercer Mettl, Honorlock, Proctorio, Examity)

---

## Executive Summary

| Benchmark Context | Score | Status |
| :--- | :---: | :--- |
| **Overall Market-Scale Production Readiness** | **4.2 / 10** | Prototype / Capstone stage — **not yet safe or scalable for public global / enterprise deployment** |
| **Local Demo / Portfolio Showcase Readiness** | **7.5 / 10** | Strong UI polish and smooth end-to-end single-machine demo flow |
| **Post-Roadmap Target (Phases 1–5 Complete)** | **8.0–8.5 / 10** | Ready for $0 global testing and institutional SaaS adoption |

---

## Category Scorecard

| # | Category | Current Score | Target Score | Primary Drag / Blocker |
| :---: | :--- | :---: | :---: | :--- |
| 1 | **UI / UX & Core Workflow** | **7.5 / 10** | 9.0 / 10 | Broken `owner.html` token mismatch; white-label branding stored in `localStorage` only |
| 2 | **Testing & Maintainability** | **6.0 / 10** | 8.5 / 10 | Legacy/duplicate files (`admin_main.py`, `db.py` vs `models/`), stale doc references |
| 3 | **AI & Proctoring Engine** | **4.5 / 10** | 8.0 / 10 | MediaPipe/pose/gaze/`SessionScorer` disconnected from live WebSocket; server-side CV bottleneck |
| 4 | **Database & Multi-Tenancy** | **4.0 / 10** | 9.0 / 10 | Split-brain SQLite (`proctorlite.db` vs `proctorlite_v3.db`); exams/sessions lack `tenant_id` |
| 5 | **Cloud Scalability & DevOps** | **3.0 / 10** | 8.5 / 10 | Process-RAM state (tokens, frames, WebSockets); local disk `./evidence/`; no Redis/R2 |
| 6 | **Security & Exam Integrity** | **2.0 / 10** | 9.0 / 10 | `adm_` prefix owner bypass; client-side `Admin1310` bypass; `subprocess` coding runner |

---

## Detailed Findings & Justification

### 1. UI / UX & Core Workflow — **7.5 / 10**
**Strengths Observed:**
- Clean dark/light theme system powered by CSS variables (`frontend/style.css`, `frontend/theme.js`).
- Complete user flows across onboarding (`frontend/index.html`), active exam with Question Navigator palette and 7-strike tab warning modal (`frontend/exam.html`, `frontend/app.js`), student history dashboard (`frontend/student_dashboard.html`), admin live monitoring + biometric ID review queue (`frontend/admin.html`, `frontend/admin.js`), and HTML/PDF report exports (`backend/app/report.py`).

**Issues Lowering Score:**
- `frontend/owner.html` (line 581) defaults `ownerToken` to `'OwnerSecret2026!'` while `backend/app/config.py` (line 70) expects `'OwnerMaster2026!'`, causing `401` on `/api/v1/tenants` and silent fallback to hardcoded fake demo data (`Global University of Technology`).
- `applyWhiteLabelBranding()` in `frontend/theme.js` (lines 34–55) reads only `localStorage.getItem('proctor_tenant_branding')` rather than fetching `/api/v1/tenants/public/{slug}`, so custom university branding never reaches remote candidates.

---

### 2. Testing & Maintainability — **6.0 / 10**
**Strengths Observed:**
- 45 automated `pytest` tests (`tests/`) verify password hashing (`argon2`), JWT lifecycle, RBAC/tenant isolation, onboarding verification, coding AST security, `SessionScorer` state transitions, evidence processing, and session APIs.

**Issues Lowering Score:**
- Architectural duplication across `backend/app/main.py` vs. legacy `backend/app/admin_main.py`, and `backend/app/db.py` vs. `backend/app/models/`.
- Outdated documentation references (e.g., audio visualizer items in `ui-ux-enhancement.md` despite audio feature decommissioning; legacy 8000/8001 ports in `README.md`).

---

### 3. AI & Proctoring Engine — **4.5 / 10**
**Strengths Observed:**
- `backend/app/detectors/face.py` (MediaPipe 478-landmark `FaceDetector`), `pose.py` (Euler angles), `gaze.py` (horizontal iris ratio), and `backend/app/scoring.py` (`SessionScorer` with calibration + majority-vote smoothing + cooldowns) are implemented and unit-tested.

**Issues Lowering Score:**
- `/ws/exam/{session_id}` in `backend/app/main.py` (line 804) **does not invoke** `FaceDetector`, `pose.py`, `gaze.py`, or `SessionScorer`. Live monitoring relies solely on OpenCV Haar Cascades + grayscale/HSV histogram comparisons (`HaarFaceAnalyzer` in `backend/app/evidence.py`) and optional YOLOv8n (`yolov8n.pt`, excluded from slim/Vercel deploys).
- Histogram-based face verification is fragile under lighting/clothing changes compared to deep facial embeddings.
- Browser-only exam timer (`timerSeconds` in `frontend/app.js`) is not enforced server-side against `started_at + duration_mins`, and there is no OS/browser lockdown beyond JS visibility/fullscreen listeners.

---

### 4. Database & Multi-Tenancy — **4.0 / 10**
**Strengths Observed:**
- Well-structured SQLAlchemy models (`Tenant`, `User`, `StudentProfile`, `AcademicClass`, `ExamModel`, `SessionModel`, `EventModel`, `AuditLog`) and `enforce_tenant_isolation()` in `backend/app/core/tenants.py`.

**Issues Lowering Score:**
- Live exams, submissions, sessions, and events still read/write raw `sqlite3` in `backend/app/db.py` (`proctorlite.db`), leaving `exams_v3` and `sessions_v3` unused at runtime.
- `exams` and `sessions` tables in `db.py` lack `tenant_id` foreign keys, meaning institutions are not isolated for exams/sessions, and configuring PostgreSQL via `DATABASE_URL` leaves core exam routes on local SQLite.

---

### 5. Cloud Scalability & DevOps — **3.0 / 10**
**Strengths Observed:**
- `Dockerfile`, `docker-compose.yml` (API, Postgres, Redis, MinIO stubs), and `/api/v1/health` (`backend/app/routers/health.py`) provide a container baseline.

**Issues Lowering Score:**
- `ACTIVE_ADMIN_TOKENS`, `ACTIVE_STUDENT_TOKENS`, `latest_live_frames`, `active_candidate_sockets`, `admin_ws_manager`, `VerificationConnectionManager`, and `violation_throttler` are stored in local Python RAM — scaling beyond 1 worker/container or running serverless breaks live monitoring and sessions.
- Evidence snapshots write to local filesystem (`./evidence/`), which resets on container rebuilds and cannot be shared across nodes (MinIO/R2/S3 isn't wired into `evidence.py`).
- Server-side CV processing on raw WebSocket video frames will saturate CPU and bandwidth on free/low-cost instances under concurrent load.

---

### 6. Security & Exam Integrity — **2.0 / 10** *(Blocking)*
**Critical Issues Observed:**
1. **Owner Auth Bypass (`backend/app/core/auth.py` line 99):** Any Bearer token starting with `"adm_"` is authenticated as **Platform Owner** without verifying membership in `ACTIVE_ADMIN_TOKENS`.
2. **Hardcoded Credentials (`auth.py`, `main.py`, `config.py`):** Static passwords (`Admin1310`, `adminsecret`, `bETU@1310`, `newsecretpassword123`) and fallback `SECRET_KEY` are embedded in source code.
3. **Client-Side Admin Privilege Exposure (`frontend/index.html`, `frontend/admin.js`):** `index.html` ships a `"Developer Bypass: Instant Auto-Approve"` button sending `Bearer Admin1310` from the student browser; `admin.js` defaults and falls back to `'Admin1310'`.
4. **Unsafe Untrusted Code Execution (`backend/app/routers/coding.py`):** Candidate Python executes via `subprocess` inside the API container guarded only by AST inspection.
5. **Weak Student Auth (`backend/app/main.py`):** `/api/student/dashboard` accepts `email` and `roll_number` in query parameters without enforcing verified session tokens/passwords.

---

## Re-Evaluation Checklist (To Compare After Implementation)
- [ ] Phase 1 Complete: Security score re-assessed (target >= 8.5/10)
- [ ] Phase 2 Complete: Unified PostgreSQL + `tenant_id` isolation verified
- [ ] Phase 3 Complete: Redis Pub/Sub/Tokens + S3/R2 storage + Pyodide/isolated coding sandbox
- [ ] Phase 4 Complete: Client-side MediaPipe CV / `SessionScorer` wired + white-label dynamic branding
- [ ] Phase 5 Complete: Docker Compose + local Kubernetes (`k8s/`) verified + $0 global deploy live
