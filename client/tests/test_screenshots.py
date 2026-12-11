from datetime import UTC, datetime, timedelta
import threading

from ppagent import config, screenshots
from ppagent.screenshots import ScreenshotRecorder
from ppcommon.models import CurrentActivity


def test_current_activity_allows_capture_only_for_recent_active_samples():
    activity = CurrentActivity(
        app_name="example.exe",
        idle_seconds=0,
        observed_at=datetime.now(UTC),
        status="active",
    )

    assert ScreenshotRecorder._should_capture(activity)
    assert not ScreenshotRecorder._should_capture(activity.model_copy(update={"status": "locked"}))
    assert not ScreenshotRecorder._should_capture(
        activity.model_copy(update={"idle_seconds": config.IDLE_THRESHOLD_SECONDS})
    )
    assert not ScreenshotRecorder._should_capture(
        activity.model_copy(update={"observed_at": activity.observed_at - timedelta(minutes=1)})
    )


def test_screenshot_sync_attempts_final_queued_clip_when_tracking_stops(tmp_path, monkeypatch):
    segment = (tmp_path / "clip.mp4", tmp_path / "clip.json", {"uuid": "test-clip"})
    uploads = []
    stop = threading.Event()
    stop.set()
    monkeypatch.setattr(screenshots, "_pending_segments", lambda directory: iter([segment]))
    monkeypatch.setattr(screenshots, "_segment_directory", lambda *args: tmp_path)

    def upload(client, video, metadata, payload, *, timeout):
        uploads.append((video, metadata, payload))

    monkeypatch.setattr(screenshots, "_upload_one", upload)
    screenshots.run_screenshot_sync("employee", "device", {"device_token": "test"}, stop)
    assert uploads == [segment]
