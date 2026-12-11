
from datetime import datetime

from sqlalchemy import (
    Text,
    String,
    Integer,
    BigInteger,
    DateTime,
    ForeignKey,
    CheckConstraint,
    Index,
    text,
    ForeignKeyConstraint,
    UniqueConstraint   
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


# ==========================================================
# Organisation
# ==========================================================

class Organisation(Base):
    __tablename__ = "organisations"

    org_id: Mapped[str] = mapped_column(
        Text, primary_key=True
    )
    name: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


# ==========================================================
# Admin
# ==========================================================

class Admin(Base):
    __tablename__ = "admins"

    admin_id: Mapped[str] = mapped_column(
        Text, primary_key=True
    )
    token_hash: Mapped[str] = mapped_column(
        Text, unique=True, nullable=False
    )
    label: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_seen: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    org_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey(
            "organisations.org_id",
            name="admins_org_fk",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    email: Mapped[str | None] = mapped_column(
    Text, nullable=True
    )

    password_hash: Mapped[str | None] = mapped_column(
        Text, nullable=True
        )

# ==========================================================
# Device
# ==========================================================

class Device(Base):
    __tablename__ = "devices"

    device_id: Mapped[str] = mapped_column(
        Text, primary_key=True
    )

    label: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    last_seen: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    token_hash: Mapped[str] = mapped_column(
        Text, unique=True, nullable=False
    )

    org_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey(
            "organisations.org_id",
            name="devices_org_fk",
            ondelete="CASCADE"
        ),
        nullable=False
    )

    employee_id: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )
    current_application: Mapped[str | None] = mapped_column(Text)
    current_window_title: Mapped[str | None] = mapped_column(Text)

    current_status: Mapped[str | None] = mapped_column(Text)

    activity_observed_at: Mapped[datetime | None] = mapped_column(
    DateTime(timezone=True)
)

    __table_args__ = (
        Index("idx_devices_org", "org_id"),

        ForeignKeyConstraint(
            ["org_id", "employee_id"],
            ["employees.org_id", "employees.employee_id"],
            name="devices_employee_fk",
            ondelete="CASCADE",
        ),
    )

# ==========================================================
# Enrollment Code
# ==========================================================

class EnrollmentCode(Base):
    __tablename__ = "enrollment_codes"

    code: Mapped[str] = mapped_column(
        Text, primary_key=True
    )
    org_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey(
            "organisations.org_id",
            name="enrollment_codes_org_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_by: Mapped[str | None] = mapped_column(Text)

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    max_uses: Mapped[int | None] = mapped_column(Integer)

    used: Mapped[int] = mapped_column(
        Integer, server_default=text("0"), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    __table_args__ = (
        CheckConstraint(
            "max_uses IS NULL OR max_uses > 0",
            name="enrollment_codes_max_uses_check",
        ),
        CheckConstraint(
            "used >= 0",
            name="enrollment_codes_used_check",
        ),
        Index(
            "idx_enrollment_org",
            org_id,
            created_at.desc(),
        ),
    )


# ==========================================================
# Activity Interval
# ==========================================================

class ActivityInterval(Base):
    __tablename__ = "intervals"

    uuid: Mapped[str] = mapped_column(
        Text, primary_key=True
    )
    device_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey(
            "devices.device_id",
            name="intervals_device_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    ended_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    app_name: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    exe_path: Mapped[str | None] = mapped_column(Text)
    window_title: Mapped[str | None] = mapped_column(Text)
    domain: Mapped[str | None] = mapped_column(Text)

    active_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    idle_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    key_count: Mapped[int] = mapped_column(
        Integer, server_default=text("0"), nullable=False
    )
    mouse_count: Mapped[int] = mapped_column(
        Integer, server_default=text("0"), nullable=False
    )

    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "ended_at >= started_at",
            name="intervals_check",
        ),
        CheckConstraint(
            "active_seconds >= 0",
            name="intervals_active_seconds_check",
        ),
        CheckConstraint(
            "idle_seconds >= 0",
            name="intervals_idle_seconds_check",
        ),
        CheckConstraint(
            "key_count >= 0",
            name="intervals_key_count_check",
        ),
        CheckConstraint(
            "mouse_count >= 0",
            name="intervals_mouse_count_check",
        ),
        Index("idx_intervals_app", "app_name"),
        Index(
            "idx_intervals_device_time",
            device_id,
            started_at.desc(),
        ),
        Index(
            "idx_intervals_started",
            started_at.desc(),
        ),
    )


# ==========================================================
# Application Category
# ==========================================================

class AppCategory(Base):
    __tablename__ = "app_categories"

    org_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey(
            "organisations.org_id",
            name="app_categories_org_fk",
            ondelete="CASCADE",
        ),
        primary_key=True,
    )
    app_name: Mapped[str] = mapped_column(
        Text, primary_key=True
    )
    category: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_by: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(
            "category IN ('productive', 'neutral', 'distracting')",
            name="app_categories_category_check",
        ),
        Index("idx_app_categories_category", "category"),
    )


# ==========================================================
# Screenshot
# ==========================================================

