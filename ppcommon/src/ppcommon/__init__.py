"""Shared data contract between the ProductivePeek agent and server."""

from ppcommon.models import (
    SCHEMA_VERSION,
    ActivityBatch,
    ActivityCategory,
    ActivityInterval,
    IngestAck,
    RejectedRecord,
    ScreenshotMeta,
    ScreenshotSkipReason,
    ScreenshotUploadGrant,
    ScreenshotUploadRequest,
    SessionEvent,
    SessionEventKind,
)

__all__ = [
    "SCHEMA_VERSION",
    "ActivityBatch",
    "ActivityCategory",
    "ActivityInterval",
    "IngestAck",
    "RejectedRecord",
    "ScreenshotMeta",
    "ScreenshotSkipReason",
    "ScreenshotUploadGrant",
    "ScreenshotUploadRequest",
    "SessionEvent",
    "SessionEventKind",
]
