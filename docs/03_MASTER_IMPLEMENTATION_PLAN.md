# ProctorLite — Master Implementation Roadmap (Unified 5-Phase Plan)

**Updated:** `2026-12-13T19:45:00+05:30`  
**Binding References:** `docs/00_CONFIRMED_BLUEPRINT.md`, `docs/07_TECH_STACK_AND_DEVELOPER_GUIDE.md`, and `docs/08_UX_PREVIEW_AND_PERMISSIONS_BLUEPRINT.md`

---

## Phase 1: Security Hardening, 4-Tier Hierarchy & 10-Char Password Engine ✅ *(Core Complete)*
**Goal:** Eliminate every exploit and establish strict Owner > Admin > Teacher > Student hierarchy before cloud exposure.

1. **Remove Dangerous Auth Bypasses (`backend/app/core/auth.py`, `main.py`, `admin_main.py`, `config.py`):** ✅
   - Deleted `(auth.credentials.startswith("adm_"))` bypass in `get_current_user`.
   - Removed hardcoded static admin passwords in backend auth and `/api/admin/login` now issues signed JWTs (`PyJWT`).
   - Added explicit env secret validation when `ENVIRONMENT=production`.
   - *Carryover into Phase 2:* Remove the leftover static `&token=bETU@1310` query link in `frontend/student_dashboard.js` line 197 (replace with `/api/student/sessions/{id}/report`) and migrate `Settings -> Current Admin Password` off global `/api/admin/password` to `/api/v1/auth/change-password`.
2. **4-Tier RBAC & Owner-Only Institution Control (`backend/app/routers/tenants.py`):** ✅
   - Exclusively **`Owner`** can create, approve, or suspend Institutions (`POST /api/v1/tenants`, `/approve`, `/suspend`).
   - Added `GET /api/v1/tenants/{id}/hierarchy` returning Institution Admins, Teachers, and Students (`Owner` across all institutions; `super_admin` strictly within their own `tenant_id`).
3. **Automatic 10-Character Password Generation & Top-Down Overrides (`backend/app/routers/users.py`):** ✅
   - `generate_random_password(10)` via `secrets.choice` when provisioning any Admin/Teacher/Student account (returned once, stored only as Argon2id hash).
   - Added `POST /api/v1/users/{id}/reset-password`, department student roster & email assignment, and credential verification gating (`verification.py`).
4. **Frontend Hardening & Core Design System (`frontend/`):** ✅
   - Removed `"Developer Bypass: Instant Auto-Approve"` and hardcoded frontend secrets.
   - Upgraded to the confirmed **Slate & Cobalt** UI system plus **Obsidian / Warm Stone / Burnished Bronze** Owner palette (light & dark themes) and decoupled Global Search overlay.

---

## Phase 2: Unified Database (Supabase PostgreSQL), Tenant Isolation & Preview/Permissions API ⏭️ *(Next)*
**Goal:** Consolidate `proctorlite.db` + `proctorlite_v3.db` into Supabase PostgreSQL with strict `tenant_id` isolation, Impersonation-Free Preview guardrails, and backend capability enforcement — built **once** without throwing away temporary `db.py` patches.

1. **Retire Duplicate Backend & Migrate Raw SQLite (`db.py` -> `models/`):**
   - Retire `backend/app/admin_main.py` duplication into unified `backend/app/main.py`.
   - Migrate `students`, `exams`, `sessions`, and `events` into `User`/`StudentProfile`, `ExamModel`, `SessionModel`, and `EventModel` with `tenant_id` scoping everywhere (assigning legacy seeded rows to `apex` so existing tests and local HTML UI stay intact).
2. **Alembic & Supabase PostgreSQL:**
   - Initialize `alembic/` migrations and validate schema against **Supabase PostgreSQL** Session Pooler (`?sslmode=require`), keeping SQLite for offline `pytest` runs.
3. **Impersonation-Free Preview Context & Granular Permissions Backend (`docs/08_UX` Steps 1–2):**
   - Upgrade `verify_admin_token()` in `main.py` to resolve `CallerContext(user, role, tenant_id, is_preview, preview_mode)`.
   - Enforce `X-Preview-Tenant-ID` and `X-Preview-Mode: read_only | authorized_action` (strictly `owner`-only; defaults to `read_only`, blocking mutations with `403 Read-Only Preview` unless `authorized_action` is explicitly enabled and written to `AuditLog`).
   - Implement `PUT /api/v1/tenants/{id}/permissions`, `PUT /api/v1/tenants/{id}/settings` (thresholds + screen-share rule), `GET /api/student/sessions/{id}/report`, and FastAPI `require_capability(...)` guards separating `Owner`, `super_admin`, `teacher`, and `student`.
