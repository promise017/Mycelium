"""Queue explicit desktop clock events until the server confirms them."""

import json
import sqlite3
import threading
from contextlib import closing

import httpx
from ppcommon.models import WorkShift

from . import config


class AttendanceSync:
    def __init__(self, employee_id: str, device: dict) -> None:
        self.device_id = device["device_id"]
        self._token = device["device_token"]
        self._path = config.db_path(employee_id, self.device_id).with_name("attendance.db")
        self.worker: threading.Thread | None = None

    def record(self, shift: WorkShift) -> None:
        with closing(sqlite3.connect(self._path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS pending_shifts (uuid TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            db.execute(
                "INSERT INTO pending_shifts VALUES (?, ?) ON CONFLICT(uuid) DO UPDATE SET payload = excluded.payload",
                (str(shift.uuid), shift.model_dump_json()),
            )
        self.start_sync()

    def start_sync(self) -> None:
        if not self._path.exists() or (self.worker and self.worker.is_alive()):
            return
        self.worker = threading.Thread(target=self._sync, name="attendance-sync", daemon=True)
        self.worker.start()

    def _sync(self) -> None:
        try:
            with closing(sqlite3.connect(self._path)) as db:
                while rows := db.execute("SELECT uuid, payload FROM pending_shifts ORDER BY rowid LIMIT 50").fetchall():
                    response = httpx.post(
                        f"{config.SERVER_URL}/devices/work-shifts",
                        headers={"Authorization": f"Bearer {self._token}"},
                        json=[json.loads(payload) for _, payload in rows],
                        timeout=5,
                    )
                    response.raise_for_status()
                    # Keep a clock-out that updated its queued clock-in during the request.
                    with db:
                        db.executemany("DELETE FROM pending_shifts WHERE uuid = ? AND payload = ?", rows)
        except (httpx.HTTPError, sqlite3.Error, ValueError) as error:
            print(f"Attendance sync will retry ({type(error).__name__})")
