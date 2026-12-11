"""Agent entrypoint for activity collection and consented screen capture.

`ppagent collect` runs until Ctrl-C. `ppagent dump` prints locally buffered
activity intervals.
"""

from __future__ import annotations

import argparse
import queue
import sqlite3
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta

from . import config, sampler
from .store import OpenInterval, Store, read_intervals
import threading

from .sync import prepare_device, run_sync
from .screenshots import ScreenshotRecorder, run_screenshot_sync

from ppcommon.models import CurrentActivity

_TITLE_WIDTH = 52


def _human(seconds: float) -> str:
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds}s"
    minutes, _ = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h{minutes:02d}m"


def _truncate(text: str | None, width: int = _TITLE_WIDTH) -> str:
    if not text:
        return "-"
    text = text.replace("\n", " ").strip()
    return text if len(text) <= width else text[: width - 1] + "…"


# -- collect ---------------------------------------------------------------


def collect(
    interval: float,
    employee_session=None,
    device_session=None,
    stop_event: threading.Event | None = None,
    on_manager_message=None,
    message_ack_queue: queue.Queue[str] | None = None,
    *,
    log_activity: bool = True,
) -> int:

    if employee_session is None or device_session is None:
        employee, device = prepare_device()
    else:
        employee, device = employee_session, device_session

    path = config.db_path(
        employee["employee_id"],
        device["device_id"]
    )

    print(f"Collecting every {interval:g}s -> {path}")
    print("Ctrl-C to stop")

    latest = None

    latest_lock = threading.Lock()

    stop_event = stop_event or threading.Event()

    def get_latest():

        with latest_lock:
            return latest

    def announce(closed: OpenInterval):

        started = closed.started_at.astimezone().strftime(
            "%H:%M:%S"
        )

        print(
            f"{started}  {closed.app_name:<18} "
            f"{_human(closed.total_seconds):>6}"
        )

    store = Store(
        path,
        tick_seconds=interval,
        idle_threshold=config.IDLE_THRESHOLD_SECONDS,
        max_interval_seconds=config.MAX_INTERVAL_SECONDS,
        on_close=announce if log_activity else None,
    )

    store.start()
    message_ack_queue = message_ack_queue or queue.Queue()

    sync_thread = threading.Thread(
        target=run_sync,
        args=(
            store,
            path,
            device,
            get_latest,
            stop_event,
            on_manager_message,
            message_ack_queue,
        ),
        daemon=True
    )

    sync_thread.start()

    screenshots = ScreenshotRecorder(
        employee["employee_id"],
        device["device_id"],
    )
    screenshots.start(get_latest, stop_event)
    screenshot_upload_stop = threading.Event()
    screenshot_sync_thread = threading.Thread(
        target=run_screenshot_sync,
        args=(employee["employee_id"], device["device_id"], device, screenshot_upload_stop),
        daemon=True,
        name="screenshot-upload",
    )
    screenshot_sync_thread.start()

    ticks = 0

    next_at = time.monotonic()

    try:

        while not stop_event.is_set():

            sample = sampler.sample()
            store.submit(sample)

            if sample.app_name == sampler.LOCKED:
                status = "locked"

            elif sample.idle_seconds >= config.IDLE_THRESHOLD_SECONDS:
                status = "idle"

            else:
                status = "active"

            with latest_lock:

                latest = CurrentActivity(
                    app_name=sample.app_name,
                    window_title=sample.window_title,
                    idle_seconds=sample.idle_seconds,
                    observed_at=sample.at,
                    status=status
                )

            ticks += 1

            next_at += interval

            delay = next_at - time.monotonic()

            if delay < 0:

                next_at = time.monotonic()
                delay = 0

            stop_event.wait(delay)

    except KeyboardInterrupt:

        print("\nStopping...")

    finally:

        stop_event.set()

        screenshots.stop()
        screenshot_upload_stop.set()
        sync_thread.join()
        screenshot_sync_thread.join()

        store.stop()

    print(f"{ticks} ticks, {store.dropped} dropped")

    return 0

    def announce(closed: OpenInterval) -> None:
        # Runs on the writer thread, right after the row is inserted.
        started = closed.started_at.astimezone().strftime("%H:%M:%S")
        print(
            f"{started}  {closed.app_name:<18} "
            f"{_truncate(closed.window_title):<{_TITLE_WIDTH}} "
            f"{_human(closed.total_seconds):>6}"
        )

    store = Store(
        path,
        tick_seconds=interval,
        idle_threshold=config.IDLE_THRESHOLD_SECONDS,
        max_interval_seconds=config.MAX_INTERVAL_SECONDS,
        on_close=announce,
    )
    store.start()

    ticks = 0
    next_at = time.monotonic()
    try:
        while True:
            store.submit(sampler.sample())
            ticks += 1

            next_at += interval
            delay = next_at - time.monotonic()
            if delay < 0:
                # Fell behind (machine was suspended, or a Win32 call blocked).
                # Resync rather than trying to catch up with a burst of ticks.
                next_at = time.monotonic()
                delay = 0.0
            time.sleep(delay)
    except KeyboardInterrupt:
        print("\nstopping...")
    finally:
        store.stop()

    print(f"{ticks} ticks, {store.dropped} dropped")
    return 0


