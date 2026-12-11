"""The wire contract between the Mycelium agent and server.

This module is imported by *both* sides. Agents live on machines that are slow
to update, so treat every change here as a public API change:

  * Only ever ADD optional fields. Never rename or remove one.
  * Bump SCHEMA_VERSION when you add something the server must branch on.
  * Models use `extra="ignore"` so a newer agent talking to an older server
    degrades quietly instead of erroring on unknown fields.
"""

from __future__ import annotations

from enum import Enum
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = 1


class _Wire(BaseModel):
    # Forward compatibility: unknown fields from a newer peer are dropped,
    # not rejected. See module docstring.
    model_config = ConfigDict(extra="ignore")


# --------------------------------------------------------------------------
# Enums
# --------------------------------------------------------------------------


class ActivityCategory(str, Enum):
    """Assigned by the SERVER, never by the agent.

    Category rules change often; agents update rarely. The agent reports raw
    facts (app name, domain) and the server decides what they mean.
    """

    PRODUCTIVE = "productive"
    UNPRODUCTIVE = "unproductive"
    NEUTRAL = "neutral"
    UNCATEGORIZED = "uncategorized"


class SessionEventKind(str, Enum):
    AGENT_START = "agent_start"
    AGENT_STOP = "agent_stop"
    SHIFT_START = "shift_start"
    SHIFT_STOP = "shift_stop"
    IDLE_START = "idle_start"
    IDLE_END = "idle_end"
    LOCK = "lock"
    UNLOCK = "unlock"
    SLEEP = "sleep"
    RESUME = "resume"
    PAUSED_BY_USER = "paused_by_user"
    RESUMED_BY_USER = "resumed_by_user"


class ScreenshotSkipReason(str, Enum):
    PRIVACY_BLOCKLIST = "privacy_blocklist"
    USER_PAUSED = "user_paused"
    SCREEN_LOCKED = "screen_locked"
    IDLE = "idle"
    CAPTURE_FAILED = "capture_failed"


# --------------------------------------------------------------------------
# Records produced by the agent
# --------------------------------------------------------------------------


class ActivityInterval(_Wire):
    """A run of consecutive ticks that shared the same foreground window.

    The agent samples every few seconds but merges identical consecutive
    samples before storing, so this is roughly one row per app switch rather
    than one row per tick.
    """

    uuid: UUID = Field(default_factory=uuid4)
    started_at: AwareDatetime
    ended_at: AwareDatetime

    app_name: str
    exe_path: str | None = None
    window_title: str | None = None
    domain: str | None = None
    """Host only (e.g. "github.com"). Never a full URL - paths and query
    strings routinely carry tokens, record IDs and search terms."""

    active_seconds: int = Field(ge=0)
    idle_seconds: int = Field(ge=0)

    key_count: int = Field(default=0, ge=0)
    mouse_count: int = Field(default=0, ge=0)
    """Counts only. Key *content* is never captured, stored or transmitted."""

    @model_validator(mode="after")
    def _check_bounds(self) -> ActivityInterval:
        if self.ended_at <= self.started_at:
            raise ValueError("ended_at must be after started_at")
        span = (self.ended_at - self.started_at).total_seconds()
        # Allow a tick of slack for rounding at interval boundaries.
        if self.active_seconds + self.idle_seconds > span + 5:
            raise ValueError("active + idle exceeds the interval duration")
        return self


class SessionEvent(_Wire):
    uuid: UUID = Field(default_factory=uuid4)
    at: AwareDatetime
    kind: SessionEventKind
    meta: dict[str, str] = Field(default_factory=dict)


class ScreenshotMeta(_Wire):
    """Metadata only. The image bytes go straight to object storage via a
    presigned URL and never pass through the API server."""

    uuid: UUID = Field(default_factory=uuid4)
    captured_at: AwareDatetime

    storage_key: str | None = None
    thumb_key: str | None = None
    width: int | None = None
    height: int | None = None
    byte_size: int | None = None
    monitor_index: int = 0

    app_name: str | None = None
    window_title: str | None = None
    blurred: bool = False

    skipped_reason: ScreenshotSkipReason | None = None
    """When set, no image exists - the agent recorded that it deliberately
    did not capture, which is itself worth reporting."""


