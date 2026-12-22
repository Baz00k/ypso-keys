"""Pages of the graphical wizard. Widgets only talk to ``ypso_keys.api`` via the wizard."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, cast

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QStandardItemModel
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import api, messages
from ..progress import CancelToken
from ..results import Device
from .tasks import ProgressCallback
from .theme import FlatComboBox

if TYPE_CHECKING:
    from .wizard import Wizard

FINISHING_TEXT = "Finishing, putting the phone back to normal…"

# Input order of the stages reported by api.transfer.
TRANSFER_STAGES = (
    "waiting_for_root",
    "installing_frida",
    "checking_source",
    "stopping_app",
    "bluetooth_off",
    "starting_frida",
    "reading_key",
    "cleaning_up",
    "saving_session",
    "copying_to_aaps",
)


def _heading(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("pageHeading")
    return label


def _subtitle(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("pageSubtitle")
    label.setWordWrap(True)
    return label


def _chip(name: str, parent: QWidget) -> QLabel:
    label = QLabel("Not checked yet", parent)
    label.setObjectName("statusChip")
    label.setProperty("role", name)
    return label


def _set_chip(label: QLabel, state: str, text: str) -> None:
    """Colour a status chip by state (ready / notready / busy / failed) and set its text."""
    label.setText(text)
    label.setProperty("state", state)
    style = label.style()
    style.unpolish(label)
    style.polish(label)


def _clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            continue
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()


def _text_field(mapping: dict[str, Any], key: str) -> str:
    value = mapping.get(key)
    return value if isinstance(value, str) else ""


def _format_expiry(value: object) -> str:
    if not isinstance(value, str) or not value:
        return "unknown"
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return "unknown"
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone().strftime("%Y-%m-%d %H:%M")


class ErrorArea(QWidget):
    """Shows a friendly error for a stable code and, when needed, a repair button."""

    repair_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.error_label = QLabel(self)
        self.error_label.setObjectName("errorLabel")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        self.repair_button = QPushButton("Repair source phone", self)
        self.repair_button.setObjectName("repairButton")
        self.repair_button.hide()
        layout.addWidget(self.error_label)
        layout.addWidget(self.repair_button)
        self.repair_button.clicked.connect(self._repair_clicked)

    def _repair_clicked(self, _checked: bool = False) -> None:
        self.repair_requested.emit()

    def show_error(self, code: str) -> None:
        self.error_label.setText(messages.error_text(code))
        self.error_label.show()
        self.repair_button.setVisible(code in ("recovery_required", "cleanup_failed"))
        self.repair_button.setEnabled(True)

    def show_note(self, text: str) -> None:
        self.error_label.setText(text)
        self.error_label.show()
        self.repair_button.hide()

    def clear(self) -> None:
        self.error_label.clear()
        self.error_label.hide()
        self.repair_button.hide()

    def set_controls_enabled(self, enabled: bool) -> None:
        self.repair_button.setEnabled(enabled)


class WizardPage(QWidget):
    next_label: str = "Next"

    def __init__(self, wizard: Wizard) -> None:
        super().__init__(wizard)
        self.setObjectName("page")
        self.wizard = wizard

    def on_enter(self) -> None:
        pass

    def can_go_next(self) -> bool:
        return True

    def back_visible(self) -> bool:
        return True

    def next_visible(self) -> bool:
        return True

    def can_go_back(self) -> bool:
        return True

    def show_finishing(self) -> None:
        pass


class WelcomePage(WizardPage):
    def __init__(self, wizard: Wizard) -> None:
        super().__init__(wizard)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 20)
        layout.setSpacing(14)
        layout.addWidget(_heading("YpsoPump key for AAPS"))
        layout.addWidget(
            _subtitle(
                "Copy your pump's key from CamAPS FX or the mylife App to AndroidAPS in a few steps."
            )
        )

        card = QWidget(self)
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(8)
        section = QLabel("You'll need", card)
        section.setObjectName("sectionLabel")
        card_layout.addWidget(section)
        needed = QLabel(
            "•  A rooted phone with CamAPS FX or the mylife App, at least device-level Play "
            "Integrity, and your pump connected in the app\n"
            "•  A phone with AndroidAPS and the YpsoPump driver (can be the same phone)\n"
            "•  USB debugging turned on on the phone(s) and a USB cable\n"
            "•  An internet connection",
            card,
        )
        needed.setWordWrap(True)
        card_layout.addWidget(needed)
        layout.addWidget(card)

        self.errors = ErrorArea(self)
        layout.addWidget(self.errors)
        layout.addStretch(1)

    def back_visible(self) -> bool:
        return False

    def on_enter(self) -> None:
        self.errors.clear()
        started = self.wizard.run_task(
            self._probe,
            success=self._found,
            error=self._failed,
        )
        if not started:
            self.errors.show_error("device_busy")

    def _probe(self, _report: ProgressCallback) -> Any:
        return api.list_devices(details=False)

    def _found(self, _result: Any) -> None:
        self.errors.clear()

    def _failed(self, code: str) -> None:
        self.errors.show_error(code)

    def show_finishing(self) -> None:
        self.errors.show_note(FINISHING_TEXT)


def _device_label(device: Device) -> str:
    serial = device.get("serial", "")
    state = device.get("state", "")
    if state != "device":
        if state == "unauthorized":
            return f"{serial}: Unlock the phone and allow USB debugging"
        return f"{serial}: Not available. Unlock the phone and check the USB cable"
    parts: list[str] = []
    model = device.get("model")
    if model:
        parts.append(model)
    android = device.get("android")
    if android:
        parts.append(f"Android {android}")
    parts.append(serial)
    hints: list[str] = []
    if device.get("camaps_installed"):
        hints.append("CamAPS FX installed")
    if device.get("mylife_installed"):
        hints.append("mylife App installed")
    version = device.get("aaps_version")
    if version:
        hints.append(f"AAPS {version}")
    if hints:
        parts.append("[" + ", ".join(hints) + "]")
    return " - ".join(parts)


class PhonesPage(WizardPage):
    def __init__(self, wizard: Wizard) -> None:
        super().__init__(wizard)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 20)
        layout.setSpacing(14)
        layout.addWidget(_heading("Choose the phones"))
        layout.addWidget(_subtitle("The two roles can be the same phone."))

        picker = QWidget(self)
        picker.setObjectName("card")
        picker_layout = QVBoxLayout(picker)
        picker_layout.setContentsMargins(18, 16, 18, 16)
        picker_layout.setSpacing(12)

        self._devices_by_serial: dict[str, Device] = {}

        form = QFormLayout()
        self.source_combo = FlatComboBox(self)
        self.source_combo.setObjectName("sourceCombo")
        self.source_combo.currentIndexChanged.connect(self._source_changed)
        self.profile_combo = FlatComboBox(self)
        self.profile_combo.setObjectName("profileCombo")
        self.profile_combo.addItem("mylife App", None)
        self.profile_combo.addItem("CamAPS FX", "camaps")
        self.profile_combo.currentIndexChanged.connect(self._selection_changed)
        self.target_combo = FlatComboBox(self)
        self.target_combo.setObjectName("targetCombo")
        self.target_combo.currentIndexChanged.connect(self._selection_changed)
        for combo in (self.source_combo, self.target_combo):
            combo.addItem("Select a phone…", None)
        form.addRow("Source phone (rooted)", self.source_combo)
        form.addRow("Source app", self.profile_combo)
        form.addRow("AAPS phone", self.target_combo)
        picker_layout.addLayout(form)

        self.refresh_button = QPushButton("Refresh", self)
        self.refresh_button.setObjectName("refreshButton")
        self.refresh_button.clicked.connect(self._refresh_clicked)
        refresh_row = QHBoxLayout()
        refresh_row.addStretch(1)
        refresh_row.addWidget(self.refresh_button)
        picker_layout.addLayout(refresh_row)
        layout.addWidget(picker)

        hints = QLabel("Phone missing? Unlock it, allow USB debugging, then Refresh.", self)
        hints.setObjectName("pageSubtitle")
        hints.setWordWrap(True)
        layout.addWidget(hints)

        self.errors = ErrorArea(self)
        self.errors.repair_requested.connect(self._start_repair)
        layout.addWidget(self.errors)
        layout.addStretch(1)

    def _refresh_clicked(self, _checked: bool = False) -> None:
        self._start_refresh()

    def on_enter(self) -> None:
        self._start_refresh()

    def _start_refresh(self) -> None:
        if self.wizard.busy:
            return
        self.refresh_button.setEnabled(False)
        self.errors.clear()
        started = self.wizard.run_task(
            self._load_devices,
            success=self._devices_loaded,
            error=self._devices_failed,
            done=self._refresh_done,
        )
        if not started:
            self.refresh_button.setEnabled(True)

    def _load_devices(self, _report: ProgressCallback) -> Any:
        return api.list_devices(details=True)

    def _devices_loaded(self, result: Any) -> None:
        devices = list(cast("list[Device]", result))
        self._devices_by_serial = {
            device["serial"]: device for device in devices if "serial" in device
        }
        source_previous = self.source_combo.currentData()
        target_previous = self.target_combo.currentData()
        self._fill_combo(
            self.source_combo,
            devices,
            source_previous if isinstance(source_previous, str) else None,
        )
        self._fill_combo(
            self.target_combo,
            devices,
            target_previous if isinstance(target_previous, str) else None,
        )
        self._suggest_profile()

    def _fill_combo(self, combo: QComboBox, devices: list[Device], previous: str | None) -> None:
        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItem("Select a phone…", None)
            for device in devices:
                serial = device.get("serial", "")
                combo.addItem(_device_label(device), serial)
                if device.get("state") != "device":
                    model = combo.model()
                    if isinstance(model, QStandardItemModel):
                        item = model.item(combo.count() - 1)
                        if item is not None:
                            item.setEnabled(False)
            chosen = 0
            if previous is not None:
                found = combo.findData(previous)
                if found > 0:
                    model = combo.model()
                    if isinstance(model, QStandardItemModel):
                        item = model.item(found)
                        if item is not None and item.isEnabled():
                            chosen = found
            combo.setCurrentIndex(chosen)
        finally:
            combo.blockSignals(False)

    def _devices_failed(self, code: str) -> None:
        for combo in (self.source_combo, self.target_combo):
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("Select a phone…", None)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        self.errors.show_error(code)

    def _refresh_done(self) -> None:
        self.refresh_button.setEnabled(True)
        self.errors.set_controls_enabled(True)
        self.wizard.nav_changed()

    def _source_changed(self, _index: int = -1) -> None:
        self._suggest_profile()
        self.wizard.nav_changed()

    def _suggest_profile(self) -> None:
        source = self.source_combo.currentData()
        if not isinstance(source, str):
            return
        device = self._devices_by_serial.get(source)
        if device is None:
            return
        has_camaps = bool(device.get("camaps_installed"))
        has_mylife = bool(device.get("mylife_installed"))
        if has_camaps and not has_mylife:
            idx = self.profile_combo.findData("camaps")
            if idx >= 0:
                self.profile_combo.setCurrentIndex(idx)
        elif has_mylife and not has_camaps:
            idx = self.profile_combo.findData(None)
            if idx >= 0:
                self.profile_combo.setCurrentIndex(idx)

    def _selection_changed(self, _index: int = -1) -> None:
        self.wizard.nav_changed()

    def selection(self) -> tuple[str | None, str | None]:
        source = self.source_combo.currentData()
        target = self.target_combo.currentData()
        return (
            source if isinstance(source, str) else None,
            target if isinstance(target, str) else None,
        )

    def selected_profile(self) -> str | None:
        value = self.profile_combo.currentData()
        return value if isinstance(value, str) else None

    def can_go_next(self) -> bool:
        source, target = self.selection()
        return source is not None and target is not None

    def _start_repair(self) -> None:
        source = self.source_combo.currentData()
        if not isinstance(source, str):
            source = self.wizard.source
        if source is None or self.wizard.busy:
            return
        self.refresh_button.setEnabled(False)
        self.errors.set_controls_enabled(False)
        started = self.wizard.run_task(
            self._repair_work(source),
            success=self._repair_success,
            error=self._repair_error,
            done=self._repair_done,
        )
        if not started:
            self.refresh_button.setEnabled(True)
            self.errors.set_controls_enabled(True)

    def _repair_work(self, source: str) -> Any:
        def work(_report: ProgressCallback) -> Any:
            return api.recover(source)

        return work

    def _repair_success(self, _result: Any) -> None:
        self.errors.show_note("The source phone was repaired. Press Refresh phones to continue.")

    def _repair_error(self, code: str) -> None:
        self.errors.show_error(code)

    def _repair_done(self) -> None:
        self.refresh_button.setEnabled(True)
        self.errors.set_controls_enabled(True)

    def reset(self) -> None:
        self._devices_by_serial.clear()
        for combo in (self.source_combo, self.target_combo):
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("Select a phone…", None)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        self.profile_combo.blockSignals(True)
        self.profile_combo.setCurrentIndex(0)
        self.profile_combo.blockSignals(False)
        self.errors.clear()
        self.refresh_button.setEnabled(True)

    def show_finishing(self) -> None:
        self.errors.show_note(FINISHING_TEXT)


class CheckPage(WizardPage):
    next_label = "Continue"

    def __init__(self, wizard: Wizard) -> None:
        super().__init__(wizard)
        self.source_result: dict[str, Any] | None = None
        self.target_result: dict[str, Any] | None = None
        self.source_ready = False
        self.target_ready = False
        self._install_token: CancelToken | None = None
        self._pending_recheck = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 20)
        layout.setSpacing(12)
        layout.addWidget(_heading("Check both phones"))

        self.status_label = QLabel("Ready to check.", self)
        self.status_label.setObjectName("pageSubtitle")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.source_title, self.source_status, self.source_steps, source_card = self._phone_card(
            "Source phone", "sourceTitle", "sourceStatus", "sourceSteps"
        )
        self.target_title, self.target_status, self.target_steps, target_card = self._phone_card(
            "AAPS phone", "targetTitle", "targetStatus", "targetSteps"
        )
        cards.addWidget(source_card, 1)
        cards.addWidget(target_card, 1)
        layout.addLayout(cards)

        install_row = QHBoxLayout()
        self.install_button = QPushButton("Install Frida server", self)
        self.install_button.setObjectName("installButton")
        self.install_button.hide()
        self.install_button.clicked.connect(self._start_install)
        self.install_cancel_button = QPushButton("Cancel", self)
        self.install_cancel_button.setObjectName("installCancelButton")
        self.install_cancel_button.hide()
        self.install_cancel_button.clicked.connect(self._cancel_install)
        install_row.addWidget(self.install_button)
        install_row.addWidget(self.install_cancel_button)
        install_row.addStretch(1)
        layout.addLayout(install_row)

        self.install_progress = QProgressBar(self)
        self.install_progress.setObjectName("installProgress")
        self.install_progress.hide()
        layout.addWidget(self.install_progress)

        self.recheck_button = QPushButton("Check again", self)
        self.recheck_button.setObjectName("recheckButton")
        self.recheck_button.clicked.connect(self._recheck_clicked)
        layout.addWidget(self.recheck_button)

        self.errors = ErrorArea(self)
        self.errors.repair_requested.connect(self._start_repair)
        layout.addWidget(self.errors)

        self.advanced_button = QToolButton(self)
        self.advanced_button.setObjectName("advancedButton")
        self.advanced_button.setText("Advanced")
        self.advanced_button.setCheckable(True)
        self.advanced_button.setChecked(False)
        self.advanced_button.setArrowType(Qt.ArrowType.RightArrow)
        self.advanced_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.advanced_button.toggled.connect(self._toggle_advanced)
        layout.addWidget(self.advanced_button)

        self.advanced_panel = QWidget(self)
        self.advanced_panel.setObjectName("advancedPanel")
        form = QFormLayout(self.advanced_panel)
        form.setContentsMargins(16, 4, 0, 0)
        self.frida_edit = QLineEdit(self.advanced_panel)
        self.frida_edit.setObjectName("fridaEdit")
        self.frida_edit.setText(api.resolve_frida_server())
        self.frida_reset_button = QPushButton("Reset to default", self.advanced_panel)
        self.frida_reset_button.setObjectName("fridaResetButton")
        self.frida_reset_button.clicked.connect(self._reset_frida_path)
        frida_row = QHBoxLayout()
        frida_row.setContentsMargins(0, 0, 0, 0)
        frida_row.addWidget(self.frida_edit, 1)
        frida_row.addWidget(self.frida_reset_button)
        frida_row_widget = QWidget(self.advanced_panel)
        frida_row_widget.setLayout(frida_row)
        form.addRow("Frida server path on the phone:", frida_row_widget)
        self.expect_pump_edit = QLineEdit(self.advanced_panel)
        self.expect_pump_edit.setObjectName("expectPumpEdit")
        self.expect_pump_edit.setPlaceholderText(
            "EC:2A:F0:… — leave empty to use the pump in the app"
        )
        form.addRow("Expected pump Bluetooth address (optional):", self.expect_pump_edit)
        self.advanced_panel.hide()
        layout.addWidget(self.advanced_panel)
        layout.addStretch(1)

    def _phone_card(
        self, title: str, title_name: str, status_name: str, steps_name: str
    ) -> tuple[QLabel, QLabel, QLabel, QWidget]:
        card = QWidget(self)
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(8)
        title_label = QLabel(title, card)
        title_label.setObjectName(title_name)
        title_label.setWordWrap(True)
        status = QLabel("Not checked yet", card)
        status.setObjectName("statusChip")
        status.setProperty("qname", status_name)
        chip_row = QHBoxLayout()
        chip_row.addWidget(status)
        chip_row.addStretch(1)
        steps = QLabel(card)
        steps.setObjectName("stepsLabel")
        steps.setWordWrap(True)
        steps.hide()
        box.addWidget(title_label)
        box.addLayout(chip_row)
        box.addWidget(steps)
        box.addStretch(1)
        return title_label, status, steps, card

    def frida_server_value(self) -> str | None:
        value = self.frida_edit.text().strip()
        return value or None

    def expect_pump_value(self) -> str | None:
        value = self.expect_pump_edit.text().strip()
        return value or None

    def _reset_frida_path(self, _checked: bool = False) -> None:
        self.frida_edit.setText(api.resolve_frida_server())

    def _toggle_advanced(self, checked: bool) -> None:
        self.advanced_panel.setVisible(checked)
        self.advanced_button.setArrowType(
            Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow
        )

    def _recheck_clicked(self, _checked: bool = False) -> None:
        self._start_check()

    def on_enter(self) -> None:
        source = self.wizard.source
        target = self.wizard.target
        self.source_title.setText(f"Source phone ({source})" if source else "Source phone")
        self.target_title.setText(f"AAPS phone ({target})" if target else "AAPS phone")
        self.source_result = None
        self.target_result = None
        self.source_ready = False
        self.target_ready = False
        _set_chip(self.source_status, "idle", "Not checked yet")
        _set_chip(self.target_status, "idle", "Not checked yet")
        self.source_steps.clear()
        self.source_steps.hide()
        self.target_steps.clear()
        self.target_steps.hide()
        self.install_button.hide()
        self.install_button.setEnabled(False)
        self.install_progress.hide()
        self.install_cancel_button.hide()
        self.errors.clear()
        self.errors.set_controls_enabled(True)
        self.recheck_button.setEnabled(True)
        self._pending_recheck = False
        self._start_check()

    def _start_check(self) -> None:
        source = self.wizard.source
        target = self.wizard.target
        if source is None or target is None or self.wizard.busy:
            return
        self.source_ready = False
        self.target_ready = False
        self.source_result = None
        self.target_result = None
        self._pending_recheck = False
        self.errors.clear()
        self.errors.set_controls_enabled(False)
        self.install_button.hide()
        self.install_button.setEnabled(False)
        self.install_progress.hide()
        self.install_cancel_button.hide()
        self.recheck_button.setEnabled(False)
        _set_chip(self.source_status, "busy", "Checking…")
        _set_chip(self.target_status, "busy", "Checking…")
        self.source_steps.clear()
        self.source_steps.hide()
        self.target_steps.clear()
        self.target_steps.hide()
        self.status_label.setText("Checking the phones…")
        frida = self.frida_server_value()
        source_profile = self.wizard.source_profile

        def work(report: ProgressCallback) -> tuple[Any, Any]:
            source_check = api.check_source(
                source, frida, profile_path=source_profile, progress=report
            )
            target_check = api.check_target(target)
            return source_check, target_check

        started = self.wizard.run_task(
            work,
            progress=self._on_check_progress,
            success=self._on_check_success,
            error=self._on_check_error,
            done=self._on_check_done,
        )
        if not started:
            self.recheck_button.setEnabled(True)
            self.errors.set_controls_enabled(True)

    def _on_check_progress(self, stage: str, _done: object, _total: object) -> None:
        self.status_label.setText(messages.stage_text(stage))

    def _on_check_success(self, result: Any) -> None:
        source_raw, target_raw = result
        self.source_result = dict(cast(dict[str, Any], source_raw))
        self.target_result = dict(cast(dict[str, Any], target_raw))
        self._render_check(self.source_status, self.source_steps, self.source_result)
        self._render_check(self.target_status, self.target_steps, self.target_result)
        self.source_ready = bool(self.source_result.get("ready"))
        self.target_ready = bool(self.target_result.get("ready"))
        steps = self.source_result.get("next_steps")
        codes = [step for step in steps if isinstance(step, str)] if isinstance(steps, list) else []
        self.install_button.setVisible("frida" in codes)
        if self.source_ready and self.target_ready:
            self.status_label.setText("Both phones are ready.")
        else:
            self.status_label.setText("Something still needs attention. Follow the notes below.")

    def _render_check(
        self, status_label: QLabel, steps_label: QLabel, check: dict[str, Any]
    ) -> None:
        ready = bool(check.get("ready"))
        _set_chip(
            status_label, "ready" if ready else "notready", "Ready" if ready else "Not ready yet"
        )
        steps = check.get("next_steps")
        codes = [step for step in steps if isinstance(step, str)] if isinstance(steps, list) else []
        lines = ["• " + messages.next_step_text(code) for code in codes]
        steps_label.setText("\n".join(lines))
        steps_label.setVisible(bool(lines))

    def _on_check_error(self, code: str) -> None:
        self.source_ready = False
        self.target_ready = False
        self.source_result = None
        self.target_result = None
        self.install_button.hide()
        _set_chip(self.source_status, "failed", "Check failed")
        _set_chip(self.target_status, "failed", "Check failed")
        self.source_steps.clear()
        self.source_steps.hide()
        self.target_steps.clear()
        self.target_steps.hide()
        self.status_label.setText("The check did not finish.")
        self._pending_recheck = False
        self.errors.show_error(code)

    def _on_check_done(self) -> None:
        self.recheck_button.setEnabled(True)
        self.install_button.setEnabled(self.install_button.isVisible())
        self.errors.set_controls_enabled(True)
        if self._pending_recheck and not self.wizard.closing:
            self._pending_recheck = False
            self._start_check()
        self.wizard.nav_changed()

    def _start_install(self, _checked: bool = False) -> None:
        source = self.wizard.source
        if source is None or self.wizard.busy:
            return
        token = CancelToken()
        self._install_token = token
        self._pending_recheck = False
        self.errors.clear()
        self.errors.set_controls_enabled(False)
        self.install_button.hide()
        self.install_button.setEnabled(False)
        self.recheck_button.setEnabled(False)
        self.install_progress.setRange(0, 0)
        self.install_progress.setValue(0)
        self.install_progress.show()
        self.install_cancel_button.show()
        self.install_cancel_button.setEnabled(True)
        self.status_label.setText("Starting Frida server installation…")
        frida = self.frida_server_value()

        def work(report: ProgressCallback) -> Any:
            return api.install_frida(source, frida_server=frida, progress=report, cancel=token)

        started = self.wizard.run_task(
            work,
            token=token,
            progress=self._on_install_progress,
            success=self._on_install_success,
            error=self._on_install_error,
            done=self._on_install_done,
        )
        if not started:
            self._install_token = None
            self.install_progress.hide()
            self.install_cancel_button.hide()
            self.recheck_button.setEnabled(True)
            self.errors.set_controls_enabled(True)
            self.install_button.setVisible(True)
            self.install_button.setEnabled(True)

    def _on_install_progress(self, stage: str, done: object, total: object) -> None:
        text = messages.stage_text(stage)
        if stage == "downloading":
            done_bytes = done if isinstance(done, int) else None
            total_bytes = total if isinstance(total, int) else None
            if done_bytes is not None and total_bytes is not None and total_bytes > 0:
                pct = min(100, max(0, int(done_bytes * 100 / total_bytes)))
                self.install_progress.setRange(0, 100)
                self.install_progress.setValue(pct)
                self.status_label.setText(f"{text}: {pct}%")
            else:
                self.install_progress.setRange(0, 0)
                self.status_label.setText(text)
            return
        self.install_progress.setRange(0, 0)
        self.status_label.setText(text)

    def _cancel_install(self, _checked: bool = False) -> None:
        if self._install_token is not None:
            self._install_token.cancel()
        self.install_cancel_button.setEnabled(False)
        self.install_progress.setRange(0, 0)
        self.status_label.setText(messages.stage_text("cancelling"))

    def _on_install_success(self, _result: Any) -> None:
        self.install_progress.hide()
        self.install_cancel_button.hide()
        self.install_button.hide()
        self._pending_recheck = True
        self.status_label.setText("Frida server installed. Checking again…")

    def _on_install_error(self, code: str) -> None:
        self.install_progress.hide()
        self.install_cancel_button.hide()
        self._pending_recheck = False
        self.errors.show_error(code)
        self.install_button.setVisible(True)
        self.install_button.setEnabled(False)
        self.status_label.setText("Frida server installation did not finish.")

    def _on_install_done(self) -> None:
        self._install_token = None
        self.recheck_button.setEnabled(True)
        self.install_button.setEnabled(self.install_button.isVisible())
        self.errors.set_controls_enabled(True)
        if self._pending_recheck and not self.wizard.closing:
            self._pending_recheck = False
            self._start_check()
        self.wizard.nav_changed()

    def _start_repair(self) -> None:
        source = self.wizard.source
        if source is None or self.wizard.busy:
            return
        self.recheck_button.setEnabled(False)
        self.install_button.setEnabled(False)
        self.errors.set_controls_enabled(False)
        self.status_label.setText("Repairing the source phone…")

        def work(_report: ProgressCallback) -> Any:
            return api.recover(source)

        started = self.wizard.run_task(
            work,
            success=self._on_repair_success,
            error=self._on_repair_error,
            done=self._on_repair_done,
        )
        if not started:
            self.recheck_button.setEnabled(True)
            self.install_button.setEnabled(self.install_button.isVisible())
            self.errors.set_controls_enabled(True)

    def _on_repair_success(self, _result: Any) -> None:
        self._pending_recheck = True
        self.errors.show_note("The source phone was repaired. Checking again…")

    def _on_repair_error(self, code: str) -> None:
        self.errors.show_error(code)

    def _on_repair_done(self) -> None:
        self.errors.set_controls_enabled(True)
        self.recheck_button.setEnabled(True)
        self.install_button.setEnabled(self.install_button.isVisible())
        if self._pending_recheck and not self.wizard.closing:
            self._pending_recheck = False
            self._start_check()
        self.wizard.nav_changed()

    def can_go_next(self) -> bool:
        return self.source_ready and self.target_ready

    def reset(self) -> None:
        self.source_result = None
        self.target_result = None
        self.source_ready = False
        self.target_ready = False
        self._install_token = None
        self._pending_recheck = False
        self.errors.clear()
        self.errors.set_controls_enabled(True)
        self.source_title.setText("Source phone")
        self.target_title.setText("AAPS phone")
        _set_chip(self.source_status, "idle", "Not checked yet")
        _set_chip(self.target_status, "idle", "Not checked yet")
        self.source_steps.clear()
        self.source_steps.hide()
        self.target_steps.clear()
        self.target_steps.hide()
        self.status_label.setText("Ready to check.")
        self.install_button.hide()
        self.install_button.setEnabled(False)
        self.install_progress.hide()
        self.install_cancel_button.hide()
        self.recheck_button.setEnabled(True)
        self.expect_pump_edit.clear()
        self.frida_edit.setText(api.resolve_frida_server())
        self.advanced_button.setChecked(False)

    def show_finishing(self) -> None:
        self.status_label.setText(FINISHING_TEXT)


class PreparePumpPage(WizardPage):
    def __init__(self, wizard: Wizard) -> None:
        super().__init__(wizard)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 20)
        layout.setSpacing(14)
        self.heading_label = _heading("")
        self.subtitle_label = _subtitle("")
        layout.addWidget(self.heading_label)
        layout.addWidget(self.subtitle_label)

        card = QWidget(self)
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(8)
        section = QLabel("Steps", card)
        section.setObjectName("sectionLabel")
        card_layout.addWidget(section)
        self.steps_label = QLabel("", card)
        self.steps_label.setObjectName("stepsLabel")
        self.steps_label.setWordWrap(True)
        card_layout.addWidget(self.steps_label)
        layout.addWidget(card)

        self.confirm_checkbox = QCheckBox("", self)
        self.confirm_checkbox.toggled.connect(self._confirmation_toggled)
        layout.addWidget(self.confirm_checkbox)
        layout.addStretch(1)
        self._refresh_copy()

    def _refresh_copy(self) -> None:
        app = self.wizard.source_app_name()
        article = "the " if app == "mylife App" else ""
        self.heading_label.setText(f"Prepare the pump in {article}{app}")
        self.subtitle_label.setText(
            f"{'The ' if article else ''}{app} needs to connect to your pump first to obtain a "
            "key before key extraction can work."
        )
        self.steps_label.setText(
            "1.  If you use AndroidAPS, stop it from connecting to your pump first "
            "(for example, turn off Bluetooth on the AAPS phone or force-stop AAPS).\n"
            "2.  Make sure the source phone has an active internet connection and at least "
            "device-level Play Integrity.\n"
            f"3.  Open {article}{app} on the source phone and connect your pump (ideally right "
            "before extraction) so the app performs the key exchange and obtains a key."
        )
        self.confirm_checkbox.setText(f"I have connected my pump in {article}{app}")

    def on_enter(self) -> None:
        self._refresh_copy()

    def _confirmation_toggled(self, _checked: bool = False) -> None:
        self.wizard.nav_changed()

    def can_go_next(self) -> bool:
        return self.confirm_checkbox.isChecked()

    def reset(self) -> None:
        self.confirm_checkbox.setChecked(False)


class TransferPage(WizardPage):
    def __init__(self, wizard: Wizard) -> None:
        super().__init__(wizard)
        self._token: CancelToken | None = None
        self._result: dict[str, Any] | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 20)
        layout.setSpacing(12)
        layout.addWidget(_heading("Copy the key to AAPS"))

        summary_card = QWidget(self)
        summary_card.setObjectName("card")
        summary_box = QVBoxLayout(summary_card)
        summary_box.setContentsMargins(16, 14, 16, 14)
        summary_box.setSpacing(6)
        self.summary_source = QLabel(summary_card)
        self.summary_source.setObjectName("summarySource")
        self.summary_source.setWordWrap(True)
        self.summary_target = QLabel(summary_card)
        self.summary_target.setObjectName("summaryTarget")
        self.summary_target.setWordWrap(True)
        self.summary_pump = QLabel(summary_card)
        self.summary_pump.setObjectName("summaryPump")
        self.summary_pump.setWordWrap(True)
        self.summary_frida = QLabel(summary_card)
        self.summary_frida.setObjectName("summaryFrida")
        self.summary_frida.setWordWrap(True)
        for label in (
            self.summary_source,
            self.summary_target,
            self.summary_pump,
            self.summary_frida,
        ):
            summary_box.addWidget(label)
        layout.addWidget(summary_card)

        note = QLabel("Keep both phones unlocked and connected.", self)
        note.setObjectName("pageSubtitle")
        note.setWordWrap(True)
        layout.addWidget(note)

        buttons = QHBoxLayout()
        self.start_button = QPushButton("Start", self)
        self.start_button.setObjectName("startButton")
        self.start_button.clicked.connect(self._start_transfer)
        self.cancel_button = QPushButton("Cancel", self)
        self.cancel_button.setObjectName("cancelButton")
        self.cancel_button.clicked.connect(self._cancel_transfer)
        self.cancel_button.hide()
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.cancel_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setObjectName("transferProgress")
        self.progress_bar.setRange(0, len(TRANSFER_STAGES))
        self.progress_bar.setValue(0)
        self.progress_bar.hide()
        layout.addWidget(self.progress_bar)

        self.status_label = QLabel("Press Start to begin.", self)
        self.status_label.setObjectName("statusLabel")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.errors = ErrorArea(self)
        self.errors.repair_requested.connect(self._start_repair)
        layout.addWidget(self.errors)
        layout.addStretch(1)

    def _refresh_summary(self) -> None:
        wizard = self.wizard
        app = wizard.source_app_name()
        article = "the " if app == "mylife App" else ""
        self.summary_source.setText(f"Source phone ({app}): {wizard.source or 'not chosen'}")
        self.summary_target.setText(f"AAPS phone: {wizard.target or 'not chosen'}")
        expect = wizard.check_page.expect_pump_value()
        if expect:
            self.summary_pump.setText(f"Expected pump address: {expect}")
        else:
            self.summary_pump.setText(f"Expected pump: any pump found in {article}{app}")
        frida = wizard.check_page.frida_server_value()
        self.summary_frida.setText(f"Frida server path: {frida or 'default'}")

    def on_enter(self) -> None:
        self._token = None
        self._result = None
        self.errors.clear()
        self.errors.set_controls_enabled(True)
        self.start_button.setVisible(True)
        self.start_button.setEnabled(True)
        self.cancel_button.setVisible(False)
        self.cancel_button.setEnabled(False)
        self.progress_bar.setRange(0, len(TRANSFER_STAGES))
        self.progress_bar.setValue(0)
        self.progress_bar.hide()
        self.status_label.setText("Press Start to begin.")
        self._refresh_summary()

    def _start_transfer(self, _checked: bool = False) -> None:
        source = self.wizard.source
        target = self.wizard.target
        if source is None or target is None or self.wizard.busy:
            return
        token = CancelToken()
        self._token = token
        self._result = None
        expect_pump = self.wizard.check_page.expect_pump_value()
        frida = self.wizard.check_page.frida_server_value()
        source_profile = self.wizard.source_profile
        self.errors.clear()
        self.errors.set_controls_enabled(False)
        self.start_button.setEnabled(False)
        self.cancel_button.setVisible(True)
        self.cancel_button.setEnabled(True)
        self.progress_bar.setRange(0, len(TRANSFER_STAGES))
        self.progress_bar.setValue(0)
        self.progress_bar.show()
        self.status_label.setText("Starting…")

        def work(report: ProgressCallback) -> Any:
            return api.transfer(
                source,
                target,
                expect_pump=expect_pump,
                frida_server=frida,
                profile_path=source_profile,
                progress=report,
                cancel=token,
            )

        started = self.wizard.run_task(
            work,
            token=token,
            progress=self._on_progress,
            success=self._on_transfer_success,
            error=self._on_transfer_error,
            done=self._on_transfer_done,
        )
        if not started:
            self._token = None
            self.cancel_button.hide()
            self.progress_bar.hide()
            self.start_button.setEnabled(True)
            self.errors.set_controls_enabled(True)

    def _on_progress(self, stage: str, _done: object, _total: object) -> None:
        self.status_label.setText(messages.stage_text(stage))
        if stage in TRANSFER_STAGES:
            value = TRANSFER_STAGES.index(stage) + 1
            self.progress_bar.setValue(max(self.progress_bar.value(), value))

    def _cancel_transfer(self, _checked: bool = False) -> None:
        if self._token is not None:
            self._token.cancel()
        self.cancel_button.setEnabled(False)
        self.status_label.setText(messages.stage_text("cancelling"))

    def _on_transfer_success(self, result: Any) -> None:
        self._result = dict(cast(dict[str, Any], result))
        self.cancel_button.hide()
        self.progress_bar.setValue(len(TRANSFER_STAGES))
        self.status_label.setText("Done.")

    def _on_transfer_error(self, code: str) -> None:
        self.cancel_button.hide()
        self.errors.show_error(code)
        self.status_label.clear()

    def _on_transfer_done(self) -> None:
        self._token = None
        self.cancel_button.hide()
        self.errors.set_controls_enabled(True)
        if self._result is not None:
            if not self.wizard.closing:
                self.wizard.finish_transfer(self._result)
            return
        self.start_button.setEnabled(True)
        self.wizard.nav_changed()

    def _start_repair(self) -> None:
        source = self.wizard.source
        if source is None or self.wizard.busy:
            return
        self.start_button.setEnabled(False)
        self.cancel_button.hide()
        self.errors.set_controls_enabled(False)
        self.status_label.setText("Repairing the source phone…")

        def work(_report: ProgressCallback) -> Any:
            return api.recover(source)

        started = self.wizard.run_task(
            work,
            success=self._on_repair_success,
            error=self._on_repair_error,
            done=self._on_repair_done,
        )
        if not started:
            self.start_button.setEnabled(True)
            self.errors.set_controls_enabled(True)

    def _on_repair_success(self, _result: Any) -> None:
        self.errors.show_note("The source phone was repaired. Press Start to try again.")
        self.status_label.setText("The source phone was repaired.")

    def _on_repair_error(self, code: str) -> None:
        self.errors.show_error(code)

    def _on_repair_done(self) -> None:
        self.errors.set_controls_enabled(True)
        self.start_button.setEnabled(True)
        self.wizard.nav_changed()

    def can_go_next(self) -> bool:
        return False

    def next_visible(self) -> bool:
        return False

    def reset(self) -> None:
        self._token = None
        self._result = None
        self.errors.clear()
        self.errors.set_controls_enabled(True)
        self.start_button.setVisible(True)
        self.start_button.setEnabled(True)
        self.cancel_button.hide()
        self.cancel_button.setEnabled(False)
        self.progress_bar.setRange(0, len(TRANSFER_STAGES))
        self.progress_bar.setValue(0)
        self.progress_bar.hide()
        self.status_label.setText("Press Start to begin.")

    def show_finishing(self) -> None:
        self.status_label.setText(FINISHING_TEXT)


class DonePage(WizardPage):
    def __init__(self, wizard: Wizard) -> None:
        super().__init__(wizard)
        self._removed = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 20)
        layout.setSpacing(12)
        layout.addWidget(_heading("The key is ready for AAPS"))

        details = QWidget(self)
        details.setObjectName("card")
        details_box = QVBoxLayout(details)
        details_box.setContentsMargins(16, 14, 16, 14)
        details_box.setSpacing(6)
        self.pump_label = QLabel(details)
        self.pump_label.setObjectName("pumpLabel")
        self.pump_label.setWordWrap(True)
        self.fingerprint_label = QLabel(details)
        self.fingerprint_label.setObjectName("fingerprintLabel")
        self.fingerprint_label.setWordWrap(True)
        self.expiry_label = QLabel(details)
        self.expiry_label.setObjectName("expiryLabel")
        self.expiry_label.setWordWrap(True)
        self.saved_label = QLabel(details)
        self.saved_label.setObjectName("savedLabel")
        self.saved_label.setWordWrap(True)
        for label in (
            self.pump_label,
            self.fingerprint_label,
            self.expiry_label,
            self.saved_label,
        ):
            details_box.addWidget(label)
        layout.addWidget(details)

        steps_title = QLabel("Finish in AndroidAPS", self)
        steps_title.setObjectName("sectionLabel")
        steps_title.setWordWrap(True)
        layout.addWidget(steps_title)
        self.steps_widget = QWidget(self)
        self.steps_layout = QVBoxLayout(self.steps_widget)
        self.steps_layout.setContentsMargins(0, 0, 0, 0)
        self.steps_layout.setSpacing(4)
        layout.addWidget(self.steps_widget)

        self.remove_button = QPushButton(
            "I've imported it — remove the copy from the phone",
            self,
        )
        self.remove_button.setObjectName("removeButton")
        self.remove_button.clicked.connect(self._remove_copy)
        layout.addWidget(self.remove_button)

        self.remove_status = QLabel(self)
        self.remove_status.setObjectName("removeStatus")
        self.remove_status.setWordWrap(True)
        layout.addWidget(self.remove_status)

        self.errors = ErrorArea(self)
        self.errors.repair_requested.connect(self._start_repair)
        layout.addWidget(self.errors)

        self.start_over_button = QPushButton("Start over", self)
        self.start_over_button.setObjectName("startOverButton")
        self.start_over_button.clicked.connect(self._start_over)
        layout.addWidget(self.start_over_button)
        layout.addStretch(1)

    def on_enter(self) -> None:
        self._removed = False
        self.errors.clear()
        self.errors.set_controls_enabled(True)
        self.remove_status.clear()
        self.remove_button.setVisible(True)
        self.remove_button.setEnabled(True)
        self.start_over_button.setEnabled(True)
        _clear_layout(self.steps_layout)
        result = self.wizard.result
        if result is None:
            self.pump_label.setText("Pump serial: not available")
            self.fingerprint_label.setText("Key fingerprint: not available")
            self.expiry_label.setText("Key expires: not available")
            self.saved_label.setText("Session saved on this computer: not available")
            return
        pump = result.get("pump")
        pump_serial: str | None = None
        if isinstance(pump, dict):
            value = pump.get("serial")
            if isinstance(value, str) and value:
                pump_serial = value
        self.pump_label.setText(f"Pump serial: {pump_serial or 'not reported'}")
        self.fingerprint_label.setText(f"Key fingerprint: {_text_field(result, 'key_fingerprint')}")
        self.expiry_label.setText(
            f"Key expires: {_format_expiry(result.get('expires_at'))} (local time)"
        )
        self.saved_label.setText(f"Session saved on this computer: {_text_field(result, 'output')}")
        steps = result.get("aaps_import")
        if isinstance(steps, list):
            index = 1
            for step in steps:
                if isinstance(step, str):
                    label = QLabel(f"{index}. {step}", self.steps_widget)
                    label.setWordWrap(True)
                    self.steps_layout.addWidget(label)
                    index += 1

    def _remove_copy(self, _checked: bool = False) -> None:
        result = self.wizard.result
        if result is None or self.wizard.busy:
            return
        target = _text_field(result, "target") or self.wizard.target
        remote_path = _text_field(result, "remote_path")
        if not target or not remote_path:
            self.errors.show_error("remove_failed")
            return
        self._removed = False
        self.errors.clear()
        self.errors.set_controls_enabled(False)
        self.remove_button.setEnabled(False)
        self.start_over_button.setEnabled(False)
        self.remove_status.setText("Removing the copy from the AAPS phone…")

        def work(_report: ProgressCallback) -> Any:
            return api.remove_copy(target, remote_path)

        started = self.wizard.run_task(
            work,
            success=self._remove_success,
            error=self._remove_error,
            done=self._remove_done,
        )
        if not started:
            self.remove_button.setEnabled(True)
            self.start_over_button.setEnabled(True)
            self.errors.set_controls_enabled(True)

    def _remove_success(self, outcome: Any) -> None:
        removed = bool(cast(dict[str, Any], outcome).get("removed"))
        self._removed = removed
        if removed:
            self.remove_status.setText("The session copy was removed from the AAPS phone.")
        else:
            self.remove_status.setText(
                "The copy was not removed. Delete the session file from Downloads "
                "on the AAPS phone."
            )

    def _remove_error(self, code: str) -> None:
        self.remove_status.setText("The copy was not removed.")
        self.errors.show_error(code)

    def _remove_done(self) -> None:
        self.errors.set_controls_enabled(True)
        self.start_over_button.setEnabled(True)
        self.remove_button.setEnabled(not self._removed)
        self.wizard.nav_changed()

    def _start_repair(self) -> None:
        source = self.wizard.source
        if source is None or self.wizard.busy:
            return
        self.remove_button.setEnabled(False)
        self.start_over_button.setEnabled(False)
        self.errors.set_controls_enabled(False)
        self.remove_status.setText("Repairing the source phone…")

        def work(_report: ProgressCallback) -> Any:
            return api.recover(source)

        started = self.wizard.run_task(
            work,
            success=self._on_repair_success,
            error=self._on_repair_error,
            done=self._on_repair_done,
        )
        if not started:
            self.remove_button.setEnabled(True)
            self.start_over_button.setEnabled(True)
            self.errors.set_controls_enabled(True)

    def _on_repair_success(self, _result: Any) -> None:
        self.errors.show_note("The source phone was repaired.")
        self.remove_status.setText("The source phone was repaired. You can try removing again.")

    def _on_repair_error(self, code: str) -> None:
        self.errors.show_error(code)

    def _on_repair_done(self) -> None:
        self.errors.set_controls_enabled(True)
        self.remove_button.setEnabled(not self._removed)
        self.start_over_button.setEnabled(True)

    def _start_over(self, _checked: bool = False) -> None:
        self.wizard.start_over()

    def can_go_next(self) -> bool:
        return False

    def back_visible(self) -> bool:
        return False

    def next_visible(self) -> bool:
        return False

    def reset(self) -> None:
        self._removed = False
        self.errors.clear()
        self.errors.set_controls_enabled(True)
        self.pump_label.clear()
        self.fingerprint_label.clear()
        self.expiry_label.clear()
        self.saved_label.clear()
        self.remove_status.clear()
        _clear_layout(self.steps_layout)
        self.remove_button.setEnabled(True)
        self.start_over_button.setEnabled(True)

    def show_finishing(self) -> None:
        self.remove_status.setText(FINISHING_TEXT)
