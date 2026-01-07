from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.dependencies import get_db
from app.models.tenant import Tenant
from app.schemas.refund import RefundRequest, RefundResponse
from app.core.security import get_current_tenant
from app.services.ledger import LedgerService

router = APIRouter()

@router.post("/refunds", response_model=RefundResponse)
async def create_refund(
    request: RefundRequest,
    db: AsyncSession = Depends(get_db),
    current_tenant: Tenant = Depends(get_current_tenant)
):
    return await LedgerService.process_refund(db, current_tenant.id, request)