# -- dump ------------------------------------------------------------------


def dump(days: int, min_seconds: int) -> int:
    path = config.db_path()
    midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    since = midnight - timedelta(days=days)

    rows = read_intervals(path, since)
    shown = [r for r in rows if r["active_seconds"] + r["idle_seconds"] >= min_seconds]

    print(f"{path}")
    print(f"{len(rows)} intervals since {since:%Y-%m-%d %H:%M} local", end="")
    print(f" ({len(rows) - len(shown)} under {min_seconds}s hidden)\n" if min_seconds else "\n")

    if not shown:
        print("nothing collected yet -- run `ppagent collect` first")
        return 0

    current_day = None
    for row in shown:
        started = datetime.fromisoformat(row["started_at"]).astimezone()
        if started.date() != current_day:
            current_day = started.date()
            print(f"\n{current_day:%A %d %B}")
            print("-" * 96)
        total = row["active_seconds"] + row["idle_seconds"]
        print(
            f"{started:%H:%M}  {row['app_name']:<18} "
            f"{_truncate(row['window_title']):<{_TITLE_WIDTH}} "
            f"{_human(total):>6}  {_human(row['active_seconds']):>6} active"
        )

    _print_totals(shown)
    return 0


def _print_totals(rows: list[sqlite3.Row]) -> None:
    totals: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for row in rows:
        bucket = totals[row["app_name"]]
        bucket[0] += row["active_seconds"] + row["idle_seconds"]
        bucket[1] += row["active_seconds"]

    print(f"\n{'by app ':-<96}")
    ranked = sorted(totals.items(), key=lambda kv: kv[1][0], reverse=True)
    for app, (total, active) in ranked:
        print(f"  {app:<24} {_human(total):>7}  {_human(active):>7} active")

    grand = sum(t for t, _ in totals.values())
    grand_active = sum(a for _, a in totals.values())
    print(f"\n  {'total':<24} {_human(grand):>7}  {_human(grand_active):>7} active")


# -- cli -------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(prog="ppagent", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_collect = sub.add_parser("collect", help="run the tick loop until Ctrl-C")
    p_collect.add_argument(
        "--interval",
        type=float,
        default=config.TICK_SECONDS,
        metavar="SECONDS",
        help=f"seconds between samples (default: {config.TICK_SECONDS:g})",
    )

    p_dump = sub.add_parser("dump", help="print collected intervals")
    p_dump.add_argument(
        "--days",
        type=int,
        default=0,
        help="how many days back to start from (0 = since midnight today)",
    )
    p_dump.add_argument(
        "--min-seconds",
        type=int,
        default=0,
        metavar="N",
        help="hide intervals shorter than N seconds (alt-tab flicker)",
    )

    args = parser.parse_args()
    if args.command == "collect":
        return collect(args.interval)
    return dump(args.days, args.min_seconds)


if __name__ == "__main__":
    sys.exit(main())
