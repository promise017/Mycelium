"""Agent tunables.

Every value here is a stand-in for something the server will push later, so
they live in one place: swapping the source becomes a single edit rather than
a hunt through the monitor code.
"""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "Mycelium"
LEGACY_APP_NAME = "ProductivePeek"

TICK_SECONDS = 5.0
"""How often the foreground window is sampled."""

IDLE_THRESHOLD_SECONDS = 60.0
"""No keyboard or mouse for this long and the tick counts as idle rather than
active. Sixty seconds is short enough to catch a coffee break and long enough
that reading a page without touching anything is not punished."""

MAX_INTERVAL_SECONDS = 15 * 60
"""Force an interval closed after this long even if the window never changed.

Without a cap, leaving one window focused all day produces a single row that
is not written until the agent shuts down -- so a crash loses the whole day,
and nothing is available to sync in the meantime."""


SERVER_URL = (
    os.environ.get("MYCELIUM_SERVER_URL")
    or os.environ.get("PRODUCTIVEPEEK_SERVER_URL")
    or "http://127.0.0.1:8000"
).rstrip("/")

SYNC_SECONDS = 5

BATCH_SIZE = 100

WORK_TIMEZONE = "Asia/Kathmandu"

def db_path(
    employee_id: str | None = None,
    device_id: str | None = None
) -> Path:

    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())

    relative = Path()

    if employee_id is not None:
        relative /= employee_id

    if device_id is not None:
        relative /= device_id

    directory = base / APP_NAME / relative
    legacy = base / LEGACY_APP_NAME / relative
    files = ("activity.db", "attendance.db", "screenshot_segments")
    if not any((directory / name).exists() for name in files) and any((legacy / name).exists() for name in files):
        directory = legacy

    directory.mkdir(parents=True, exist_ok=True)

    return directory / "activity.db"
