from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hmac
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from ppcommon.models import ScreenshotSegmentGrant, ScreenshotSegmentUpload
from ppserver.activity_period import day_bounds
from ppserver.config import settings
from ppserver.database import get_db
from ppserver.dependencies import get_current_admin, get_current_device
from ppserver.models import Admin, Device, ScreenshotSegment
from ppserver.storage import (
    LOCAL_PREFIX,
    ScreenshotStorageUnavailable,
    create_playback_url,
    create_upload_grant,
    local_segment_path,
    verify_uploaded_segment,
)

device_router = APIRouter(prefix="/devices/segments", tags=["Screenshots"])
admin_router = APIRouter(prefix="/screenshots", tags=["Screenshots"])

_MAX_SEGMENT_BYTES = 50 * 1024 * 1024


def _segment_key(device: Device, segment_id: UUID) -> str:
    return f"{device.org_id}/{device.device_id}/{segment_id}.mp4"


def _signature(token_hash: str, action: str, actor: str, segment_id: UUID, expires: int) -> str:
    payload = f"{action}:{actor}:{segment_id}:{expires}".encode()
    return hmac.digest(token_hash.encode(), payload, "sha256").hex()


def _local_url(request: Request, action: str, actor: str, token_hash: str, segment_id: UUID) -> tuple[str, datetime]:
    expiration = datetime.now(timezone.utc) + timedelta(seconds=settings.screenshot_url_ttl_seconds)
    expires = int(expiration.timestamp())
    signature = _signature(token_hash, action, actor, segment_id, expires)
    url = request.url_for(action, segment_id=str(segment_id)).include_query_params(
        actor=actor, expires=expires, signature=signature
    )
    return str(url), expiration


def _check_signature(token_hash: str, action: str, actor: str, segment_id: UUID, expires: int, signature: str) -> None:
    expected = _signature(token_hash, action, actor, segment_id, expires)
    if expires <= datetime.now(timezone.utc).timestamp() or not hmac.compare_digest(signature.encode(), expected.encode()):
        raise HTTPException(status_code=403, detail="Invalid or expired screen clip link")


def _storage_failure(error: Exception) -> HTTPException:
    if isinstance(error, ScreenshotStorageUnavailable):
        return HTTPException(status_code=503, detail=str(error))
    return HTTPException(
        status_code=502,
        detail="Screenshot object storage is unavailable",
    )


@device_router.post("/upload-url", response_model=ScreenshotSegmentGrant)
async def request_segment_upload(
    data: ScreenshotSegmentUpload,
    request: Request,
    device: Device = Depends(get_current_device),
):
    if data.byte_size > _MAX_SEGMENT_BYTES:
        raise HTTPException(status_code=413, detail="Segment exceeds 50 MB")

    storage_key = _segment_key(device, data.uuid)
    if not settings.screenshot_bucket:
        url, expires_at = _local_url(request, "upload_local_segment", device.device_id, device.token_hash, data.uuid)
        return ScreenshotSegmentGrant(
            upload_url=url, storage_key=LOCAL_PREFIX + storage_key, expires_at=expires_at,
            headers={"Content-Type": "video/mp4"},
        )
    try:
        url, issued_at = await run_in_threadpool(create_upload_grant, storage_key)
    except (ScreenshotStorageUnavailable, BotoCoreError, ClientError) as error:
        raise _storage_failure(error) from error

    return ScreenshotSegmentGrant(
        upload_url=url,
        storage_key=storage_key,
        expires_at=issued_at + timedelta(seconds=settings.screenshot_url_ttl_seconds),
        headers={"Content-Type": "video/mp4"},
    )


@device_router.put("/local/{segment_id}", status_code=204, include_in_schema=False)
async def upload_local_segment(
    segment_id: UUID, actor: str, expires: int, signature: str, request: Request,
    db: AsyncSession = Depends(get_db),
):
    device = await db.get(Device, actor)
    if device is None or device.revoked_at is not None or device.employee_id is None:
        raise HTTPException(status_code=403, detail="Invalid screen clip upload link")
    _check_signature(device.token_hash, "upload_local_segment", actor, segment_id, expires, signature)
    if request.headers.get("content-type") != "video/mp4":
        raise HTTPException(status_code=415, detail="Expected an MP4 video")
    destination = local_segment_path(LOCAL_PREFIX + _segment_key(device, segment_id))
    temporary: Path | None = None
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w+b", dir=destination.parent, suffix=".part", delete=False) as output:
            temporary = Path(output.name)
            size = 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > _MAX_SEGMENT_BYTES:
                    raise HTTPException(status_code=413, detail="Segment exceeds 50 MB")
                output.write(chunk)
            output.seek(0)
            if output.read(8)[4:8] != b"ftyp":
                raise HTTPException(status_code=400, detail="Expected an MP4 video")
        # Publish the completed file atomically. A retried upload keeps the existing file.
        try:
            destination.hardlink_to(temporary)
        except FileExistsError:
            pass
    except OSError as error:
        raise HTTPException(status_code=503, detail="Local screen clip storage is unavailable") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@device_router.post("/complete", status_code=status.HTTP_201_CREATED)
