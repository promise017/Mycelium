from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ppserver.database import get_db
from ppserver.models import Admin,Employee,Device
from ppserver.auth import hash_token


security = HTTPBearer(auto_error=False)


async def get_current_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: AsyncSession = Depends(get_db)
) -> Admin:

    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"}
        )

    token = credentials.credentials
    token_hash = hash_token(token)

    result = await db.execute(
        select(Admin).where(Admin.token_hash == token_hash)
    )

    admin = result.scalar_one_or_none()

    if admin is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"}
        )

    return admin

async def get_current_employee(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: AsyncSession = Depends(get_db)
) -> Employee:

    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required"
        )

    token = credentials.credentials

    token_hash = hash_token(token)

    result = await db.execute(
        select(Employee).where(
            Employee.token_hash == token_hash
        )
    )

    employee = result.scalar_one_or_none()

    if employee is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid employee token"
        )

    return employee

async def get_current_device(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: AsyncSession = Depends(get_db)
) -> Device:

    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Device authentication required"
        )

    result = await db.execute(
        select(Device).where(
            Device.token_hash == hash_token(credentials.credentials),
            Device.revoked_at.is_(None)
        )
    )

    device = result.scalar_one_or_none()

    if device is None or device.employee_id is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or revoked device"
        )

    return device