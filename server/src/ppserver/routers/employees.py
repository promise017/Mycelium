
from datetime import UTC, date, datetime, time, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from sqlalchemy import Date, cast, desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from starlette.concurrency import run_in_threadpool
from botocore.exceptions import BotoCoreError, ClientError

from ppserver.database import get_db
from ppserver.dependencies import get_current_admin, get_current_employee

from ppserver.models import (
    Employee,
    Organisation,
    EnrollmentCode,
    Admin,
    Device,
    Screenshot,
    ScreenshotSegment,
    EmployeeMessage,
    EmployeeActivityFeedback,
    ActivityInterval,
)
from ppserver.storage import ScreenshotStorageUnavailable, delete_screenshot_objects
from ppserver.schemas import (
    EmployeeMessageCreate,
    EmployeeRegister,
    EmployeeRegisterResponse,
    EmployeeLogin,
    EmployeeLoginResponse,
    EmployeeRoleUpdate,
    EmployeeResponse
)

from ppserver.auth import (
    hash_password,
    verify_password,
    generate_token,
    hash_token
)


router = APIRouter(
    prefix="/employees",
    tags=["Employees"]
)


class ActivityFeedbackCreate(BaseModel):
    interval_uuid: str = Field(min_length=1, max_length=64)
    reason: str = Field(min_length=1, max_length=40)
    note: str = Field(default="", max_length=500)


# ==========================================
# EMPLOYEE REGISTRATION
# ==========================================

@router.post(
    "/register",
    response_model=EmployeeRegisterResponse,
    status_code=status.HTTP_201_CREATED
)
async def register_employee(
    data: EmployeeRegister,
    db: AsyncSession = Depends(get_db)
):
    hashed_password = await run_in_threadpool(
        hash_password,
        data.password
    )

    try:

        async with db.begin():

            # Check if email already exists

            result = await db.execute(
                select(Employee.employee_id)
                .where(Employee.email == data.email)
            )

            existing_employee = result.scalar_one_or_none()

            if existing_employee is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Email is already registered"
                )

            # Find and lock enrollment code

            result = await db.execute(
                select(EnrollmentCode)
                .where(EnrollmentCode.code == data.code)
                .with_for_update()
            )

            enrollment = result.scalar_one_or_none()

            if enrollment is None:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid enrollment code"
                )

            now = datetime.now(timezone.utc)

            # Validate enrollment code

            if enrollment.revoked_at is not None:
                raise HTTPException(
                    status_code=400,
                    detail="Enrollment code has been revoked"
                )

            if enrollment.expires_at <= now:
                raise HTTPException(
                    status_code=400,
                    detail="Enrollment code has expired"
                )

            if (
                enrollment.max_uses is not None
                and enrollment.used >= enrollment.max_uses
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Enrollment code usage limit reached"
                )

            # Find organisation

            organisation = await db.get(
                Organisation,
                enrollment.org_id
            )

            if organisation is None:
                raise HTTPException(
                    status_code=400,
                    detail="Organisation not found"
                )

            # Create employee account

            employee = Employee(
                employee_id=str(uuid4()),
                org_id=enrollment.org_id,
                name=data.name,
                email=data.email,
                password_hash=hashed_password,
                created_at=now
            )

            db.add(employee)

            enrollment.used += 1

            await db.flush()

            response = EmployeeRegisterResponse(
                employee_id=employee.employee_id,
                name=employee.name,
                email=employee.email,
                org_id=employee.org_id,
                organisation_name=organisation.name,
                created_at=employee.created_at
            )

    except IntegrityError:

        await db.rollback()

        result = await db.execute(
            select(Employee.employee_id)
            .where(Employee.email == data.email)
        )

        if result.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=409,
                detail="Email is already registered"
            )

        raise

    return response


# ==========================================
# EMPLOYEE LOGIN
# ==========================================

@router.post(
    "/login",
    response_model=EmployeeLoginResponse
)
async def login_employee(
    data: EmployeeLogin,
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(Employee)
        .where(Employee.email == data.email)
    )

    employee = result.scalar_one_or_none()

    if employee is None or employee.password_hash is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    # Verify password

    password_valid = await run_in_threadpool(
        verify_password,
        data.password,
        employee.password_hash
    )

    if not password_valid:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    organisation = await db.get(
        Organisation,
        employee.org_id
    )

    if organisation is None:
        raise HTTPException(
            status_code=403,
            detail="Organisation not available"
        )

    # Generate employee authentication token

    token = generate_token()

    employee.token_hash = hash_token(token)

    employee.last_seen = datetime.now(timezone.utc)

    response = EmployeeLoginResponse(
        employee_id=employee.employee_id,
        name=employee.name,
        email=employee.email,
        org_id=employee.org_id,
        organisation_name=organisation.name,
        access_token=token
    )

    await db.commit()

    return response


