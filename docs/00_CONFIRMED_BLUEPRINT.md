# ProctorLite — Confirmed Global Blueprint (Binding Specification)

**Locked:** `2026-12-13T02:24:30+05:30`  
**Rule:** This document reflects every architectural, RBAC, UI, and infrastructure decision explicitly confirmed by the project owner.

---

## 1. Confirmed Tech Stack & Platforms (All 7 Platforms Ready)

| Layer | Technology / Platform | Purpose |
| :--- | :--- | :--- |
| **Frontend** | **React + Vite (TypeScript)** deployed on **Vercel** | Modular global SaaS frontend importing existing `style.css` verbatim (**zero unintended visual design changes**) |
| **Backend** | **Python FastAPI** (unified `backend.app.main:app`) in **Docker** on **Render** | Single cohesive API + WebSocket engine (legacy `admin_main.py` retired) |
| **Database** | **Supabase PostgreSQL** (`SQLAlchemy` + `Alembic`) | Unified relational DB (`tenant_id` scoped everywhere; local SQLite kept only for offline unit tests) |
| **Cache & Pub/Sub** | **Upstash Redis** (`exciting-pipefish-229748.upstash.io`, TLS `rediss://`) | Session/token store, throttling cooldowns, live WebSocket Pub/Sub fan-out across workers |
| **Object Storage** | **Cloudflare R2** (`proctorlite-evidence`, private) / **MinIO** in local Docker | Stores biometric face photos, ID cards, and exam violation screenshots off disk |
| **Client-Side AI** | **MediaPipe (`@mediapipe/tasks-vision`)** in browser WASM | Offloads face, head pose, and gaze checks to student device (with `SessionScorer` server validation) |
| **Coding Sandbox** | **Pyodide (WebAssembly)** in browser Web Worker | Runs candidate Python safely inside student's browser (zero server RCE risk/CPU load) |
| **Containers & K8s** | **Docker Desktop + WSL 2** (`docker-compose.yml`) + `k8s/` manifests | Local multi-service stack + local Kubernetes learning lab & enterprise portability |

---

## 2. Confirmed Role Hierarchy & Password Management Rules

```mermaid
flowchart TD
    O["1. Platform Owner (owner)<br/>- Sole authority to Add / Approve / Suspend Institutions<br/>- Full global visibility across all Institutions<br/>- Override / Reset passwords for ANY user in ANY Institution"]
    A["2. Institution Admin (super_admin)<br/>- Strictly scoped to OWN Institution (tenant_id)<br/>- Add / Manage Teachers & Students in own Institution<br/>- Override / Reset passwords for Teachers & Students in OWN Institution"]
    T["3. Teacher / Proctor (teacher)<br/>- Strictly scoped to OWN Institution & assigned classes<br/>- Approve/Reject Student ID & Face Verification<br/>- Create Exams, Monitor Live Sessions, Send Warnings / Terminate"]
    S["4. Student / Candidate (student)<br/>- Belongs to an Institution<br/>- Submits ID/Face Verification -> Waiting Room<br/>- Takes Proctored Exam (7-strike tab limit, Fullscreen, Coding, Dashboard)"]

    O --> A --> T --> S
```

### Account Generation & Password Rules
1. **Automatic 10-Character Password Generation:**
   - Whenever an Owner creates an Institution Admin, or an Owner/Admin creates a Teacher or Student account, the backend automatically generates a **10-character cryptographically random password** (`secrets.choice`).
   - The generated plaintext password is displayed **once** in the provisioning response/modal for sharing, while **only its Argon2id hash** is saved in PostgreSQL.
2. **Top-Down Password Override (Strictly Scoped & Audited):**
   - **Owner** can browse all Institutions $\rightarrow$ view Admins, Teachers, and Students $\rightarrow$ override/reset **any user's** password (generates a new 10-char password or sets a custom password).
   - **Institution Admin (`super_admin`)** can browse Teachers and Students **inside their own Institution only** $\rightarrow$ override/reset their passwords (`403 Forbidden` if targeting another institution or an Owner).
   - Every password generation and override writes an immutable `AuditLog` record (`actor_user_id`, `target_user_id`, `tenant_id`, timestamp, IP).
3. **Zero Hardcoded Bypasses:**
   - Remove `adm_` prefix owner bypass in `auth.py`, remove static passwords (`Admin1310`, `adminsecret`, `bETU@1310`, `newsecretpassword123`) in production, and remove the client-side `"Developer Bypass"` button in `index.html`.
   - Initial Owner bootstrap uses `OWNER_EMAIL` + `OWNER_PASSWORD` strictly from server environment variables.

---

## 3. Top-to-Bottom Dashboard Rollout Order (Preserving Design)

All dashboards preserve the existing `style.css` dark/light glassmorphic aesthetic and are built/upgraded strictly **from top to bottom**:
1. **Level 1 — Owner Dashboard:** Institution approval/creation, multi-tenant hierarchy explorer (`Institution -> Admins -> Teachers -> Students`), auto-10-char password provisioning & override, white-label customizer, global audit logs.
2. **Level 2 — Institution Admin Dashboard:** Institution-scoped Teacher & Student provisioning (auto 10-char password + override), Verification Queue, Exam Manager, Live Monitoring, Flagged Sessions, Reports, Institution Settings.
3. **Level 3 — Teacher / Invigilator Dashboard:** Focused class & proctoring workspace (Verification Queue, Assigned Exams, Live Monitoring & Proctor Controls, Reports — without Admin-level user/password override powers).
4. **Level 4 — Student Portal & Exam Room:** Onboarding verification + waiting room, Exam Room (7-strike tab switch, fullscreen, browser MediaPipe CV, Pyodide coding runner), Student Dashboard & Report downloads.
