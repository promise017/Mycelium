# ProductivePeek

Employee activity monitoring: a Windows agent, an ingest/reporting API, and an
admin dashboard.

## Layout

```
ppcommon/    Shared Pydantic wire contract. Imported by BOTH agent and server.
client/      Windows agent. Python 3.12, frozen to an exe with PyInstaller.
server/      FastAPI + Postgres/TimescaleDB ingest, reporting and auth.
dashboard/   React + Vite admin SPA.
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
uv sync          # creates client/.venv, installs deps + ppcommon (editable)
uv run ppagent   # once the entrypoint exists
```

Same shape in `server/`.

## Design notes

- **Categories are a server concern.** The agent reports `chrome.exe` +
  `github.com`; the server decides that's productive. Agents update rarely,
  category rules change weekly.
- **Screenshots never pass through the API.** The agent requests a presigned
  URL and uploads straight to object storage.
- **Keystrokes are counted, never recorded.** No key content is captured,
  stored or transmitted anywhere in this system.
- **Every record carries a client-generated UUID** so a retry after a network
  timeout dedupes instead of double-inserting.
