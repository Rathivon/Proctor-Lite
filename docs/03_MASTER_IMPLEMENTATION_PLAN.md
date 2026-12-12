# ProctorLite — Master Implementation Roadmap (Awaiting Confirmation)

> **Rule:** Zero code edits until every phase & decision in this plan is confirmed by the project owner.

---

## Phase 1: Security Hardening & Auth Cleanup (Critical First Step)
**Goal:** Eliminate every public exploit before deploying anywhere online.

1. **Remove Dangerous Auth Bypasses (`backend/app/core/auth.py`, `main.py`):**
   - Delete `(auth.credentials.startswith("adm_"))` bypass in `get_current_user`.
   - Validate `adm_` session tokens against Redis (or verified JWT only) instead of accepting arbitrary prefixes.
   - Remove hardcoded static admin passwords (`Admin1310`, `adminsecret`, `bETU@1310`, `newsecretpassword123`) when `ENVIRONMENT=production`; enforce env vars (`ADMIN_PASSWORD`, `OWNER_PASSWORD`, `SECRET_KEY`).
2. **Remove Client-Side Admin Shortcuts (`frontend/index.html`, `frontend/admin.js`, `frontend/owner.html`):**
   - Remove or strictly dev-gate (`DEBUG=true` only on backend + hidden in prod UI) the `"Developer Bypass: Instant Auto-Approve"` button and hardcoded `Bearer Admin1310` in `index.html`.
   - Replace hardcoded `'Admin1310'` fallback in `admin.js` with a proper Admin Login modal calling `/api/v1/auth/login` (or `/api/admin/login`).
   - Fix `owner.html` (`'OwnerSecret2026!'` mismatch) with a real Owner Login prompt calling `/api/v1/auth/login` so multi-tenant & white-label management actually works!
3. **Harden Student Login & Dashboard Access:**
   - Replace passwordless query-param lookup on `/api/student/dashboard` with verified Bearer token authentication (or optional student PIN/password).

---

## Phase 2: Database Unification & Tenant Isolation
**Goal:** Eliminate the `proctorlite.db` vs `proctorlite_v3.db` split so PostgreSQL works 100% end-to-end.

1. **Migrate Legacy Tables (`db.py`) into SQLAlchemy (`models/`):**
   - Consolidate `students`, `exams`, `sessions`, and `events` into `User` + `StudentProfile`, `ExamModel`, `SessionModel`, and `EventModel`.
   - Ensure every exam, session, violation event, and verification item carries `tenant_id` (multi-institution isolation).
   - Remove legacy `admin_main.py` duplicate routes (or convert into a thin redirect/alias) so there is **one** unified FastAPI backend.
2. **Alembic Migrations:**
   - Wire `alembic/` migrations properly so PostgreSQL (Neon/Supabase/Docker) and SQLite (local tests) stay identical in schema.
3. **Server-Side Exam Integrity:**
   - Enforce `started_at + duration_mins` deadline check on `/api/session/{id}/submit`.
   - Keep confirmed 7-strike tab-switch policy & disabled audio proctoring consistent across backend, frontend, and owner settings.

---

## Phase 3: Redis, Object Storage & Safe Coding Sandbox
**Goal:** Make the app stateless across containers so multiple servers or restarts never lose data.

1. **Redis Integration (Optional locally, Required for Multi-Container / K8s):**
   - Store active admin/student session tokens & revocation list in Redis (with TTL expiration).
   - Store `violation_throttler` & `confirmation_gate` cooldowns in Redis instead of Python RAM.
   - Use Redis Pub/Sub to fan out WebSocket updates (`CANDIDATE_FRAME`, `NEW_VIOLATION`, `verification_decision`) across multiple backend containers.
   - Graceful fallback: if `REDIS_URL` is unset in local single-process dev mode, fall back cleanly to in-memory stores.
2. **S3 / Cloudflare R2 / MinIO Evidence Storage:**
   - Abstract `save_evidence_image`, `save_student_evidence`, and `report.py` thumbnails behind a storage interface (`local` disk for offline dev vs `S3/R2/MinIO` via `boto3` for cloud/Docker/K8s).
3. **Safe Coding Sandbox (`coding.py`):**
   - **Recommended:** Execute Python coding challenges client-side via **Pyodide (WebAssembly)** or delegate to an isolated runner/Judge0 API so candidate code never executes via `subprocess` on the API container.

---

## Phase 4: AI Proctoring Pipeline Alignment & Frontend Polish
**Goal:** Reconcile disconnected CV detectors and clean up UI/white-label branding.

1. **Wire or Offload AI Proctoring:**
   - Either move MediaPipe Face/Pose/Gaze checks to browser JS (WASM) so server CPU handles 10x–50x more users for free, OR wire `FaceDetector` + `SessionScorer` cleanly into the backend pipeline with configurable toggles.
2. **Activate White-Label Branding Everywhere:**
   - Have `index.html`, `exam.html`, `student_dashboard.html`, and `admin.html` load `/api/v1/tenants/public/{slug}` to dynamically apply the institution's name, logo, and CSS color tokens.
3. **Align UI/UX Docs:**
   - Remove obsolete audio visualizer references from docs/UI toggles to reflect the confirmed decision removing audio proctoring.

---

## Phase 5: Docker, Local Kubernetes Learning & Global Deployment
**Goal:** Run anywhere in 1 command and prepare production Kubernetes manifests.

1. **Docker & Docker Compose:**
   - Update `Dockerfile` (non-root user, healthcheck on `/api/v1/health`, port `5000` or `8000` standardized).
   - Update `docker-compose.yml` to run API + PostgreSQL + Redis + MinIO smoothly with `.env`.
2. **Kubernetes (`k8s/` folder — Beginner-Documented):**
   - Create clean, commented Kubernetes YAML files:
     - `k8s/namespace.yaml`
     - `k8s/configmap.yaml` & `k8s/secret.example.yaml`
     - `k8s/postgres.yaml`, `k8s/redis.yaml`
     - `k8s/api-deployment.yaml` (with liveness/readiness probes on `/api/v1/health`, resource limits, and HorizontalPodAutoscaler `hpa.yaml`)
     - `k8s/service.yaml` & `k8s/ingress.yaml`
   - Write `docs/04_DOCKER_AND_KUBERNETES_GUIDE.md` explaining step-by-step how to run it **for free on your Windows laptop** using Docker Desktop / Minikube / Kind!
3. **Global Free Deployment:**
   - Frontend (`frontend/`) deployed to Cloudflare Pages / Vercel CDN.
   - Backend deployed as Docker container (Oracle Cloud Always Free / Hugging Face Spaces / Render) connected to Neon Postgres + Upstash Redis + Cloudflare R2.

---

## Phase 6: Verification Plan (After Implementation)
- **Automated Tests:** All unit, RBAC, multi-tenant isolation, verification, scoring, and E2E tests pass against both SQLite and Docker PostgreSQL/Redis (`pytest -v`).
- **Container & K8s Smoke Test:** `docker compose up` passes healthcheck; `kubectl apply -k k8s/` starts healthy pods locally in Kind/Minikube.
- **Manual End-to-End Walkthrough:** Student onboarding -> Admin queue review -> Live proctored exam (7-strike tab enforcement + fullscreen + coding) -> Report PDF/HTML -> Owner white-label customization.
