from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import Date, and_, case, cast, select, func, true
from sqlalchemy.ext.asyncio import AsyncSession

from ppserver.database import get_db
from ppserver.dependencies import get_current_admin
from ppserver.app_classification import UTILITY_APP_NAMES, category_for_activity
from ppserver.activity_period import day_bounds, hour_totals
from ppserver.models import (
    Admin,
    Device,
    DeviceWorkShift,
    ActivityInterval,
    Employee,
)

router = APIRouter(
    prefix="/reports",
    tags=["Reports"]
)


async def employee_work_shifts(
    db: AsyncSession, org_id: str, employee_id: str, bounds: tuple[datetime, datetime] | None
) -> list[dict]:
    started = DeviceWorkShift.clocked_in_at
    ended = DeviceWorkShift.clocked_out_at
    query = (
        select(started, ended, Device.label.label("device_label"))
        .join(Device, Device.device_id == DeviceWorkShift.device_id)
        .where(Device.org_id == org_id, Device.employee_id == employee_id)
        .order_by(started.desc(), DeviceWorkShift.uuid.desc())
    )
    if bounds:
        start, end = bounds
        query = query.where(started < end, (started >= start) | (ended >= start))
    result = await db.execute(query)
    return [dict(row._mapping) for row in result.all()]


def activity_in_period(bounds):
    started, ended = ActivityInterval.started_at, ActivityInterval.ended_at
    active, idle = ActivityInterval.active_seconds, ActivityInterval.idle_seconds
    if bounds is None:
        return true(), active, idle
    start, end = bounds
    condition = (started < end) & ((started >= start) | (ended > start))
    overlap = func.extract("epoch", func.least(ended, end) - func.greatest(started, start))
    elapsed = func.extract("epoch", ended - started)
    fraction = case((ended > started, overlap / func.nullif(elapsed, 0)), else_=1)
    return condition, active * fraction, idle * fraction


