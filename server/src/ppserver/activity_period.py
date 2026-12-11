from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException


def day_bounds(day: date | None, timezone_name: str) -> tuple[datetime, datetime] | None:
    if day is None:
        return None
    try:
        zone = ZoneInfo(timezone_name)
        start = datetime.combine(day, time.min, tzinfo=zone).astimezone(UTC)
        end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone).astimezone(UTC)
    except (ZoneInfoNotFoundError, ValueError, OverflowError) as error:
        raise HTTPException(422, "Choose a valid day and time zone") from error
    return start, end


def hour_totals(rows, bounds: tuple[datetime, datetime]) -> list[dict]:
    start, end = bounds
    step = timedelta(hours=1)
    hours = []
    cursor = start
    while cursor < end:
        hours.append({
            "started_at": cursor,
            "ended_at": min(cursor + step, end),
            "active_seconds": 0.0,
            "idle_seconds": 0.0,
            "first_recorded_at": None,
            "last_recorded_at": None,
            "apps": {},
        })
        cursor += step

    def record_slice(hour, row, slice_start, slice_end, fraction):
        active = (row.active_seconds or 0) * fraction
        idle = (row.idle_seconds or 0) * fraction
        if not (active or idle):
            return
        hour["active_seconds"] += active
        hour["idle_seconds"] += idle
        hour["first_recorded_at"] = min(hour["first_recorded_at"] or slice_start, slice_start)
        hour["last_recorded_at"] = max(hour["last_recorded_at"] or slice_end, slice_end)
        app = hour["apps"].setdefault(row.app_name, {
            "app_name": row.app_name, "active_seconds": 0.0, "idle_seconds": 0.0,
        })
        app["active_seconds"] += active
        app["idle_seconds"] += idle

    for row in rows:
        row_start, row_end = row.started_at, row.ended_at
        if row_end <= row_start:
            index = (row_start - start) // step
            if 0 <= index < len(hours):
                record_slice(hours[index], row, row_start, row_start, 1)
            continue
        elapsed = (row_end - row_start).total_seconds()
        cursor = max(start, row_start)
        stop = min(end, row_end)
        while cursor < stop:
            index = (cursor - start) // step
            boundary = min(stop, start + (index + 1) * step)
            fraction = (boundary - cursor).total_seconds() / elapsed
            record_slice(hours[index], row, cursor, boundary, fraction)
            cursor = boundary
    for hour in hours:
        hour["apps"] = sorted(hour["apps"].values(), key=lambda app: (
            -app["active_seconds"], -app["idle_seconds"], app["app_name"],
        ))
    return hours