async def complete_segment_upload(
    data: ScreenshotSegmentUpload,
    device: Device = Depends(get_current_device),
    db: AsyncSession = Depends(get_db),
):
    remote_key = _segment_key(device, data.uuid)
    expected_key = data.storage_key
    if expected_key not in (remote_key, LOCAL_PREFIX + remote_key):
        raise HTTPException(status_code=400, detail="Invalid screenshot storage key")

    existing = await db.get(ScreenshotSegment, str(data.uuid))
    if existing is not None:
        if existing.device_id != device.device_id or existing.path != expected_key:
            raise HTTPException(status_code=409, detail="Segment ID already exists")
        return {"status": "duplicate", "uuid": str(data.uuid)}

    try:
        object_info = await run_in_threadpool(verify_uploaded_segment, expected_key)
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail="Screen clip upload not found") from error
    except OSError as error:
        raise HTTPException(status_code=503, detail="Local screen clip storage is unavailable") from error
    except (ScreenshotStorageUnavailable, BotoCoreError, ClientError) as error:
        raise _storage_failure(error) from error

    actual_size = int(object_info.get("ContentLength", 0))
    if actual_size != data.byte_size or actual_size > _MAX_SEGMENT_BYTES:
        raise HTTPException(status_code=400, detail="Uploaded segment size does not match")
    if object_info.get("ContentType") != "video/mp4":
        raise HTTPException(status_code=400, detail="Uploaded object is not an MP4 segment")

    db.add(
        ScreenshotSegment(
            uuid=str(data.uuid),
            device_id=device.device_id,
            started_at=data.started_at,
            ended_at=data.ended_at,
            width=data.width,
            height=data.height,
            fps=data.fps,
            frame_count=data.frame_count,
            offsets_ms=data.offsets_ms,
            size_bytes=actual_size,
            path=expected_key,
            received_at=datetime.now(timezone.utc),
        )
    )
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        existing = await db.get(ScreenshotSegment, str(data.uuid))
        if existing is None or existing.device_id != device.device_id:
            raise HTTPException(status_code=409, detail="Segment ID already exists")
        return {"status": "duplicate", "uuid": str(data.uuid)}

    return {"status": "stored", "uuid": str(data.uuid)}


@admin_router.get("/segments")
async def list_segments(
    employee_id: str | None = None,
    limit: int = 100,
    day: date | None = None,
    timezone_name: str = "UTC",
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    limit = max(1, min(limit, 500))
    query = (
        select(ScreenshotSegment, Device.label, Device.employee_id)
        .join(Device, Device.device_id == ScreenshotSegment.device_id)
        .where(Device.org_id == admin.org_id)
        .order_by(ScreenshotSegment.started_at.desc())
        .limit(limit)
    )
    if employee_id:
        query = query.where(Device.employee_id == employee_id)
    bounds = day_bounds(day, timezone_name)
    if bounds:
        start, end = bounds
        query = query.where(
            ScreenshotSegment.started_at < end,
            (ScreenshotSegment.ended_at > start) | (ScreenshotSegment.started_at == start),
        )

    result = await db.execute(query)
    return [
        {
            "uuid": segment.uuid,
            "device_id": segment.device_id,
            "employee_id": segment_device_employee,
            "device_label": device_label,
            "started_at": segment.started_at,
            "ended_at": segment.ended_at,
            "width": segment.width,
            "height": segment.height,
            "fps": segment.fps,
            "frame_count": segment.frame_count,
            "offsets_ms": segment.offsets_ms,
            "size_bytes": segment.size_bytes,
        }
        for segment, device_label, segment_device_employee in result.all()
    ]


@admin_router.get("/segments/{segment_id}/playback")
async def get_segment_playback_url(
    segment_id: UUID,
    request: Request,
    admin: Admin = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ScreenshotSegment)
        .join(Device, Device.device_id == ScreenshotSegment.device_id)
        .where(
            ScreenshotSegment.uuid == str(segment_id),
            Device.org_id == admin.org_id,
        )
    )
    segment = result.scalar_one_or_none()
    if segment is None:
        raise HTTPException(status_code=404, detail="Segment not found")

    if segment.path.startswith(LOCAL_PREFIX):
        if not local_segment_path(segment.path).is_file():
            raise HTTPException(status_code=404, detail="The stored screen clip file is missing")
        url, expires_at = _local_url(request, "play_local_segment", admin.admin_id, admin.token_hash, segment_id)
        return {"playback_url": url, "expires_at": expires_at}

    try:
        url, issued_at = await run_in_threadpool(create_playback_url, segment.path)
    except (ScreenshotStorageUnavailable, BotoCoreError, ClientError) as error:
        raise _storage_failure(error) from error

    return {
        "playback_url": url,
        "expires_at": issued_at + timedelta(seconds=settings.screenshot_url_ttl_seconds),
    }


@admin_router.get("/local/{segment_id}", include_in_schema=False)
async def play_local_segment(
    segment_id: UUID, actor: str, expires: int, signature: str,
    db: AsyncSession = Depends(get_db),
):
    admin = await db.get(Admin, actor)
    if admin is None:
        raise HTTPException(status_code=403, detail="Invalid screen clip playback link")
    _check_signature(admin.token_hash, "play_local_segment", actor, segment_id, expires, signature)
    path_key = await db.scalar(
        select(ScreenshotSegment.path)
        .join(Device, Device.device_id == ScreenshotSegment.device_id)
        .where(ScreenshotSegment.uuid == str(segment_id), Device.org_id == admin.org_id)
    )
    if not path_key or not path_key.startswith(LOCAL_PREFIX):
        raise HTTPException(status_code=404, detail="Segment not found")
    path = local_segment_path(path_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="The stored screen clip file is missing")
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "private, no-store"})
