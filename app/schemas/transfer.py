from pydantic import BaseModel
from decimal import Decimal
import uuid
from typing import Optional

class TransferRequest(BaseModel):
    from_account_id: uuid.UUID
    to_account_id: uuid.UUID
    amount: Decimal
    currency: str
    idempotency_key: str

class TransferResponse(BaseModel):
    id: uuid.UUID
    status: str
