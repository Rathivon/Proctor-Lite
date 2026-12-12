# ProctorLite — Account Setup Checklist & Feature Impact Analysis

**Created:** `2026-12-13T00:31:27+05:30`  
**Strict Rule:** **Zero visual/UI design changes** — all layouts, CSS tokens (`frontend/style.css`), dark/light theme, cards, modals, and workflows remain visually identical. Every existing feature must pass end-to-end verification.

---

## Part A: Account & Infrastructure Readiness Checklist

Confirm each item below before deployment (keep all secret keys strictly in `.env` or cloud dashboards — **never** commit `.env` or paste secrets in code/chat):

| # | Service / Tool | Status | What Must Be Configured & Verified | Env Variables Saved Privately |
| :-: | :--- | :---: | :--- | :--- |
| 1 | **GitHub** (`Rathivon/Proctor-Lite`) | ✅ Connected | Repo initialized (`main` tracking `origin/main`). Push updated commits when ready. | — |
| 2 | **Docker Desktop (Windows + WSL 2)** | ✅ Ready (`v4.102.0`) | Installed & running on WSL 2. *(Leave Kubernetes disabled until Phase 6 lab to save RAM.)* | — |
| 3 | **Upstash Redis** (`exciting-pipefish-229748`) | ✅ Ready | Free database active. TLS `rediss://...` URL (TCP tab) saved privately. | `REDIS_URL=rediss://...` |
| 4 | **Cloudflare R2** (`proctorlite-evidence`) | ✅ Ready | Private bucket created (`Public Access: Disabled`) + Account API Token (`Object Read & Write`) saved privately. | `STORAGE_BACKEND=s3`<br>`S3_ENDPOINT`<br>`S3_ACCESS_KEY_ID`<br>`S3_SECRET_ACCESS_KEY`<br>`S3_BUCKET_NAME` |
| 5 | **Supabase PostgreSQL** (`proctorlite`) | ✅ Ready | Free project created; Session Pooler (`aws-1-ap-northeast-2.pooler.supabase.com:5432`) URI ready. *(Rotate DB password before final prod launch.)* | `DATABASE_URL=postgresql://...?sslmode=require` |
| 6 | **Vercel** | ✅ Connected | Connected to GitHub (`Proctor-Lite`). Will deploy `frontend-react/` (React + Vite) pointing to Render backend URL. | `VITE_API_URL` |
| 7 | **Render** (`My Workspace`) | ✅ Ready | Workspace created & GitHub authorized. Will deploy unified FastAPI `Dockerfile` as 1 Free Web Service (`750 hrs/mo`). | `ENVIRONMENT=production`<br>`SECRET_KEY`<br>`OWNER_EMAIL`<br>`OWNER_PASSWORD` |

---

## Part B: Every Feature Affected After the Planned Updates

> **Design Guarantee:** We keep your exact existing UI styling (`style.css`), dark/light mode (`theme.js`), layouts, modals, and 7-strike tab-switch policy intact. Changes target **wiring, security, persistence, and scalability** underneath.

### 1. Student Onboarding & Biometric Verification (`index.html`, `/api/v1/verification/*`)
- **Affected By:** Auth hardening + Cloudflare R2 storage + Redis WebSocket Pub/Sub + Student Auth update.
- **What Changes Under the Hood:**
  - `"Developer Bypass: Instant Auto-Approve"` button & hardcoded `Bearer Admin1310` are **removed in production** (`ENVIRONMENT=production`).
  - Student login moves to verified credentials/JWT (or optional teacher-enabled exam access code).
  - Face photo & ID card `.jpg` upload to **Cloudflare R2 / MinIO** instead of local `./evidence/students/`.
  - Live waiting-room WebSocket decision (`/api/v1/verification/ws/{student_id}`) routes through **Redis Pub/Sub** so approvals work across multiple backend containers.
- **Risk & Protection:** Presigned or proxied R2 URLs could break `<img>` tags if CORS or `/evidence/` fallback isn't preserved. We keep `/evidence/...` working seamlessly via proxy or signed URLs and test photo display end-to-end.

### 2. Live Exam Room & Question Navigator (`exam.html`, `app.js`)
- **Affected By:** DB unification (`db.py` $\rightarrow$ SQLAlchemy/Postgres) + server-side timer check + CORS/API base URL split (Vercel frontend $\leftrightarrow$ backend host).
- **What Changes Under the Hood:**
  - `GET /api/exams/{code}`, `POST /api/login`, and `POST /api/session/{id}/submit` read/write **PostgreSQL (`exams_v3`, `sessions_v3`)** instead of raw SQLite `proctorlite.db`.
  - Server checks `started_at + duration_mins` on submission to reject/flag tampered browser timers.
  - All fetch/WebSocket calls use a centralized `API_BASE_URL` / `WS_BASE_URL` helper instead of hardcoded relative `location.host` (mandatory once frontend is on Vercel and backend is on another domain!).
- **Unchanged Behavior:** **7-strike tab-switch warning & termination**, fullscreen enforcement, 8s startup / 4s screen-share grace periods, Question Navigator palette (Answered / For Review / Remaining), and Confirmation Modal remain identical.

