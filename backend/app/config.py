import os
from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_IS_VERCEL = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))
_WRITABLE_DIR = "/tmp/proctorlite_data" if _IS_VERCEL else _BASE_DIR
if _IS_VERCEL:
    os.makedirs(_WRITABLE_DIR, exist_ok=True)
_DEFAULT_V3_DB = os.path.join(_WRITABLE_DIR, "proctorlite_v3.db").replace("\\", "/")
_DEFAULT_V2_DB = os.path.join(_WRITABLE_DIR, "proctorlite.db").replace("\\", "/")

class Settings(BaseSettings):
    # App
    APP_NAME: str = "ProctorLite"
    APP_VERSION: str = "3.0.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    PORT: int = 5000
    HOST: str = "0.0.0.0"
    CORS_ORIGINS: List[str] = ["*"]

    # Security
    SECRET_KEY: str = Field(
        default="3c726e39fe5378505df90689879db97fe2c2be12c4834d8c7c2ce67d2370a1ba",
        description="Cryptographic secret key for signing JWT tokens"
    )
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL", f"sqlite:///{_DEFAULT_V3_DB}")
    DB_ECHO: bool = False
    db_path: str = os.getenv("SQLITE_DB_PATH", _DEFAULT_V2_DB)

    # Redis
    REDIS_URL: Optional[str] = None

    # Storage
    STORAGE_BACKEND: str = "local"
    STORAGE_DIR: str = "evidence"
    MINIO_ENDPOINT: Optional[str] = "localhost:9000"
    MINIO_ACCESS_KEY: Optional[str] = "minioadmin"
    MINIO_SECRET_KEY: Optional[str] = "minioadmin"
    MINIO_BUCKET_NAME: str = "proctorlite-evidence"
    MINIO_SECURE: bool = False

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

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
Config = Settings
config = settings
