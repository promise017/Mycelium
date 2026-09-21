"""Merge behaviour of the single writer.

These drive the Store with synthetic Samples rather than real Win32 calls, so
they run anywhere and in milliseconds. The sampler itself is tested by running
`ppagent collect` and looking at the output -- there is nothing to assert about
"what window is in front" that does not just restate the API.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from ppagent.sampler import LOCKED, Sample
from ppagent.store import Store, read_intervals

T0 = datetime(2026, 9, 21, 9, 0, tzinfo=UTC)
EPOCH = T0 - timedelta(days=1)


def at(offset: int, app: str, title: str | None, idle: float = 0.0) -> Sample:
    return Sample(T0 + timedelta(seconds=offset), app, f"C:\\{app}", title, idle)


def drain(tmp_path: Path, samples: list[Sample], **kwargs):
    db = tmp_path / "activity.db"
    options = {
        "tick_seconds": 5.0,
        "idle_threshold": 60.0,
        "max_interval_seconds": 900.0,
        **kwargs,
    }
    store = Store(db, **options)
    store.start()
    for sample in samples:
        store.submit(sample)
    store.stop()
    return read_intervals(db, EPOCH)


def test_identical_samples_merge_into_one_interval(tmp_path: Path) -> None:
    rows = drain(
        tmp_path,
        [at(0, "chrome.exe", "A"), at(5, "chrome.exe", "A"), at(10, "chrome.exe", "A")],
    )
    assert len(rows) == 1
    assert rows[0]["app_name"] == "chrome.exe"
    assert rows[0]["active_seconds"] == 10


def test_title_change_splits_even_within_one_process(tmp_path: Path) -> None:
    # Switching browser tabs never changes the process. If the title were not
    # part of the merge key, a day of browsing would collapse to one row.
    rows = drain(
        tmp_path,
        [at(0, "chrome.exe", "docs"), at(5, "chrome.exe", "docs"), at(10, "chrome.exe", "youtube")],
    )
    assert [r["window_title"] for r in rows] == ["docs"]
    assert rows[0]["active_seconds"] == 10


def test_time_is_conserved_across_a_switch(tmp_path: Path) -> None:
    rows = drain(
        tmp_path,
        [
            at(0, "chrome.exe", "A"),
            at(5, "chrome.exe", "A"),
            at(10, "chrome.exe", "A"),
            at(15, "code.exe", "B"),
            at(20, "code.exe", "B"),
        ],
    )
    assert len(rows) == 2
    # The gap that contained the switch is credited to the window we had
    # actually observed, so the two intervals are contiguous and nothing is
    # double counted.
    assert rows[0]["active_seconds"] == 15
    assert rows[1]["active_seconds"] == 5
    assert rows[0]["ended_at"] == rows[1]["started_at"]
    assert sum(r["active_seconds"] for r in rows) == 20


def test_no_input_counts_as_idle(tmp_path: Path) -> None:
    rows = drain(
        tmp_path,
        [
            at(0, "chrome.exe", "A"),
            at(5, "chrome.exe", "A", idle=200),
            at(10, "chrome.exe", "A", idle=205),
        ],
    )
    assert len(rows) == 1
    assert rows[0]["active_seconds"] == 0
    assert rows[0]["idle_seconds"] == 10


def test_lock_opens_its_own_interval_and_is_always_idle(tmp_path: Path) -> None:
    rows = drain(
        tmp_path,
        [at(0, "chrome.exe", "A"), at(5, LOCKED, None), at(10, LOCKED, None)],
    )
    assert [r["app_name"] for r in rows] == ["chrome.exe", LOCKED]
    # Idle despite an input timer of zero -- there is nothing to do at a lock
    # screen, so the input timer is not the authority here.
    assert rows[1]["idle_seconds"] == 5
    assert rows[1]["active_seconds"] == 0


def test_long_focus_is_flushed_rather_than_held_open(tmp_path: Path) -> None:
    rows = drain(
        tmp_path,
        [
            at(0, "code.exe", "A"),
            at(5, "code.exe", "A"),
            at(10, "code.exe", "A"),
            at(15, "code.exe", "A"),
        ],
        max_interval_seconds=10.0,
    )
    # Same window throughout, but the cap closes a row so a crash cannot lose
    # the whole session and the sync step has something to send.
    assert len(rows) == 2


def test_machine_sleep_does_not_credit_hours_of_activity(tmp_path: Path) -> None:
    rows = drain(tmp_path, [at(0, "code.exe", "A"), at(3600, "code.exe", "A")])
    # An hour of wall clock passed, but only one tick was observed. The gap is
    # clamped to two ticks rather than crediting the sleep as work.
    assert sum(r["active_seconds"] for r in rows) == 10
