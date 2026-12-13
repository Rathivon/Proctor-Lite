# ProctorLite — Docker, Kubernetes & Cloud Clean-Database Guide

**Updated:** `2026-12-13T21:10:00+05:30`

---

## 1. Local Demo vs. Clean Cloud Database Guarantee

ProctorLite automatically keeps your **cloud production database completely clean** while keeping **local Docker / dev testing pre-loaded with sample universities**:

| Environment | `SEED_SAMPLE_DATA` | What Gets Created on Startup |
| :--- | :---: | :--- |
| **Local SQLite / Docker Compose (`docker-compose.yml`)** | `true` | Platform Owner + Sample Universities (`Apex`, `Horizon`) + Demo Students + Sample Exams (`CS101`, `AI201`, `DATA301`, `MATH101`) |
| **Cloud Supabase / Render / Kubernetes (`ENVIRONMENT=production`)** | `false` *(default whenever `ENVIRONMENT=production` or `DATABASE_URL` points to Supabase)* | **Only** your Platform Owner account (`OWNER_EMAIL` + `OWNER_PASSWORD`). **Zero** fake institutions, students, or sample exams! |

*(To reset Supabase back to Owner-only anytime, run `python -m backend.app.core.clean_cloud_db`.)*

---

## 2. Running the Full Stack Locally with Docker Compose

Ensure **Docker Desktop** is open, then run inside `proctorlite/`:

```powershell
# Build & start FastAPI + PostgreSQL 16 + Redis 7 + MinIO S3 + React Vite UI
docker compose up --build
```

- **React + Vite UI:** `http://localhost:5173` (add `?portal=owner` for Owner Studio or `?portal=admin` for Campus Admin)
- **FastAPI Backend & Health Probe:** `http://localhost:8000/api/v1/health`
- **MinIO S3 Console (Local R2):** `http://localhost:9002` (`minioadmin` / `minioadmin`)

To stop containers while keeping local sample data (`--volumes` resets local DB too):
```powershell
docker compose down
```

---

## 3. Kubernetes Explained in Plain English (`k8s/` Folder)

Think of **Docker** as building one shipping container with your app inside. **Kubernetes (K8s)** is the automated port manager that runs and heals multiple copies of that container:

| Manifest File | Plain-English Role |
| :--- | :--- |
| `k8s/00-namespace.yaml` | Creates an isolated folder (`proctorlite`) inside the cluster. |
| `k8s/01-configmap.yaml` | Non-secret settings (`ENVIRONMENT=production`, `SEED_SAMPLE_DATA=false`, retention days). |
| `k8s/02-secret.example.yaml` | Template for `.env` secrets (`DATABASE_URL`, `REDIS_URL`, `S3_*`, `SECRET_KEY`). |
| `k8s/03-deployment.yaml` | Keeps 2 pods running, restarts unhealthy ones (`/api/v1/health`), caps RAM at `512Mi`. |
| `k8s/04-service.yaml` | Stable internal/external LoadBalancer IP distributing traffic across healthy pods. |
| `k8s/05-ingress.yaml` | Routes WebSockets (`/ws`) & API traffic from `proctorlite.local` into the Service. |
| `k8s/06-hpa.yaml` | Auto-scales pods from 1 to 5 if CPU usage passes 70%. |

### Test Locally on Docker Desktop Kubernetes
1. Open **Docker Desktop -> Settings -> Kubernetes -> Enable Kubernetes -> Apply & Restart**.
2. Build the local image:
   ```powershell
   docker build -t proctorlite-api:latest .
   ```
3. Apply manifests (loading secrets safely from `.env` without editing YAML secrets):
   ```powershell
   kubectl apply -f k8s/00-namespace.yaml
   kubectl apply -f k8s/01-configmap.yaml
   kubectl -n proctorlite create secret generic proctorlite-secrets --from-env-file=.env
   kubectl apply -f k8s/03-deployment.yaml
   kubectl apply -f k8s/04-service.yaml
   kubectl apply -f k8s/05-ingress.yaml
   kubectl apply -f k8s/06-hpa.yaml
   ```
4. Check running pods:
   ```powershell
   kubectl -n proctorlite get pods,svc
   ```

---

## 4. `$0` Cloud Production Launch (`Render` + `Vercel`)

1. **Backend on Render:**
   - Connect `Rathivon/Proctor-Lite` (**Root Directory:** leave blank / `.`, **Environment: Docker**).
   - Set env vars in Render Dashboard (`ENVIRONMENT=production`, `SEED_SAMPLE_DATA=false`, `STORAGE_BACKEND=s3`, `SECRET_KEY`, `DATABASE_URL` with `?sslmode=require`, `REDIS_URL`, `S3_ENDPOINT`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_BUCKET_NAME=proctorlite-evidence`, `OWNER_EMAIL`, `OWNER_PASSWORD`).
   - Health Check Path: `/api/v1/health`.
2. **Frontend on Vercel:**
   - Import `Rathivon/Proctor-Lite`, set **Root Directory** to `frontend-react`, Framework **Vite**, and set `VITE_API_URL=https://<your-render-service>.onrender.com`.