# --------------------------------------------------------------------------
# Ingest envelope
# --------------------------------------------------------------------------

class CurrentActivity(_Wire):
    app_name: str
    window_title: str | None = None
    idle_seconds: float = Field(ge=0)
    observed_at: AwareDatetime
    status: str

class WorkShift(_Wire):
    uuid: UUID = Field(default_factory=uuid4)
    clocked_in_at: AwareDatetime
    clocked_out_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def validate_shift_times(self) -> WorkShift:
        if self.clocked_out_at is not None and self.clocked_out_at < self.clocked_in_at:
            raise ValueError("Clock-out cannot precede clock-in")
        return self


class ActivityBatch(_Wire):
    schema_version: int = SCHEMA_VERSION
    device_id: UUID
    agent_version: str
    sent_at: AwareDatetime
    timezone: str
    """IANA name, e.g. "Asia/Kolkata". Needed to render local work hours."""

    intervals: list[ActivityInterval] = Field(default_factory=list)
    events: list[SessionEvent] = Field(default_factory=list)
    screenshots: list[ScreenshotMeta] = Field(default_factory=list)
    current_activity: CurrentActivity | None = None
    message_acknowledgements: list[UUID] = Field(default_factory=list)


class ManagerMessage(_Wire):
    message_id: UUID
    sender_name: str
    body: str
    created_at: AwareDatetime

class RejectedRecord(_Wire):
    uuid: UUID
    reason: str


class IngestAck(_Wire):
    accepted: int = 0
    duplicate: int = 0
    """Retries after a timeout are expected and must be harmless - the server
    dedupes on record uuid rather than creating a second row."""
    rejected: list[RejectedRecord] = Field(default_factory=list)

    server_time: AwareDatetime
    """Lets the agent detect clock skew. Users change their system clock."""
    acknowledged_ids: list[UUID] = Field(default_factory=list)
    messages: list[ManagerMessage] = Field(default_factory=list)


# --------------------------------------------------------------------------
# Screenshot upload handshake
# --------------------------------------------------------------------------


class ScreenshotUploadRequest(_Wire):
    uuid: UUID
    captured_at: AwareDatetime
    content_type: str = "image/webp"
    byte_size: int = Field(ge=0)


class ScreenshotUploadGrant(_Wire):
    upload_url: str
    storage_key: str
    expires_at: AwareDatetime
    headers: dict[str, str] = Field(default_factory=dict)


class ScreenshotSegmentUpload(_Wire):
    """Metadata for one locally encoded time-lapse segment."""

    uuid: UUID
    storage_key: str | None = None
    started_at: AwareDatetime
    ended_at: AwareDatetime
    width: int = Field(gt=0, le=1280)
    height: int = Field(gt=0, le=720)
    fps: int = Field(default=1, ge=1, le=5)
    frame_count: int = Field(ge=1, le=60)
    offsets_ms: list[int] = Field(max_length=60)
    byte_size: int = Field(gt=0, le=50 * 1024 * 1024)

    @model_validator(mode="after")
    def validate_offsets(self) -> ScreenshotSegmentUpload:
        if len(self.offsets_ms) != self.frame_count:
            raise ValueError("offset count must match frame count")
        if not self.offsets_ms or self.offsets_ms[0] != 0:
            raise ValueError("first frame offset must be zero")
        if any(offset < 0 for offset in self.offsets_ms):
            raise ValueError("frame offsets cannot be negative")
        if any(a >= b for a, b in zip(self.offsets_ms, self.offsets_ms[1:])):
            raise ValueError("frame offsets must be strictly increasing")
        if self.ended_at < self.started_at:
            raise ValueError("segment end must not precede its start")
        elapsed_ms = int((self.ended_at - self.started_at).total_seconds() * 1000)
        if self.offsets_ms[-1] > elapsed_ms:
            raise ValueError("frame offset cannot exceed segment duration")
        return self


class ScreenshotSegmentGrant(_Wire):
    upload_url: str
    storage_key: str
    expires_at: AwareDatetime
    headers: dict[str, str] = Field(default_factory=dict)
