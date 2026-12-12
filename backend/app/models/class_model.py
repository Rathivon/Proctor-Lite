import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from backend.app.core.database import Base

class AcademicClass(Base):
    __tablename__ = "academic_classes"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id = Column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    code = Column(String(50), nullable=False, index=True)
    department = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_tenant_class_code"),
    )

    tenant = relationship("Tenant", back_populates="classes")
    students = relationship("StudentProfile", back_populates="academic_class")
    teachers = relationship("ClassTeacher", back_populates="academic_class", cascade="all, delete-orphan")

class ClassTeacher(Base):
    __tablename__ = "class_teachers"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    class_id = Column(String(36), ForeignKey("academic_classes.id", ondelete="CASCADE"), nullable=False, index=True)
    teacher_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        UniqueConstraint("class_id", "teacher_user_id", name="uq_class_teacher"),
    )

    academic_class = relationship("AcademicClass", back_populates="teachers")
    teacher = relationship("User", back_populates="assigned_classes")
