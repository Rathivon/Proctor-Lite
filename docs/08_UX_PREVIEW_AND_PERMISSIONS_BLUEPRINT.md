# ProctorLite — Platform-Wide UX Audit, Impersonation-Free Preview & Permissions Architecture Blueprint

**Status:** Pre-Implementation Audit & Blueprint (Phases 1–3 Complete; Awaiting Approval for Phase 4 Implementation)  
**Scope:** Owner Console, Campus Admin Center, Student Portal, Student Dashboard, Exam Room, Backend APIs, RBAC & Multi-Tenant Isolation

---

## 1. Executive Reconnaissance Findings (Current Source of Truth)

### 1.1 Dual-Database Split & Missing Tenant Isolation on Legacy Routes
- **Enterprise Auth & Governance (`proctorlite_v3.db` via SQLAlchemy):** Stores `tenants` (`Tenant`), `users` (`User`), `student_profiles` (`StudentProfile`), `academic_classes` (`AcademicClass`), `audit_logs` (`AuditLog`), `exams_v3`, and `sessions_v3`.
- **Active Exam Runtime (`proctorlite.db` via `backend/app/db.py`):** Still stores the live `exams`, `sessions`, `events`, and `students` tables used by `main.py`.
- **Critical Architectural Gap:**
  1. `verify_admin_token()` in `backend/app/main.py` returns a bare boolean `True` without resolving the caller's `User`, `role`, or `tenant_id`.
  2. Consequently, `/api/exams`, `/api/sessions`, `/api/sessions/{id}`, `/api/stats`, `/api/sessions/{id}/report`, `/api/session/{id}/*`, and `/api/sessions/live-frames` have **no `tenant_id` column or tenant filtering**. All institutions see the same flat list of exams and sessions.
  3. **Implication for Preview Mode:** True institutional preview is impossible unless `/api/exams`, `/api/sessions`, `/api/stats`, and `/api/v1/verification/queue` resolve an explicit institution context (`tenant_id`), distinguishing **Owner previewing Tenant X** from **Tenant X's Admin**.

### 1.2 Broken / Legacy Coupling Spots Identified
1. `frontend/owner.html` sidebar links (`Campus Admin Center` -> `admin.html`, `Student Portal` -> `index.html`) perform raw external redirects, losing the Owner's console context, session token (`proctor_owner_token` vs `proctor_admin_token`), and selected institution.
2. `frontend/student_dashboard.js` line 197 still contains a dead static token (`&token=bETU@1310`) on the HTML Report link, which returns `401 Unauthorized` since Phase 1 removed hardcoded passwords.
3. `frontend/admin.html` contains **dead / unwired UI controls**:
   - `#saveThresholdsBtn` ("Save Thresholds") and `#settingFlagThreshold` / `#settingTabWeight` in `Settings` have **no event listeners** in `admin.js`.
   - `#exportCandidatesCsvBtn` ("Export CSV") in `Candidates` has **no click handler** in `admin.js`.
   - The `Screen Share Requirement` dropdown in `Settings` has no `id` and is never persisted.
4. `Tenant.config_json` stores `branding` and initial `features` checkboxes, but **nothing on the backend or frontend enforces module toggles or granular Admin/Student capabilities**. Furthermore, portals (`index.html`, `student_dashboard.html`, `exam.html`, `admin.html`) do not dynamically load institution config from `/api/v1/tenants/public/{slug_or_id}` — they rely on `localStorage.proctor_tenant_branding` if set locally by White-Label Studio.

---

## 2. Page-by-Page Functional Audit Inventory

