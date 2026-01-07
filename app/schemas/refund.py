from pydantic import BaseModel
from decimal import Decimal
import uuid
from typing import Optional

class RefundRequest(BaseModel):
    transfer_id: uuid.UUID
    amount: Optional[Decimal] = None # If None, full refund
    idempotency_key: str
    reason: Optional[str] = None

class RefundResponse(BaseModel):
    id: uuid.UUID
    original_transfer_id: uuid.UUID
    status: str
