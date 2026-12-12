# 🏛️ ProctorLite Enterprise Transformation: Phase 1 Audit Report

**Date:** October 19, 2026  
**Role:** Senior Full-Stack Architect & Security Engineer  
**Objective:** Transform ProctorLite into a production-grade, white-label, multi-tenant proctoring and examination platform for university procurement.  
**Phase:** Phase 1 — Comprehensive Architecture, Security, and Codebase Audit (Zero blind rewriting; written audit first).

---

## 1. Executive Summary: Where the Backend is & Current Working State

### A. Location & Architecture of the Backend
The backend is located in `proctorlite/backend/app/`:
- **Core API & Student Service (`main.py`):** Runs a FastAPI application listening on port `8000`. Serves the candidate verification flow, student dashboard, examination submission, evidence ingestion, and real-time candidate WebSocket telemetry.
- **Admin Management API (`admin_main.py`):** Runs a second FastAPI application listening on port `8001`. Serves the admin proctoring control center, live monitoring video stream broadcaster, exam CRUD operations, incident review, and report generation.
- **Dual Server Launcher (`run_servers.py`):** Orchestrates both servers concurrently via subprocesses on `localhost:8000` (Student Portal) and `localhost:8001` (Admin Dashboard).
- **Database Engine (`db.py`):** Uses SQLite (`proctorlite.db`) with raw SQL queries and connection factories. Automatically initializes schemas (`sessions`, `events`, `exams`, `students`) and seeds demo exams (`CS101`, `AI201`) and demo students (`alex@example.com`, `priya@example.com`).
- **AI / Computer Vision Pipeline:**
  - Face Tracking & Orientation: MediaPipe Face Landmarker (`models/face_landmarker.task`) with Haar Cascade fallback (`face.py`, `pose.py`).
  - Gaze Tracking: Horizontal iris-to-canthus ratio calculation (`gaze.py`).
  - Phone / Secondary Device: Ultralytics YOLOv8 (`yolov8n.pt`, Class 67) (`phone.py`).
  - Scoring & Anomaly Detection: Exponential sliding window scoring with 10s cooldown and 15.0 flag threshold (`scoring.py`).
- **Evidence Vault (`evidence.py`):** File-system backed image store (`evidence/{session_id}/`) with path sanitization, 50MB per-session quotas, and 30-day retention pruning.
- **Audit Reports (`report.py`):** Generates standalone HTML and PDF reports with embedded base64 evidence snapshots and timeline breakdowns.

### B. Current Functional & Test Status
- **Automated Pytest Suite:** All **17 unit/integration tests** pass cleanly (`python -m pytest tests/` in 7.48s).
- **End-to-End Workflow:** The full student login -> tab switch capture -> secondary device detection -> submission -> admin review -> report generation lifecycle (`tests/test_e2e_flow.py`) passes 100%.

---

## 2. Critical Findings & Architectural Deficiencies

To sell to universities and enterprise accreditation boards, the platform must meet stringent standards in security, isolation, scalability, and branding. Our audit revealed 7 major architectural blockers:

### 1. Security Vulnerability: Hardcoded Credentials & Weak Auth
- **Finding:** `main.py` (lines 27-29) and `admin_main.py` (lines 22-24) contain hardcoded bypass passwords:
  ```python
  ALLOWED_ADMIN_PASSWORDS = {ADMIN_PASSWORD, "adminsecret", "bETU@1310"}
  ```
- **Finding:** Authentication tokens are plain strings matching the password rather than cryptographically signed, expiring JWTs (JSON Web Tokens).
- **Finding:** Student credentials are plain email + roll number checks without password hashing (bcrypt/argon2) or session tokens.
- **Risk:** High. Any student knowing or guessing `adminsecret` or `bETU@1310` has instant SuperAdmin access to all candidate feeds and exams.

### 2. Multi-Tenancy Deficit: Zero Tenant Isolation
- **Finding:** The database has zero concept of a `tenant`, `institution`, or `organization`.
- **Tables:** `sessions`, `exams`, `students`, and `events` contain flat IDs with no `tenant_id` foreign key.
- **Risk:** Critical. If University of Michigan and Oxford both run on this platform, Oxford professors will see Michigan's exams, student records, and cheating evidence.

### 3. White-Labeling Deficit: Hardcoded Branding
- **Finding:** "ProctorLite" branding is hardcoded across HTML titles, header logos, CSS gradients, emails, and generated PDF reports.
- **Requirement for Sale:** Universities require custom institution name, logo upload, accent colors, custom subdomain/URL routing, and white-labeled audit reports.

### 4. Split-Server Architectural Disconnect
- **Finding:** Having two separate FastAPI applications on ports `8000` and `8001` leads to:
  - Code duplication across routes and authentication logic.
  - Inability to share in-memory state: Candidate video frames ingested on port `8000` cannot be forwarded through WebSocket to proctors connected to port `8001` unless written to disk or synced via IPC.
  - Deployment complexity: Two ports required instead of standard single-origin routing with subpaths (`/`, `/admin`, `/api`).