| Page | Feature / Element | Current Behavior | Expected Behavior | Issue | Recommendation | Dependencies | Regression Risk |
|---|---|---|---|---|---|---|---|
| `owner.html` | Sidebar: `Campus Admin Center` | External `<a href="admin.html">` redirect; loses Owner context & requires separate login; picks no institution | Opens Institutional Selection -> loads selected institution in Impersonation-Free Admin Preview inside preserved Owner context | Redirect-only, no tenant selection, breaks identity preservation | **Redesign** into Institutional Preview Launcher + Preview Mode shell | `GET /api/v1/tenants`, `X-Preview-Tenant-ID`, `admin.html` preview mode | Medium (must keep `admin.html` standalone login intact) |
| `owner.html` | Sidebar: `Student Portal` | External `<a href="index.html">` redirect; uses generic/stale `localStorage` | Opens Institutional Student Portal Preview reflecting selected institution's config, branding, modules, and exams | Redirect-only, no institution config or exit path | **Redesign** into Student Preview Launcher with Exit Preview bar | `/api/v1/tenants/public/{id}`, sanitized preview mode | Low |
| `owner.html` | `Institutions` table (`Hierarchy`, `Branding` row buttons) | Switches tabs (`viewHierarchy` / `viewCustomizer`) for that tenant | Retain quick contextual jump + add **Preview Admin**, **Preview Student**, **Permissions**, **Verify/Approve** actions directly on institution cards/rows | Missing Preview, Permissions, and Verification workflow controls | **Integrate** full institution governance actions per row | `/api/v1/tenants/*`, permission endpoints | Low |
| `owner.html` | Register Institution -> Enabled Modules checkboxes | Saved once into `config_json.features`; never editable afterward or enforced anywhere | Centralized **Modules & Permissions Matrix** editable anytime and enforced by backend endpoints | Incomplete flow; decorative toggles | **Redesign** as dedicated Institution Permissions & Configuration tab/panel | `PUT /api/v1/tenants/{id}/permissions`, backend guards | Medium |
| `owner.html` | `White-Label Studio` | Saves `config_json` and writes `localStorage` locally | Persists branding per institution AND portals dynamically fetch `/api/v1/tenants/public/{slug}` | Portals ignore DB branding unless edited on same browser | **Integrate** server-backed branding fetch on `index.html`, `exam.html`, `student_dashboard.html`, `admin.html` | `GET /api/v1/tenants/public/{slug_or_id}` | Low |
| `owner.html` | `Global Audit Logs` & `Platform Telemetry` | Audit logs + global `/api/stats` & `/api/v1/health` | Keep Audit Logs (add tenant filter); upgrade Telemetry with per-institution activity breakdown | Missing per-institution breakdown | **Retain & Enhance** with tenant filter | `/api/v1/audit-logs`, `/api/stats` | Low |
| `admin.html` | Right-sidebar `Quick Actions` (`View All Exams`, `Manage Candidates`, `Settings`) + `View All ->` | Switches to left-sidebar views already visible 100% of the time | Replace redirect shortcuts with live **Institution Policy & Queue Alert Summary** (or quick-create / pending verification count with direct action) | Redundant navigation | **Remove** redirect shortcuts; **Integrate** live policy/alert card | `verificationQueueData`, tenant permissions | Low |
| `admin.html` | `Dashboard` (`Live Candidate Overview`) vs `Candidates -> Exam Session History` vs `Reports` | Three separate views render nearly identical `allSessions` tables | `Dashboard` = Live Active/Flagged triage table; `Candidates` = Department Student Roster & Assignment lifecycle; `Reports` = Official HTML/PDF/CSV audit exports | Duplicate functionality across `Candidates` sub-tab and `Reports` | **Consolidate**: Keep `Candidates` focused on Department Roster + Student Detail Drawer; move CSV export to `Reports` & `Dashboard` | `users.py`, `main.py` | Medium (preserve existing test flows) |
| `admin.html` | `Candidates` -> `+ Export CSV` (`#exportCandidatesCsvBtn`) | Dead button (no click listener in `admin.js`) | Generates and downloads filtered CSV export of sessions/roster (gated by `reports.export` permission) | Dead control | **Implement** real CSV export & place in `Reports` / `Dashboard` | `allSessions`, `deptStudentsCache` | Low |
| `admin.html` | `Settings` -> `Save Thresholds` (`#saveThresholdsBtn`) & Screen Share `<select>` | Dead button; inputs are never saved or loaded | Loads/persists institution proctoring thresholds (`flag_threshold`, `tab_weight`, `screen_share_required`) via backend API (gated by `settings.manage_thresholds`) | Dead control | **Implement** backend persistence in `Tenant.config_json` | `PUT /api/v1/tenants/{id}` or `/settings` | Low |
| `admin.html` | `Settings` -> `Current Admin Password` (`#saveAdminAuthBtn`) | Calls `/api/admin/password` mutating global in-memory `ADMIN_PASSWORD` for all tenants | Replace with authenticated user's **Change Own Password** (`POST /api/v1/auth/change-password`) | Security/multi-tenancy flaw | **Redesign** to use `/api/v1/auth/change-password` | `auth.py` | Low (keep `/api/admin/password` for backward test compat only) |
| `admin.html` | Teacher vs Institution Admin capabilities | Both roles see identical UI and hit shared endpoints | Respect institution Admin permission matrix & role boundaries (e.g., Teachers cannot provision/override users or change tenant settings) | Incomplete RBAC enforcement on UI & `/api/*` routes | **Enforce** backend capability dependencies + UI visibility | `require_permission(...)` | Medium |
| `index.html` | Institution Selection & Branding | Always shows generic ProctorLite unless `localStorage` exists; no institution switcher | Accept `?tenant=<slug>` (or institution selector dropdown from `/api/v1/tenants/public`) + apply institution branding, module rules, and permissions | No multi-tenant entry routing | **Enhance** with institution selector & public config hydration | `GET /api/v1/tenants/public` | Low |
| `student_dashboard.js` | `Report` button (`line 197`) | Hardcodes `&token=bETU@1310` -> fails with `401` | Opens authenticated `/api/student/sessions/{id}/report` using student Bearer token (and checks `portal.view_reports` permission) | Broken endpoint link (`401`) | **Fix** with student-scoped report endpoint | `main.py` student token auth | Low |
| `exam.html` | Coding module & screen-share checks | Always active regardless of institution config | Reads institution's enabled modules & thresholds (`coding_module`, `screen_share_capture`, `flag_threshold`) | Ignores institution capabilities | **Enforce** institution config on exam start & runtime | `Tenant.config_json` | Low |

