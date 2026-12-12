import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Boolean, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from backend.app.core.database import Base

class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id = Column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    email = Column(String(120), nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    full_name = Column(String(120), nullable=False)
    role = Column(String(30), nullable=False, default="student", index=True) # owner, super_admin, teacher, student
    is_active = Column(Boolean, default=True, nullable=False)
    is_verified = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    tenant = relationship("Tenant", back_populates="users")
    student_profile = relationship("StudentProfile", back_populates="user", uselist=False, cascade="all, delete-orphan")
    assigned_classes = relationship("ClassTeacher", back_populates="teacher", cascade="all, delete-orphan")
    sessions = relationship("SessionModel", back_populates="student", cascade="all, delete-orphan")

class StudentProfile(Base):
    __tablename__ = "student_profiles"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    enrollment_id = Column(String(50), nullable=False, index=True)
    department = Column(String(100), nullable=True)
    class_id = Column(String(36), ForeignKey("academic_classes.id", ondelete="SET NULL"), nullable=True, index=True)
    photo_url = Column(String(255), nullable=True)
    id_card_url = Column(String(255), nullable=True)
    verification_status = Column(String(30), default="pending", nullable=False) # pending, approved, rejected, reupload
    verified_by_user_id = Column(String(36), nullable=True)
    verified_at = Column(DateTime, nullable=True)
    rejection_reason = Column(Text, nullable=True)
    face_encoding_json = Column(Text, nullable=True)
    device_info_json = Column(Text, nullable=True)

    user = relationship("User", back_populates="student_profile")
    academic_class = relationship("AcademicClass", back_populates="students")
