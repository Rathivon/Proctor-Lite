FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /app

# Minimal OS libraries required for opencv-python-headless, psycopg2, and health probes
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Lean production dependencies (browser MediaPipe WASM + Pyodide run client-side)
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend, migrations, and static fallback frontend
COPY alembic.ini ./
COPY alembic ./alembic
COPY backend ./backend
COPY frontend ./frontend
COPY run_servers.py ./

RUN adduser --disabled-password --gecos "" proctoruser \
    && mkdir -p /app/evidence /app/reports \
    && chown -R proctoruser:proctoruser /app

USER proctoruser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD sh -c "curl -f http://127.0.0.1:${PORT:-8000}/api/v1/health || exit 1"

# Apply pending Alembic schema migrations then start unified FastAPI + WebSocket server
CMD ["sh", "-c", "alembic upgrade head && uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
