# ProctorLite — Layman's Guide to Stacks, Free Hosting, Docker, Redis & Kubernetes

This document explains every piece of infrastructure in plain English, clarifies common misconceptions (especially around **Vercel** and **Kubernetes**), and presents **3 complete architectural options** to run ProctorLite at **$0 cost** or scale into an **organization-grade global platform**.

---

## 1. Plain-English Glossary: What Each Piece Actually Does

### Frontend (What the Student & Admin See in Their Browser)
- **What you have now:** Vanilla HTML + CSS + JavaScript (`index.html`, `exam.html`, `admin.html`, `owner.html`, `student_dashboard.html`).
- **Verdict:** You do **NOT** need to rewrite the frontend in React/Next.js just to deploy globally! Plain HTML/CSS/JS loads faster, has zero build bugs, and can be hosted **for free forever** on Cloudflare Pages or Vercel Edge CDN worldwide. *(Optional later: upgrade to Next.js/React only if the UI team wants component state management.)*

### Backend (The Brain & API Server)
- **What you have now:** Python **FastAPI** (`backend/app/main.py`).
- **Verdict:** **Keep FastAPI!** It is industry-standard, ultra-fast, natively supports async REST APIs + WebSockets, and shares Python natively with OpenCV/AI tools. Just clean up the legacy `admin_main.py` duplicate and unify everything cleanly inside `main.py` + `routers/`.

### Database (Permanent Memory)
- **What you have now:** Two separate local SQLite files (`proctorlite.db` + `proctorlite_v3.db`).
- **Why SQLite fails at global scale:** SQLite is just a file on one computer's hard drive. If 200 students submit answers at the same second, SQLite locks up, and cloud hosts delete local disk files on restarts.
- **Recommended Free Stack:** **PostgreSQL** (specifically **Neon** or **Supabase** free tiers). Unifying all tables (`tenants`, `users`, `exams`, `sessions`, `events`, `audit_logs`) into PostgreSQL makes the whole app work from anywhere on Earth.

### Object Storage (Evidence Photos & ID Cards)
- **Why local `evidence/` fails:** Just like SQLite, saving `.jpg` photos on the server's disk vanishes on redeploys and cannot be shared across multiple servers.
- **Recommended Free Stack:** **Cloudflare R2** (10 GB free/month, **$0 bandwidth/egress cost**) or **Supabase Storage** (1 GB free). Works with the exact same S3/MinIO pattern already stubbed in `docker-compose.yml`!

### Redis (Short-Term Shared Memory & Live Messenger — Do You Need It?)
- **In simple words:** Imagine 3 cashiers (3 backend containers) working at the same store. PostgreSQL is the filing cabinet in the back room (slow if checked 10 times a second). **Redis** is a shared whiteboard on the wall between all 3 cashiers:
  - Cashier 1 writes: *"Student #42 is logged in, token = xyz"* or *"Latest webcam frame from Student #42"* or *"Warning cooldown active for 8s"*.
  - When an Admin connects to Cashier 2, Redis Pub/Sub forwards live alerts/frames from Cashier 1 to Cashier 2 in milliseconds!
- **When you need it:**
  - Running **1 container** for small tests? Optional (in-memory works for 1 container, though login tokens still vanish on restart).
  - Running **2+ containers** (Kubernetes / scaled cloud) OR needing persistent login sessions & rate limiting? **Required.**
- **Free Setup:** **Upstash Redis** (serverless Redis with a generous free tier, works over HTTPS/TLS with zero server maintenance) or a Redis container inside Docker locally.

### Docker (Packaging the App So It Runs Identically Everywhere)
- **In simple words:** Instead of saying *"It works on my Windows laptop, why did it crash on the Linux cloud server?"*, **Docker** packs your code + Python 3.11 + OpenCV + libraries into one sealed **shipping container** (an Image).
- **Docker Compose (`docker-compose.yml`):** A single command (`docker compose up`) that starts all your containers together on your laptop or on one VM: `[API Container] + [PostgreSQL Container] + [Redis Container] + [MinIO Storage Container]`.
- You already have a `Dockerfile` and `docker-compose.yml` in this repo — they just need minor alignment with the unified codebase!

### Kubernetes (K8s) — Plain-English Explanation & Reality Check
You mentioned: *"never used - just heard it manages containers - don't know how."* Here is the honest truth:

- **What Kubernetes is:** If Docker is a **shipping container**, Kubernetes is a **robot port crane** that manages **dozens or hundreds of servers** automatically:
  - If traffic spikes from 100 to 10,000 students, K8s spins up 20 extra API containers automatically.
  - If one container crashes at 3 AM, K8s restarts it in seconds.
  - When you push an update, K8s swaps containers one by one with **zero downtime**.
