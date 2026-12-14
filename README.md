# ProctorLite

Lightweight webcam-based online exam proctoring web application using computer vision.

## Setup & Download Models

1. Create a virtual environment and install dependencies:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   pip install -r requirements-ml.txt
   ```

2. Download `face_landmarker.task` into `models/`:
   - **curl (Linux/macOS/Windows PowerShell)**:
     ```bash
     curl -L -o models/face_landmarker.task https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
     ```
   - **PowerShell**:
     ```powershell
     Invoke-WebRequest -Uri "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task" -OutFile "models/face_landmarker.task"
     ```

3. Configure Environment Variables:
   ```bash
   cp .env.example .env
   ```

## Running ProctorLite

### Dual-Portal Run (Recommended)
Run both Student and Admin services simultaneously on dedicated ports:
```bash
python run_servers.py
```
- **Student Portal & Dashboard**: [[http://localhost:8000](https://aegivon-proctor.vercel.app/student)]
- **Admin Proctoring Dashboard**: [http://localhost:8001](http://localhost:8001)

### Independent Server Commands
- **Student Portal (Port 8000)**:
  ```bash
  python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
  ```
- **Admin Dashboard (Port 8001)**:
  ```bash
  python -m uvicorn backend.app.admin_main:app --host 127.0.0.1 --port 8001
  ```

### Credentials & Access
- **Admin Password**: `bETU@1310` (or `ADMIN_PASSWORD` in `.env`)
- **Demo Students**:
  - `alex@example.com` / `STU-1001` (Alex Johnson)
  - `priya@example.com` / `STU-1002` (Priya Sharma)

### Tests
```bash
pytest -q
```