---

## 3. Navigation Redundancy Report

| Current Item | Location | Classification | Action Taken |
|---|---|---|---|
| `Campus Admin Center` link | `owner.html` sidebar | **Case C (Broken Context-Breaking Redirect)** | Replace with **Institution Preview** (`Select Institution` modal/hub -> opens Admin Preview with persistent Exit Preview bar) |
| `Student Portal` link | `owner.html` sidebar | **Case C (Broken Context-Breaking Redirect)** | Replace with **Student Portal Preview** (scoped to selected institution, sanitized preview, Exit Preview bar) |
| `Quick Actions` widget (`View All Exams`, `Manage Candidates`, `Settings`) | `admin.html` Dashboard right column | **Case C (Redirect-Only)** | **Remove** redundant navigation card; replace with **Pending Verifications & Active Policy Summary** widget |
| `View All ->` link in Recent Activity | `admin.html` Dashboard right column | **Case C (Redirect-Only)** | Keep ONLY if linked to actionable Flagged Review or inline filter (`setDashboardFilter('flagged')`) |
| `Candidates` -> `Exam Session History` sub-tab | `admin.html` `viewCandidates` | **Case B (Duplicate of Dashboard + Reports)** | **Consolidate**: Keep `Candidates` dedicated to **Department Roster & Student Assignment** (with click-to-inspect student history); consolidate session CSV export & session report downloads in `Reports` |
| `Hierarchy` & `Branding` buttons on Institutions table | `owner.html` `viewInstitutions` | **Case E (Cross-Module Workflow)** | Keep contextual deep-links AND add **Permissions**, **Preview Admin**, **Preview Student** contextual actions |

---

## 4. Critical Evaluation & Architectural Recommendations

