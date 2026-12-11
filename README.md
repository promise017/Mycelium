# Mycelium

Employee activity monitoring: a Windows agent, an ingest/reporting API, and an
admin dashboard.

## Layout

```
ppcommon/    Shared Pydantic wire contract. Imported by BOTH agent and server.
client/      Windows agent. Python 3.12, frozen to an exe with PyInstaller.
server/      FastAPI + Postgres/TimescaleDB ingest, reporting and auth.
frontend/    Admin-only dashboard.
```

`client/` and `server/` are **separate uv projects with their own `.venv` and
lockfile** — not a uv workspace. Two reasons:

1. PyInstaller freezes whatever is importable in the active environment. The
   agent's venv must not contain FastAPI, SQLAlchemy or boto3.
2. The agent is Windows-only (`pywin32`); the server runs in a Linux container.
   One lockfile can't express both cleanly.

Both depend on `ppcommon` through an editable path dependency, so a contract
change is visible to both sides at import time rather than at runtime in
production.

## Setup

```powershell
cd client
uv sync  # run on first setup or when dependencies change
.\.venv\Scripts\python.exe -m ppagent.employee_gui
# Optional terminal-based agent: .\.venv\Scripts\python.exe -m ppagent collect
```

Same shape in `server/`.

The PyQt6 employee timer shows elapsed time for the current clock-in and excludes
paused time. Clock out ends the session and keeps its total visible until
the next clock-in. Closing the window moves the clock to the Windows system tray.

### Admin dashboard

From the project root, install the dashboard build dependencies once and build
the static files:

```powershell
npm --prefix frontend ci
.\frontend\build.ps1
```

Open the FastAPI server's root URL to use the dashboard. To change graph colors,
edit `frontend/chart-colors.css`, save it, and refresh your browser. Run the
build again after changing the other dashboard sources.

## Screenshot time-lapse storage

When an employee acknowledges monitoring and starts tracking, the Windows
agent captures the primary monitor at cryptographically randomized intervals
of 10–30 seconds. It skips locked or idle screens, scales frames to at most
1280×720, and encodes the sampled screenshots at 5 fps into H.264 MP4 clips
with one video frame per screenshot.
The writer closes a clip after two minutes, at 60 frames, or when tracking
stops. The client keeps encoded clips queued for upload. Capture pauses if the
queue reaches 256 MiB. Postgres stores segment metadata and frame offsets.
Admins can play clips or jump to an individual screenshot in the employee’s
**Screen clips** section.

With no bucket configured, the API stores clips on the server’s filesystem.
On Windows the default for new clips is `%LOCALAPPDATA%/Mycelium/server/screenshot_segments`.
Set `SCREENSHOT_LOCAL_DIRECTORY` to a persistent directory for a deployed server.
Configure an object-storage bucket and region in `server/.env` to send new clips
directly to S3-compatible storage:

```dotenv
SCREENSHOT_BUCKET=mycelium-screenshots
SCREENSHOT_REGION=us-east-1
# Optional for S3-compatible providers such as MinIO:
# SCREENSHOT_ENDPOINT_URL=https://object-storage.example.com
```

Give the server's AWS credential chain permission to put and read objects in
that bucket. For local development, use a non-production bucket. Add a bucket
lifecycle rule to expire screenshot objects after the retention period your
organization chooses; 30 days is a reasonable initial setting. Schedule the
matching metadata cleanup in Postgres as well, for example:

```sql
DELETE FROM screenshot_segments
WHERE ended_at < now() - interval '30 days';
```

Run
`server/migrations/001_screenshot_segments.sql` once if the screenshot segment
table is not already present. If an upload fails, the client retains completed
clips in its local queue and retries.

Run `server/migrations/002_employee_delete_cascade.sql` to enable admin employee
removal. It makes deleting an employee cascade to their registered devices and
device-linked activity records.

Run `server/migrations/003_employee_messages.sql` to enable manager messages and
employee acknowledgements.

Run `server/migrations/004_employee_activity_feedback.sql` to support the
activity feedback API. Admins can retrieve previously submitted reports
through `GET /employees/{employee_id}/activity-feedback`.

Select an employee in Live activity to see current devices, foreground window
titles, and logs since their latest open shift began. The live view refreshes
every 12 seconds. In Employees, Activity logs follows the employee report’s date
selection and offers pages of older records.

Run `server/migrations/005_device_current_window_title.sql` to show the title of
the currently focused window in the live activity card. Rebuild/redeploy the
employee client and restart it before expecting live window titles. Activity
log entries appear as their interval closes and syncs; the current live card
shows the in-progress title sooner.

Run `server/migrations/006_device_work_shifts.sql` to show clock-in times in
Live activity and both times in employee shift history. The desktop app queues
those times locally while offline. Pausing or resuming preserves the same shift.

Run `server/migrations/007_employee_roles.sql` to enable job roles in the
employee directory.

The client uses `imageio-ffmpeg` to provide FFmpeg without requiring employees
to install it separately. Its Windows x64 wheel is about 39 MB, which increases
the employee client's install/package size. When freezing with PyInstaller,
include it with `--collect-all imageio_ffmpeg`.

## Design notes

- **Categories are a server concern.** The agent reports application facts and
  the server decides what they mean. Agents update rarely, category rules
  change weekly.
- **Screen clips use signed links.** The agent uploads to server disk by default
  or directly to object storage when a bucket is configured.
- **The client deletes synced activity locally.** It keeps intervals only
  until the server confirms their database commit, then removes those rows.
  Unconfirmed rows stay queued for retry. Screenshot files are removed after
  the server confirms the uploaded segment.
- **Keystrokes are counted, never recorded.** No key content is captured,
  stored or transmitted anywhere in this system.
- **Every record carries a client-generated UUID** so a retry after a network
  timeout dedupes instead of double-inserting.
