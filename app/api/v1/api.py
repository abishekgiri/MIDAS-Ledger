from fastapi import APIRouter
from app.api.v1.endpoints import tenants, accounts, transfers, refunds, audit

api_router = APIRouter()
api_router.include_router(tenants.router, tags=["tenants"])
api_router.include_router(accounts.router, tags=["accounts"])
api_router.include_router(transfers.router, tags=["transfers"])
api_router.include_router(refunds.router, tags=["refunds"])
api_router.include_router(audit.router, tags=["audit"])