### 4.1 Why Impersonation-Free Preview Must Not Issue Admin Tokens
- **Risk of Impersonation:** Issuing a temporary `super_admin` token or swapping `sessionStorage` tokens breaks audit attribution (an Owner action looks like an Admin action), exposes token-fixation vectors, and destroys the Owner's active dashboard state.
- **Recommended Solution — Context Header + Preserved Owner Shell:**
  1. **Backend Identity Remains `owner`:** Owner authenticates once via `/api/v1/auth/login` (`role = "owner"`). Every API call continues to send `Authorization: Bearer <owner_jwt>`.
  2. **Explicit Preview Headers:**
     - `X-Preview-Tenant-ID: <tenant_id>` — scopes read/inspection data strictly to `<tenant_id>`. Ignored/rejected (`403`) if sent by any non-`owner` account.
     - `X-Preview-Mode: read_only | authorized_action` — defaults to **`read_only`** so every `POST`/`PUT`/`PATCH`/`DELETE` mutation is **blocked with `403 Read-Only Preview`** unless the Owner explicitly toggles/confirms **"Authorized Owner Action"** (which logs `preview_tenant_id` and `owner_preview_override: true` in `AuditLog`).
  3. **Frontend Context Preservation:**
     - `owner.html` keeps the top Owner Governance shell, active navigation state, and scroll/filter memory intact.
     - Selecting **Admin Preview** or **Student Preview** opens the Institutional Preview Banner (`Previewing: <Institution Name> (<slug>) • Read-Only / Authorized Mode | Switch to Student View | Exit Preview`) and mounts the real `admin.html?preview_tenant=<id>` or `index.html?preview_tenant=<id>&preview_role=student` inside a clean full-height preview frame communicating via `postMessage` / `sessionStorage` preview envelope — guaranteeing **zero duplicate portal code** while completely preserving Owner navigation and session state.

### 4.2 Unifying `tenant_id` Across `exams` and `sessions` Now
- Before Admin Preview or Institution-scoped Admin controls can work accurately, `exams` and `sessions` in `db.py` MUST add a nullable/backfilled `tenant_id` column (defaulting existing seeded records to `apex`) and `verify_admin_token` in `main.py` MUST resolve a `CallerContext(user, role, tenant_id, is_preview, preview_mode)` object!
- Otherwise, previewing **Horizon State University** would show **Apex Institute** exams and sessions — violating multi-tenant isolation.

### 4.3 Granular Permission Model (Owner Controls vs Admin vs Student Capabilities)
Permissions will be stored in `Tenant.config_json["permissions"]` (plus `Tenant.config_json["modules"]`) with sane defaults, edited via a dedicated **Permissions & Capabilities** interface in `owner.html`, and enforced via FastAPI dependencies (`require_capability(...)`):

1. **Institution Modules (Enabled/Disabled by Owner):**
   - `live_monitoring` — Live webcam grid & remote proctor telemetry
   - `verification_queue` — Biometric ID & face onboarding approval queue
   - `department_roster` — Department student directory & email assignment
   - `coding_module` — Python coding sandbox questions
   - `screen_share_capture` — Mandatory screen share & tab-switch capture
   - `audit_reports` — HTML/PDF audit reports & CSV data exports
2. **Administrator Capabilities (`permissions.admin`):**
   - `exams.manage` — Create & delete exams/quizzes
   - `students.assign` — Assign students by department, reset 10-char passwords, suspend/activate
   - `verification.review` — Approve, reject, or request re-capture on onboarding queue
   - `proctoring.remote_actions` — Warn, pause, or terminate live sessions
   - `proctoring.override_verdict` — Flag session or clear cheating flag
   - `reports.export` — Download HTML/PDF reports & CSV exports
   - `settings.manage` — Update institution proctoring thresholds & branding settings
3. **Student Capabilities (`permissions.student`):**
   - `portal.dashboard` — View exam history & score KPIs
   - `portal.reports` — View/download own integrity reports & violation timelines
   - `portal.profile_edit` — Fill/update missing student profile details
   - `portal.unassigned_entry` — Allow new/unassigned emails to enter Verification Queue (vs strict pre-assigned roster only)

