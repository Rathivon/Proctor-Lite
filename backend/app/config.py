import json
import os
import sys
from typing import List, Optional, Union
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_IS_VERCEL = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))
_IS_PYTEST = ("pytest" in sys.modules) or bool(os.getenv("PYTEST_CURRENT_TEST"))
_WRITABLE_DIR = "/tmp/proctorlite_data" if _IS_VERCEL else _BASE_DIR
if _IS_VERCEL:
    os.makedirs(_WRITABLE_DIR, exist_ok=True)
_DEFAULT_V3_DB = os.path.join(_WRITABLE_DIR, "proctorlite_v3.db").replace("\\", "/")
_DEFAULT_V2_DB = os.path.join(_WRITABLE_DIR, "proctorlite.db").replace("\\", "/")


def _normalize_database_url(raw_url: str) -> str:
    """Normalize Postgres schemes for psycopg2 and enforce sslmode=require for Supabase."""
    url = (raw_url or "").strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg2://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    if "supabase.com" in url and "sslmode=" not in url:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}sslmode=require"
    return url

class Settings(BaseSettings):
    # App
    APP_NAME: str = "ProctorLite"
    APP_VERSION: str = "3.0.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    PORT: int = 5000
    HOST: str = "0.0.0.0"
    CORS_ORIGINS: Union[List[str], str] = ["*"]

    @property
    def cors_origins_list(self) -> List[str]:
        raw = self.CORS_ORIGINS
        if isinstance(raw, list):
            return [str(o).strip() for o in raw if str(o).strip()] or ["*"]
        text = str(raw or "").strip()
        if not text:
            return ["*"]
        if text.startswith("["):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    return [str(o).strip() for o in parsed if str(o).strip()] or ["*"]
            except Exception:
                pass
        return [item.strip() for item in text.split(",") if item.strip()] or ["*"]

    # Security
    SECRET_KEY: str = Field(
        default="3c726e39fe5378505df90689879db97fe2c2be12c4834d8c7c2ce67d2370a1ba",
        description="Cryptographic secret key for signing JWT tokens"
    )
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL", f"sqlite:///{_DEFAULT_V3_DB}")
    DB_ECHO: bool = False
    db_path: str = os.getenv("SQLITE_DB_PATH", _DEFAULT_V2_DB)

    # Redis
    REDIS_URL: Optional[str] = None

    # Storage (supports both S3_* for Cloudflare R2 and MINIO_* locally)
    STORAGE_BACKEND: str = "local"
    STORAGE_DIR: str = "evidence"
    S3_ENDPOINT: Optional[str] = None
    S3_ACCESS_KEY_ID: Optional[str] = None
    S3_SECRET_ACCESS_KEY: Optional[str] = None
    S3_BUCKET_NAME: str = "proctorlite-evidence"
    S3_REGION: str = "auto"
    MINIO_ENDPOINT: Optional[str] = "localhost:9000"
    MINIO_ACCESS_KEY: Optional[str] = "minioadmin"
    MINIO_SECRET_KEY: Optional[str] = "minioadmin"
    MINIO_BUCKET_NAME: str = "proctorlite-evidence"
    MINIO_SECURE: bool = False

    # Free-tier auto-retention & memory limits (prevents DB / Redis / R2 / RAM bloat)
    RETENTION_DAYS_EVENTS: int = 30
    RETENTION_DAYS_SESSIONS: int = 90
    RETENTION_DAYS_AUDIT_LOGS: int = 180
    RETENTION_DAYS_EVIDENCE: int = 15
    RETENTION_DAYS_REJECTED_VERIFICATION: int = 7
    RETENTION_INTERVAL_MINUTES: int = 360
    LIVE_FRAME_TTL_SECONDS: int = 15
    MAX_LIVE_FRAMES_RAM: int = 100
    MAX_EVENT_ROWS_PER_SESSION: int = 200

    # AI & Risk Thresholds (matching both v2 detectors & v3 pipeline)
    face_absent_seconds: float = 3.0
    face_absent_weight: float = 3.0
    multi_face_seconds: float = 2.0
    multi_face_weight: float = 5.0
    head_turn_yaw_deg: float = 30.0
    head_turn_pitch_deg: float = 25.0
    head_turn_seconds: float = 3.0
    head_turn_weight: float = 2.0
    gaze_h_low: float = 0.35
    gaze_h_high: float = 0.65
    gaze_seconds: float = 4.0
    gaze_weight: float = 1.5
    phone_conf: float = 0.65
    phone_consecutive_frames: int = 3
    phone_weight: float = 15.0
    cooldown_seconds: float = 10.0
    smoothing_window: int = 5
    flag_threshold: float = 15.0
    calibration_seconds: float = 5.0
    phone_every_n_frames: int = 2

    # Initial Platform Owner Account
    OWNER_EMAIL: str = "owner@proctorlite.com"
    OWNER_PASSWORD: str = "OwnerMaster2026!"
    admin_password: Optional[str] = None
    SEED_SAMPLE_DATA: Optional[bool] = None

    @property
    def is_production(self) -> bool:
        return (self.ENVIRONMENT or "").strip().lower() == "production"

    @property
    def seed_sample_data_enabled(self) -> bool:
        """
        Seeds demo universities/exams ONLY for local development & pytest runs.
        Cloud PostgreSQL (Supabase) and production start completely clean with
        only the Platform Owner bootstrap account unless SEED_SAMPLE_DATA=true.
        """
        if ("pytest" in sys.modules) or os.getenv("PYTEST_CURRENT_TEST"):
            return True
        if self.SEED_SAMPLE_DATA is not None:
            return bool(self.SEED_SAMPLE_DATA)
        if self.is_production:
            return False
        if "supabase.com" in (self.DATABASE_URL or "").lower():
            return False
        return True

    model_config = SettingsConfigDict(
        env_file=None if _IS_PYTEST else os.path.join(_BASE_DIR, ".env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
settings.DATABASE_URL = _normalize_database_url(settings.DATABASE_URL)
Config = Settings
config = settings
