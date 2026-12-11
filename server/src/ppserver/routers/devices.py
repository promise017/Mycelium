from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy import func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from ppserver.database import get_db

from ppserver.models import (
    Device,
    Employee,
    Organisation
)

from ppserver.schemas import (
    DeviceEnrollRequest,
    DeviceEnrollResponse,
    DeviceResponse
)

from ppserver.auth import generate_token, hash_token
from ppserver.dependencies import get_current_employee
from sqlalchemy.dialects.postgresql import insert

from ppcommon.models import ActivityBatch, IngestAck, ManagerMessage, WorkShift

from ppserver.models import (
    ActivityInterval as IntervalRow,
    Admin,
    DeviceWorkShift,
    EmployeeMessage,
)

from ppserver.dependencies import (
    get_current_device,
    get_current_admin
)
from ppserver.app_classification import category_for_activity

router = APIRouter(
    prefix="/devices",
    tags=["Devices"]
)


@router.post("/sync", response_model=IngestAck)
async def sync_device_activity(
    batch: ActivityBatch,
    device: Device = Depends(get_current_device),
    db: AsyncSession = Depends(get_db),
):
    """Accept an agent batch and acknowledge intervals safe to discard locally."""
    if str(batch.device_id) != device.device_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Batch device does not match authenticated device",
        )

    now = datetime.now(timezone.utc)
    interval_ids = [str(interval.uuid) for interval in batch.intervals]
    inserted_ids: set[str] = set()

    if batch.intervals:
        values = [
            {
                "uuid": str(interval.uuid),
                "device_id": device.device_id,
                "started_at": interval.started_at,
                "ended_at": interval.ended_at,
                "app_name": interval.app_name,
                "exe_path": interval.exe_path,
                "window_title": interval.window_title,
                "active_seconds": interval.active_seconds,
                "idle_seconds": interval.idle_seconds,
                "key_count": interval.key_count,
                "mouse_count": interval.mouse_count,
                "received_at": now,
            }
            for interval in batch.intervals
        ]
        statement = (
            insert(IntervalRow.__table__)
            .values(values)
            .on_conflict_do_nothing(index_elements=[IntervalRow.uuid])
            .returning(IntervalRow.uuid)
        )
        result = await db.execute(statement)
        inserted_ids = set(result.scalars().all())

    # Acknowledge only rows owned by this device. This handles retries while
    # avoiding acknowledging a UUID that belongs to a different device.
    acknowledged_ids: list[str] = []
    if interval_ids:
        result = await db.execute(
            select(IntervalRow.uuid).where(
                IntervalRow.uuid.in_(interval_ids),
                IntervalRow.device_id == device.device_id,
            )
        )
        acknowledged_ids = result.scalars().all()

    acknowledged_set = set(acknowledged_ids)
    rejected = [
        {"uuid": interval.uuid, "reason": "UUID already belongs to another device"}
        for interval in batch.intervals
        if str(interval.uuid) not in acknowledged_set
    ]

    device.last_seen = now
    if batch.current_activity is not None:
        device.current_application = batch.current_activity.app_name
        device.current_window_title = batch.current_activity.window_title
        device.current_status = batch.current_activity.status
        device.activity_observed_at = batch.current_activity.observed_at

    if batch.message_acknowledgements and device.employee_id:
        result = await db.execute(
            select(EmployeeMessage).where(
                EmployeeMessage.message_id.in_(
                    [str(message_id) for message_id in batch.message_acknowledgements]
                ),
                EmployeeMessage.org_id == device.org_id,
                EmployeeMessage.employee_id == device.employee_id,
                EmployeeMessage.acknowledged_at.is_(None),
            )
        )
        for message in result.scalars().all():
            message.acknowledged_at = now
            message.acknowledged_device_id = device.device_id

    pending_messages = []
    if device.employee_id:
        result = await db.execute(
            select(EmployeeMessage)
            .where(
                EmployeeMessage.org_id == device.org_id,
                EmployeeMessage.employee_id == device.employee_id,
                EmployeeMessage.acknowledged_at.is_(None),
                or_(
                    EmployeeMessage.delivery_device_id.is_(None),
                    EmployeeMessage.delivery_device_id == device.device_id,
                    EmployeeMessage.delivered_at < now - timedelta(minutes=10),
                ),
            )
            .order_by(EmployeeMessage.created_at)
            .limit(20)
            .with_for_update(skip_locked=True)
        )
        pending_messages = result.scalars().all()
        for message in pending_messages:
            message.delivery_device_id = device.device_id
            message.delivered_at = now

    await db.commit()

    return IngestAck(
        accepted=len(inserted_ids),
        duplicate=max(0, len(acknowledged_ids) - len(inserted_ids)),
        rejected=rejected,
        acknowledged_ids=acknowledged_ids,
        server_time=now,
        messages=[
            ManagerMessage(
                message_id=message.message_id,
                sender_name=message.sender_name,
                body=message.body,
                created_at=message.created_at,
            )
            for message in pending_messages
        ],
    )