### 3. Live AI Proctoring Telemetry (`evidence.py`, `detectors/*`, `scoring.py`, `/ws/exam/{session_id}`)
- **Affected By:** Browser-side MediaPipe CV offload + Redis cooldown/frame storage.
- **What Changes Under the Hood:**
  - Face presence, multi-face, head-turn (`pose`), and off-screen gaze (`gaze`) run inside the **candidate's browser (MediaPipe JS/WASM)** and send structured violation events + snapshots over `/ws/exam/{session_id}` (or REST fallback) to `SessionScorer`.
  - `violation_throttler` (8–10s cooldowns) and `latest_live_frames` move from Python RAM to **Redis** so live frames & alerts survive restarts and multi-worker setups.
- **Risk & Protection:** Browser CPU load on low-end laptops or webcam permissions conflict. We throttle client inference (~1–2 FPS) and reuse the existing single webcam stream without prompting twice.

### 4. Coding Questions Module (`coding.py`, `app.js`)
- **Affected By:** Moving Python execution from backend `subprocess` to **in-browser Pyodide (WebAssembly)**.
- **What Changes Under the Hood:**
  - `Run Code` executes candidate Python safely inside the student's browser tab via Pyodide Web Worker (with timeout enforcement for infinite loops), submitting only code + test results to the backend for grading/audit.
- **Risk & Protection:** Initial Pyodide WASM download (~10 MB, cached by browser) needs a clean loading indicator in the existing coding card; we keep `coding.py` AST/test schema validation intact so grading results stay trustworthy.

### 5. Student Dashboard & Past Reports (`student_dashboard.html`, `student_dashboard.js`, `report.py`)
- **Affected By:** Student JWT enforcement + PostgreSQL unification + R2 evidence retrieval.
- **What Changes Under the Hood:**
  - `GET /api/student/dashboard` requires a valid student JWT (`Authorization: Bearer ...`) instead of unauthenticated `email` & `roll_number` query params.
  - `report.py` reads evidence images from R2/S3 (or local storage in dev) when embedding thumbnails into HTML/PDF reports.
- **Risk & Protection:** Verify both HTML and ReportLab PDF downloads still render violation tables and evidence thumbnails cleanly.

### 6. Admin Control Center (`admin.html`, `admin.js`)
- **Affected By:** Auth hardening + DB unification + Redis Pub/Sub + retiring `admin_main.py`.
- **Affected Views in Admin:**
  - **Dashboard & Stats (`/api/stats`, `/api/sessions`)**: Reads unified PostgreSQL `sessions_v3` filtered strictly by the admin's `tenant_id`.
  - **Live Monitoring (`/ws/admin`, `/api/sessions/live-frames`, `/message`, `/pause`, `/terminate`)**: Relayed via **Redis Pub/Sub** across workers.
  - **Verification Queue (`/api/v1/verification/queue`, `/{id}/review`, evidence zoom preview)**: Real image previews served from R2/storage; removes `'Admin1310'` auto-fallback and prompts real Admin Sign-In modal on `401`.
  - **Exams (`POST /api/exams`, `DELETE /api/exams/{id}`)**: Tenant-scoped (`tenant_id`), so Apex admins only manage Apex exams.
  - **Candidates, Flagged Activity, Reports, Settings (`/api/admin/password`)**: Password updates persist safely in PostgreSQL `User.password_hash` (`Argon2id`) instead of trying to write `.env` on a container filesystem!

### 7. Platform Owner & White-Label Studio (`owner.html`, `tenants.py`, `theme.js`)
- **Affected By:** Fixing broken auth + real cross-browser white-label branding.
- **What Changes Under the Hood:**
  - Fixes the `'OwnerSecret2026!'` mismatch in `owner.html` with a real Owner Login modal calling `/api/v1/auth/login`.
  - Updates `theme.js` to fetch `/api/v1/tenants/public/{slug}` (from URL `?tenant=apex` or subdomain) and apply institution colors/name/logo globally instead of relying only on `localStorage`.

### 8. Automated Test Suite (`tests/` — 45 Existing Tests)
- **Affected By:** Auth changes + DB unification + `db.py` removal/refactor.
- **What Changes Under the Hood:**
  - Tests relying on static `'Admin1310'` or unauthenticated `/api/student/dashboard` or legacy `db.py` helpers will be updated alongside new tests for Redis fallback, tenant-scoped exams/sessions, and strict JWT enforcement so **all tests pass 100%**.

---

## Pre-Phase-1 Quick Check on Frontend Stack vs. "No Design Changes"
Because you confirmed **no design changes** and **every feature must work properly**, note two safe paths for the Vercel frontend:
1. **React + Vite (Pixel-Identical Port):** Reuses the exact `style.css` design tokens, dark/light themes, layouts, and modals inside clean React components + native `npm` packages (`@mediapipe/tasks-vision`, `pyodide`).
2. **Keep Existing HTML/CSS/JS (Zero Rewrite Risk):** Deploys directly to Vercel static CDN identically as today, adding only a small shared `config.js` for backend API/WS URL + CDN imports for MediaPipe & Pyodide.
