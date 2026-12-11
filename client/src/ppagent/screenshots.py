"""Randomized screen sampling, local time-lapse encoding, and segment upload."""

from __future__ import annotations

import json
import queue
import secrets
import threading
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from uuid import uuid4

import httpx
import imageio_ffmpeg
import mss
from PIL import Image, ImageOps
from ppcommon.models import CurrentActivity

from . import config

FRAME_SIZE = (1280, 720)
PLAYBACK_FPS = 5
SEGMENT_FRAMES = 60
SEGMENT_SECONDS = 120
MAX_PENDING_BYTES = 256 * 1024 * 1024
UPLOAD_RETRY_SECONDS = 30


def _segment_directory(employee_id: str, device_id: str) -> Path:
    path = config.db_path(employee_id, device_id).parent / "screenshot_segments"
    path.mkdir(parents=True, exist_ok=True)
    return path


class ScreenshotRecorder:
    """Capture on a random timer and encode frames on a separate thread."""

    def __init__(self, employee_id: str, device_id: str) -> None:
        self.directory = _segment_directory(employee_id, device_id)
        for partial in self.directory.glob("*.part.mp4"):
            partial.unlink(missing_ok=True)
        for temporary in self.directory.glob("*.json.tmp"):
            temporary.unlink(missing_ok=True)
        for video in self.directory.glob("*.mp4"):
            if not video.with_suffix(".json").exists():
                video.unlink(missing_ok=True)
        self._frames: queue.Queue[tuple[bytes, datetime] | None] = queue.Queue(maxsize=2)
        self._stop = threading.Event()
        self._writer_thread: threading.Thread | None = None
        self._capture_thread: threading.Thread | None = None
        self._dropped = 0
        self._spool_notice_sent = False

    def start(self, get_latest_sample, parent_stop: threading.Event) -> None:
        self._writer_thread = threading.Thread(
            target=self._write_loop,
            name="screenshot-encoder",
            daemon=True,
        )
        self._capture_thread = threading.Thread(
            target=self._capture_loop,
            args=(get_latest_sample, parent_stop),
            name="screenshot-capture",
            daemon=True,
        )
        self._writer_thread.start()
        self._capture_thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._capture_thread is not None:
            self._capture_thread.join()
        self._frames.put(None)
        if self._writer_thread is not None:
            self._writer_thread.join()

    def _pending_bytes(self) -> int:
        total = 0
        for path in self.directory.glob("*.mp4"):
            try:
                total += path.stat().st_size
            except FileNotFoundError:
                continue
        return total

    def _capture_loop(self, get_latest_sample, parent_stop: threading.Event) -> None:
        while not self._stop.is_set() and not parent_stop.is_set():
            if self._stop.wait(secrets.randbelow(21) + 10) or parent_stop.is_set():
                break
            try:
                if not self._should_capture(get_latest_sample()):
                    continue
                if self._pending_bytes() >= MAX_PENDING_BYTES:
                    if not self._spool_notice_sent:
                        print("Screenshot capture paused: pending upload storage reached 256 MB")
                        self._spool_notice_sent = True
                    continue
                self._spool_notice_sent = False

                frame = self._capture_primary_monitor()
                captured_at = datetime.now(UTC)
                self._frames.put_nowait((frame, captured_at))
            except queue.Full:
                self._dropped += 1
                print(f"Screenshot encoder is behind; skipped frame ({self._dropped} skipped)")
            except Exception as error:
                print(f"Screenshot capture failed: {error}")

    @staticmethod
    def _should_capture(sample: CurrentActivity | None) -> bool:
        if sample is None or sample.status != "active":
            return False
        if sample.idle_seconds >= config.IDLE_THRESHOLD_SECONDS:
            return False
        return (datetime.now(UTC) - sample.observed_at).total_seconds() <= config.TICK_SECONDS * 2

    @staticmethod
    def _capture_primary_monitor() -> bytes:
        with mss.mss() as screen:
            monitor = screen.monitors[1]
            shot = screen.grab(monitor)
        image = Image.frombytes("RGB", shot.size, shot.rgb)
        image = ImageOps.pad(
            image,
            FRAME_SIZE,
            method=Image.Resampling.LANCZOS,
            color=(0, 0, 0),
        )
        return image.tobytes()

    def _write_loop(self) -> None:
        active: dict | None = None
        while True:
            try:
                item = self._frames.get(timeout=max(0, active["deadline"] - monotonic())) if active else self._frames.get()
            except queue.Empty:
                try:
                    self._finish_segment(active)
                except OSError as error:
                    print(f"Could not save screenshot segment: {error}")
                active = None
                continue
            if item is None:
                break
            frame, captured_at = item
            try:
                if active is None:
                    segment_id = str(uuid4())
                    partial_path = self.directory / f"{segment_id}.part.mp4"
                    writer = imageio_ffmpeg.write_frames(
                        str(partial_path),
                        FRAME_SIZE,
                        fps=PLAYBACK_FPS,
                        codec="libx264",
                        quality=None,
                        macro_block_size=16,
                        output_params=["-preset", "medium", "-crf", "30", "-movflags", "+faststart"],
                    )
                    writer.send(None)
                    active = {
                        "uuid": segment_id,
                        "partial_path": partial_path,
                        "writer": writer,
                        "started_at": captured_at,
                        "ended_at": captured_at,
                        "offsets_ms": [],
                        "deadline": monotonic() + SEGMENT_SECONDS,
                    }

                active["writer"].send(frame)
                offset_ms = int((captured_at - active["started_at"]).total_seconds() * 1000)
                active["offsets_ms"].append(offset_ms)
                active["ended_at"] = captured_at
                if len(active["offsets_ms"]) >= SEGMENT_FRAMES or monotonic() >= active["deadline"]:
                    self._finish_segment(active)
                    active = None
            except Exception as error:
                print(f"Screenshot segment encoding failed: {error}")
                if active is not None:
                    try:
                        active["writer"].close()
                    except Exception:
                        pass
                    active["partial_path"].unlink(missing_ok=True)
                    active = None

        if active is not None:
            self._finish_segment(active)

    def _finish_segment(self, active: dict) -> None:
        writer = active["writer"]
        partial_path: Path = active["partial_path"]
        try:
            writer.close()
            if not partial_path.exists() or partial_path.stat().st_size == 0:
                partial_path.unlink(missing_ok=True)
                return

            video_path = partial_path.with_name(f"{active['uuid']}.mp4")
            partial_path.replace(video_path)
            metadata = {
                "uuid": active["uuid"],
                "started_at": active["started_at"].isoformat(),
                "ended_at": active["ended_at"].isoformat(),
                "width": FRAME_SIZE[0],
                "height": FRAME_SIZE[1],
                "fps": PLAYBACK_FPS,
                "frame_count": len(active["offsets_ms"]),
                "offsets_ms": active["offsets_ms"],
                "byte_size": video_path.stat().st_size,
            }
            temporary = video_path.with_suffix(".json.tmp")
            temporary.write_text(json.dumps(metadata), encoding="utf-8")
            temporary.replace(video_path.with_suffix(".json"))
            print(f"Prepared screenshot segment with {metadata['frame_count']} frames")
        except Exception:
            partial_path.unlink(missing_ok=True)
            raise


