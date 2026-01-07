from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from app.api.dependencies import get_db
from app.models.tenant import Tenant
from app.core.security import get_password_hash, get_current_tenant
import uuid
import secrets
from pydantic import BaseModel

router = APIRouter()

class TenantCreate(BaseModel):
    name: str

class TenantResponse(BaseModel):
    id: uuid.UUID
    name: str
    api_key: str  # Only returned on creation

class Config:
    orm_mode = True

@router.post("/tenants", response_model=TenantResponse)
async def create_tenant(tenant_in: TenantCreate, db: AsyncSession = Depends(get_db)):
    # Check if exists
    result = await db.execute(select(Tenant).where(Tenant.name == tenant_in.name))
    if result.scalars().first():
        raise HTTPException(status_code=400, detail="Tenant already exists")

    # Generate API Key
    api_secret = secrets.token_urlsafe(32)
    api_key_hash = get_password_hash(api_secret)
    
    new_tenant = Tenant(name=tenant_in.name, api_key_hash=api_key_hash)
    db.add(new_tenant)
    await db.commit()
    await db.refresh(new_tenant)
    
    # Return the compound key "name:secret" so client can use it
    full_api_key = f"{new_tenant.name}:{api_secret}"
    
    return TenantResponse(id=new_tenant.id, name=new_tenant.name, api_key=full_api_key)

@router.get("/me", response_model=TenantResponse)
async def read_users_me(current_tenant: Tenant = Depends(get_current_tenant)):
    # We don't return the secret key on GET /me, obviously.
    # But response model requires it?
    # Let's make it optional or return "hidden".
    return TenantResponse(id=current_tenant.id, name=current_tenant.name, api_key="hidden")
