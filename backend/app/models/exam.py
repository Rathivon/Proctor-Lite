import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, Text, JSON, UniqueConstraint
from sqlalchemy.orm import relationship
from backend.app.core.database import Base

class ExamModel(Base):
    __tablename__ = "exams_v3"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id = Column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(String(36), nullable=True)
    title = Column(String(150), nullable=False)
    code = Column(String(50), nullable=False, index=True)
    description = Column(Text, nullable=True)
    duration_mins = Column(Integer, default=30, nullable=False)
    total_marks = Column(Integer, default=100, nullable=False)
    pass_marks = Column(Integer, default=50, nullable=False)
    status = Column(String(30), default="active", nullable=False)
    schedule_start = Column(DateTime, nullable=True)
    schedule_end = Column(DateTime, nullable=True)
    questions_json = Column(JSON, default=list, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_tenant_exam_code"),
    )

    tenant = relationship("Tenant", back_populates="exams")
    sessions = relationship("SessionModel", back_populates="exam", cascade="all, delete-orphan")