# ==========================================
# ADMIN: LIST / GET EMPLOYEES
# ==========================================

@router.get("", response_model=list[EmployeeResponse])
async def list_employees(
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(Employee).where(Employee.org_id == admin.org_id)
    )
    return result.scalars().all()


@router.get("/{employee_id}", response_model=EmployeeResponse)
async def get_employee(
    employee_id: str,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    employee = await db.get(Employee, employee_id)
    if not employee or employee.org_id != admin.org_id:
        raise HTTPException(status_code=404, detail="Employee not found")
    return employee


@router.patch("/{employee_id}/role", response_model=EmployeeResponse)
async def update_employee_role(
    employee_id: str,
    data: EmployeeRoleUpdate,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    employee = await db.scalar(
        select(Employee).where(Employee.employee_id == employee_id, Employee.org_id == admin.org_id)
    )
    if employee is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    employee.role = (data.role or "").strip() or None
    await db.commit()
    return employee


@router.delete("/{employee_id}")
async def delete_employee(
    employee_id: str,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    employee = await db.scalar(
        select(Employee).where(
            Employee.employee_id == employee_id,
            Employee.org_id == admin.org_id,
        )
    )
    if employee is None:
        raise HTTPException(status_code=404, detail="Employee not found")

    device_ids_result = await db.execute(
        select(Device.device_id).where(
            Device.employee_id == employee_id,
            Device.org_id == admin.org_id,
        )
    )
    device_ids = list(device_ids_result.scalars().all())
    if device_ids:
        screenshot_paths_result = await db.execute(
            select(Screenshot.path).where(Screenshot.device_id.in_(device_ids))
        )
        segment_paths_result = await db.execute(
            select(ScreenshotSegment.path).where(ScreenshotSegment.device_id.in_(device_ids))
        )
        object_keys = [*screenshot_paths_result.scalars().all(), *segment_paths_result.scalars().all()]
        try:
            await run_in_threadpool(delete_screenshot_objects, object_keys)
        except (ScreenshotStorageUnavailable, BotoCoreError, ClientError, OSError, RuntimeError) as error:
            raise HTTPException(
                status_code=502,
                detail="Could not remove the employee’s stored screenshots; employee was not deleted",
            ) from error

    await db.delete(employee)
    await db.commit()
    return {
        "status": "deleted",
        "employee_id": employee_id,
        "devices_deleted": len(device_ids),
    }


@router.get("/{employee_id}/messages")
async def list_employee_messages(
    employee_id: str,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    employee = await db.scalar(select(Employee).where(
        Employee.employee_id == employee_id,
        Employee.org_id == admin.org_id,
    ))
    if employee is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    result = await db.execute(
        select(EmployeeMessage)
        .where(
            EmployeeMessage.employee_id == employee_id,
            EmployeeMessage.org_id == admin.org_id,
        )
        .order_by(desc(EmployeeMessage.created_at))
        .limit(50)
    )
    return [
        {
            "message_id": message.message_id,
            "sender_name": message.sender_name,
            "body": message.body,
            "created_at": message.created_at,
            "delivered_at": message.delivered_at,
            "acknowledged_at": message.acknowledged_at,
            "status": "acknowledged" if message.acknowledged_at else "delivered" if message.delivered_at else "pending",
        }
        for message in result.scalars().all()
    ]


@router.post("/{employee_id}/messages", status_code=status.HTTP_201_CREATED)
async def send_employee_message(
    employee_id: str,
    data: EmployeeMessageCreate,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    employee = await db.scalar(select(Employee).where(
        Employee.employee_id == employee_id,
        Employee.org_id == admin.org_id,
    ))
    if employee is None:
        raise HTTPException(status_code=404, detail="Employee not found")

    now = datetime.now(timezone.utc)
    message = EmployeeMessage(
        message_id=str(uuid4()),
        org_id=admin.org_id,
        employee_id=employee_id,
        sender_admin_id=admin.admin_id,
        sender_name=admin.label or admin.email or "Workspace admin",
        body=data.body,
        created_at=now,
    )
    db.add(message)
    await db.commit()
    return {
        "message_id": message.message_id,
        "sender_name": message.sender_name,
        "body": message.body,
        "created_at": message.created_at,
        "delivered_at": None,
        "acknowledged_at": None,
        "status": "pending",
    }


@router.get("/me/activity")
async def get_my_activity(
    date_from: date,
    date_to: date,
    timezone_name: str = "UTC",
    employee: Employee = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
):
    if date_to < date_from:
        raise HTTPException(status_code=422, detail="date_to must be on or after date_from")
    try:
        zone = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise HTTPException(status_code=422, detail="timezone_name must be a valid IANA timezone") from error

    start = datetime.combine(date_from, time.min, tzinfo=zone).astimezone(UTC)
    end = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=zone).astimezone(UTC)
    conditions = (
        Device.org_id == employee.org_id,
        Device.employee_id == employee.employee_id,
        Device.revoked_at.is_(None),
        ActivityInterval.started_at >= start,
        ActivityInterval.started_at < end,
        ActivityInterval.app_name.notin_(("__locked__", "__none__")),
    )

    summary_result = await db.execute(
        select(
            func.count(ActivityInterval.uuid).label("intervals"),
            func.coalesce(func.sum(ActivityInterval.active_seconds), 0).label("active_seconds"),
            func.coalesce(func.sum(ActivityInterval.idle_seconds), 0).label("idle_seconds"),
        )
        .select_from(ActivityInterval)
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .where(*conditions)
    )
    apps_result = await db.execute(
        select(
            ActivityInterval.app_name,
            func.sum(ActivityInterval.active_seconds).label("active_seconds"),
            func.sum(ActivityInterval.idle_seconds).label("idle_seconds"),
            func.count(ActivityInterval.uuid).label("intervals"),
        )
        .select_from(ActivityInterval)
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .where(*conditions)
        .group_by(ActivityInterval.app_name)
        .order_by(func.sum(ActivityInterval.active_seconds).desc())
        .limit(10)
    )
    local_day = cast(func.timezone(timezone_name, ActivityInterval.started_at), Date)
    daily_result = await db.execute(
        select(
            local_day.label("day"),
            func.sum(ActivityInterval.active_seconds).label("active_seconds"),
            func.sum(ActivityInterval.idle_seconds).label("idle_seconds"),
        )
        .select_from(ActivityInterval)
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .where(*conditions)
        .group_by(local_day)
        .order_by(local_day)
    )
    recent_result = await db.execute(
        select(
            ActivityInterval.uuid,
            ActivityInterval.started_at,
            ActivityInterval.ended_at,
            ActivityInterval.app_name,
            ActivityInterval.active_seconds,
            ActivityInterval.idle_seconds,
        )
        .select_from(ActivityInterval)
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .where(*conditions)
        .order_by(ActivityInterval.started_at.desc())
        .limit(50)
    )
    current_result = await db.execute(
        select(
            Device.label,
            Device.current_application,
            Device.current_window_title,
            Device.current_status,
            Device.activity_observed_at,
            Device.last_seen,
        ).where(
            Device.org_id == employee.org_id,
            Device.employee_id == employee.employee_id,
            Device.revoked_at.is_(None),
        )
    )
    current_now = datetime.now(UTC)
    current_cutoff = current_now - timedelta(seconds=30)
    current_activity = [
        {
            "device_label": row.label,
            "app_name": row.current_application,
            "window_title": row.current_window_title,
            "status": row.current_status,
            "observed_at": row.activity_observed_at,
        }
        for row in current_result.all()
        if row.activity_observed_at is not None
        and row.last_seen is not None
        and row.last_seen >= current_cutoff
    ]
    return {
        "employee": {"name": employee.name},
        "date_from": date_from,
        "date_to": date_to,
        "timezone": timezone_name,
        "summary": dict(summary_result.one()._mapping),
        "apps": [dict(row._mapping) for row in apps_result.all()],
        "daily": [dict(row._mapping) for row in daily_result.all()],
        "recent": [dict(row._mapping) for row in recent_result.all()],
        "current_activity": current_activity,
    }


@router.post("/me/activity-feedback", status_code=status.HTTP_201_CREATED)
async def submit_activity_feedback(
    data: ActivityFeedbackCreate,
    employee: Employee = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ActivityInterval)
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .where(
            ActivityInterval.uuid == data.interval_uuid,
            Device.org_id == employee.org_id,
            Device.employee_id == employee.employee_id,
        )
    )
    interval = result.scalar_one_or_none()
    if interval is None:
        raise HTTPException(status_code=404, detail="Activity record not found")
    feedback = EmployeeActivityFeedback(
        feedback_id=str(uuid4()),
        org_id=employee.org_id,
        employee_id=employee.employee_id,
        interval_uuid=data.interval_uuid,
        app_name=interval.app_name,
        reason=data.reason,
        note=data.note.strip(),
        created_at=datetime.now(UTC),
    )
    db.add(feedback)
    await db.commit()
    return {"status": "received", "feedback_id": feedback.feedback_id}


@router.get("/{employee_id}/activity-feedback")
async def list_activity_feedback(
    employee_id: str,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(EmployeeActivityFeedback)
        .where(
            EmployeeActivityFeedback.org_id == admin.org_id,
            EmployeeActivityFeedback.employee_id == employee_id,
        )
        .order_by(EmployeeActivityFeedback.created_at.desc())
        .limit(100)
    )
    return [
        {"feedback_id": item.feedback_id, "interval_uuid": item.interval_uuid,
         "app_name": item.app_name, "reason": item.reason, "note": item.note,
         "created_at": item.created_at}
        for item in result.scalars().all()
    ]
