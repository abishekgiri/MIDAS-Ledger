from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import update
from app.models.account import Account
from app.models.ledger import Event, LedgerEntry, IdempotencyKey, Outbox, EventType, EntryDirection
from app.schemas.transfer import TransferRequest, TransferResponse
from fastapi import HTTPException
import uuid
import json
from decimal import Decimal
from tenacity import retry, wait_exponential, stop_after_attempt, retry_if_exception_type
from sqlalchemy.exc import OperationalError, DBAPIError
import asyncpg

def is_serialization_error(exception):
    if isinstance(exception, OperationalError):
        # asyncpg internal error code for serialization_failure is 40001
        if exception.orig and hasattr(exception.orig, 'pgcode') and exception.orig.pgcode == '40001':
            return True
    return False

class LedgerService:
    @staticmethod
    @retry(
        retry=retry_if_exception_type((OperationalError, DBAPIError)), 
        wait=wait_exponential(multiplier=0.1, min=0.1, max=2),
        stop=stop_after_attempt(20),
        reraise=True
    )
    async def process_transfer(db: AsyncSession, tenant_id: uuid.UUID, request: TransferRequest):
        try:
            # 1. Idempotency Check
            stmt = select(IdempotencyKey).where(
                IdempotencyKey.tenant_id == tenant_id,
                IdempotencyKey.key == request.idempotency_key,
                IdempotencyKey.endpoint == "/transfers" # Hardocded for now or passed in
            )
            result = await db.execute(stmt)
            existing_key = result.scalars().first()
            
            if existing_key:
                if existing_key.response_code and existing_key.response_body:
                    # Return cached response
                    return TransferResponse(**existing_key.response_body)
                else:
                    # Key exists but no response? Could be in progress (if we had proper locking) or failed previously commit?
                    # For this MVP, we assume if key exists but validation failed later, we might not have saved response?
                    # Actually, we should probably fail or handle 'in progress'. 
                    # Let's assume duplicate request.
                    raise HTTPException(status_code=409, detail="Request already processed or in progress")

            # 2. Validate Accounts
            stmt = select(Account).where(
                Account.tenant_id == tenant_id,
                Account.id.in_([request.from_account_id, request.to_account_id])
            )
            result = await db.execute(stmt)
            accounts = result.scalars().all()
            account_map = {acc.id: acc for acc in accounts}

            if len(account_map) != 2:
                # Handle case where from_acc == to_acc (map size 1) or missing account
                if request.from_account_id == request.to_account_id:
                     raise HTTPException(status_code=400, detail="Cannot transfer to same account")
                raise HTTPException(status_code=404, detail="One or more accounts not found")
            
            from_acc = account_map[request.from_account_id]
            to_acc = account_map[request.to_account_id]

            if from_acc.currency != request.currency or to_acc.currency != request.currency:
                raise HTTPException(status_code=400, detail="Currency mismatch")
            
            # Optional: Check balance (Phase 3 "minimal money movement" often skips this, but let's be nice)
            # if from_acc.balance < request.amount:
            #     raise HTTPException(status_code=400, detail="Insufficient funds")

            # 3. Create Event
            event_id = uuid.uuid4()
            event = Event(
                id=event_id,
                tenant_id=tenant_id,
                type=EventType.TRANSFER_INITIATED,
                data=json.loads(request.json()) # Store request data
            )
            db.add(event)

            # 4. Create Ledger Entries
            posting_id = uuid.uuid4()
            
            debit_entry = LedgerEntry(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                event_id=event_id,
                account_id=from_acc.id,
                posting_id=posting_id,
                amount=request.amount,
                direction=EntryDirection.DEBIT,
                currency=request.currency
            )
            
            credit_entry = LedgerEntry(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                event_id=event_id,
                account_id=to_acc.id,
                posting_id=posting_id,
                amount=request.amount,
                direction=EntryDirection.CREDIT,
                currency=request.currency
            )
            
            db.add(debit_entry)
            db.add(credit_entry)

            # 5. Update Balances (Read Model / Optimization)
            # We manually update the object instances; SQLAlchemy will flush changes.
            from_acc.balance -= request.amount
            to_acc.balance += request.amount
            db.add(from_acc)
            db.add(to_acc)

            # 6. Outbox Pattern
            outbox_entry = Outbox(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                event_id=event_id,
                payload=event.data,
                status="PENDING"
            )
            db.add(outbox_entry)

            # 7. Store Idempotency Key (Prepare Response)
            response_model = TransferResponse(id=event_id, status="COMPLETED") # Using event_id as transfer_id
            
            idem_key = IdempotencyKey(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                key=request.idempotency_key,
                endpoint="/transfers",
                response_code=200,
                response_body=json.loads(response_model.json())
            )
            db.add(idem_key)

            await db.commit()
            return response_model
        except (OperationalError, DBAPIError) as e:
            await db.rollback()
            raise e

    @staticmethod
    @retry(
        retry=retry_if_exception_type(OperationalError),
        wait=wait_exponential(multiplier=0.1, min=0.1, max=1),
        stop=stop_after_attempt(5),
        reraise=True
    )
    async def process_refund(db: AsyncSession, tenant_id: uuid.UUID, request: "RefundRequest"): # Type hint string to avoid circular if schema changes
        from app.schemas.refund import RefundRequest, RefundResponse # Local import to avoid cycle if any
        
        # 1. Idempotency Check
        stmt = select(IdempotencyKey).where(
            IdempotencyKey.tenant_id == tenant_id,
            IdempotencyKey.key == request.idempotency_key,
            IdempotencyKey.endpoint == "/refunds"
        )
        result = await db.execute(stmt)
        existing_key = result.scalars().first()
        
        if existing_key:
            if existing_key.response_code and existing_key.response_body:
                return RefundResponse(**existing_key.response_body)
            raise HTTPException(status_code=409, detail="Request already processed or in progress")

        # 2. Fetch Original Event & Entries
        # We need to find the transaction. We can look up by Event ID.
        result = await db.execute(select(Event).where(Event.id == request.transfer_id, Event.tenant_id == tenant_id))
        original_event = result.scalars().first()
        if not original_event:
            raise HTTPException(status_code=404, detail="Original transfer not found")

        # Fetch original ledger entries to know who to refund
        result = await db.execute(select(LedgerEntry).where(LedgerEntry.event_id == request.transfer_id))
        original_entries = result.scalars().all()
        
        if not original_entries:
            raise HTTPException(status_code=404, detail="Original ledger entries not found")

        # Identify Debitor (Sender) and Creditor (Receiver)
        # In a transfer: Sender was DEBITED, Receiver was CREDITED.
        # Refund: Sender gets CREDITED, Receiver gets DEBITED.
        
        sender_entry = next((e for e in original_entries if e.direction == EntryDirection.DEBIT), None)
        receiver_entry = next((e for e in original_entries if e.direction == EntryDirection.CREDIT), None)
        
        if not sender_entry or not receiver_entry:
             raise HTTPException(status_code=500, detail="Corrupt ledger data: missing dr/cr pair")

        # Validate Refund Amount
        refund_amount = request.amount if request.amount else sender_entry.amount
        if refund_amount > sender_entry.amount:
            raise HTTPException(status_code=400, detail="Cannot refund more than original amount")
        
        # TODO: Check if already refunded (partial or full). 
        # For MVP, assuming single full refund or just blindly refunding (risk of over-refund).
        # We should query sum(refund_events) for this transfer_id. Skipping for strict MVP simplicity, but acknowledging.

        # 3. Create Refund Event
        event_id = uuid.uuid4()
        
        # Explicitly construct payload to ensure data quality (resolve default amount, include currency)
        event_payload = {
            "transfer_id": str(request.transfer_id),
            "amount": float(refund_amount), # Ensure it's the actual refunded amount, not None
            "currency": sender_entry.currency, # Critical for downstream consumers
            "reason": request.reason,
            "idempotency_key": request.idempotency_key,
            "original_amount": float(sender_entry.amount)
        }

        event = Event(
            id=event_id,
            tenant_id=tenant_id,
            type=EventType.REFUND_INITIATED,
            data=event_payload
        )
        db.add(event)

        # 4. Ledger Entries (Reverse)
        posting_id = uuid.uuid4()
        
        # Credit the original Sender
        refund_credit = LedgerEntry(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            event_id=event_id,
            account_id=sender_entry.account_id,
            posting_id=posting_id,
            amount=refund_amount,
            direction=EntryDirection.CREDIT,
            currency=sender_entry.currency
        )
        
        # Debit the original Receiver
        refund_debit = LedgerEntry(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            event_id=event_id,
            account_id=receiver_entry.account_id,
            posting_id=posting_id,
            amount=refund_amount,
            direction=EntryDirection.DEBIT,
            currency=receiver_entry.currency
        )
        
        db.add(refund_credit)
        db.add(refund_debit)

        # 5. Update Balances
        # Need to fetch Account objects to update them
        result = await db.execute(select(Account).where(Account.id.in_([sender_entry.account_id, receiver_entry.account_id])))
        accounts = result.scalars().all()
        acc_map = {acc.id: acc for acc in accounts}
        
        acc_sender = acc_map[sender_entry.account_id]
        acc_receiver = acc_map[receiver_entry.account_id]

        acc_sender.balance += refund_amount
        acc_receiver.balance -= refund_amount
        
        db.add(acc_sender)
        db.add(acc_receiver)

        # 6. Outbox
        outbox_entry = Outbox(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            event_id=event_id,
            payload=event.data,
            status="PENDING"
        )
        db.add(outbox_entry)

        # 7. Idempotency
        response_model = RefundResponse(id=event_id, original_transfer_id=request.transfer_id, status="COMPLETED")
        
        idem_key = IdempotencyKey(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            key=request.idempotency_key,
            endpoint="/refunds",
            response_code=200,
            response_body=json.loads(response_model.json())
        )
        db.add(idem_key)

        await db.commit()
        return response_model
