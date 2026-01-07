from sqlalchemy import Column, String, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from app.db.base_class import Base
import uuid

class Account(Base):
    __tablename__ = "accounts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    code = Column(String, nullable=False)
    currency = Column(String, nullable=False)
    balance = Column(Numeric, default=0, nullable=False) # Simple MVP balance

    __table_args__ = (
        UniqueConstraint('tenant_id', 'code', name='uix_tenant_code'),
        UniqueConstraint('tenant_id', 'name', name='uix_tenant_name'),
    )
