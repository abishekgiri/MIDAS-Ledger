from pydantic import BaseModel
from typing import List, Any
from decimal import Decimal
import uuid
from datetime import datetime

class LedgerEntrySchema(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID
    amount: Decimal
    direction: str
    currency: str

    class Config:
        from_attributes = True

class EventSchema(BaseModel):
    id: uuid.UUID
    type: str
    occurred_at: datetime
    data: Any

    class Config:
        from_attributes = True

class AuditResponse(BaseModel):
    event: EventSchema
    entries: List[LedgerEntrySchema]
