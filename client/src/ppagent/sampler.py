"""One tick: which window is in front, and how long since the user touched
anything.

Windows only. Every call in here is a synchronous Win32 call -- which is why
the agent is built from threads rather than asyncio. There is nothing to await.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from datetime import UTC, datetime

import psutil
import win32gui
import win32process

LOCKED = "__locked__"
"""Pseudo app name used while the workstation is locked. It flows through the
merge logic like any other app, so a lock naturally closes the open interval
and opens its own."""

NO_WINDOW = "__none__"
"""Pseudo app name for "nothing is focused" -- briefly true during app
switches and while the desktop itself has focus."""

_DESKTOP_READOBJECTS = 0x0001


@dataclass(frozen=True, slots=True)
class Sample:
    """A single observation. Cheap to make; thousands per day."""

    at: datetime
    app_name: str
    exe_path: str | None
    window_title: str | None
    idle_seconds: float

    @property
    def merge_key(self) -> tuple[str, str | None]:
        """What makes two consecutive samples "the same activity".

        Title is part of the key on purpose: switching browser tabs never
        changes the process, and tab switches are exactly what we need to see.
        """
        return (self.app_name, self.window_title)


class _LastInputInfo(ctypes.Structure):
    _fields_ = (("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD))


def idle_seconds() -> float:
    """Seconds since the last keyboard or mouse input, system-wide.

    This is a count of *events*, not content -- the API returns a timestamp and
    nothing else. No key is captured here or anywhere in the agent.
    """
    info = _LastInputInfo()
    info.cbSize = ctypes.sizeof(info)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    # Both values are 32-bit millisecond tick counts that wrap roughly every
    # 49.7 days. Taking the difference modulo 2**32 stays correct across the
    # wrap; plain subtraction would briefly report a ~49-day idle time.
    elapsed_ms = (ctypes.windll.kernel32.GetTickCount() - info.dwTime) % 2**32
    return elapsed_ms / 1000.0


def is_locked() -> bool:
    """True while the secure desktop is in front (lock screen or a UAC prompt).

    There is no direct "is locked" API. OpenInputDesktop fails with access
    denied when the input desktop belongs to Winlogon, which is the documented
    way to infer it.
    """
    handle = ctypes.windll.user32.OpenInputDesktop(0, False, _DESKTOP_READOBJECTS)
    if not handle:
        return True
    ctypes.windll.user32.CloseDesktop(handle)
    return False


def _process_of(hwnd: int) -> tuple[str, str | None]:
    """Executable name and full path behind a window handle."""
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        proc = psutil.Process(pid)
        return proc.name(), proc.exe()
    except (psutil.Error, OSError):
        # AccessDenied is routine: any window owned by an elevated process
        # refuses to name its executable to a non-elevated agent.
        return "unknown", None


def sample() -> Sample:
    """Take one observation of the current foreground state."""
    now = datetime.now(UTC)
    idle = idle_seconds()

    if is_locked():
        return Sample(now, LOCKED, None, None, idle)

    hwnd = win32gui.GetForegroundWindow()
    if not hwnd:
        return Sample(now, NO_WINDOW, None, None, idle)

    title = win32gui.GetWindowText(hwnd) or None
    app_name, exe_path = _process_of(hwnd)
    return Sample(now, app_name, exe_path, title, idle)
