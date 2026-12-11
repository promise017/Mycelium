from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from ppserver.database import get_db
from ppserver.dependencies import get_current_admin
from ppserver.models import Admin, EnrollmentCode
from ppserver.schemas import (
    EnrollmentCodeCreate,
    EnrollmentCodeResponse
)
from ppserver.auth import generate_enrollment_code


router = APIRouter(
    prefix="/enrollment",
    tags=["Enrollment"]
)


@router.post(
    "/codes",
    response_model=EnrollmentCodeResponse,
    status_code=status.HTTP_201_CREATED
)
async def create_enrollment_code(
    data: EnrollmentCodeCreate,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    now = datetime.now(timezone.utc)

    enrollment = EnrollmentCode(
        code=generate_enrollment_code(),
        org_id=admin.org_id,
        created_at=now,
        created_by=admin.admin_id,
        expires_at=now + timedelta(
            hours=data.expires_in_hours
        ),
        max_uses=data.max_uses,
        used=0
    )

    db.add(enrollment)
    await db.commit()
    await db.refresh(enrollment)

    return enrollment