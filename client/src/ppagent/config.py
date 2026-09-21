"""Agent tunables.

Every value here is a stand-in for something the server will push later, so
they live in one place: swapping the source becomes a single edit rather than
a hunt through the monitor code.
"""

from __future__ import annotations

import os
from pathlib import Path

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


def db_path() -> Path:
    """Local buffer location. Per-user, because the agent runs per Windows
    session and two employees on one machine must not share a database."""
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    directory = base / "ProductivePeek"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "activity.db"