### 5. Database Concurrency & Enterprise Readiness
- **Finding:** SQLite is currently used via raw SQL strings with `check_same_thread=False`.
- **Limitation:** While great for dev/testing, SQLite locks the entire database file on writes. An exam room with 500 students sending audio/video telemetry events concurrently will experience database write locks and timeouts.
- **Recommendation:** Implement a clean repository pattern supporting **PostgreSQL** in production with connection pooling, while maintaining SQLite for zero-config local testing.

### 6. Containerization & Developer Experience Deficit
- **Finding:** No `Dockerfile` or `docker-compose.yml` exists.
- **Requirement:** A one-command start (`docker compose up`) and beginner-friendly instructions are mandatory for enterprise devops handoff.

### 7. Test Suite Gaps
- **Finding:** `tests/test_e2e_flow.py` contains `run_e2e_test()` instead of standard pytest `test_*` naming conventions, meaning it is skipped during standard `pytest` runs.
- **Finding:** No tests currently exist for multi-tenancy, JWT expiration, or tenant-scoped data isolation.

---

## 3. Recommended Phased Transformation Plan

```mermaid
graph TD
    P1["Phase 1: Audit & Discovery (Completed)"] --> P2["Phase 2: Core Platform Unification & Security Hardening"]
    P2 --> P3["Phase 3: Multi-Tenancy & White-Label Architecture"]
    P3 --> P4["Phase 4: Scalable Telemetry & Enterprise Proctoring Engine"]
    P4 --> P5["Phase 5: Dockerization, Full Automated Tests & Beginner README"]
```

### Phase 2: Core Platform Unification & Security Hardening
1. Unify `main.py` and `admin_main.py` into a single, cohesive FastAPI enterprise application running on port `8000` with modular APIRouters:
   - `/api/v1/auth`: JWT authentication, bcrypt password hashing, token refresh.
   - `/api/v1/exams`: Exam CRUD and question bank.
   - `/api/v1/proctor`: Telemetry ingestion, WebSocket streams, and risk scoring.
   - `/api/v1/admin`: Proctor oversight and review.
   - `/api/v1/students`: Student portal and dashboard data.
2. Completely remove all hardcoded passwords (`bETU@1310`, `adminsecret`).
3. Enforce strict `.env` loading with strong defaults and validated `.env.example`.
4. Implement Role-Based Access Control (RBAC): `super_admin`, `institution_admin`, `proctor`, and `student`.

### Phase 3: Multi-Tenancy & White-Label Architecture
1. **Tenant Domain Model:**
   - Create `tenants` table (`id`, `name`, `slug`, `domain`, `logo_url`, `primary_color`, `created_at`).
   - Add `tenant_id` foreign key with compound indexes to `exams`, `students`, `sessions`, and `events`.
2. **Tenant Resolution Middleware:**
   - Detect tenant via custom header (`X-Tenant-ID`), subdomain (e.g. `harvard.proctorlite.com`), or authenticated user context.
   - Automatic query scoping: queries automatically filter by `tenant_id` to guarantee zero data leakage between universities.
3. **White-Label UI Customizer:**
   - Dynamic CSS variable injection (`--accent-indigo` overridden by tenant's primary color).
   - Dynamic university logo and name replacement across portals and reports.

### Phase 4: Scalable Telemetry & Enterprise Proctoring Engine
1. **Telemetry Pipeline:**
   - Unified WebSocket broadcaster so proctors see real-time webcam feeds and screen captures without cross-process lag.
   - Pluggable storage backend (local filesystem with S3/MinIO abstraction).
2. **Proctor Audit Trails:**
   - Immutable audit log for proctor actions (manual flagging, session termination, notes).

### Phase 5: Containerization, Testing & Documentation
1. Production multi-stage `Dockerfile` (optimized Python 3.11/3.12 with OpenCV headless, MediaPipe, PyTorch/YOLO).
2. `docker-compose.yml` orchestrating API + PostgreSQL + optional Redis.
3. Automated test suite for multi-tenancy, RBAC, and exam flows.
4. Step-by-step, beginner-friendly `README.md`.

---

## 4. Verification Guide for the User

You can verify the current state of the backend and tests right now with these steps:

1. **Verify Backend Services are Alive:**
   - Open http://localhost:8000/docs in your browser: You will see the interactive Swagger UI for the Student & Proctoring API.
   - Open http://localhost:8001/docs in your browser: You will see the interactive Swagger UI for the Admin API.
2. **Verify Portals:**
   - Student Portal: http://localhost:8000
   - Student Dashboard: http://localhost:8000/student_dashboard.html
   - Admin Proctoring Dashboard: http://localhost:8001/admin.html
3. **Run Existing Automated Tests:**
   Open a terminal in `a:\Proctor lite\proctorlite` and run:
   ```bash
   python -m pytest tests/
   ```
   *Expected Output: 17 passed in ~7 seconds.*
4. **Run Live End-to-End Workflow Test:**
   ```bash
   python tests/test_e2e_flow.py
   ```
   *Expected Output: ALL E2E INTEGRATION FLOWS PASSED 100%!*
