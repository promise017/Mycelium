from datetime import UTC, datetime, timedelta

import httpx
from ppcommon.models import WorkShift

from ppagent import attendance


def test_clock_out_survives_a_retry_and_an_in_flight_clock_in(tmp_path, monkeypatch):
    monkeypatch.setattr(attendance.config, "db_path", lambda *args: tmp_path / "activity.db")
    device = {"device_id": "test-device", "device_token": "test"}
    queue = attendance.AttendanceSync("employee", device)
    started = WorkShift(clocked_in_at=datetime.now(UTC))
    ended = started.model_copy(update={"clocked_out_at": started.clocked_in_at + timedelta(minutes=1)})
    sent = []

    def send(url, *, headers, json, timeout):
        sent.append(json[0]["clocked_out_at"])
        if len(sent) == 1:
            raise httpx.ConnectError("offline")
        if len(sent) == 2:
            queue_after_restart.record(ended)
        return httpx.Response(204, request=httpx.Request("POST", url))

    monkeypatch.setattr(attendance.httpx, "post", send)
    queue.record(started)
    queue.worker.join(5)
    assert not queue.worker.is_alive()
    queue_after_restart = attendance.AttendanceSync("employee", device)
    queue_after_restart.start_sync()
    queue_after_restart.worker.join(5)
    assert not queue_after_restart.worker.is_alive()
    assert sent == [None, None, ended.model_dump(mode="json")["clocked_out_at"]]
