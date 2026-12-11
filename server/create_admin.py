import asyncio
from datetime import datetime, timezone
from uuid import uuid4

from ppserver.database import AsyncSessionLocal, engine
from ppserver.models import Admin, Organisation
from ppserver.auth import generate_token, hash_token


async def create_admin():
    org_id = input("Enter organisation ID: ").strip()
    label = input("Enter admin name: ").strip()

    try:
        async with AsyncSessionLocal() as db:

            organisation = await db.get(Organisation, org_id)

            if organisation is None:
                print("Organisation not found.")
                return

            token = generate_token()

            admin = Admin(
                admin_id=str(uuid4()),
                org_id=org_id,
                label=label,
                token_hash=hash_token(token),
                created_at=datetime.now(timezone.utc)
            )

            db.add(admin)
            await db.commit()

            print("\nAdmin created successfully!")
            print("Organisation:", organisation.name)
            print("Admin ID:", admin.admin_id)
            print("Admin token:", token)

    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(create_admin())

#Plnf9HdIDJgcdLgY1EoxEMBH6SxthR-rpdDD_PAS1Nc