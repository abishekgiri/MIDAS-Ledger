from pydantic import BaseModel
from typing import Optional
from decimal import Decimal
import uuid

class AccountCreate(BaseModel):
    name: str
    code: str
    currency: str

class AccountResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    code: str
    currency: str
    balance: Decimal

    class Config:
        from_attributes = True