def _pending_segments(directory: Path):
    for metadata_path in sorted(directory.glob("*.json")):
        video_path = metadata_path.with_suffix(".mp4")
        if not video_path.exists():
            continue
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            print(f"Invalid screenshot segment metadata {metadata_path.name}: {error}")
            continue
        yield video_path, metadata_path, metadata


def _upload_one(
    client: httpx.Client, video_path: Path, metadata_path: Path, metadata: dict, *, timeout: float = 120,
) -> None:
    request = {**metadata, "storage_key": None}
    grant_response = client.post("/devices/segments/upload-url", json=request, timeout=min(timeout, 15))
    grant_response.raise_for_status()
    grant = grant_response.json()

    with video_path.open("rb") as video:
        upload_response = httpx.put(
            grant["upload_url"],
            content=video,
            headers=grant.get("headers", {"Content-Type": "video/mp4"}),
            timeout=timeout,
        )
    upload_response.raise_for_status()

    metadata["storage_key"] = grant["storage_key"]
    complete_response = client.post(
        "/devices/segments/complete",
        json=metadata,
        timeout=min(timeout, 15),
    )
    complete_response.raise_for_status()
    video_path.unlink(missing_ok=True)
    metadata_path.unlink(missing_ok=True)
    print(f"Uploaded screenshot segment {metadata['uuid']}")


def run_screenshot_sync(
    employee_id: str,
    device_id: str,
    device: dict,
    stop_event: threading.Event,
) -> None:
    directory = _segment_directory(employee_id, device_id)
    with httpx.Client(
        base_url=config.SERVER_URL,
        headers={"Authorization": f"Bearer {device['device_token']}"},
        timeout=15,
    ) as client:
        while True:
            finishing = stop_event.is_set()
            deadline = monotonic() + 10 if finishing else None
            for video_path, metadata_path, metadata in _pending_segments(directory):
                if not finishing and stop_event.is_set():
                    break
                timeout = deadline - monotonic() if deadline is not None else 120
                if timeout <= 0:
                    break
                try:
                    _upload_one(client, video_path, metadata_path, metadata, timeout=timeout)
                except httpx.HTTPStatusError as error:
                    if error.request.method == "POST" and error.response.status_code in (401, 403):
                        print("Screenshot upload stopped: device authorization failed")
                        return
                    print(f"Screenshot upload {error.request.method} failed (HTTP {error.response.status_code}); will retry")
                    break
                except (httpx.RequestError, OSError, ValueError) as error:
                    print(f"Screenshot upload failed ({type(error).__name__}); will retry")
                    break
            if finishing:
                break
            stop_event.wait(UPLOAD_RETRY_SECONDS)
