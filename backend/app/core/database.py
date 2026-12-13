import os
from typing import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from backend.app.config import settings

# Configure engine with dialect-specific options
connect_args = {}
engine_kwargs = {}

if settings.DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}
else:
    # Lean PostgreSQL pool tailored for Supabase Session Pooler & 512 MB Render containers
    engine_kwargs = {
        "pool_size": 5,
        "max_overflow": 5,
        "pool_recycle": 300,
        "pool_pre_ping": True,
    }

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    echo=settings.DB_ECHO,
    **engine_kwargs
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db_models():
    """Create all tables in the configured database and perform lightweight column migrations."""
    # Ensure all models are imported before creating tables
    import backend.app.models.tenant
    import backend.app.models.user
    import backend.app.models.audit
    import backend.app.models.class_model
    import backend.app.models.exam
    import backend.app.models.session
    Base.metadata.create_all(bind=engine)

    # Lightweight auto-migration for existing dev/test databases
    try:
        from sqlalchemy import inspect, text
        inspector = inspect(engine)
        if "student_profiles" in inspector.get_table_names():
            columns = [c["name"] for c in inspector.get_columns("student_profiles")]
            with engine.connect() as conn:
                if "face_encoding_json" not in columns:
                    conn.execute(text("ALTER TABLE student_profiles ADD COLUMN face_encoding_json TEXT"))
                if "device_info_json" not in columns:
                    conn.execute(text("ALTER TABLE student_profiles ADD COLUMN device_info_json TEXT"))
                conn.commit()
    except Exception as e:
        print(f"[WARN] Auto-migration check: {e}")
