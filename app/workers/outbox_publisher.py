import asyncio
import logging
from sqlalchemy.future import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import AsyncSessionLocal
from app.db.base import Base # Load all models
from app.models.ledger import Outbox
from sqlalchemy import update
from app.core.logging import setup_logging

setup_logging()
logger = logging.getLogger("outbox_worker")

async def process_outbox():
    logger.info("Starting Outbox Worker...")
    while True:
        try:
            async with AsyncSessionLocal() as session:
                # Select pending events with locking to prevent other workers from grabbing them
                # FOR UPDATE SKIP LOCKED is key for queue-like tables
                stmt = select(Outbox).where(Outbox.status == "PENDING").limit(10).with_for_update(skip_locked=True)
                result = await session.execute(stmt)
                messages = result.scalars().all()

                if not messages:
                    await asyncio.sleep(1)
                    continue

                for msg in messages:
                    # Simulate publishing to Kafka
                    logger.info(f"Publishing Event: {msg.event_id} | Payload: {msg.payload}")
                    
                    # In real life: await producer.send(...)
                    
                    # Mark as processed
                    msg.status = "PROCESSED"
                    session.add(msg)
                
                await session.commit()
                logger.info(f"Processed {len(messages)} messages.")

        except Exception as e:
            logger.error(f"Error in outbox loop: {e}")
            await asyncio.sleep(5)

if __name__ == "__main__":
    asyncio.run(process_outbox())
