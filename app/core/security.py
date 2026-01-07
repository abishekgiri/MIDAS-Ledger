from passlib.context import CryptContext
from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader
from app.db.session import AsyncSessionLocal
from app.models.tenant import Tenant
from sqlalchemy.future import select

pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

async def get_current_tenant(api_key: str = Security(api_key_header)):
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Could not validate credentials"
        )
    
    # In a real scenario, we might decode a JWT or look up a hashed key.
    # For this MVP, we are storing hashed API keys. 
    # BUT, we can't look up by hash (hashing is one-way).
    # So we need to store the API key (encrypted) or use a lookup ID + Secret.
    # User requirement: "API keys or JWT (pick one first)".
    # "Middleware: extract tenant_id from token/key".
    
    # Approach for Phase 1 MVP:
    # 1. API Key = "tenant_id:secret" (simple)
    # 2. Extract tenant_id, look up tenant, verify secret matches hash.
    
    try:
        # Expect key format: "tenant_name:secret_key" or just a raw key if we do lookup.
        # Let's do a simple lookup if we index keys? storage in plain text is bad.
        # Let's use the "tenant_name:secret" approach.
        if ":" not in api_key:
             raise HTTPException(status_code=403, detail="Invalid API Key format")
        
        name, secret = api_key.split(":", 1)
        
        async with AsyncSessionLocal() as session:
            result = await session.execute(select(Tenant).where(Tenant.name == name))
            tenant = result.scalars().first()
            
            if not tenant:
                raise HTTPException(status_code=403, detail="Tenant not found")
            
            if not verify_password(secret, tenant.api_key_hash):
                raise HTTPException(status_code=403, detail="Invalid API Key")
                
            return tenant

    except ValueError:
        raise HTTPException(status_code=403, detail="Invalid API Key")
