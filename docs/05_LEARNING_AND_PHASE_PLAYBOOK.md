# ProctorLite — Phase-Wise Learning & Implementation Playbook

**Updated:** `2026-12-13T02:47:54+05:30`  
**Goal:** Upgrade ProctorLite from a **4.2 / 10 prototype** to an **8.0–8.5 / 10 global production SaaS** while teaching you every concept step by step.

---

## Learning & Execution Map

```mermaid
flowchart TD
    P1["Phase 1: Security, Hierarchy & 10-Char Password Engine<br/>(JWT, Argon2id, Owner > Admin > Teacher > Student)"]
    P1 --> P2["Phase 2: Unified Supabase PostgreSQL<br/>(SQLAlchemy + Alembic + Tenant Isolation + Timer)"]
    P2 --> P3["Phase 3: Upstash Redis & Cloudflare R2<br/>(Pub/Sub, TTL Cooldowns, S3/R2 Storage)"]
    P3 --> P4["Phase 4: Top-to-Bottom React + Vite & Browser WASM<br/>(Owner -> Admin -> Teacher -> Student, MediaPipe, Pyodide)"]
    P4 --> P5["Phase 5: Docker Compose, Local K8s Lab & Cloud Launch<br/>(Render + Vercel + Docker Desktop Kubernetes)"]
```

---

## Phase 1 — Security Hardening, Hierarchy & 10-Char Passwords
*What You Learn:* Signed JWTs vs. static strings, why prefix checks (`adm_`) are backdoors, Argon2id hashing, strict RBAC (`403` vs `401`), and audit trails (`AuditLog`).
*What We Verify:* Forged tokens fail (`401`), cross-institution overrides fail (`403`), 10-char password generation + top-down override works cleanly, and Admin/Owner login modals replace hardcoded JS secrets.

## Phase 2 — Unified Database (Supabase PostgreSQL) & Integrity
*What You Learn:* Why raw SQLite splits break multi-tenancy, SQLAlchemy ORM modeling, Alembic migrations on Supabase PostgreSQL, and server-side exam deadline checks.
*What We Verify:* All tables live cleanly in Supabase Postgres; Apex cannot read Horizon exams/sessions; expired submissions are caught server-side.

## Phase 3 — Upstash Redis & Cloudflare R2 (Stateless Scaling)
*What You Learn:* Why RAM fails across 2+ containers, Redis TTL + Pub/Sub over `rediss://`, and private S3/R2 object storage via `boto3` + local MinIO.
*What We Verify:* Running 2 Uvicorn processes with Redis + R2/MinIO delivers live WebSockets, image previews, and HTML/PDF report thumbnails across processes.

## Phase 4 — Top-to-Bottom React + Vite, MediaPipe WASM & Pyodide
*What You Learn:* Porting `style.css` verbatim into modular React + TypeScript (`zero visual changes`), offloading MediaPipe CV and Python `Pyodide` WebAssembly to the student browser (`>90%` server CPU savings), and building top-to-bottom (`Owner -> Admin -> Teacher -> Student`).
*What We Verify:* `npm run build` passes cleanly and every dashboard role works end-to-end with identical visual styling.

## Phase 5 — Docker Compose, Local Kubernetes Lab & Global Deploy
*What You Learn:* Multi-container Compose networking (`api`, `postgres`, `redis`, `minio`), Kubernetes Pods/Deployments/Services/Probes/HPA tested locally on Docker Desktop Kubernetes at `$0`, and deploying Render + Vercel.
*What We Verify:* `docker compose up`, `kubectl apply -f k8s/` pod auto-healing, and live global Vercel + Render end-to-end walkthrough pass.