@router.get("/employees/{employee_id}/live-logs")
@router.get("/employees/{employee_id}/activity-logs")
async def get_employee_live_logs(
    employee_id: str,
    limit: int = 100,
    offset: int = 0,
    day: date | None = None,
    timezone_name: str = "UTC",
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    """Recent activity rows for the admin's employee, including terminal-style window titles."""
    limit = max(1, min(limit, 250))
    bounds = day_bounds(day, timezone_name)
    period, active, idle = activity_in_period(bounds)
    started = func.greatest(ActivityInterval.started_at, bounds[0]) if bounds else ActivityInterval.started_at
    result = await db.execute(
        select(
            ActivityInterval.uuid,
            started.label("started_at"),
            ActivityInterval.ended_at,
            ActivityInterval.app_name,
            ActivityInterval.window_title,
            Device.label.label("device_label"),
            category_for_activity(
                Device.org_id, ActivityInterval.app_name
            ).label("category"),
            active.label("active_seconds"),
            idle.label("idle_seconds"),
        )
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .where(
            Device.org_id == admin.org_id,
            Device.employee_id == employee_id,
            Device.revoked_at.is_(None),
            period,
        )
        .order_by(ActivityInterval.started_at.desc(), ActivityInterval.uuid.desc())
        .offset(max(0, offset))
        .limit(limit)
    )
    return [dict(row._mapping) for row in result.all()]


@router.get("/employees/{employee_id}/current-shift")
async def get_employee_current_shift(
    employee_id: str,
    offset: int = 0,
    limit: int = 100,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    name = await db.scalar(select(Employee.name).where(
        Employee.employee_id == employee_id, Employee.org_id == admin.org_id
    ))
    if name is None:
        raise HTTPException(status_code=404, detail="Employee not found")

    latest = (
        select(DeviceWorkShift.device_id, DeviceWorkShift.clocked_in_at, DeviceWorkShift.clocked_out_at)
        .join(Device, Device.device_id == DeviceWorkShift.device_id)
        .where(Device.org_id == admin.org_id, Device.employee_id == employee_id, Device.revoked_at.is_(None))
        .distinct(DeviceWorkShift.device_id)
        .order_by(DeviceWorkShift.device_id, DeviceWorkShift.clocked_in_at.desc(), DeviceWorkShift.uuid.desc())
        .subquery()
    )
    open_shifts = select(latest.c.device_id, latest.c.clocked_in_at).where(
        latest.c.clocked_out_at.is_(None)
    ).subquery()
    clock_in = await db.scalar(select(func.max(open_shifts.c.clocked_in_at)))
    response = {"name": name, "clocked_in_at": clock_in, "summary": {}, "logs": [], "apps": []}
    if clock_in is None:
        return response

    condition, active, idle = activity_in_period((clock_in, datetime.now(UTC)))
    category = category_for_activity(Device.org_id, ActivityInterval.app_name)
    recorded = (
        select(
            ActivityInterval.uuid,
            func.greatest(ActivityInterval.started_at, clock_in).label("started_at"),
            Device.label.label("device_label"),
            ActivityInterval.app_name,
            ActivityInterval.window_title,
            category.label("category"),
            active.label("active_seconds"),
            idle.label("idle_seconds"),
        )
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .join(open_shifts, open_shifts.c.device_id == Device.device_id)
        .where(condition)
        .cte()
    )
    totals = await db.execute(select(
        func.count().label("records"),
        func.coalesce(func.sum(recorded.c.active_seconds), 0).label("active_seconds"),
        func.coalesce(func.sum(recorded.c.idle_seconds), 0).label("idle_seconds"),
        func.coalesce(func.sum(case(
            (recorded.c.category == "productive", recorded.c.active_seconds), else_=0
        )), 0).label("productive_seconds"),
    ))
    logs = await db.execute(
        select(recorded)
        .order_by(recorded.c.started_at.desc(), recorded.c.uuid.desc())
        .offset(max(0, offset))
        .limit(max(1, min(limit, 250)))
    )
    app_active = func.sum(recorded.c.active_seconds)
    apps = await db.execute(
        select(recorded.c.app_name, app_active.label("active_seconds"), func.sum(recorded.c.idle_seconds).label("idle_seconds"))
        .where(recorded.c.app_name.notin_(("__locked__", "__none__")))
        .group_by(recorded.c.app_name)
        .order_by(app_active.desc(), recorded.c.app_name)
    )
    response["summary"] = dict(totals.one()._mapping)
    response["logs"] = [dict(row._mapping) for row in logs.all()]
    response["apps"] = [dict(row._mapping) for row in apps.all()]
    return response


@router.get("/workspace")
async def get_workspace_report(
    date_from: date,
    date_to: date,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
    timezone_name: str = "UTC",
    all_apps: bool = False,
):
    """Return workspace activity aggregates for an inclusive calendar date range."""
    if date_to < date_from:
        raise HTTPException(status_code=422, detail="date_to must be on or after date_from")

    start, _ = day_bounds(date_from, timezone_name)
    _, end = day_bounds(date_to, timezone_name)
    conditions = (
        Device.org_id == admin.org_id,
        ActivityInterval.started_at >= start,
        ActivityInterval.started_at < end,
        ActivityInterval.app_name.notin_(("__locked__", "__none__")),
    )
    active_sum = func.coalesce(func.sum(ActivityInterval.active_seconds), 0)
    idle_sum = func.coalesce(func.sum(ActivityInterval.idle_seconds), 0)
    is_work_app = func.lower(ActivityInterval.app_name).notin_(tuple(UTILITY_APP_NAMES))
    work_app_sum = func.coalesce(
        func.sum(case((is_work_app, ActivityInterval.active_seconds), else_=0)), 0
    )
    activity_category = category_for_activity(
        Device.org_id, ActivityInterval.app_name
    )
    productive_sum = func.coalesce(
        func.sum(case(
            (and_(activity_category == "productive", is_work_app), ActivityInterval.active_seconds),
            else_=0,
        )),
        0,
    )
    totals_result = await db.execute(
        select(
            func.count(ActivityInterval.uuid).label("records"),
            active_sum.label("active_seconds"),
            idle_sum.label("idle_seconds"),
        ).select_from(ActivityInterval)
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .where(*conditions)
    )
    totals = dict(totals_result.one()._mapping)

    apps_result = await db.execute(
        select(ActivityInterval.app_name, active_sum.label("seconds"), idle_sum.label("idle_seconds"))
        .select_from(ActivityInterval)
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .where(*conditions)
        .group_by(ActivityInterval.app_name)
        .order_by(active_sum.desc())
        .limit(None if all_apps else 20)
    )
    categories_result = await db.execute(
        select(
            activity_category.label("category"),
            active_sum.label("seconds"),
        )
        .select_from(ActivityInterval)
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .where(
            *conditions,
            func.lower(ActivityInterval.app_name).notin_(tuple(UTILITY_APP_NAMES)),
        )
        .group_by(activity_category)
        .order_by(active_sum.desc())
    )
    local_day = cast(func.timezone(timezone_name, ActivityInterval.started_at), Date)
    daily_result = await db.execute(
        select(
            local_day.label("day"),
            active_sum.label("active_seconds"),
            idle_sum.label("idle_seconds"),
            func.count(func.distinct(Device.employee_id)).filter(ActivityInterval.active_seconds > 0).label("active_employees"),
        )
        .select_from(ActivityInterval)
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .where(*conditions)
        .group_by(local_day)
        .order_by(local_day)
    )
    employee_result = await db.execute(
        select(
            Employee.employee_id,
            Employee.name,
            active_sum.label("active_seconds"),
            idle_sum.label("idle_seconds"),
            productive_sum.label("productive_seconds"),
            work_app_sum.label("work_app_active_seconds"),
            func.max(ActivityInterval.ended_at).label("last_active"),
            func.max(Device.last_seen).label("last_seen"),
        )
        .select_from(Employee)
        .outerjoin(
            Device,
            (Device.employee_id == Employee.employee_id)
            & (Device.org_id == Employee.org_id)
            & Device.revoked_at.is_(None),
        )
        .outerjoin(
            ActivityInterval,
            (ActivityInterval.device_id == Device.device_id)
            & (ActivityInterval.started_at >= start)
            & (ActivityInterval.started_at < end)
            & ActivityInterval.app_name.notin_(("__locked__", "__none__")),
        )
        .where(Employee.org_id == admin.org_id)
        .group_by(Employee.employee_id, Employee.name)
        .order_by(active_sum.desc(), Employee.name)
    )
    devices = await db.scalar(
        select(func.count()).select_from(Device).where(Device.org_id == admin.org_id)
    )
    return {
        "date_from": date_from,
        "date_to": date_to,
        "summary": {**totals, "devices": devices or 0},
        "apps": [dict(row._mapping) for row in apps_result.all()],
        "productivity": [dict(row._mapping) for row in categories_result.all()],
        "daily": [dict(row._mapping) for row in daily_result.all()],
        "employees": [dict(row._mapping) for row in employee_result.all()],
    }


@router.get("/drilldown")
async def get_report_drilldown(
    date_from: date,
    date_to: date,
    employee_id: str | None = None,
    day: date | None = None,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
    timezone_name: str = "UTC",
):
    """Return app totals and recent source intervals for a selected report slice."""
    if date_to < date_from:
        raise HTTPException(status_code=422, detail="date_to must be on or after date_from")
    if day is not None and not date_from <= day <= date_to:
        raise HTTPException(status_code=422, detail="day must be inside the selected date range")

    start_day = day or date_from
    end_day = day or date_to
    start, _ = day_bounds(start_day, timezone_name)
    _, end = day_bounds(end_day, timezone_name)
    conditions = [
        Device.org_id == admin.org_id,
        ActivityInterval.started_at >= start,
        ActivityInterval.started_at < end,
        ActivityInterval.app_name.notin_(("__locked__", "__none__")),
    ]
    if employee_id:
        conditions.append(Device.employee_id == employee_id)

    employee = None
    if employee_id:
        employee = await db.scalar(select(Employee).where(
            Employee.employee_id == employee_id,
            Employee.org_id == admin.org_id,
        ))
        if employee is None:
            raise HTTPException(status_code=404, detail="Employee not found")

    activity_category = category_for_activity(
        Device.org_id, ActivityInterval.app_name
    )
    app_result = await db.execute(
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
    )
    interval_result = await db.execute(
        select(
            Employee.name.label("employee_name"),
            ActivityInterval.app_name,
            activity_category.label("category"),
            ActivityInterval.started_at,
            ActivityInterval.ended_at,
            ActivityInterval.active_seconds,
            ActivityInterval.idle_seconds,
        )
        .select_from(ActivityInterval)
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .join(
            Employee,
            (Employee.employee_id == Device.employee_id)
            & (Employee.org_id == Device.org_id),
        )
        .where(*conditions, Employee.org_id == admin.org_id)
        .order_by(ActivityInterval.started_at.desc())
        .limit(100)
    )
    count_result = await db.execute(
        select(func.count(ActivityInterval.uuid))
        .select_from(ActivityInterval)
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .where(*conditions)
    )
    total_intervals = count_result.scalar_one()
    return {
        "employee": {"employee_id": employee.employee_id, "name": employee.name} if employee else None,
        "day": day,
        "date_from": start_day,
        "date_to": end_day,
        "total_intervals": total_intervals,
        "apps": [dict(row._mapping) for row in app_result.all()],
        "intervals": [dict(row._mapping) for row in interval_result.all()],
        "intervals_limited": total_intervals > 100,
        "work_shifts": await employee_work_shifts(db, admin.org_id, employee_id, (start, end)) if employee_id else [],
    }


@router.get("/employees")
async def get_employee_summaries(
    day: date | None = None,
    timezone_name: str = "UTC",
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    period, active, idle = activity_in_period(day_bounds(day, timezone_name))
    active_seconds = func.coalesce(
        func.sum(active), 0
    ).label("active_seconds")
    idle_seconds = func.coalesce(
        func.sum(idle), 0
    ).label("idle_seconds")
    is_work_app = func.lower(ActivityInterval.app_name).notin_(tuple(UTILITY_APP_NAMES))
    work_app_active_seconds = func.coalesce(
        func.sum(case((is_work_app, active), else_=0)), 0
    ).label("work_app_active_seconds")
    activity_category = category_for_activity(
        Device.org_id, ActivityInterval.app_name
    )
    productive_seconds = func.coalesce(
        func.sum(
            case(
                (and_(activity_category == "productive", is_work_app), active),
                else_=0,
            )
        ),
        0,
    ).label("productive_seconds")
    interval_join = (
        (ActivityInterval.device_id == Device.device_id)
        & ActivityInterval.app_name.notin_(("__locked__", "__none__"))
        & period
    )

    result = await db.execute(
        select(
            Employee.employee_id,
            Employee.name,
            Employee.email,
            active_seconds,
            idle_seconds,
            work_app_active_seconds,
            productive_seconds,
            func.count(func.distinct(ActivityInterval.app_name)).label("apps_used"),
            func.max(ActivityInterval.ended_at).label("last_active"),
        )
        .outerjoin(
            Device,
            (Device.employee_id == Employee.employee_id)
            & (Device.org_id == Employee.org_id)
            & Device.revoked_at.is_(None),
        )
        .outerjoin(ActivityInterval, interval_join)
        .where(Employee.org_id == admin.org_id)
        .group_by(
            Employee.employee_id,
            Employee.name,
            Employee.email,
        )
        .order_by(Employee.name)
    )
    return [dict(row._mapping) for row in result.all()]


@router.get("/employees/{employee_id}/daily")
async def get_employee_daily_report(
    employee_id: str,
    date_from: date,
    date_to: date,
    timezone_name: str = "UTC",
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    if not 0 <= (date_to - date_from).days < 7:
        raise HTTPException(status_code=422, detail="Choose a date range of up to seven days")
    start, _ = day_bounds(date_from, timezone_name)
    _, end = day_bounds(date_to, timezone_name)
    name = await db.scalar(select(Employee.name).where(
        Employee.employee_id == employee_id, Employee.org_id == admin.org_id
    ))
    if name is None:
        raise HTTPException(status_code=404, detail="Employee not found")

    days = {
        date_from + timedelta(days=index): {"day": date_from + timedelta(days=index), "clock_ins": [], "apps": []}
        for index in range((date_to - date_from).days + 1)
    }
    local_day = cast(func.timezone(timezone_name, ActivityInterval.started_at), Date)
    active = func.sum(ActivityInterval.active_seconds)
    result = await db.execute(
        select(
            local_day.label("day"), ActivityInterval.app_name,
            active.label("active_seconds"), func.sum(ActivityInterval.idle_seconds).label("idle_seconds"),
        )
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .where(
            Device.org_id == admin.org_id, Device.employee_id == employee_id,
            ActivityInterval.started_at >= start, ActivityInterval.started_at < end,
            ActivityInterval.app_name.notin_(("__locked__", "__none__")),
        )
        .group_by(local_day, ActivityInterval.app_name)
        .order_by(local_day, active.desc(), ActivityInterval.app_name)
    )
    for row in result.mappings():
        days[row["day"]]["apps"].append({
            "app_name": row["app_name"], "active_seconds": row["active_seconds"], "idle_seconds": row["idle_seconds"]
        })
    zone = ZoneInfo(timezone_name)
    shifts = await employee_work_shifts(db, admin.org_id, employee_id, (start, end))
    for shift in reversed(shifts):
        clocked_in = shift["clocked_in_at"]
        day = clocked_in.astimezone(zone).date()
        if day in days:
            days[day]["clock_ins"].append(clocked_in)
    return {"name": name, "days": list(days.values())}


@router.get("/employees/{employee_id}")
async def get_employee_report(
    employee_id: str,
    day: date | None = None,
    timezone_name: str = "UTC",
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    employee = await db.scalar(
        select(Employee).where(
            Employee.employee_id == employee_id,
            Employee.org_id == admin.org_id,
        )
    )
    if employee is None:
        raise HTTPException(status_code=404, detail="Employee not found")

    bounds = day_bounds(day, timezone_name)
    period, interval_active, interval_idle = activity_in_period(bounds)
    conditions = (
        Device.org_id == admin.org_id,
        Device.employee_id == employee_id,
        Device.revoked_at.is_(None),
        ActivityInterval.app_name.notin_(("__locked__", "__none__")),
    )
    activity_category = category_for_activity(
        Device.org_id, ActivityInterval.app_name
    )
    app_result = await db.execute(
        select(
            ActivityInterval.app_name,
            func.sum(interval_active).label("active_seconds"),
            func.sum(interval_idle).label("idle_seconds"),
            func.count(ActivityInterval.uuid).label("intervals"),
            case(
                (func.lower(ActivityInterval.app_name).in_(tuple(UTILITY_APP_NAMES)), "utility"),
                else_=activity_category,
            ).label("category"),
        )
        .join(Device, Device.device_id == ActivityInterval.device_id)
        .where(*conditions, period)
        .group_by(ActivityInterval.app_name, activity_category)
        .order_by(func.sum(interval_active).desc(), ActivityInterval.app_name)
    )
    apps = [dict(row._mapping) for row in app_result.all()]
    active = sum(app["active_seconds"] or 0 for app in apps)
    idle = sum(app["idle_seconds"] or 0 for app in apps)
    work_app_active = sum(
        (app["active_seconds"] or 0)
        for app in apps
        if app["category"] != "utility"
    )
    productive = sum(
        (app["active_seconds"] or 0)
        for app in apps
        if app["category"] == "productive"
    )
    categories = {}
    for app in apps:
        if app["category"] == "utility":
            continue
        categories[app["category"]] = categories.get(app["category"], 0) + (app["active_seconds"] or 0)

    daily = []
    hourly = []
    if bounds:
        intervals = await db.execute(
            select(
                ActivityInterval.app_name,
                ActivityInterval.started_at,
                ActivityInterval.ended_at,
                ActivityInterval.active_seconds,
                ActivityInterval.idle_seconds,
            )
            .join(Device, Device.device_id == ActivityInterval.device_id)
            .where(*conditions, period)
        )
        hourly = hour_totals(intervals, bounds)
    else:
        since = datetime.now(UTC) - timedelta(days=6)
        local_day = cast(ActivityInterval.started_at, Date)
        daily_result = await db.execute(
            select(
                local_day.label("day"),
                func.sum(ActivityInterval.active_seconds).label("active_seconds"),
                func.sum(ActivityInterval.idle_seconds).label("idle_seconds"),
            )
            .join(Device, Device.device_id == ActivityInterval.device_id)
            .where(*conditions, ActivityInterval.started_at >= since)
            .group_by(local_day)
            .order_by(local_day)
        )
        daily = [dict(row._mapping) for row in daily_result.all()]

    return {
        "employee": {
            "employee_id": employee.employee_id,
            "name": employee.name,
            "email": employee.email,
            "created_at": employee.created_at,
        },
        "summary": {
            "active_seconds": active,
            "idle_seconds": idle,
            "productive_seconds": productive,
            "work_app_active_seconds": work_app_active,
            "records": sum(int(app["intervals"] or 0) for app in apps),
            "apps_used": len(apps),
        },
        "apps": apps,
        "productivity": [
            {"category": category, "seconds": seconds}
            for category, seconds in categories.items()
        ],
        "daily": daily,
        "hourly": hourly,
        "work_shifts": await employee_work_shifts(db, admin.org_id, employee_id, bounds),
    }

@router.get("/summary")
async def get_summary(
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    devices = await db.scalar(
        select(func.count())
        .select_from(Device)
        .where(Device.org_id == admin.org_id)
    )

    result = await db.execute(
        select(
            func.count(ActivityInterval.uuid),
            func.coalesce(
                func.sum(ActivityInterval.active_seconds), 0
            ),
            func.coalesce(
                func.sum(ActivityInterval.idle_seconds), 0
            ),
        )
        .join(
            Device,
            Device.device_id == ActivityInterval.device_id
        )
        .where(Device.org_id == admin.org_id)
    )

    records, active, idle = result.one()

    return {
        "devices": devices,
        "records": records,
        "active_seconds": active,
        "idle_seconds": idle
    }


@router.get("/apps")
async def get_apps(
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    total = func.sum(ActivityInterval.active_seconds)

    result = await db.execute(
        select(
            ActivityInterval.app_name,
            total.label("seconds")
        )
        .join(
            Device,
            Device.device_id == ActivityInterval.device_id
        )
        .where(Device.org_id == admin.org_id)
        .group_by(ActivityInterval.app_name)
        .order_by(total.desc())
        .limit(10)
    )

    return [
        dict(row._mapping)
        for row in result.all()
    ]


@router.get("/productivity")
async def get_productivity(
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db)
):
    category = category_for_activity(
        Device.org_id, ActivityInterval.app_name
    )

    result = await db.execute(
        select(
            category.label("category"),
            func.sum(
                ActivityInterval.active_seconds
            ).label("seconds")
        )
        .join(
            Device,
            Device.device_id == ActivityInterval.device_id
        )
        .where(
            Device.org_id == admin.org_id,
            ActivityInterval.app_name.notin_(("__locked__", "__none__")),
            func.lower(ActivityInterval.app_name).notin_(tuple(UTILITY_APP_NAMES)),
        )
        .group_by(category)
    )

    return [
        dict(row._mapping)
        for row in result.all()
    ]