@router.post(
    "/enroll",
    response_model=DeviceEnrollResponse,
    status_code=201
)
async def enroll_device(
    data: DeviceEnrollRequest,
    employee: Employee = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db)
):

    if not data.monitoring_acknowledged:
        raise HTTPException(
            status_code=400,
            detail="Monitoring acknowledgement is required"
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

    token = generate_token()

    device = Device(
        device_id=str(uuid4()),
        employee_id=employee.employee_id,
        org_id=employee.org_id,
        label=data.label,
        token_hash=hash_token(token),
        created_at=datetime.now(timezone.utc)
    )

    db.add(device)

    await db.flush()

    response = DeviceEnrollResponse(
        device_id=device.device_id,
        device_token=token,
        employee_id=employee.employee_id,
        employee_name=employee.name,
        org_id=employee.org_id,
        organisation_name=organisation.name,
        label=device.label
    )

    await db.commit()

    return response

@router.get("/live")
async def live_devices(
    include_activity: bool = False,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):

    latest_shift = (
        select(DeviceWorkShift.clocked_in_at, DeviceWorkShift.clocked_out_at)
        .where(DeviceWorkShift.device_id == Device.device_id)
        .order_by(DeviceWorkShift.clocked_in_at.desc(), DeviceWorkShift.uuid.desc())
        .limit(1)
        .lateral()
    )
    result = await db.execute(
        select(
            Device,
            Employee.name,
            category_for_activity(Device.org_id, Device.current_application).label("category"),
            latest_shift.c.clocked_in_at,
            latest_shift.c.clocked_out_at,
        )
        .join(
            Employee,
            (Device.employee_id == Employee.employee_id)
            & (Device.org_id == Employee.org_id)
        )
        .outerjoin(latest_shift, true())
        .where(
            Device.org_id == admin.org_id,
            Device.revoked_at.is_(None)
        )
    )

    now = datetime.now(timezone.utc)
    recent = await recent_device_activity(db, admin.org_id, now) if include_activity else {}

    devices = []

    for device, employee_name, category, clocked_in_at, clocked_out_at in result.all():

        online = (
            device.last_seen is not None
            and (now - device.last_seen).total_seconds() < 30
        )

        fresh = (
            online
            and device.activity_observed_at is not None
            and 0 <= (
                now - device.activity_observed_at
            ).total_seconds() < 30
        )

        devices.append({
            "device_id": device.device_id,
            "employee_id": device.employee_id,
            "employee_name": employee_name,
            "label": device.label,
            "online": online,
            "application": device.current_application if fresh else None,
            "window_title": device.current_window_title if fresh else None,
            "category": category if fresh else None,
            "status": (
                device.current_status if fresh
                else "unknown" if online
                else "offline"
            ),
            "last_seen": device.last_seen,
            "clocked_in_at": clocked_in_at,
            "clocked_out_at": clocked_out_at,
            **({"activity_minutes": recent.get(device.device_id, [0.0] * 10)} if include_activity else {}),
        })

    return devices


async def recent_device_activity(db: AsyncSession, org_id: str, now: datetime) -> dict[str, list[float]]:
    start = now - timedelta(minutes=10)
    result = await db.execute(
        select(IntervalRow.device_id, IntervalRow.started_at, IntervalRow.ended_at, IntervalRow.active_seconds)
        .join(Device, Device.device_id == IntervalRow.device_id)
        .where(
            Device.org_id == org_id, Device.revoked_at.is_(None),
            IntervalRow.ended_at > start, IntervalRow.started_at < now,
            IntervalRow.active_seconds > 0,
        )
    )
    devices: dict[str, list[float]] = {}
    for device_id, began, ended, active in result.all():
        duration = (ended - began).total_seconds()
        if duration <= 0:
            continue
        minutes = devices.setdefault(device_id, [0.0] * 10)
        low = max(0, (began - start).total_seconds())
        high = min(600, (ended - start).total_seconds())
        for index in range(int(low // 60), 10):
            overlap = min(high, (index + 1) * 60) - max(low, index * 60)
            if overlap <= 0:
                break
            minutes[index] = min(60, minutes[index] + overlap * active / duration)
    return devices


@router.post("/work-shifts", status_code=204)
async def sync_work_shifts(
    shifts: list[WorkShift] = Body(min_length=1, max_length=50),
    device: Device = Depends(get_current_device),
    db: AsyncSession = Depends(get_db),
):
    if len({shift.uuid for shift in shifts}) != len(shifts):
        raise HTTPException(status_code=422, detail="Duplicate shift in request")

    statement = insert(DeviceWorkShift).values([
        {
            "uuid": str(shift.uuid),
            "device_id": device.device_id,
            "clocked_in_at": shift.clocked_in_at,
            "clocked_out_at": shift.clocked_out_at,
        }
        for shift in shifts
    ])
    result = await db.execute(
        statement.on_conflict_do_update(
            index_elements=[DeviceWorkShift.uuid],
            set_={"clocked_out_at": func.coalesce(
                DeviceWorkShift.clocked_out_at, statement.excluded.clocked_out_at
            )},
            where=(
                (DeviceWorkShift.device_id == device.device_id)
                & (DeviceWorkShift.clocked_in_at == statement.excluded.clocked_in_at)
            ),
        ).returning(DeviceWorkShift.uuid)
    )
    if len(result.scalars().all()) != len(shifts):
        raise HTTPException(status_code=409, detail="Shift does not match the registered device or start time")
    await db.commit()


@router.get("", response_model=list[DeviceResponse])
async def list_devices(
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(Device).where(Device.org_id == admin.org_id)
    )
    return result.scalars().all()


@router.get("/{device_id}", response_model=DeviceResponse)
async def get_device(
    device_id: str,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    device = await db.get(Device, device_id)
    if not device or device.org_id != admin.org_id:
        raise HTTPException(status_code=404, detail="Device not found")
    return device
