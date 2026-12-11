"""PyQt desktop clock for Mycelium employees."""

from __future__ import annotations

import json
import queue
import sqlite3
import threading
from datetime import UTC, datetime
from time import monotonic

import httpx
import keyring
from ppcommon.models import WorkShift
from PyQt6.QtCore import QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QCloseEvent, QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from . import config
from .__main__ import collect
from .attendance import AttendanceSync
from .sync import EMPLOYEE_CREDENTIAL_SERVICES, prepare_device, saved_credential, saved_device

STYLESHEET = """
QWidget {
    background: #141915;
    color: #edf4ee;
    font-family: "Segoe UI";
    font-size: 14px;
}
QLabel { background: transparent; }
QLabel#brand { font-weight: 700; }
QLabel#title { font-size: 24px; font-weight: 600; }
QLabel#muted { color: #a8b9ad; }
QLabel#error { color: #ffada5; }
QFrame#timerPanel {
    background: #1e2921;
    border: 1px solid #304035;
    border-radius: 22px;
}
QLabel#timer {
    color: #f4fcf6;
    font-size: 52px;
    font-weight: 600;
}
QLineEdit {
    background: #1e2921;
    padding: 10px 12px;
    border: 1px solid #394a40;
    border-radius: 9px;
    selection-background-color: #407451;
}
QLineEdit:focus { border-color: #93ddb0; }
QPushButton {
    padding: 10px 14px;
    min-height: 24px;
    border-radius: 11px;
    border: 2px solid #3b5044;
    background: #26332b;
    color: #edf4ee;
    font-weight: 600;
}
QPushButton:hover { background: #324439; }
QPushButton:pressed { background: #1d2821; }
QPushButton:focus { border-color: #e5f7eb; }
QPushButton#primary {
    background: #9ce7b6;
    color: #112b1d;
    border-color: #9ce7b6;
}
QPushButton#primary:hover { background: #bcf0cd; border-color: #bcf0cd; }
QPushButton#primary:pressed { background: #79c99a; border-color: #79c99a; }
QPushButton#primary:focus { border-color: #f1fff5; }
QPushButton:disabled, QPushButton#primary:disabled {
    background: #27332b;
    color: #a4b1a8;
    border-color: #344339;
}
"""


def text_label(text: str, role: str = "") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setObjectName(role)
    return label


def clock_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#9ce7b6"))
    painter.drawRoundedRect(QRectF(2, 2, 60, 60), 16, 16)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor("#112b1d"), 4, cap=Qt.PenCapStyle.RoundCap))
    painter.drawEllipse(QRectF(15, 15, 34, 34))
    painter.drawLine(32, 22, 32, 32)
    painter.drawLine(32, 32, 39, 36)
    painter.end()
    return QIcon(pixmap)


