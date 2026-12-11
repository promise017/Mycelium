from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import os
from pathlib import Path

import boto3

from ppserver.config import settings


class ScreenshotStorageUnavailable(RuntimeError):
    pass


LOCAL_PREFIX = "local/"


def local_segment_path(storage_key: str) -> Path:
    if not storage_key.startswith(LOCAL_PREFIX):
        raise ValueError("Invalid local screenshot key")
    relative = storage_key.removeprefix(LOCAL_PREFIX)
    if settings.screenshot_local_directory:
        return _segment_path_in_root(settings.screenshot_local_directory, relative)

    base = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    directory = Path("server") / "screenshot_segments"
    path = _segment_path_in_root(base / "Mycelium" / directory, relative)
    if path.exists():
        return path
    legacy = _segment_path_in_root(base / "ProductivePeek" / directory, relative)
    return legacy if legacy.is_file() else path


def _segment_path_in_root(root: Path, relative: str) -> Path:
    root = root.resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or path.suffix != ".mp4":
        raise ValueError("Invalid local screenshot key")
    return path


def screenshot_bucket() -> str:
    if not settings.screenshot_bucket:
        raise ScreenshotStorageUnavailable(
            "Screenshot storage is not configured; set SCREENSHOT_BUCKET"
        )
    return settings.screenshot_bucket


@lru_cache(maxsize=1)
def _s3_client():
    return boto3.client(
        "s3",
        region_name=settings.screenshot_region,
        endpoint_url=settings.screenshot_endpoint_url,
    )


def create_upload_grant(storage_key: str) -> tuple[str, datetime]:
    bucket = screenshot_bucket()
    url = _s3_client().generate_presigned_url(
        "put_object",
        Params={
            "Bucket": bucket,
            "Key": storage_key,
            "ContentType": "video/mp4",
        },
        ExpiresIn=settings.screenshot_url_ttl_seconds,
    )
    return url, datetime.now(timezone.utc)


def verify_uploaded_segment(storage_key: str) -> dict:
    if storage_key.startswith(LOCAL_PREFIX):
        path = local_segment_path(storage_key)
        return {"ContentLength": path.stat().st_size, "ContentType": "video/mp4"}
    bucket = screenshot_bucket()
    return _s3_client().head_object(
        Bucket=bucket,
        Key=storage_key,
    )


def create_playback_url(storage_key: str) -> tuple[str, datetime]:
    bucket = screenshot_bucket()
    url = _s3_client().generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": storage_key},
        ExpiresIn=settings.screenshot_url_ttl_seconds,
    )
    return url, datetime.now(timezone.utc)


def delete_screenshot_objects(storage_keys: list[str]) -> int:
    """Delete stored screenshots in S3 batches before their metadata is removed."""
    if not storage_keys:
        return 0

    remote_keys = [key for key in storage_keys if not key.startswith(LOCAL_PREFIX)]
    deleted = 0
    for offset in range(0, len(remote_keys), 1000):
        batch = remote_keys[offset : offset + 1000]
        response = _s3_client().delete_objects(
            Bucket=screenshot_bucket(),
            Delete={"Objects": [{"Key": key} for key in batch], "Quiet": True},
        )
        errors = response.get("Errors", [])
        if errors:
            raise RuntimeError(f"Could not delete {len(errors)} screenshot object(s)")
        deleted += len(batch)
    for key in storage_keys:
        if key.startswith(LOCAL_PREFIX):
            local_segment_path(key).unlink(missing_ok=True)
            deleted += 1
    return deleted
