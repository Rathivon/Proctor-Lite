import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, ForeignKey, JSON
from sqlalchemy.orm import relationship
from backend.app.core.database import Base

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id = Column(String(36), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    actor_user_id = Column(String(36), nullable=True, index=True)
    actor_role = Column(String(30), nullable=True)
    actor_email = Column(String(120), nullable=True)
    action = Column(String(80), nullable=False, index=True) # e.g. user.login, student.verify, exam.create, session.flag
    resource_type = Column(String(50), nullable=True, index=True) # tenant, user, exam, session
    resource_id = Column(String(50), nullable=True, index=True)
    ip_address = Column(String(45), nullable=True)
    details_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    tenant = relationship("Tenant", back_populates="audit_logs")
