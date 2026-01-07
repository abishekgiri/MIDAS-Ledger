from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from app.api.dependencies import get_db
from app.models.tenant import Tenant
from app.models.account import Account
from app.schemas.account import AccountCreate, AccountResponse
from app.core.security import get_current_tenant
import uuid

router = APIRouter()

@router.post("/accounts", response_model=AccountResponse)
async def create_account(
    account_in: AccountCreate,
    db: AsyncSession = Depends(get_db),
    current_tenant: Tenant = Depends(get_current_tenant)
):
    # Check if code exists
    result = await db.execute(
        select(Account).where(
            Account.tenant_id == current_tenant.id,
            Account.code == account_in.code
        )
    )
    if result.scalars().first():
        raise HTTPException(status_code=400, detail="Account code already exists")

    new_account = Account(
        tenant_id=current_tenant.id,
        name=account_in.name,
        code=account_in.code,
        currency=account_in.currency,
        balance=0
    )
    db.add(new_account)
    await db.commit()
    await db.refresh(new_account)
    return new_account

@router.get("/accounts/{account_id}", response_model=AccountResponse)
async def get_account(
    account_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_tenant: Tenant = Depends(get_current_tenant)
):
    result = await db.execute(
        select(Account).where(
            Account.tenant_id == current_tenant.id,
            Account.id == account_id
        )
    )
    account = result.scalars().first()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return account

@router.get("/accounts/{account_id}/balance")
async def get_balance(
    account_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_tenant: Tenant = Depends(get_current_tenant)
):
    # Deliverable: GET /accounts/{id}/balance
    # We can just reuse get_account or return specific structure.
    # Plan says "Get balance".
    account = await get_account(account_id, db, current_tenant)
    return {
        "account_id": account.id,
        "balance": account.balance,
        "currency": account.currency
    }
