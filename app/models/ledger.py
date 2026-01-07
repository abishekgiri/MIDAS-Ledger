from sqlalchemy import Column, String, ForeignKey, Numeric, Integer, DateTime, JSON, Enum, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func
from app.db.base_class import Base
import uuid
import enum

class EventType(str, enum.Enum):
    TRANSFER_INITIATED = "TransferInitiated"
    REFUND_INITIATED = "RefundInitiated"

class EntryDirection(str, enum.Enum):
    CREDIT = "CREDIT"
    DEBIT = "DEBIT"

class Event(Base):
    __tablename__ = "events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    type = Column(String, nullable=False)
    data = Column(JSONB, nullable=False)
    occurred_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class LedgerEntry(Base):
    __tablename__ = "ledger_entries"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    event_id = Column(UUID(as_uuid=True), ForeignKey("events.id"), nullable=False)
    account_id = Column(UUID(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    posting_id = Column(UUID(as_uuid=True), nullable=False, index=True) # Groups Dr/Cr
    amount = Column(Numeric, nullable=False)
    direction = Column(String, nullable=False) # CREDIT/DEBIT
    currency = Column(String, nullable=False)

class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    key = Column(String, nullable=False, index=True)
    endpoint = Column(String, nullable=False)
    response_code = Column(Integer, nullable=True)
    response_body = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint('tenant_id', 'key', 'endpoint', name='uix_tenant_key_endpoint'),
    )

class Outbox(Base):
    __tablename__ = "outbox"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id"), nullable=False, index=True)
    event_id = Column(UUID(as_uuid=True), ForeignKey("events.id"), nullable=False)
    payload = Column(JSONB, nullable=False)
    status = Column(String, default="PENDING", nullable=False) # PENDING, PROCESSED
    created_at = Column(DateTime(timezone=True), server_default=func.now())
