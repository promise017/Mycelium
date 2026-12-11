import json
import queue
import socket
import sqlite3
import threading

from datetime import datetime, UTC
from getpass import getpass

import httpx
import keyring

from ppcommon.models import (
    ActivityBatch,
    ActivityInterval,
    CurrentActivity,
    IngestAck
)

from . import __version__, config
from .store import read_unsynced

DEVICE_CREDENTIAL_SERVICES = (config.APP_NAME, config.LEGACY_APP_NAME)
EMPLOYEE_CREDENTIAL_SERVICES = tuple(f"{name}Employee" for name in DEVICE_CREDENTIAL_SERVICES)


def saved_credential(services: tuple[str, ...], account: str) -> str | None:
    for service in services:
        saved = keyring.get_password(service, account)
        if saved is not None:
            return saved
    return None


def login():

    saved = saved_credential(
        EMPLOYEE_CREDENTIAL_SERVICES,
        f"session:{config.SERVER_URL.rstrip('/')}"
    )

    if saved is not None:
        try:
            return json.loads(saved)
        except (TypeError, json.JSONDecodeError):
            pass

    email = input("Enter email: ")
    password = getpass("Enter password: ")

    response = httpx.post(
        f"{config.SERVER_URL}/employees/login",
        json={
            "email": email,
            "password": password
        },
        timeout=10
    )

    response.raise_for_status()

    return response.json()


def enroll_device(employee_token):

    response = httpx.post(
        f"{config.SERVER_URL}/devices/enroll",
        headers={
            "Authorization": f"Bearer {employee_token}"
        },
        json={
            "label": socket.gethostname(),
            "monitoring_acknowledged": True
        },
        timeout=10
    )

    response.raise_for_status()

    return response.json()


def _device_account(employee: dict) -> str:
    return f"{config.SERVER_URL}:{employee['org_id']}:{employee['employee_id']}"


def saved_device(employee: dict) -> dict | None:
    saved = saved_credential(DEVICE_CREDENTIAL_SERVICES, _device_account(employee))
    return json.loads(saved) if saved is not None else None


def prepare_device(monitoring_acknowledged=False, *, employee_session=None):

    employee = login() if employee_session is None else employee_session

    print("Logged in as:", employee["name"])

    print(
        f"During this work session, {config.APP_NAME} records application usage "
        "and active/idle duration, and captures screen images at random "
        "10-30 second intervals for short time-lapse clips. Workspace admins "
        "can review those clips."
    )

    if not monitoring_acknowledged:
        acknowledged = input(
            "Acknowledge activity and screenshot monitoring, then start? (yes/no): "
        )

        if acknowledged.strip().lower() != "yes":
            raise SystemExit("Monitoring cancelled.")

    device = saved_device(employee)
    if device is not None:

        print("Using registered device")

    else:

        device = enroll_device(
            employee["access_token"]
        )

        keyring.set_password(
            DEVICE_CREDENTIAL_SERVICES[0],
            _device_account(employee),
            json.dumps({
                "device_id": device["device_id"],
                "device_token": device["device_token"]
            })
        )

        print("Device registered successfully")

    return employee, device


def sync_activity(
    client,
    store,
    path,
    device_id,
    latest_sample,
    message_ack_queue: queue.Queue[str] | None = None,
):

    rows = read_unsynced(
        path,
        config.BATCH_SIZE
    )

    intervals = []

    for row in rows:

        # Window titles are included so workspace admins can inspect the same
        # activity detail the agent prints locally. Executable paths stay local.
        row["exe_path"] = None

        intervals.append(
            ActivityInterval.model_validate(row)
        )

    message_acknowledgements = []
    if message_ack_queue is not None:
        while True:
            try:
                message_acknowledgements.append(message_ack_queue.get_nowait())
            except queue.Empty:
                break

    batch = ActivityBatch(
        device_id=device_id,
        agent_version=__version__,
        sent_at=datetime.now(UTC),
        timezone=config.WORK_TIMEZONE,
        intervals=intervals,
        current_activity=latest_sample,
        message_acknowledgements=message_acknowledgements,
    )

    try:
        response = client.post(
            "/devices/sync",
            json=batch.model_dump(mode="json")
        )
        response.raise_for_status()
    except Exception:
        if message_ack_queue is not None:
            for message_id in message_acknowledgements:
                message_ack_queue.put(message_id)
        raise

    ack = IngestAck.model_validate(
        response.json()
    )

    sent_ids = {
        str(interval.uuid)
        for interval in intervals
    }

    ids = [
        str(uid)
        for uid in ack.acknowledged_ids
        if str(uid) in sent_ids
    ]

    if ids:

        store.acknowledge(ids)

        print(f"Synchronized {len(ids)} intervals")

    return ack.messages


def run_sync(
    store,
    path,
    device,
    get_latest,
    stop_event: threading.Event,
    on_manager_message=None,
    message_ack_queue: queue.Queue[str] | None = None,
):

    delay = config.SYNC_SECONDS
    message_ack_queue = message_ack_queue or queue.Queue()
    logged_message_ids: set[str] = set()

    with httpx.Client(
        base_url=config.SERVER_URL,
        headers={
            "Authorization":
                f"Bearer {device['device_token']}"
        },
        timeout=10
    ) as client:

        while not stop_event.is_set():

            try:

                messages = sync_activity(
                    client,
                    store,
                    path,
                    device["device_id"],
                    get_latest(),
                    message_ack_queue,
                )

                for message in messages:
                    message_id = str(message.message_id)
                    if on_manager_message is not None:
                        try:
                            on_manager_message(message, message_ack_queue)
                        except Exception as error:
                            print(f"Could not display manager message: {error}")
                    elif message_id not in logged_message_ids:
                        print(f"Manager message from {message.sender_name}: {message.body}")
                        logged_message_ids.add(message_id)

                delay = config.SYNC_SECONDS

            except httpx.HTTPStatusError as error:

                if error.response.status_code in (401, 403):

                    print("Device authorization failed")

                    stop_event.set()
                    return

                print("Server error:", error)

                delay = min(delay * 2, 60)

            except (
                httpx.RequestError,
                sqlite3.Error,
                queue.Full,
                ValueError
            ) as error:

                print("Sync failed:", error)

                delay = min(delay * 2, 60)

            stop_event.wait(delay)
