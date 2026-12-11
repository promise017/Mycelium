import asyncio

from sqlalchemy import select, func
from ppserver.database import AsyncSessionLocal, engine
from ppserver.models import Base


async def test():
    try:
        async with AsyncSessionLocal() as db:
            for name, table in Base.metadata.tables.items():
                result = await db.execute(
                    select(func.count()).select_from(table)
                )

                print(f"{name}: {result.scalar_one()} records")

    finally:
        await engine.dispose()


asyncio.run(test())