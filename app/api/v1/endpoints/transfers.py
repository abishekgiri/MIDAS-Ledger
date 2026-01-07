from typing import List, Optional
from datetime import datetime
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.exc import OperationalError, DBAPIError
from app.api.dependencies import get_db
from app.models.tenant import Tenant
from app.models.ledger import Event, EventType, LedgerEntry
from app.schemas.transfer import TransferRequest, TransferResponse
from app.core.security import get_current_tenant
from app.services.ledger import LedgerService
import uuid

router = APIRouter()

class TransferDetail(BaseModel):
    id: uuid.UUID
    amount: float
    currency: str
    from_account_id: uuid.UUID
    to_account_id: uuid.UUID
    status: str = "COMPLETED"
    occurred_at: datetime
    
    class Config:
        orm_mode = True

@router.post("/transfers", response_model=TransferResponse)
async def create_transfer(
    request: TransferRequest,
    db: AsyncSession = Depends(get_db),
    current_tenant: Tenant = Depends(get_current_tenant)
):
    try:
        return await LedgerService.process_transfer(db, current_tenant.id, request)
    except (OperationalError, DBAPIError):
        # Gracefully handle concurrency exhaustion
        raise HTTPException(
            status_code=503, 
            detail="System busy. The transfer could not be processed due to high load. Please retry."
        )

@router.get("/transfers", response_model=List[TransferDetail])
async def list_transfers(
    account_id: Optional[uuid.UUID] = None,
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
    current_tenant: Tenant = Depends(get_current_tenant)
):
    stmt = select(Event).where(
        Event.tenant_id == current_tenant.id,
        Event.type == EventType.TRANSFER_INITIATED
    )
    
    if account_id:
        # Filter by account participation via LedgerEntry
        stmt = stmt.join(LedgerEntry, LedgerEntry.event_id == Event.id)\
                   .where(LedgerEntry.account_id == account_id).distinct()

    stmt = stmt.order_by(Event.occurred_at.desc()).limit(limit)
    
    result = await db.execute(stmt)
    events = result.scalars().all()
    
    # Map Event to TransferDetail
    response = []
    for e in events:
        data = e.data
        response.append(TransferDetail(
            id=e.id,
            amount=data.get("amount"),
            currency=data.get("currency"),
            from_account_id=data.get("from_account_id"),
            to_account_id=data.get("to_account_id"),
            status="COMPLETED", # Events are immutable facts
            occurred_at=e.occurred_at
        ))
        
    return response
