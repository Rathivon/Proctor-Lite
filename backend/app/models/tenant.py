import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Boolean, DateTime, JSON, Integer
from sqlalchemy.orm import relationship
from backend.app.core.database import Base

class Tenant(Base):
    __tablename__ = "tenants"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(120), nullable=False)
    slug = Column(String(50), unique=True, index=True, nullable=False)
    domain = Column(String(120), unique=True, index=True, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    max_students = Column(Integer, default=500, nullable=False)
    license_expires_at = Column(DateTime, nullable=True)
    
    # White-label branding & feature configuration JSON
    # Stores: logo_url, favicon_url, primary_color, secondary_color, font_family,
    # institution_code, feature_flags (live_video, coding_module, screen_share),
    # proctoring_thresholds override
    config_json = Column(JSON, default=dict, nullable=False)

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    users = relationship("User", back_populates="tenant", cascade="all, delete-orphan")
    classes = relationship("AcademicClass", back_populates="tenant", cascade="all, delete-orphan")
    exams = relationship("ExamModel", back_populates="tenant", cascade="all, delete-orphan")
    audit_logs = relationship("AuditLog", back_populates="tenant", cascade="all, delete-orphan")
