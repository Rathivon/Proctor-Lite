# ProctorLite — Phase-Wise Learning & Implementation Playbook

**Created:** `2026-12-12T22:18:20+05:30`  
**Goal:** Upgrade ProctorLite from a **4.2 / 10 prototype** to an **8.5 / 10 global production platform** while teaching you every concept (Auth, PostgreSQL, Redis, Object Storage, Client CV, Docker, and Kubernetes) step by step.

> **Working Agreement:** We proceed **one phase at a time**. At the start of each phase, we review the plain-English concept, inspect the exact files, apply the changes, and run a hands-on verification lab before moving on.

---

## Learning & Execution Map

```mermaid
flowchart TD
    P0["Phase 0: Lock Decisions (6 Choices)"] --> P1["Phase 1: Security & Auth Hardening<br/>(JWT, Argon2, RBAC, No Client Secrets)"]
    P1 --> P2["Phase 2: Database Unification<br/>(SQLAlchemy + PostgreSQL + Alembic + Multi-Tenancy)"]
    P2 --> P3["Phase 3: Redis, R2/MinIO & Safe Sandbox<br/>(Pub/Sub, S3 Storage, Pyodide/Sandbox)"]
    P3 --> P4["Phase 4: AI Pipeline & White-Label UI<br/>(Browser/Server CV + Dynamic Branding)"]
    P4 --> P5["Phase 5: Docker & Compose Mastery<br/>(Containers, Volumes, Networks)"]
    P5 --> P6["Phase 6: Kubernetes Lab & $0 Global Launch<br/>(Local K8s Pods/HPA + Live Cloud Deploy)"]
```

---

## Phase 0 — Confirm Blueprint (Before Editing Any Code)
- **What we do:** Confirm your 6 architecture choices (hosting, K8s scope, CV placement, coding sandbox, student auth strictness, frontend stack).
- **Output:** Locked configuration in `docs/` so every future phase stays consistent.

---

## Phase 1 — Security & Authentication Hardening
*Target Scorecard Jump: Security `2.0 -> 8.5+`*

### What You Will Learn
1. **JWT vs. Random Session Tokens:** Why signed JWTs (`PyJWT`) prove identity mathematically without trusting client claims, and why prefix checks like `startswith("adm_")` are critical vulnerabilities.
2. **Never Trust the Browser:** Anything in `frontend/*.html` or `*.js` (like `Bearer Admin1310` or `"Developer Bypass"`) can be read and abused by any visitor in DevTools (`F12`).
3. **Password Hashing (`Argon2id`):** How `hash_password()` and `verify_password()` protect stored credentials.

### What We Fix
- **`backend/app/core/auth.py` & `main.py`:** Remove the `adm_` prefix bypass, remove hardcoded fallback passwords in production, and require `SECRET_KEY` / `ADMIN_PASSWORD` / `OWNER_PASSWORD` via `.env`.
- **`frontend/index.html`:** Remove or strictly server-gate the `"Developer Bypass"` shortcut.
- **`frontend/admin.js` & `frontend/owner.html`:** Replace hardcoded `'Admin1310'` and mismatched `'OwnerSecret2026!'` with proper login prompts calling `/api/v1/auth/login`.
- **`backend/app/main.py`:** Secure `/api/student/dashboard` so it requires a valid Bearer token instead of raw query parameters.

### Hands-On Learning Lab
- Try sending a fake `Bearer adm_hacker` token -> confirm the API now rejects it with `401 Unauthorized`.
- Log into `owner.html` with real Owner credentials -> watch real institutions load from the database instead of fake fallback data.

---

## Phase 2 — Database Unification & True Multi-Tenancy
*Target Scorecard Jump: Database `4.0 -> 9.0`*

### What You Will Learn
1. **Why SQLite Doesn't Scale Globally:** A single file locks under concurrent writes and disappears on cloud container restarts.
2. **ORM (`SQLAlchemy`) & Migrations (`Alembic`):** How one codebase talks seamlessly to SQLite (local tests) and **PostgreSQL** (Neon/Supabase/Docker) without rewriting SQL.
3. **Multi-Tenancy & IDOR Protection:** Why every `exam`, `session`, and `event` row needs a `tenant_id` column so Institution A can never read Institution B's data.
4. **Server-Side Source of Truth:** Enforcing exam time limits (`started_at + duration_mins`) on the server instead of trusting the browser clock.

### What We Fix
- Retire `backend/app/admin_main.py` duplication (keep one unified FastAPI backend in `main.py`).
- Migrate `backend/app/db.py` raw SQLite queries (`exams`, `sessions`, `events`, `students`) into SQLAlchemy (`ExamModel`, `SessionModel`, `EventModel`, `User`).
- Configure `alembic/` migrations and test against PostgreSQL.