class Screenshot(Base):
    __tablename__ = "screenshots"

    uuid: Mapped[str] = mapped_column(
        Text, primary_key=True
    )
    device_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey(
            "devices.device_id",
            name="screenshots_device_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    taken_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    app_name: Mapped[str | None] = mapped_column(Text)
    window_title: Mapped[str | None] = mapped_column(Text)

    width: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    height: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    size_bytes: Mapped[int] = mapped_column(
        BigInteger, nullable=False
    )
    path: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "width > 0",
            name="screenshots_width_check",
        ),
        CheckConstraint(
            "height > 0",
            name="screenshots_height_check",
        ),
        CheckConstraint(
            "size_bytes > 0",
            name="screenshots_size_bytes_check",
        ),
        Index(
            "idx_screenshots_device_time",
            device_id,
            taken_at.desc(),
        ),
        Index(
            "idx_screenshots_taken",
            taken_at.desc(),
        ),
    )


# ==========================================================
# Screenshot Segment
# ==========================================================

class DeviceWorkShift(Base):
    __tablename__ = "device_work_shifts"

    uuid: Mapped[str] = mapped_column(Text, primary_key=True)
    device_id: Mapped[str] = mapped_column(
        ForeignKey("devices.device_id", ondelete="CASCADE"), nullable=False
    )
    clocked_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    clocked_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ScreenshotSegment(Base):
    __tablename__ = "screenshot_segments"

    uuid: Mapped[str] = mapped_column(
        Text, primary_key=True
    )
    device_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey(
            "devices.device_id",
            name="screenshot_segments_device_id_fkey",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    ended_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    width: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    height: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    fps: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    frame_count: Mapped[int] = mapped_column(
        Integer, nullable=False
    )
    offsets_ms: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), nullable=False
    )
    size_bytes: Mapped[int] = mapped_column(
        BigInteger, nullable=False
    )
    path: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "ended_at >= started_at",
            name="screenshot_segments_check",
        ),
        CheckConstraint(
            "width > 0",
            name="screenshot_segments_width_check",
        ),
        CheckConstraint(
            "height > 0",
            name="screenshot_segments_height_check",
        ),
        CheckConstraint(
            "fps > 0",
            name="screenshot_segments_fps_check",
        ),
        CheckConstraint(
            "frame_count > 0",
            name="screenshot_segments_frame_count_check",
        ),
        CheckConstraint(
            "size_bytes > 0",
            name="screenshot_segments_size_bytes_check",
        ),
        Index(
            "idx_segments_device_time",
            device_id,
            started_at.desc(),
        ),
        Index(
            "idx_segments_span",
            device_id,
            started_at,
            ended_at,
        ),
    )

class Employee(Base):
    __tablename__ = "employees"

    employee_id: Mapped[str] = mapped_column(
        Text,
        primary_key=True
    )

    org_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("organisations.org_id"),
        nullable=False
    )

    name: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    role: Mapped[str | None] = mapped_column(String(80))

    email: Mapped[str | None] = mapped_column(
        Text,
        unique=True,
        nullable=True
    )

    password_hash: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    token_hash: Mapped[str | None] = mapped_column(
        Text,
        unique=True,
        nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    last_seen: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    __table_args__ = (
        UniqueConstraint("org_id", "employee_id"),
    )


class EmployeeMessage(Base):
    __tablename__ = "employee_messages"

    message_id: Mapped[str] = mapped_column(Text, primary_key=True)
    org_id: Mapped[str] = mapped_column(Text, nullable=False)
    employee_id: Mapped[str] = mapped_column(Text, nullable=False)
    sender_admin_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("admins.admin_id", ondelete="SET NULL"),
    )
    sender_name: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivery_device_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("devices.device_id", ondelete="SET NULL"),
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_device_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("devices.device_id", ondelete="SET NULL"),
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "employee_id"],
            ["employees.org_id", "employees.employee_id"],
            name="employee_messages_employee_fk",
            ondelete="CASCADE",
        ),
        CheckConstraint("length(body) BETWEEN 1 AND 500", name="employee_messages_body_length_check"),
        Index("idx_employee_messages_employee_created", "org_id", "employee_id", "created_at"),
    )


class EmployeeActivityFeedback(Base):
    __tablename__ = "employee_activity_feedback"

    feedback_id: Mapped[str] = mapped_column(Text, primary_key=True)
    org_id: Mapped[str] = mapped_column(Text, nullable=False)
    employee_id: Mapped[str] = mapped_column(Text, nullable=False)
    interval_uuid: Mapped[str] = mapped_column(Text, nullable=False)
    app_name: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["org_id", "employee_id"],
            ["employees.org_id", "employees.employee_id"],
            name="employee_activity_feedback_employee_fk",
            ondelete="CASCADE",
        ),
        CheckConstraint("length(reason) BETWEEN 1 AND 40", name="employee_activity_feedback_reason_check"),
        CheckConstraint("length(note) <= 500", name="employee_activity_feedback_note_check"),
        Index("idx_employee_activity_feedback_org_created", "org_id", "created_at"),
    )
