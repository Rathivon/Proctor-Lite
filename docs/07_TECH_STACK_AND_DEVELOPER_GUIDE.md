# ProctorLite — Complete Tech Stack, Architecture & Developer Collaboration Guide

**Last Updated:** `2026-12-13T19:45:00+05:30`  
**Mandatory Rule for Contributors & AI Agents:** **Read this document, `docs/00_CONFIRMED_BLUEPRINT.md`, and `docs/08_UX_PREVIEW_AND_PERMISSIONS_BLUEPRINT.md` before making any architectural, dependency, permission, or UI update.** Do not introduce unapproved frameworks, alternate databases, hardcoded credentials, impersonation shortcuts, or unrequested visual redesigns.

---

## 1. Checklist Applications & Complete Stack Explanation

Every platform configured in our readiness checklist (`docs/06_ACCOUNT_CHECKLIST_AND_FEATURE_IMPACT.md`) and its exact technical stack, integration, and role inside ProctorLite:

| Application / Platform | Use of Each Application | Everything About That Stack in ProctorLite |
| :--- | :--- | :--- |
| **GitHub** (`Rathivon/Proctor-Lite`) | Source code version control, team collaboration, and automatic CI/CD trigger for cloud deployments. | Stores the canonical `proctorlite/` repo on branch `main` (ignoring secrets `.env`, SQLite `*.db`, `__pycache__/`, `evidence/` via `.gitignore`). Every `git push origin main` triggers automatic builds on **Vercel** (frontend) and **Render** (backend Docker container). Collaborators branch/PR against `main` after running `pytest`. |
| **Docker Desktop (Windows + WSL 2)** | Packages the backend + dependencies into isolated Linux containers and runs local multi-service stacks + local Kubernetes. | Uses `Dockerfile` (`python:3.11-slim`, `uvicorn`) and `docker-compose.yml` to run **FastAPI + PostgreSQL 16 + Redis 7 + MinIO (S3)** locally in one command (`docker compose up`). Ensures zero *"works on Windows, fails on Linux"* bugs. Also provides a built-in **Kubernetes** single-node cluster (`Settings -> Kubernetes`) for testing `k8s/` manifests (`Deployment`, `Service`, `Ingress`, `HPA`) locally at `$0`. |
| **Upstash Redis** (`exciting-pipefish-229748.upstash.io`) | Ultra-fast shared in-memory store and real-time Pub/Sub message bus across backend server instances. | Connected via **TCP TLS (`REDIS_URL=rediss://...`)** using Python `redis.asyncio` (not JS `@upstash/redis`, because our backend is FastAPI—and Redis tokens never touch client browser code). Replaces Python RAM for active session tokens (`TTL`), violation cooldown throttlers (`violation_throttler`), latest webcam frame cache, and cross-worker WebSocket broadcasts (`/ws/exam/{id}`, `/ws/admin`, `/api/v1/verification/ws/*`). Falls back gracefully to RAM if `REDIS_URL` is unset in local unit tests. |
| **Cloudflare R2** (`proctorlite-evidence`) | Private S3-compatible cloud object storage for candidate photos, ID documents, and exam evidence screenshots. | Configured as a **private bucket** (`Public Access: Disabled`) with **10 GB/month + $0 egress free**. Accessed solely by the FastAPI backend via **`boto3`** (`S3_ENDPOINT`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_BUCKET_NAME`, `STORAGE_BACKEND=s3`), serving previews via secure backend proxy or short-lived signed URLs. Swaps seamlessly with local **MinIO** in Docker Compose during offline/local development and supplies evidence images for `report.py` HTML/PDF certificates. |
| **Supabase PostgreSQL** (`proctorlite`) | Managed cloud relational database storing all persistent institutional, user, exam, and audit data. | Connected via **Session Pooler (`aws-1-ap-northeast-2.pooler.supabase.com:5432`, IPv4-compatible, `?sslmode=require`)** through **SQLAlchemy ORM + `psycopg2-binary` + Alembic migrations**. Unifies all tables (`tenants`, `users`, `student_profiles`, `academic_classes`, `exams_v3`, `sessions_v3`, `events_v3`, `audit_logs`) with strict `tenant_id` isolation, Argon2id password hashes (`hash_password`), and ACID grading transactions. *(Local SQLite is used strictly for offline `pytest` runs.)* |
| **Vercel** | Global edge CDN hosting the user-facing web portals with automatic HTTPS and instant previews. | Hosts the **React + Vite (TypeScript)** SPA (`frontend-react/` in Phase 4, reusing the finalized **Slate & Cobalt + Owner Obsidian/Bronze** tokens from `frontend/style.css`) and injects `VITE_API_URL` / `VITE_WS_URL` pointing to the Render backend. Offloads heavy compute directly into the user's browser via **`@mediapipe/tasks-vision` (WASM)** for face/pose/gaze proctoring and **`pyodide` (WebAssembly Python)** for coding questions—cutting server CPU/bandwidth by >90%. *(Not used as the stateful FastAPI WebSocket host.)* |
| **Render** (`My Workspace`) | Runs the always-reachable Python FastAPI + WebSocket Docker backend service (`750 hrs/month` free, no card). | Builds and runs **1 Docker Web Service** from `Dockerfile` using lean `requirements.txt` (`FastAPI`, `Uvicorn`, `SQLAlchemy`, `PyJWT`, `Argon2`, `OpenCV-headless`, `ReportLab`, `boto3`, `redis`)—staying well within **512 MB RAM** because browser WASM handles MediaPipe & Pyodide. Handles REST APIs, `/ws/exam`, `/ws/admin`, `/api/v1/verification/ws`, RBAC (`Owner > Admin > Teacher > Student`), 10-char password generation/overrides, and server-side exam timer enforcement. *(Note: sleeps after 15 mins idle; `/api/v1/health` monitor keeps 1 service within 744 hrs/mo.)* |

---

## 2. Quick Stack Summary (What We Use & Why)

| Category | Stack / Service | Status | Exact Role in ProctorLite |
| :--- | :--- | :---: | :--- |
| **Backend Framework** | **Python 3.11+ / FastAPI** (`backend/app/main.py`) | ✅ Active | High-speed async REST APIs + WebSockets (`uvicorn[standard]`) |
| **Validation & Config** | **Pydantic v2 & `pydantic-settings`** (`backend/app/config.py`) | ✅ Active | Request/response schemas and typed `.env` configuration |
| **Auth & Security** | **PyJWT + Argon2id (`argon2-cffi`)** (`backend/app/core/auth.py`) | ✅ Active *(Hardening in Phase 1)* | Signed JWT access tokens, Argon2 password hashing, 4-tier RBAC (`owner`, `super_admin`, `teacher`, `student`), auto-generated 10-char passwords |
| **Primary Database** | **Supabase PostgreSQL** (`SQLAlchemy` + `psycopg2-binary` + `Alembic`) | 🔧 Configured / Wiring in Phase 2 | Single source of truth for tenants, users, verification, exams, sessions, events, audit logs *(SQLite used only for offline unit tests)* |
| **Cache & Live Pub/Sub** | **Upstash Redis** (Cloud TLS `rediss://`) / **Redis 7** (Docker) | 🔧 Configured / Wiring in Phase 3 | Shared session tokens, violation cooldown throttlers, live frame cache, cross-worker WebSocket Pub/Sub (`redis` / `redis.asyncio`) |
| **Object Storage** | **Cloudflare R2** (`proctorlite-evidence`, private) / **MinIO** (Docker) | 🔧 Configured / Wiring in Phase 3 | S3-compatible storage (`boto3`) for student face anchors, ID cards, and exam violation screenshots |
| **Frontend (Current)** | **Vanilla HTML5 / CSS3 / ES6+ JS** (`frontend/`) | ✅ Active | Existing multi-page UI (`style.css` dark/light design tokens) |
| **Frontend (Target)** | **React + Vite (TypeScript)** deployed on **Vercel** (`frontend-react/`) | 📋 Planned (Phase 4) | Modular component UI preserving **`style.css` Slate & Cobalt + Owner Obsidian/Bronze tokens** verbatim, built top-to-bottom (`Owner -> Admin -> Teacher -> Student`) with Impersonation-Free Preview |
| **Computer Vision (Target)** | **MediaPipe (`@mediapipe/tasks-vision` WASM)** in browser + **OpenCV Headless** (`opencv-python-headless`) | 🔄 Migrating (Phase 4) | Client browser runs face count, head pose, and iris gaze checks (`$0` server CPU); OpenCV handles server-side image decode/validation/cropping |
| **Optional Server ML** | **Ultralytics YOLOv8n (`yolov8n.pt`) + Python MediaPipe** (`requirements-ml.txt`) | ✅ Optional (Local/Docker ML) | Heavy phone detection & local scripts (`detectors/`), excluded from slim 512 MB cloud builds |
| **Coding Sandbox (Target)** | **Pyodide (WebAssembly Python)** in browser Web Worker | 📋 Planned (Phase 4) | Safe client-side execution of candidate Python coding questions (replaces server `subprocess` in `coding.py`) |
| **PDF & Audit Reports** | **Jinja2 + ReportLab** (+ optional `WeasyPrint` in `requirements-ml.txt`) | ✅ Active (`backend/app/report.py`) | Generates downloadable HTML and PDF proctoring certificates with embedded evidence thumbnails |
| **Containerization** | **Docker + Docker Compose** (`Dockerfile`, `docker-compose.yml`) | ✅ Installed (`Docker Desktop WSL 2`) | Reproducible containers for API, PostgreSQL, Redis, and MinIO |
| **Orchestration (Lab & Scale)** | **Kubernetes (`k8s/` manifests)** via Docker Desktop K8s | 📋 Planned (Phase 5) | Local K8s learning lab & enterprise multi-replica deployment (`Deployment`, `Service`, `ConfigMap`, `Secret`, `Ingress`, `HPA`) |
| **Cloud Hosting** | **Vercel** (Frontend CDN) + **Render** (Backend Docker Web Service) | ✅ Accounts Ready | Global `$0` split hosting (`GitHub -> Vercel & Render`) |
| **Testing** | **pytest + FastAPI TestClient** (`tests/`) | ✅ Active (45 tests) | Automated unit, RBAC, IDOR tenant isolation, scoring, verification, and integration suite |

---

## 3. How Every Stack Connects (System Flow)

```mermaid
flowchart LR
    U["Users (Owner / Admin / Teacher / Student)<br/>Browser + MediaPipe WASM + Pyodide"] -->|HTTPS / Static| V["Vercel Edge CDN<br/>(React + Vite, style.css)"]
    U -->|REST API + WSS| R["Render Docker Container<br/>(Unified FastAPI: backend.app.main:app)"]
    R -->|SQLAlchemy + Alembic| DB[("Supabase PostgreSQL<br/>Tenants, Users, Exams, Sessions, Audit")]
    R -->|TLS rediss://| RD[("Upstash Redis<br/>Tokens, Cooldowns, WS Pub/Sub")]
    R -->|S3 API / boto3| R2[("Cloudflare R2<br/>Face, ID Card & Evidence JPEGs")]
```

---

## 4. Repository & Module Ownership Map

| Path | Purpose | Collaborator Notes |
| :--- | :--- | :--- |
| `docs/` | Confirmed blueprint, system audit, ratings, checklist & stack guide | Read `00_CONFIRMED_BLUEPRINT.md` & `07_TECH_STACK_AND_DEVELOPER_GUIDE.md` first |
| `backend/app/main.py` | Single unified FastAPI application entrypoint | All new routes & WebSockets go here or in `routers/` (retiring `admin_main.py`) |
| `backend/app/config.py` | Typed `Settings` loaded from `.env` | Never hardcode production secrets or passwords here |
| `backend/app/core/` | `auth.py` (JWT/Argon2/RBAC), `database.py`, `tenants.py`, `audit.py`, `seed.py` | All multi-tenant isolation & security guards live here |
| `backend/app/models/` | SQLAlchemy ORM models (`Tenant`, `User`, `StudentProfile`, `AcademicClass`, `ExamModel`, `SessionModel`, `EventModel`, `AuditLog`) | Single schema source of truth for Postgres & SQLite tests |
| `backend/app/routers/` | Modular API routers (`auth`, `tenants`, `verification`, `coding`, `audit`, `health`) | Keep endpoints tenant-scoped (`tenant_id`) and role-protected (`require_roles`) |
| `backend/app/evidence.py` | Image decode, OpenCV face anchor validation, storage adapter, throttler | Must stay compatible with both `local` (tests) and `s3` (R2/MinIO) backends |
| `backend/app/scoring.py` | `SessionScorer` calibration, majority smoothing & cooldown engine | Preserve deterministic scoring rules verified by `tests/test_scoring.py` |
| `backend/app/report.py` | Standalone HTML & ReportLab/WeasyPrint PDF generator | Reads evidence from active storage backend |
| `frontend/` | Current working HTML/CSS/JS portals | Reference for exact design tokens (`style.css`), light/dark Owner Obsidian/Bronze styling, and 7-strike / fullscreen behavior |
| `frontend-react/` | *(Phase 4)* React + Vite (TypeScript) SPA | Must import `style.css` design tokens verbatim and implement `08_UX` Preview/Permissions/Consolidation architecture |
| `tests/` | `pytest` automated suite | All tests must pass before any commit or push |
| `k8s/` | *(Phase 5)* Commented Kubernetes manifests | Tested locally on Docker Desktop Kubernetes |

---

## 5. Environment Variables Contract (Never Commit `.env`)

Collaborators should copy `.env.example` $\rightarrow$ `.env` and populate values locally:

| Variable | Local / Docker Value | Cloud Production Value |
| :--- | :--- | :--- |
| `ENVIRONMENT` | `development` | `production` |
| `SECRET_KEY` | Random local hex string | Strong 256-bit secret (`openssl rand -hex 32`) |
| `OWNER_EMAIL` / `OWNER_PASSWORD` | Configured in local `.env` | Secret Platform Owner credentials |
| `DATABASE_URL` | `sqlite:///./proctorlite_v3.db` or Docker Postgres URL | **Supabase** Session Pooler URI (`postgresql://...?sslmode=require`) |
| `REDIS_URL` | Optional locally (`redis://redis:6379/0` in Docker) | **Upstash** TCP TLS URL (`rediss://...`) |
| `STORAGE_BACKEND` | `local` (or `s3` with Docker MinIO) | `s3` (**Cloudflare R2**) |
| `S3_ENDPOINT` / `S3_BUCKET_NAME` | `http://minio:9000` / `proctorlite-evidence` | R2 `S3 API` endpoint / `proctorlite-evidence` |
| `S3_ACCESS_KEY_ID` / `S3_SECRET_ACCESS_KEY` | MinIO credentials locally | Cloudflare R2 Account API Token keys |
| `CORS_ORIGINS` | `["*"]` | Explicit Vercel frontend origin + custom domain |

---

## 6. Rules for Collaborators & Future Updates

1. **Design Preservation:** Any UI update must preserve the confirmed **Slate & Cobalt + Owner Obsidian/Bronze** tokens in `style.css`, dark/light theme toggle (`theme.js`), layouts, and existing UX flows (including **7-strike tab switch enforcement**, startup/screen-share grace periods, and **no audio proctoring**).
2. **RBAC & Preview Integrity:** Respect the 4-tier hierarchy strictly (`owner` > `super_admin` > `teacher` > `student`) and institution capability grants (`permissions.admin`, `permissions.student`). Only `owner` creates/approves institutions; Owner Preview uses explicit `X-Preview-Tenant-ID` / `X-Preview-Mode` headers (`read_only` by default) and **never impersonates** admin or student accounts. Password overrides strictly respect institution boundaries and always log to `AuditLog`.
3. **Database & Storage Discipline:** Never reintroduce raw `sqlite3` side-tables or write permanent files to container local disk when `STORAGE_BACKEND=s3`.
4. **No Secrets in Client Code or Git:** Never place passwords, R2 keys, Redis tokens, or bypass buttons inside `frontend/` / `frontend-react/` or commit `.env` / `*.db`.
5. **Pre-Push Verification:** Always run `python -m pytest tests/ -v` (and `npm run build` once `frontend-react/` exists) before pushing to GitHub (`main`).

---

## 7. Quick Onboarding for New Developers

```bash
# 1. Clone repo
git clone https://github.com/Rathivon/Proctor-Lite.git
cd Proctor-Lite

# 2. Local Python setup (slim or full ML)
python -m venv venv
# Windows: venv\Scripts\activate  |  Linux/macOS: source venv/bin/activate
pip install -r requirements.txt          # Lean runtime (or requirements-ml.txt for YOLO/MediaPipe/pytest)
pip install pytest

# 3. Configure environment
cp .env.example .env

# 4. Run tests & local server
python -m pytest tests/ -v
python run_servers.py                    # Runs unified platform at http://localhost:5000
```
*(Or start the full containerized stack with `docker compose up --build` once Phase 5 updates land.)*