### 4.4 Student Portal Preview Safety
- When the Owner previews **Student Portal** for a selected institution:
  - Uses `GET /api/v1/tenants/public/{tenant_id}` + `X-Preview-Tenant-ID` to display that institution's exact title, logo, accent color, enabled modules, disabled-module indicators, and real published exam catalog.
  - Uses a clearly badged **Representative Preview Candidate** (`preview.student@<slug>.edu` — read-only synthetic state) so the Owner **never reads, impersonates, or mutates any real student's personal account, password, or biometric files**.

---

## 5. Harmonized Implementation Mapping (Zero-Rework Integration into `03_MASTER_IMPLEMENTATION_PLAN.md`)

> **Execution Strategy:** Rather than patching legacy SQLite `db.py` temporarily or building the UX twice (HTML now + React later), Steps 1–2 execute inside **Master Phase 2 (Unified Supabase DB)** and Steps 3–6 execute inside **Master Phase 4 (`frontend-react/` Top-to-Bottom)** while keeping `frontend/*.html` intact as the working fallback (patching only the broken `bETU@1310` report link in Phase 2).

| Step | Master Phase Alignment | Scope | Key Files | Dependencies | Risk & Mitigation |
|---|---|---|---|---|---|
| **Step 1** | **Master Phase 2** *(Backend Unification)* | **Unified SQLAlchemy `tenant_id` Scoping, Preview `CallerContext` & `bETU@1310` Fix** | `core/tenants.py`, `models/`, `main.py`, `routers/verification.py`, `routers/users.py`, `frontend/student_dashboard.js` | Supabase DB pooler URI in `.env` | Risk: existing tests calling `/api/login` without `tenant_id`. Mitigation: default unassigned legacy rows/requests to `apex`; run full `pytest` after step. |
| **Step 2** | **Master Phase 2** *(Permissions API)* | **Institutional Modules & Granular Permissions API + `require_capability` Enforcement** | `routers/tenants.py`, `routers/coding.py`, `routers/users.py`, `routers/verification.py`, `main.py` | Step 1 | Risk: Owner vs Admin vs Teacher permission conflicts. Mitigation: Owner retains override only when `X-Preview-Mode: authorized_action` is explicitly enabled; all changes logged in `AuditLog`. |
| **Step 3** | **Master Phase 4 (Level 1)** | **Owner Console: Institution Selector, Verification, Permissions Studio & Preview Shell** | `frontend-react/` (Owner Studio, preserving `style.css` Obsidian/Bronze tokens) | Master Phase 2 & 3 | Risk: preview state bleed across tenants. Mitigation: explicit `X-Preview-Tenant-ID` + scoped preview state cleared cleanly on **Exit Preview**. |
| **Step 4** | **Master Phase 4 (Levels 2 & 3)** | **Admin & Teacher Consoles: Preview Support, RBAC UI & Redundancy Cleanup** | `frontend-react/` (Admin & Teacher Views, replacing `admin.html` / `admin.js`) | Steps 1–3 | Risk: hidden vs dead buttons. Mitigation: wire real thresholds/settings persistence and CSV exports; gate Teacher vs Admin capabilities; omit redirect-only `Quick Actions`. |
| **Step 5** | **Master Phase 4 (Level 4)** | **Student Portal, Dashboard & Exam Room: Multi-Tenant Config, Student Preview, MediaPipe & Pyodide** | `frontend-react/` (Student Portal + Exam Room) | Steps 1–3 | Risk: student isolation & timer drift. Mitigation: authenticated `/api/student/sessions/{id}/report`, representative Student Preview only, 7-strike tab rule + disabled audio + server `started_at + duration_mins` check. |
| **Step 6** | **Master Phase 4 & 5** | **Responsive Mobile/Tablet Pass & Full Regression Suite** | `frontend-react/` CSS/layout + `tests/test_preview_and_permissions.py` | Steps 1–5 | Verify `pytest` (all 53+ existing tests + new security/preview/permission tests), `npm run build`, and desktop/mobile viewports. |