class EmployeeWindow(QWidget):
    auth_finished = pyqtSignal(object, str)
    tracking_started = pyqtSignal(object, bool, object)
    tracking_finished = pyqtSignal(bool, str)
    manager_message = pyqtSignal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(config.APP_NAME)
        self.setFixedWidth(430)
        self.icon = clock_icon()
        self.setWindowIcon(self.icon)
        self.server = config.SERVER_URL.rstrip("/")
        self.session_key = f"session:{self.server}"
        self.employee_session = self._load_saved_employee()
        self.registering = False
        self.fields: dict[str, QLineEdit] = {}
        self.phase = "out"
        self.elapsed = 0.0
        self.running_since: float | None = None
        self.stop_event: threading.Event | None = None
        self.closing = False
        self.manager_dialogs: dict[str, QDialog] = {}
        self.message_ack_queue: queue.Queue[str] = queue.Queue()
        self.attendance: AttendanceSync | None = None
        self.work_shift: WorkShift | None = None

        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(24, 22, 24, 20)
        self.layout_box.setSpacing(16)
        self.view: QWidget | None = None
        self.clock_timer = QTimer(self)
        self.clock_timer.setInterval(200)
        self.clock_timer.timeout.connect(self._render_time)
        self.attendance_timer = QTimer(self)
        self.attendance_timer.setInterval(int(config.SYNC_SECONDS * 1000))
        self.attendance_timer.timeout.connect(self._sync_attendance)
        self.attendance_timer.start()
        self.auth_finished.connect(self._show_auth_result)
        self.tracking_started.connect(self._tracking_started)
        self.tracking_finished.connect(self._tracking_finished)
        self.manager_message.connect(self._show_manager_message)
        self._setup_tray()
        if self.employee_session is None:
            self.show_auth()
        else:
            self.show_clock()

    def _load_saved_employee(self) -> dict | None:
        try:
            saved = saved_credential(EMPLOYEE_CREDENTIAL_SERVICES, self.session_key)
            employee = json.loads(saved) if saved else None
        except (keyring.errors.KeyringError, TypeError, json.JSONDecodeError):
            return None
        return employee if isinstance(employee, dict) and employee.get("access_token") else None

    def _set_view(self) -> QVBoxLayout:
        if self.view is not None:
            self.layout_box.removeWidget(self.view)
            self.view.hide()
            self.view.deleteLater()
        self.view = QWidget()
        self.layout_box.addWidget(self.view)
        layout = QVBoxLayout(self.view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        return layout

    def _brand_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(9)
        icon = QLabel()
        icon.setPixmap(self.icon.pixmap(28, 28))
        row.addWidget(icon)
        row.addWidget(text_label(config.APP_NAME, "brand"))
        row.addStretch()
        return row

    def show_auth(self) -> None:
        layout = self._set_view()
        layout.addLayout(self._brand_row())
        layout.addWidget(text_label("Join your team" if self.registering else "Sign in", "title"))
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        form.setVerticalSpacing(7)
        layout.addLayout(form)
        self.fields.clear()
        if self.registering:
            self._auth_field(form, "Your name", "name")
        self._auth_field(form, "Work email", "email")
        if self.registering:
            self._auth_field(form, "Invite code", "code")
        self._auth_field(form, "Password", "password", password=True)
        if self.registering:
            self._auth_field(form, "Confirm password", "confirm", password=True)
        self.auth_error = text_label("", "error")
        self.auth_error.setWordWrap(True)
        self.auth_error.hide()
        layout.addWidget(self.auth_error)
        self.auth_button = QPushButton("Create account" if self.registering else "Sign in")
        self.auth_button.setObjectName("primary")
        self.auth_button.clicked.connect(self.submit)
        layout.addWidget(self.auth_button)
        self.auth_switch = QPushButton(
            "Back to sign in" if self.registering else "Join with an invite code",
        )
        self.auth_switch.clicked.connect(self._toggle_auth)
        layout.addWidget(self.auth_switch)
        self.fields["name" if self.registering else "email"].setFocus()
        self.adjustSize()
        self._update_tray()

    def _auth_field(
        self, form: QFormLayout, label: str, key: str, *, password: bool = False,
    ) -> None:
        field = QLineEdit()
        field.setAccessibleName(label)
        if password:
            field.setEchoMode(QLineEdit.EchoMode.Password)
        field.returnPressed.connect(self.submit)
        self.fields[key] = field
        form.addRow(label, field)

    def _toggle_auth(self) -> None:
        self.registering = not self.registering
        self.show_auth()

    def submit(self) -> None:
        if not self.auth_button.isEnabled():
            return
        values = {key: field.text() for key, field in self.fields.items()}
        if self.registering and values["password"] != values["confirm"]:
            self._show_auth_result(None, "The passwords do not match.")
            return
        self.auth_error.hide()
        self.auth_button.setEnabled(False)
        self.auth_switch.setEnabled(False)
        self.auth_button.setText("Connecting…")
        threading.Thread(
            target=self._authenticate, args=(values, self.registering), daemon=True,
        ).start()

    def _authenticate(self, values: dict[str, str], registering: bool) -> None:
        credentials = {"email": values["email"].strip(), "password": values["password"]}
        employee = None
        error = ""
        try:
            if registering:
                response = httpx.post(
                    f"{self.server}/employees/register",
                    json={
                        **credentials,
                        "name": values["name"].strip(),
                        "code": values["code"].strip(),
                    },
                    timeout=15,
                )
                response.raise_for_status()
            response = httpx.post(f"{self.server}/employees/login", json=credentials, timeout=15)
            response.raise_for_status()
            session = response.json()
            keyring.set_password(EMPLOYEE_CREDENTIAL_SERVICES[0], self.session_key, json.dumps(session))
            employee = session
        except httpx.HTTPStatusError as exc:
            error = self._http_error(exc)
        except (httpx.RequestError, ValueError, keyring.errors.KeyringError) as exc:
            error = str(exc)
        self.auth_finished.emit(employee, error)

    @staticmethod
    def _http_error(error: httpx.HTTPStatusError) -> str:
        try:
            return str(error.response.json()["detail"])
        except (TypeError, ValueError, KeyError):
            return f"Request failed ({error.response.status_code})."

    def _show_auth_result(self, employee: dict | None, error: str) -> None:
        if self.closing:
            return
        if employee is not None:
            self.employee_session = employee
            self.fields.clear()
            self.show_clock()
        else:
            self.auth_error.setText(error)
            self.auth_error.show()
            self.auth_button.setEnabled(True)
            self.auth_switch.setEnabled(True)
            self.auth_button.setText("Create account" if self.registering else "Sign in")
            self.adjustSize()

    def show_clock(self) -> None:
        try:
            device = saved_device(self.employee_session)
            if device:
                self.attendance = AttendanceSync(self.employee_session["employee_id"], device)
                self._sync_attendance()
        except (KeyError, ValueError, OSError, keyring.errors.KeyringError) as error:
            print(f"Could not restore attendance queue ({type(error).__name__})")
        layout = self._set_view()
        header = self._brand_row()
        self.status = text_label("")
        header.addWidget(self.status)
        layout.addLayout(header)
        panel = QFrame()
        panel.setObjectName("timerPanel")
        panel.setMinimumHeight(158)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setSpacing(1)
        panel_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.timer = text_label("00:00:00", "timer")
        self.timer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        panel_layout.addWidget(self.timer)
        caption = text_label("Session time", "muted")
        caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        panel_layout.addWidget(caption)
        layout.addWidget(panel)

        controls = QHBoxLayout()
        controls.setSpacing(10)
        self.primary = QPushButton()
        self.primary.setObjectName("primary")
        self.primary.clicked.connect(self._primary_action)
        self.clock_out_button = QPushButton("Clock out")
        self.clock_out_button.clicked.connect(self.clock_out)
        controls.addWidget(self.primary, 1)
        controls.addWidget(self.clock_out_button, 1)
        layout.addLayout(controls)
        self.notice = text_label("", "muted")
        self.notice.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)
        self._update_clock()
        self._render_time()
        self.clock_timer.start()
        self.adjustSize()

    def _update_clock(self, error: str = "") -> None:
        status, action, notice, accent = {
            "out": (
                "Clocked out", "Clock in", "Clock in to start activity and capture.", "#b4c5ba",
            ),
            "starting": ("Connecting", "Clock in", "Preparing your device…", "#f0cf90"),
            "running": ("Clocked in", "Pause", "Activity and screen capture are on.", "#a6ecbc"),
            "pausing": ("Pausing", "Resume", "Stopping capture…", "#f0cf90"),
            "paused": ("Paused", "Resume", "Activity and screen capture are off.", "#f0cf90"),
            "stopping": ("Clocking out", "Clock in", "Stopping capture…", "#b4c5ba"),
        }[self.phase]
        self.status.setText(status)
        self.status.setStyleSheet(
            f"color: {accent}; background: #28362e; border-radius: 12px; padding: 5px 10px;",
        )
        self.primary.setText(action)
        self.primary.setEnabled(self.phase in {"out", "running", "paused"})
        self.clock_out_button.setVisible(self.phase not in {"out", "stopping"})
        self.notice.setText(error or notice)
        self.notice.setStyleSheet("color: #ffada5;" if error else "")
        self._update_tray()

    def _render_time(self) -> None:
        seconds = self.elapsed
        if self.running_since is not None:
            seconds += monotonic() - self.running_since
        hours, remainder = divmod(int(seconds), 3600)
        minutes, seconds = divmod(remainder, 60)
        self.timer.setText(f"{hours:02d}:{minutes:02d}:{seconds:02d}")

    def _freeze_time(self) -> None:
        if self.running_since is not None:
            self.elapsed += monotonic() - self.running_since
            self.running_since = None
            self._render_time()

    def _primary_action(self) -> None:
        if self.phase == "out":
            self.clock_in()
        elif self.phase == "paused":
            self._start_tracking(new_session=False)
        elif self.phase == "running":
            self.pause()

    def _dialog(self, title: str, body: str) -> tuple[QDialog, QVBoxLayout]:
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.setFixedWidth(370)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(14)
        heading = text_label(title, "title")
        heading.setWordWrap(True)
        layout.addWidget(heading)
        message = text_label(body, "muted")
        message.setWordWrap(True)
        layout.addWidget(message)
        return dialog, layout

    def clock_in(self) -> None:
        dialog, layout = self._dialog(
            "Clock in",
            "Clocking in records app usage and periodically captures your screen. "
            "Workspace admins can review this data. You can pause or clock out at any time.",
        )
        buttons = QHBoxLayout()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(dialog.reject)
        buttons.addWidget(cancel, 1)
        confirm = QPushButton("Clock in")
        confirm.setObjectName("primary")
        confirm.clicked.connect(dialog.accept)
        buttons.addWidget(confirm, 1)
        layout.addLayout(buttons)
        cancel.setFocus()
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        if accepted and not self.closing:
            self._start_tracking(new_session=True)

    def _start_tracking(self, *, new_session: bool) -> None:
        stop_event = threading.Event()
        self.stop_event = stop_event
        self.phase = "starting"
        self._update_clock()
        threading.Thread(
            target=self._tracking_worker, args=(stop_event, new_session), daemon=True,
        ).start()

    def _tracking_worker(self, stop_event: threading.Event, new_session: bool) -> None:
        error = ""
        try:
            employee, device = prepare_device(
                monitoring_acknowledged=True, employee_session=self.employee_session,
            )
            if stop_event.is_set():
                return
            self.tracking_started.emit(stop_event, new_session, device)
            collect(
                config.TICK_SECONDS, employee, device, stop_event,
                self.manager_message.emit, self.message_ack_queue, log_activity=False,
            )
        except httpx.HTTPStatusError as exc:
            error = self._http_error(exc)
        except Exception as exc:
            error = str(exc) or type(exc).__name__
        finally:
            self.tracking_finished.emit(new_session, error)

    def _tracking_started(self, stop_event: threading.Event, new_session: bool, device: dict) -> None:
        if self.phase != "starting" or stop_event.is_set():
            return
        if new_session:
            self.elapsed = 0.0
            self.work_shift = WorkShift(clocked_in_at=datetime.now(UTC))
        self.running_since = monotonic()
        self.phase = "running"
        self._render_time()
        error = ""
        try:
            if not self.attendance or self.attendance.device_id != device["device_id"]:
                self.attendance = AttendanceSync(self.employee_session["employee_id"], device)
            if new_session:
                self.attendance.record(self.work_shift)
        except (OSError, sqlite3.Error) as exc:
            error = f"Could not save clock-in: {exc}"
        self._update_clock(error)

    def _sync_attendance(self) -> None:
        if self.attendance:
            self.attendance.start_sync()

    def _finish_work_shift(self) -> str:
        if self.work_shift is None:
            return ""
        shift, self.work_shift = self.work_shift, None
        if self.attendance is None:
            return "Could not access the attendance queue."
        try:
            self.attendance.record(shift.model_copy(update={"clocked_out_at": datetime.now(UTC)}))
        except (OSError, sqlite3.Error) as exc:
            return f"Could not save clock-out: {exc}"
        return ""

    def pause(self) -> None:
        if self.phase == "running":
            self._request_stop("pausing")

    def clock_out(self) -> None:
        if self.phase == "paused":
            self.phase = "out"
            self._update_clock(self._finish_work_shift())
        elif self.phase in {"starting", "running", "pausing"}:
            self._request_stop("stopping")

    def _request_stop(self, phase: str) -> None:
        if self.stop_event is not None:
            self.stop_event.set()
        self._freeze_time()
        self.phase = phase
        self._update_clock(self._finish_work_shift() if phase == "stopping" else "")

    def _tracking_finished(self, new_session: bool, error: str) -> None:
        self.stop_event = None
        if self.closing:
            self._quit()
            return
        self._freeze_time()
        if self.phase == "pausing" or (self.phase == "starting" and not new_session):
            self.phase = "paused"
        elif self.phase == "running":
            self.phase = "paused"
            error = error or "Tracking ended. Resume to try again."
        else:
            self.phase = "out"
        self._update_clock(error)

    def _show_manager_message(self, message, acknowledgement_queue: queue.Queue[str]) -> None:
        message_id = str(message.message_id)
        if self.closing or message_id in self.manager_dialogs:
            return
        dialog, layout = self._dialog(f"Message from {message.sender_name}", message.body)
        dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.manager_dialogs[message_id] = dialog
        dialog.finished.connect(lambda: self.manager_dialogs.pop(message_id, None))
        acknowledge = QPushButton("Acknowledge")
        acknowledge.setObjectName("primary")
        layout.addWidget(acknowledge)

        def acknowledge_message() -> None:
            acknowledgement_queue.put(message_id)
            dialog.accept()

        acknowledge.clicked.connect(acknowledge_message)
        dialog.show()

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self.icon, self)
        self.tray.setToolTip(config.APP_NAME)
        self.tray_menu = QMenu(self)
        open_action = self.tray_menu.addAction(f"Open {config.APP_NAME}", self._restore_window)
        self.tray_menu.setDefaultAction(open_action)
        self.tray_pause = self.tray_menu.addAction("Pause", self.pause)
        self.tray_out = self.tray_menu.addAction("Clock out", self.clock_out)
        self.tray_sign_out = self.tray_menu.addAction("Sign out", self.sign_out)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction(f"Quit {config.APP_NAME}", self.quit_app)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._tray_clicked)

    def _update_tray(self) -> None:
        self.tray_pause.setEnabled(self.phase == "running")
        self.tray_out.setEnabled(self.phase in {"starting", "running", "pausing", "paused"})
        self.tray_sign_out.setEnabled(self.employee_session is not None and self.phase == "out")

    def _tray_clicked(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._restore_window()

    def _restore_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event: QCloseEvent) -> None:
        event.ignore()
        if self.tray.isSystemTrayAvailable():
            self.tray.show()
            self.hide()
        else:
            self.quit_app()

    def quit_app(self) -> None:
        self.closing = True
        if self.stop_event is not None:
            self._request_stop("stopping")
        else:
            self._finish_work_shift()
            self._quit()

    def _quit(self) -> None:
        self.clock_timer.stop()
        self.attendance_timer.stop()
        self._sync_attendance()
        self._quit_after_attendance_sync()

    def _quit_after_attendance_sync(self) -> None:
        worker = self.attendance.worker if self.attendance else None
        if worker and worker.is_alive():
            QTimer.singleShot(100, self._quit_after_attendance_sync)
            return
        self.tray.hide()
        QApplication.quit()

    def sign_out(self) -> None:
        if self.employee_session is None or self.phase != "out":
            return
        self._restore_window()
        try:
            for service in EMPLOYEE_CREDENTIAL_SERVICES:
                try:
                    keyring.delete_password(service, self.session_key)
                except keyring.errors.PasswordDeleteError:
                    continue
        except keyring.errors.KeyringError as exc:
            self._update_clock(str(exc))
            return
        self.clock_timer.stop()
        for dialog in list(self.manager_dialogs.values()):
            dialog.reject()
        self.message_ack_queue = queue.Queue()
        self.employee_session = None
        self.attendance = None
        self.elapsed = 0.0
        self.registering = False
        self.show_auth()


def main() -> None:
    app = QApplication([])
    app.setApplicationName(config.APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(STYLESHEET)
    window = EmployeeWindow()
    window.show()
    app.exec()


if __name__ == "__main__":
    main()
