import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Float, DateTime, ForeignKey, Text, JSON, Integer
from sqlalchemy.orm import relationship
from backend.app.core.database import Base

class SessionModel(Base):
    __tablename__ = "sessions_v3"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id = Column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    exam_id = Column(String(36), ForeignKey("exams_v3.id", ondelete="CASCADE"), nullable=True, index=True)
    student_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    
    candidate_name = Column(String(120), nullable=False)
    student_email = Column(String(120), nullable=True)
    exam_code = Column(String(50), nullable=False, index=True)
    
    status = Column(String(30), default="active", nullable=False, index=True) # active, completed, abandoned, flagged
    risk_score = Column(Float, default=0.0, nullable=False)
    cheating_status = Column(String(30), default="clean", nullable=False) # clean, suspicious, needs_review, confirmed_cheating
    
    score = Column(Float, nullable=True)
    max_score = Column(Float, nullable=True)
    percentage = Column(Float, nullable=True)
    
    answers_json = Column(JSON, default=dict, nullable=True)
    
    started_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    ended_at = Column(DateTime, nullable=True)
    last_heartbeat_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    exam = relationship("ExamModel", back_populates="sessions")
    student = relationship("User", back_populates="sessions")
    events = relationship("EventModel", back_populates="session", cascade="all, delete-orphan")

class EventModel(Base):
    __tablename__ = "events_v3"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String(36), ForeignKey("sessions_v3.id", ondelete="CASCADE"), nullable=False, index=True)
    type = Column(String(50), nullable=False, index=True)
    severity = Column(String(30), default="low", nullable=False) # low, medium, high, critical
    confidence = Column(Float, default=1.0, nullable=False)
    detail = Column(Text, nullable=True)
    timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    evidence_path = Column(String(255), nullable=True)

    session = relationship("SessionModel", back_populates="events")
