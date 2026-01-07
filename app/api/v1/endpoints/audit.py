from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from app.api.dependencies import get_db
from app.models.tenant import Tenant
from app.models.ledger import Event, LedgerEntry
from app.schemas.audit import AuditResponse
from app.core.security import get_current_tenant
import uuid

router = APIRouter()

@router.get("/audit/transactions/{transaction_id}", response_model=AuditResponse)
async def get_transaction_audit(
    transaction_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_tenant: Tenant = Depends(get_current_tenant)
):
    # Fetch Event
    result = await db.execute(select(Event).where(Event.id == transaction_id, Event.tenant_id == current_tenant.id))
    event = result.scalars().first()
    
    if not event:
        raise HTTPException(status_code=404, detail="Transaction not found")

    # Fetch Entries
    result = await db.execute(select(LedgerEntry).where(LedgerEntry.event_id == transaction_id))
    entries = result.scalars().all()

    return {
        "event": event,
        "entries": entries
    }
