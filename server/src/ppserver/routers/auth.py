
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from starlette.concurrency import run_in_threadpool

from ppserver.database import get_db
from ppserver.models import Admin, Organisation

from ppserver.schemas import (
    AdminRegister,
    AdminRegisterResponse,
    AdminLogin,
    AdminLoginResponse,
)

from ppserver.auth import (
    hash_password,
    verify_password,
    generate_token,
    hash_token,
)


router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)


# Administrator registration

@router.post(
    "/register",
    response_model=AdminRegisterResponse,
    status_code=status.HTTP_201_CREATED
)
async def register(
    request: AdminRegister,
    db: AsyncSession = Depends(get_db)
):
    hashed_password = await run_in_threadpool(
        hash_password,
        request.password
    )

    now = datetime.now(timezone.utc)

    try:
        async with db.begin():

            result = await db.execute(
                select(Admin.admin_id).where(
                    Admin.email == request.email
                )
            )

            existing_admin = result.scalar_one_or_none()

            if existing_admin is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Email is already registered"
                )

            organisation = Organisation(
                org_id=str(uuid4()),
                name=request.organisation_name,
                created_at=now
            )

            db.add(organisation)
            await db.flush()

            admin = Admin(
                admin_id=str(uuid4()),
                label=request.name,
                email=request.email,
                password_hash=hashed_password,
                token_hash=hash_token(generate_token()),
                org_id=organisation.org_id,
                created_at=now
            )

            db.add(admin)
            await db.flush()

            response = AdminRegisterResponse(
                admin_id=admin.admin_id,
                name=admin.label,
                email=admin.email,
                org_id=organisation.org_id,
                organisation_name=organisation.name,
                created_at=admin.created_at
            )

    except IntegrityError:
        await db.rollback()

        result = await db.execute(
            select(Admin.admin_id).where(
                Admin.email == request.email
            )
        )

        if result.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=409,
                detail="Email is already registered"
            )

        raise

    return response


# Administrator login

@router.post(
    "/login",
    response_model=AdminLoginResponse
)
async def login(
    request: AdminLogin,
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(Admin).where(
            Admin.email == request.email
        )
    )

    admin = result.scalar_one_or_none()

    if admin is None or admin.password_hash is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    password_valid = await run_in_threadpool(
        verify_password,
        request.password,
        admin.password_hash
    )

    if not password_valid:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    token = generate_token()

    admin.token_hash = hash_token(token)
    admin.last_seen = datetime.now(timezone.utc)

    await db.commit()

    return AdminLoginResponse(
        admin_id=admin.admin_id,
        org_id=admin.org_id,
        name=admin.label,
        email=admin.email,
        access_token=token
    )