4. **Server-Side Integrity & Carryover Fixes:**
   - Enforce `started_at + duration_mins` deadline on `/api/session/{id}/submit`, preserving the confirmed 7-strike tab switch limit and disabled audio policy.
   - Patch the critical `bETU@1310` link in `frontend/student_dashboard.js` right away so existing HTML stays 100% functional during backend migration.

---

## Phase 3: Upstash Redis & Cloudflare R2 Storage
**Goal:** Remove local RAM and local disk dependencies so containers scale cleanly without breaking any UI contracts.

1. **Upstash Redis (`REDIS_URL=rediss://...` via `redis.asyncio`):**
   - Move active tokens/revocations, `violation_throttler` cooldowns, live webcam frame cache, and WebSocket Pub/Sub (`/ws/exam`, `/ws/admin`, `/api/v1/verification/ws`) into Redis (with safe in-memory fallback when `REDIS_URL` is unset in tests).
2. **Cloudflare R2 (`proctorlite-evidence` private bucket) / MinIO locally:**
   - Abstract `evidence.py` and `report.py` via `boto3` S3 adapter for face anchors, ID cards, screenshots, and HTML/PDF report thumbnails.

---

## Phase 4: Top-to-Bottom React + Vite Dashboards, UX Architecture (`08_UX`), Browser AI & Pyodide
**Goal:** Build the cohesive multi-institutional **React + Vite (`frontend-react/`)** frontend on **Vercel** in Top-to-Bottom order — importing your finalized **Slate & Cobalt + Obsidian/Bronze** CSS tokens verbatim while keeping `frontend/*.html` untouched as the working local fallback until cutover (zero double UI work, zero regressions).

1. **Level 1 — Owner Studio (`08_UX` Step 3):** Institution creation/approval/verification, **Institutional Selection Hub -> Impersonation-Free Admin & Student Preview** (persistent institution banner + Read-Only/Authorized switch + Exit Preview preserving Owner context), **Permissions & Modules Studio**, hierarchy explorer (`Admins -> Teachers -> Students`), auto 10-char password override, white-label customizer, and tenant-filtered Audit Logs/Telemetry.
2. **Level 2 — Institution Admin Console (`08_UX` Step 4):** Preview-aware & permission-gated (`permissions.admin`) Department Student Roster & Assignment, Verification Queue with R2 preview, Exams, Live Monitoring, Flagged, consolidated Reports + working CSV export, and persisted Settings (`flag_threshold`, `tab_weight`, `screen_share_required`, own password change). Removes redirect-only `Quick Actions` & duplicate `Candidates -> Exam Session History` tab.
3. **Level 3 — Teacher / Invigilator Dashboard (`08_UX` Step 4):** Dedicated capability-scoped workspace (`permissions.admin` subset / teacher grants) for Verification Queue, Class Exams, Live Monitoring controls, and Reports — enforcing Level 2 vs Level 3 separation.
4. **Level 4 — Student Portal & Exam Room (`08_UX` Step 5):** Multi-tenant entry selector (`?tenant=<slug>`), global **`/api/v1/tenants/public/{slug}`** branding & module hydration, safe **Representative Student Preview** for Owners, Waiting Room, Exam Room (Question Navigator, 7-strike tab switch, fullscreen + grace periods, **`@mediapipe/tasks-vision`** browser CV, **`pyodide`** WebAssembly Python runner), and authenticated Student Dashboard & Reports.
5. **Responsive Mobile/Tablet Pass (`08_UX` Step 6):** Dedicated desktop, laptop, tablet, and mobile navigation, preview banners, tables, and drawers.

---

## Phase 5: Docker Compose, Local Kubernetes Lab & Global Launch
**Goal:** Package for local K8s learning, run full security/preview/permission regression tests, and launch `$0` cloud deployment (`Render` + `Vercel`).

1. **Docker & Compose:** Update `Dockerfile` (lean `requirements.txt` under Render's 512 MB RAM, non-root user, `/api/v1/health`) and `docker-compose.yml` (`api + postgres + redis + minio`).
2. **Kubernetes (`k8s/`) + Guide:** Create commented manifests (`Namespace`, `ConfigMap`, `Secret` template, `Deployment`, `Service`, `Ingress`, `HPA`) tested on **Docker Desktop Kubernetes**.
3. **Live Cloud Deployment & Final Scorecard:** Run full regression suite (`pytest` + `tests/test_preview_and_permissions.py` + `npm run build`), deploy backend to **Render** (Supabase + Upstash + R2) and `frontend-react/` to **Vercel**, set `/api/v1/health` uptime monitor, rotate exposed Supabase password, and re-evaluate `docs/04_MARKET_READINESS_SCORECARD.md` (target **8.0–8.5 / 10**).