### Hands-On Learning Lab
- Create an exam under **Apex Institute**, log in as **Horizon University**, and verify Horizon cannot list or open Apex's exam/sessions.
- Attempt submitting an expired exam via API -> confirm server rejects or flags late submission.

---

## Phase 3 — Redis, Cloud Object Storage & Safe Coding Sandbox
*Target Scorecard Jump: Scalability `3.0 -> 8.0`*

### What You Will Learn
1. **Why Python RAM Fails at Scale:** If 2 backend containers run side-by-side, Container A doesn't know what WebSockets or tokens Container B holds in RAM.
2. **Redis (Shared Fast Memory + Pub/Sub):**
   - **Key-Value with TTL:** Store active sessions & violation cooldowns (`violation_throttler`) in Redis so both containers share the same state.
   - **Pub/Sub:** When a student's webcam alert hits Container A, Redis broadcasts it to Container B where the Admin dashboard is connected.
3. **Object Storage (`S3 / Cloudflare R2 / MinIO`):** Why evidence `.jpg` files belong in object buckets rather than server hard drives.
4. **Why `subprocess` Code Execution Is Dangerous:** Running student Python on your API host lets malicious code probe your server; running Python in **Pyodide (WebAssembly inside the browser)** or a dedicated isolated runner protects your infrastructure.

### What We Fix
- Add a clean Redis service wrapper (`REDIS_URL` for Upstash/Docker, with automatic in-memory fallback when running simple single-process local dev).
- Add a storage adapter in `backend/app/evidence.py` & `report.py` supporting `local` or `s3` (MinIO locally / Cloudflare R2 in cloud).
- Replace/isolate `backend/app/routers/coding.py` per your Phase 0 decision.

### Hands-On Learning Lab
- Start **2 Uvicorn server processes** pointing to the same Postgres + Redis + MinIO -> watch an exam event on Process 1 appear live on an Admin dashboard connected to Process 2!

---

## Phase 4 — AI Proctoring Alignment & White-Label Frontend
*Target Scorecard Jump: AI `4.5 -> 8.0+`, UI/UX `7.5 -> 9.0`*

### What You Will Learn
1. **Edge AI vs. Server AI:** Why running MediaPipe face/gaze tracking in the student's browser saves >90% of server CPU/bandwidth so free tiers handle global users.
2. **Signal Smoothing (`SessionScorer`):** How 5-second baseline calibration + majority voting prevents false cheating flags from a 0.2-second blink or head twitch.
3. **Dynamic White-Labeling:** Loading tenant colors/logos from `/api/v1/tenants/public/{slug}` before login.

### What We Fix
- Wire/unify `detectors/` + `scoring.py` (or browser MediaPipe telemetry + `SessionScorer`) per your Phase 0 choice.
- Connect `frontend/theme.js` to `/api/v1/tenants/public/{slug}` across all pages.
- Clean up stale audio references in `ui-ux-enhancement.md` and `owner.html`.

### Hands-On Learning Lab
- Open `index.html?tenant=apex` vs `index.html?tenant=horizon` -> watch brand name, logo, and theme colors update automatically from PostgreSQL.

---

## Phase 5 — Docker & Docker Compose Mastery
### What You Will Learn
1. **Dockerfile Anatomy:** Base image, dependencies (`requirements.txt` vs `requirements-ml.txt`), non-root security user, `HEALTHCHECK`.
2. **Multi-Container Networking (`docker-compose.yml`):** How `api`, `db` (Postgres), `redis`, and `minio` discover each other by hostname without hardcoded IPs, and how Docker Volumes keep data safe across restarts.

### What We Build & Verify
- Harden `Dockerfile`, `.dockerignore`, and `docker-compose.yml`.
- **Lab:** Run `docker compose up --build`, inspect logs, restart containers, and confirm zero data loss.

---

## Phase 6 — Kubernetes (K8s) Hands-On + \$0 Global Cloud Launch
### What You Will Learn (Demystifying Kubernetes)
1. **Pods & Deployments:** Running 2+ identical copies of ProctorLite API; if one crashes, K8s replaces it automatically.
2. **Services & Ingress:** Stable internal/external routing across changing Pod IPs.
3. **ConfigMaps & Secrets:** Separating settings from encrypted passwords/keys.
4. **Probes (`/api/v1/health`) & HPA:** Auto-healing + Horizontal Pod Autoscaling when CPU/traffic rises.

### Hands-On Learning Lab + Global Launch
- **Local K8s (100% Free):** Deploy `k8s/` manifests on Docker Desktop Kubernetes / Minikube / Kind, intentionally kill a Pod (`kubectl delete pod ...`), and watch K8s self-heal in seconds.
- **Global \$0 Launch:** Deploy `frontend/` to Cloudflare Pages / Vercel CDN + Backend container to Oracle Cloud Always Free / Hugging Face Spaces / Render wired to Neon Postgres + Upstash Redis + Cloudflare R2.