- **Crucial Clarification (Common Confusion!):**
  1. **Kubernetes is NOT free in the cloud** (managed K8s on AWS EKS / GCP GKE / Azure AKS charges ~$70–$150+/month just for cluster overhead/load balancers, before counting compute!).
  2. **You do NOT need Kubernetes to run Docker in production** for a showcase or early global org rollout. A single container PaaS or Docker VM handles thousands of users without K8s complexity.
  3. **HOWEVER, you CAN learn and test Kubernetes 100% for free locally** using **k3d / Minikube / Kind / Docker Desktop K8s** on your own computer, AND you can keep clean `k8s/` manifests (`Deployment`, `Service`, `ConfigMap`, `Ingress`, `HPA`) in the repo so any university/enterprise DevOps team can deploy ProctorLite onto their existing K8s cluster on Day 1!

---

## 2. Brainstorm: 3 Architecture Options for Your Goals

### Option A: Zero-Cost Global Showcase + Smart Client-Side CV (Best for $0 Global Testing)
- **Frontend:** Cloudflare Pages or Vercel (Free global CDN)
- **Backend:** Render / Koyeb Free Container OR **Hugging Face Spaces (Free 16 GB Docker Space)** OR **Oracle Cloud Always Free VM (4 ARM cores, 24 GB RAM)**
- **Database:** **Neon** or **Supabase** (Free managed PostgreSQL)
- **Cache / PubSub:** **Upstash Redis** (Free tier)
- **File Storage:** **Cloudflare R2** (10 GB free, $0 egress)
- **Coding Sandbox:** **Pyodide (WebAssembly Python right inside the student's browser!)** — zero server CPU cost & zero security risk to your server!
- **CV Proctoring:** Run **MediaPipe Face/Gaze in Browser (JS/WASM)** + send compact violation alerts & JPEG snapshots to backend; optionally keep YOLOv8 phone check on server when running on HF Spaces / Oracle VM.

✅ **Pros:** Truly $0/month, globally fast, handles hundreds of simultaneous test-takers because browser handles code execution + face landmarks, persistent Postgres + R2 storage.  
❌ **Cons:** Requires migrating `db.py` to SQLAlchemy/Postgres, moving client CV + Pyodide logic, and setting up free Neon/Upstash/R2 accounts.  
📊 **Effort:** Medium–High (best long-term ROI)

---

### Option B: Docker-First Unified Monolith + Local Kubernetes Manifests (Best for Learning K8s + Org Self-Hosting)
- **Local & Enterprise Stack:** `docker-compose.yml` + `k8s/` Helm/YAML manifests (`FastAPI` + `PostgreSQL` + `Redis` + `MinIO`)
- **Free Global Showcase:** Deploy the exact same `Dockerfile` to **Oracle Cloud Always Free VM** (runs Docker Compose or lightweight **K3s** single-node Kubernetes completely free!) or **Hugging Face Spaces (Docker)**
- **CV & Coding:** Keeps Python CV (`MediaPipe` + `YOLOv8` on server) & isolated coding runner container.

✅ **Pros:** 100% self-contained, zero vendor lock-in, directly teaches you Docker + Kubernetes hands-on, and universities love receiving a `docker compose up` + `k8s/` bundle they can host on their own servers.  
❌ **Cons:** Server-side CV + coding uses more RAM/CPU per student; Oracle Cloud requires card verification for free-tier account creation (never charged unless upgraded).  
📊 **Effort:** Medium

---

### Option C: Quick Patch on Current Setup (Minimal Rewrite, Fast Demo Only)
- Fix security holes + merge `db.py` into SQLite/Postgres + deploy single container on Render/HF Spaces + Vercel static frontend.
- Keep server-side OpenCV Haar only, skip Redis & Kubernetes for now.

✅ **Pros:** Fastest path to a working online URL (1–2 days).  
❌ **Cons:** Does not scale well globally under concurrent load, no Redis horizontal scaling, no K8s artifacts.  
📊 **Effort:** Low

---

## 3. Recommendation

**Combine Option A + Option B's K8s portability:**
1. **Fix the core app & security first** (remove auth bypasses, unify `db.py` + `models/` onto PostgreSQL, fix `owner.html`, harden exam timer & verification flow).
2. **Use Free Managed Cloud Services for the Global Showcase** (**Cloudflare Pages / Vercel** for frontend + **Neon Postgres** + **Upstash Redis** + **Cloudflare R2** + **Docker container** on Render / HF Spaces / Oracle Always Free).
3. **Move heavy browser-capable tasks off the free CPU** where possible (especially **Pyodide** for Python coding questions so untrusted user code runs safely in the student's browser instead of your server!).
4. **Include clean `docker-compose.yml` + beginner-friendly `k8s/` manifests** (tested locally with Minikube/Kind/Docker Desktop K8s) so you learn Kubernetes safely for free and give global organizations production K8s deployment files.
