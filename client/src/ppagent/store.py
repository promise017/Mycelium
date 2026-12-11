"""The single writer.

Producers push Samples onto one queue; exactly one thread drains it and owns
the only write connection. This is the structural decision the rest of the
agent hangs off, so it is worth stating plainly:

  * Four monitors writing to SQLite independently means lock contention, and
    no way to answer "which window was focused when this screenshot was taken"
    -- the records would be written by different threads with no shared clock.
  * With one writer, ordering is free. A screenshot record and the interval it
    belongs to are merged by the same thread, in the order they happened.

The writer also does the merging. A 5-second tick is 17,280 samples per day of
mostly identical data; consecutive samples that share a merge key are folded
into one interval and written only when the activity actually changes.
"""

from __future__ import annotations

import queue
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .sampler import LOCKED, Sample

_SENTINEL = object()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS intervals (
    uuid           TEXT PRIMARY KEY,
    started_at     TEXT    NOT NULL,
    ended_at       TEXT    NOT NULL,
    app_name       TEXT    NOT NULL,
    exe_path       TEXT,
    window_title   TEXT,
    domain         TEXT,
    active_seconds INTEGER NOT NULL,
    idle_seconds   INTEGER NOT NULL,
    key_count      INTEGER NOT NULL DEFAULT 0,
    mouse_count    INTEGER NOT NULL DEFAULT 0,
    synced         INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_intervals_unsynced
    ON intervals (synced, started_at);
"""
# domain, key_count and mouse_count are unused in step 1 but present from the
# start: the columns mirror ppcommon.ActivityInterval field for field, so the
# sync step becomes a straight row -> model mapping with no migration.


def connect(path: Path) -> sqlite3.Connection:
    """Open the local buffer, creating it if needed."""
    conn = sqlite3.connect(path, isolation_level=None)
    # WAL lets the dump command read while collect is still writing.
    conn.execute("PRAGMA journal_mode=WAL")
    # NORMAL trades a fsync per commit for a small window of loss on power cut.
    # Losing the last few seconds of activity is not worth the disk churn on
    # somebody's work machine.
    conn.execute("PRAGMA synchronous=NORMAL")
    # Activity rows can include window titles. Overwrite deleted cell content
    # so synced rows are not left in reusable SQLite pages.
    conn.execute("PRAGMA secure_delete=ON")
    conn.executescript(_SCHEMA)
    # Older clients retained acknowledged rows with synced=1. They are already
    # safely stored on the server, so clear those local copies on upgrade.
    conn.execute("DELETE FROM intervals WHERE synced = 1")
    return conn


@dataclass
class OpenInterval:
    """The run of samples currently being merged. Not yet on disk."""

    merge_key: tuple[str, str | None]
    app_name: str
    exe_path: str | None
    window_title: str | None
    started_at: datetime
    ended_at: datetime
    active_seconds: float = 0.0
    idle_seconds: float = 0.0

    @property
    def total_seconds(self) -> float:
        return self.active_seconds + self.idle_seconds


class Store:
    """Queue in, merged intervals out."""

    def __init__(
        self,
        path: Path,
        *,
        tick_seconds: float,
        idle_threshold: float,
        max_interval_seconds: float,
        on_close: Callable[[OpenInterval], None] | None = None,
    ) -> None:
        self._path = path
        self._tick = tick_seconds
        self._idle_threshold = idle_threshold
        self._max_interval = max_interval_seconds
        self._on_close = on_close

        self._queue: queue.Queue = queue.Queue(maxsize=10_000)
        self._thread: threading.Thread | None = None
        self._conn: sqlite3.Connection | None = None
        self._open: OpenInterval | None = None
        self._last_at: datetime | None = None
        self.dropped = 0

    # -- producer side -----------------------------------------------------

    def submit(self, item: Sample) -> None:
        """Called from monitor threads. Never blocks."""
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            # A full queue means the writer is wedged. Dropping a sample is the
            # right failure: the agent must never stall the machine it watches.
            self.dropped += 1

    def acknowledge(self, ids: list[str]) -> bool:
        """Remove server-acknowledged intervals, preserving the single-writer
        rule. Returns False if the queue stayed full."""
        try:
            self._queue.put(("acknowledge", ids), timeout=5)
            return True
        except queue.Full:
            return False

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="store-writer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Flush the open interval and close the connection."""
        if self._thread is None:
            return
        try:
            self._queue.put(_SENTINEL, timeout=5)
        except queue.Full:
            pass
        self._thread.join(timeout=10)
        self._thread = None

    # -- writer thread -----------------------------------------------------

    def _run(self) -> None:
        self._conn = connect(self._path)

        try:
            while True:
                item = self._queue.get()

                if item is _SENTINEL:
                    self._close_open()
                    return

                if isinstance(item, tuple) and item[0] == "acknowledge":
                    self._conn.executemany(
                        "DELETE FROM intervals WHERE uuid = ?",
                        [(uid,) for uid in item[1]],
                    )
                    continue

                self._ingest(item)

        finally:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def _ingest(self, s: Sample) -> None:
        elapsed = self._elapsed_since_last(s.at)
        self._last_at = s.at
        # A locked screen is idle by definition, whatever the input timer says.
        # The *new* sample decides how the gap is classified: an idle timer of
        # 200s at this tick means there was no input during the gap either.
        gap_was_idle = s.app_name == LOCKED or s.idle_seconds >= self._idle_threshold

        current = self._open
        if current is not None:
            # Credit the elapsed time to the state we last observed, not to the
            # one we are only now seeing. Sampling cannot tell us when during
            # the gap the switch happened, and crediting it forward would give
            # a brand-new interval more seconds than its own span covers.
            current.ended_at = s.at
            if gap_was_idle:
                current.idle_seconds += elapsed
            else:
                current.active_seconds += elapsed

        if current is None:
            self._open = self._begin(s)
        elif self._should_close(current, s):
            self._close_open()
            self._open = self._begin(s)

    def _should_close(self, current: OpenInterval, s: Sample) -> bool:
        """Two unrelated reasons, kept apart on purpose.

        The first is the whole point of merging: the activity changed, so the
        run ends. The second is a durability cap -- the activity has not
        changed, but an interval held open indefinitely is one a crash loses
        and one the sync step cannot see.
        """
        if s.merge_key != current.merge_key:
            return True
        return (s.at - current.started_at).total_seconds() >= self._max_interval

    def _elapsed_since_last(self, now: datetime) -> float:
        """Real time covered by this tick, clamped.

        Using the wall-clock gap rather than assuming one tick matters because
        the gap is not always one tick: if the machine sleeps for three hours,
        the first sample after resume would otherwise credit three hours of
        activity to whatever window happened to be focused.
        """
        if self._last_at is None:
            return 0.0
        gap = (now - self._last_at).total_seconds()
        return min(max(gap, 0.0), self._tick * 2)

    def _begin(self, s: Sample) -> OpenInterval:
        return OpenInterval(
            merge_key=s.merge_key,
            app_name=s.app_name,
            exe_path=s.exe_path,
            window_title=s.window_title,
            started_at=s.at,
            ended_at=s.at,
        )

    def _close_open(self) -> None:
        current, self._open = self._open, None
        if current is None or current.total_seconds <= 0:
            return
        assert self._conn is not None
        self._conn.execute(
            """
            INSERT INTO intervals (
                uuid, started_at, ended_at, app_name, exe_path, window_title,
                active_seconds, idle_seconds
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid4()),
                current.started_at.isoformat(),
                current.ended_at.isoformat(),
                current.app_name,
                current.exe_path,
                current.window_title,
                round(current.active_seconds),
                round(current.idle_seconds),
            ),
        )
        if self._on_close is not None:
            self._on_close(current)


# -- read side -------------------------------------------------------------


def read_intervals(path: Path, since: datetime) -> list[sqlite3.Row]:
    """Intervals that ended at or after `since`, oldest first."""
    conn = connect(path)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(
            """
            SELECT * FROM intervals
            WHERE ended_at >= ?
            ORDER BY started_at
            """,
            (since.astimezone(UTC).isoformat(),),
        ).fetchall()
    finally:
        conn.close()


def read_unsynced(path: Path, limit: int = 100) -> list[dict]:
    """Oldest unsynced intervals, as plain dicts ready to send to the server."""
    conn = connect(path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT *
            FROM intervals
            WHERE synced = 0
            ORDER BY started_at
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()
