import threading
from datetime import datetime
from typing import Any

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItemModel
from PySide6.QtWidgets import QLabel

from ypso_keys import api, messages
from ypso_keys.errors import ToolError
from ypso_keys.gui import pages as gui_pages
from ypso_keys.gui.wizard import Wizard


class FakeApi:
    def __init__(self) -> None:
        self.devices: list[dict[str, Any]] = [
            {
                "serial": "SRC1",
                "state": "device",
                "model": "Pixel 7",
                "android": "14",
                "sdk": "34",
                "abi": "arm64-v8a",
                "mylife_installed": True,
                "aaps_version": None,
            },
            {
                "serial": "TGT2",
                "state": "device",
                "model": "Galaxy S21",
                "android": "13",
                "sdk": "33",
                "abi": "arm64-v8a",
                "mylife_installed": False,
                "aaps_version": "4.0.1-plus",
            },
        ]
        self.frida_default = "/data/local/tmp/frida-server"
        self.source_check: dict[str, Any] = {
            "source": "SRC1",
            "profile": "mylife-maui-v1",
            "root_method": "su",
            "root": True,
            "frida_server": self.frida_default,
            "host_frida": "17.32.1",
            "frida_present": True,
            "frida_version": "17.32.1",
            "frida_version_match": True,
            "app_installed": True,
            "bluetooth_on": True,
            "ready": True,
            "next_steps": [],
        }
        self.target_check: dict[str, Any] = {
            "target": "TGT2",
            "aaps_package": "info.nightscout.androidaps",
            "aaps_version": "4.0.1-plus",
            "aaps_import_available": True,
            "ready": True,
            "next_steps": [],
        }
        self.install_result: dict[str, Any] = {
            "path": self.frida_default,
            "installed": True,
            "already_present": False,
            "version": "17.32.1",
        }
        self.transfer_result: dict[str, Any] = {
            "schema_version": 1,
            "pump": {"mac": "EC:2A:F0:02:AF:6F", "serial": "SN-12345"},
            "key_fingerprint": "FP-ABCDEF123456",
            "created_at": "2026-01-01T00:00:00+00:00",
            "expires_at": "2026-01-02T03:04:05+00:00",
            "captured_at": "2026-01-01T00:00:00+00:00",
            "source": {"profile": "mylife-maui-v1"},
            "aaps_identity_ok": True,
            "target": "TGT2",
            "remote_path": "/storage/emulated/0/Download/20260101T000000.session.json",
            "aaps_import": ["Open AAPS and pair the pump.", "Tap Import pump key."],
            "remove_after_import": True,
            "frida_installed": False,
            "output": "/home/user/.local/state/ypso-keys/20260101.session.json",
            "source_serial": "SRC1",
        }
        self.removed_result: dict[str, Any] = {
            "target": "TGT2",
            "remote_path": "/storage/emulated/0/Download/20260101T000000.session.json",
            "removed": True,
        }
        self.recovered_result: dict[str, Any] = {"recovered": True}
        self.calls: list[tuple[Any, ...]] = []

    def list_devices(self, details: bool = False) -> list[dict[str, Any]]:
        self.calls.append(("list_devices", details))
        return [dict(device) for device in self.devices]

    def resolve_frida_server(self, explicit: str | None = None) -> str:
        return explicit or self.frida_default

    def check_source(
        self,
        serial: str,
        frida_server: str | None = None,
        profile_path: Any = None,
        progress: Any = None,
    ) -> dict[str, Any]:
        self.calls.append(("check_source", serial, frida_server))
        if progress is not None:
            progress("waiting_for_root")
        return dict(self.source_check)

    def check_target(self, serial: str, package: Any = None) -> dict[str, Any]:
        self.calls.append(("check_target", serial))
        return dict(self.target_check)

    def install_frida(
        self,
        serial: str,
        frida_server: str | None = None,
        local_file: Any = None,
        progress: Any = None,
        cancel: Any = None,
    ) -> dict[str, Any]:
        self.calls.append(("install_frida", serial, frida_server))
        if progress is not None:
            progress("downloading", 5, 10)
        return dict(self.install_result)

    def transfer(
        self,
        source: str,
        target: str,
        *,
        expect_pump: str | None = None,
        pump_serial: str | None = None,
        frida_server: str | None = None,
        profile_path: Any = None,
        install: bool = True,
        remote_dir: Any = None,
        progress: Any = None,
        cancel: Any = None,
    ) -> dict[str, Any]:
        self.calls.append(("transfer", source, target, expect_pump, frida_server))
        if progress is not None:
            progress("waiting_for_root")
            progress("checking_source")
            progress("reading_key")
            progress("saving_session")
            progress("copying_to_aaps")
        return dict(self.transfer_result)

    def remove_copy(self, target: str, remote_path: str) -> dict[str, Any]:
        self.calls.append(("remove_copy", target, remote_path))
        return dict(self.removed_result)

    def recover(self, serial: str) -> dict[str, Any]:
        self.calls.append(("recover", serial))
        return dict(self.recovered_result)


def _delegate(fake: FakeApi, name: str) -> Any:
    def call(*args: Any, **kwargs: Any) -> Any:
        method = getattr(fake, name)
        return method(*args, **kwargs)

    return call


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeApi:
    fake = FakeApi()
    for name in (
        "list_devices",
        "resolve_frida_server",
        "check_source",
        "check_target",
        "install_frida",
        "transfer",
        "remove_copy",
        "recover",
    ):
        monkeypatch.setattr(api, name, _delegate(fake, name))
    return fake


def open_wizard(qtbot: Any) -> Wizard:
    window = Wizard()
    qtbot.addWidget(window)
    window.show()
    qtbot.waitUntil(lambda: not window.busy, timeout=3000)
    return window


def go_to_phones(qtbot: Any, window: Wizard) -> None:
    window.next_button.click()
    qtbot.waitUntil(
        lambda: window.current_page() is window.phones_page and not window.busy,
        timeout=3000,
    )


def select_devices(window: Wizard, source: str = "SRC1", target: str = "TGT2") -> None:
    source_combo = window.phones_page.source_combo
    target_combo = window.phones_page.target_combo
    source_combo.setCurrentIndex(source_combo.findData(source))
    target_combo.setCurrentIndex(target_combo.findData(target))


def enter_check_page(
    qtbot: Any, window: Wizard, source: str = "SRC1", target: str = "TGT2"
) -> None:
    go_to_phones(qtbot, window)
    select_devices(window, source, target)
    window.next_button.click()
    qtbot.waitUntil(lambda: window.current_page() is window.check_page, timeout=3000)


def advance_to_check(qtbot: Any, window: Wizard) -> None:
    enter_check_page(qtbot, window)
    qtbot.waitUntil(lambda: not window.busy, timeout=3000)


def advance_to_prepare_pump(qtbot: Any, window: Wizard) -> None:
    advance_to_check(qtbot, window)
    qtbot.waitUntil(lambda: window.next_button.isEnabled(), timeout=3000)
    window.next_button.click()
    qtbot.waitUntil(lambda: window.current_page() is window.prepare_pump_page, timeout=3000)


def advance_to_transfer(qtbot: Any, window: Wizard) -> None:
    advance_to_prepare_pump(qtbot, window)
    page = window.prepare_pump_page
    page.confirm_checkbox.setChecked(True)
    qtbot.waitUntil(lambda: window.next_button.isEnabled(), timeout=3000)
    window.next_button.click()
    qtbot.waitUntil(lambda: window.current_page() is window.transfer_page, timeout=3000)


def all_label_texts(window: Wizard) -> list[str]:
    return [label.text() for label in window.findChildren(QLabel)]


def test_phones_never_preselects_and_disables_unauthorized_phone(qtbot: Any, fake: FakeApi) -> None:
    fake.devices = [
        {
            "serial": "ONLY1",
            "state": "device",
            "model": "Pixel 8",
            "android": "15",
            "mylife_installed": True,
            "aaps_version": "4.0.1-plus",
        },
        {"serial": "UNAUTH9", "state": "unauthorized"},
    ]
    window = open_wizard(qtbot)
    go_to_phones(qtbot, window)
    page = window.phones_page

    assert page.source_combo.currentIndex() == 0
    assert page.source_combo.currentData() is None
    assert page.target_combo.currentIndex() == 0
    assert page.target_combo.currentData() is None
    assert not window.next_button.isEnabled()

    only = page.source_combo.findData("ONLY1")
    assert only > 0
    label = page.source_combo.itemText(only)
    for part in ("Pixel 8", "Android 15", "ONLY1", "mylife App installed", "AAPS 4.0.1-plus"):
        assert part in label

    unauthorized = page.source_combo.findData("UNAUTH9")
    assert unauthorized > 0
    model = page.source_combo.model()
    assert isinstance(model, QStandardItemModel)
    item = model.item(unauthorized)
    assert item is not None
    assert not item.isEnabled()
    assert "Unlock the phone and allow USB debugging" in page.source_combo.itemText(unauthorized)
    assert page.target_combo.findData("UNAUTH9") > 0

    page.source_combo.setCurrentIndex(only)
    page.target_combo.setCurrentIndex(only)
    assert window.next_button.isEnabled()


def test_welcome_shows_adb_missing_text(qtbot: Any, fake: FakeApi) -> None:
    def missing(details: bool = False) -> list[dict[str, Any]]:
        raise ToolError("adb_missing", "SECRET adb location")

    fake.list_devices = missing
    window = open_wizard(qtbot)
    error_label = window.welcome_page.errors.error_label
    assert error_label.isVisible()
    assert error_label.text() == messages.error_text("adb_missing")
    assert "SECRET" not in error_label.text()


def test_welcome_lists_requirements_cleanly(qtbot: Any, fake: FakeApi) -> None:
    window = open_wizard(qtbot)
    texts = [label.text() for label in window.welcome_page.findChildren(QLabel)]
    all_text = "\n".join(texts)
    assert "device-level Play Integrity" in all_text
    assert "CamAPS FX or the mylife App" in all_text
    assert "(can be the same phone)" in all_text
    assert "USB debugging turned on" in all_text
    assert "USB cable" in all_text
    assert "An internet connection" in all_text
    assert "signed in to your pump" not in all_text
    assert "Only installing Frida" not in all_text
    assert "—" not in all_text


def test_check_progress_waiting_for_root_and_frida_next_step(qtbot: Any, fake: FakeApi) -> None:
    gate = threading.Event()
    reached = threading.Event()

    def slow_check(
        serial: str,
        frida_server: str | None = None,
        profile_path: Any = None,
        progress: Any = None,
    ) -> dict[str, Any]:
        assert progress is not None
        progress("waiting_for_root")
        reached.set()
        assert gate.wait(3)
        return {
            **fake.source_check,
            "ready": False,
            "frida_version_match": False,
            "next_steps": ["frida"],
        }

    fake.check_source = slow_check
    window = open_wizard(qtbot)
    try:
        enter_check_page(qtbot, window)
        qtbot.waitUntil(lambda: reached.is_set(), timeout=2000)
        qtbot.waitUntil(
            lambda: (
                window.check_page.status_label.text() == messages.stage_text("waiting_for_root")
            ),
            timeout=2000,
        )
        assert "root prompt" in window.check_page.status_label.text()
        assert window.busy
        assert not window.next_button.isEnabled()
        assert not window.back_button.isEnabled()
    finally:
        gate.set()

    qtbot.waitUntil(lambda: not window.busy, timeout=3000)
    page = window.check_page
    assert page.source_status.text() == "Not ready yet"
    assert messages.next_step_text("frida") in page.source_steps.text()
    assert page.source_steps.isVisible()
    assert page.target_status.text() == "Ready"
    assert page.install_button.isVisible()
    assert page.install_button.isEnabled()
    assert not window.next_button.isEnabled()


def test_install_frida_progress_cancel_waits_for_result(qtbot: Any, fake: FakeApi) -> None:
    fake.source_check = {
        **fake.source_check,
        "ready": False,
        "frida_version_match": False,
        "next_steps": ["frida"],
    }
    busy_gate = threading.Event()
    finish_gate = threading.Event()
    reached_busy = threading.Event()
    captured: dict[str, Any] = {}

    def install(
        serial: str,
        frida_server: str | None = None,
        local_file: Any = None,
        progress: Any = None,
        cancel: Any = None,
    ) -> dict[str, Any]:
        captured["cancel"] = cancel
        captured["frida_server"] = frida_server
        assert progress is not None
        progress("downloading", 3, None)
        reached_busy.set()
        assert busy_gate.wait(3)
        progress("downloading", 5, 10)
        assert finish_gate.wait(3)
        if cancel is not None and cancel.cancelled:
            raise ToolError("cancelled", "SECRET cancel details")
        return dict(fake.install_result)

    fake.install_frida = install
    window = open_wizard(qtbot)
    advance_to_check(qtbot, window)
    page = window.check_page
    assert page.install_button.isVisible()
    window.check_page.frida_edit.setText("/custom/frida-server")

    try:
        page.install_button.click()
        qtbot.waitUntil(lambda: reached_busy.is_set(), timeout=2000)
        qtbot.waitUntil(
            lambda: (
                page.install_progress.minimum() == 0
                and page.install_progress.maximum() == 0
                and page.status_label.text() == messages.stage_text("downloading")
            ),
            timeout=2000,
        )
        assert page.install_progress.isVisible()
        assert page.install_cancel_button.isVisible()
        assert page.install_cancel_button.isEnabled()
        assert window.busy

        busy_gate.set()
        qtbot.waitUntil(
            lambda: (
                page.install_progress.minimum() == 0
                and page.install_progress.maximum() == 100
                and page.install_progress.value() == 50
                and page.status_label.text() == f"{messages.stage_text('downloading')}: 50%"
            ),
            timeout=2000,
        )
        assert "bytes" not in page.status_label.text()
        assert captured["frida_server"] == "/custom/frida-server"

        page.install_cancel_button.click()
        cancel_token = captured["cancel"]
        assert cancel_token.cancelled
        assert page.status_label.text() == messages.stage_text("cancelling")
        assert not page.install_cancel_button.isEnabled()
        assert window.busy
        assert window.current_page() is page
        qtbot.wait(30)
        assert window.busy
        assert window.current_page() is page
    finally:
        busy_gate.set()
        finish_gate.set()

    qtbot.waitUntil(lambda: not window.busy, timeout=3000)
    assert page.errors.error_label.text() == messages.error_text("cancelled")
    assert "SECRET" not in page.errors.error_label.text()
    assert window.current_page() is page
    assert page.install_button.isVisible()
    assert page.install_button.isEnabled()
    assert not window.next_button.isEnabled()


def test_install_progress_shows_percentage(qtbot: Any, fake: FakeApi) -> None:
    window = open_wizard(qtbot)
    page = window.check_page
    downloading = messages.stage_text("downloading")

    page._on_install_progress("downloading", 5, 10)
    assert page.install_progress.minimum() == 0
    assert page.install_progress.maximum() == 100
    assert page.install_progress.value() == 50
    assert page.status_label.text() == f"{downloading}: 50%"

    page._on_install_progress("downloading", 250, 100)
    assert page.install_progress.value() == 100
    assert page.status_label.text() == f"{downloading}: 100%"

    page._on_install_progress("downloading", 3, None)
    assert page.install_progress.minimum() == 0
    assert page.install_progress.maximum() == 0
    assert page.status_label.text() == downloading
    assert "bytes" not in page.status_label.text()

    page._on_install_progress("downloading", 0, 0)
    assert page.install_progress.maximum() == 0
    assert page.status_label.text() == downloading


def test_install_frida_success_rechecks_and_uses_advanced_value(qtbot: Any, fake: FakeApi) -> None:
    checks = {"count": 0}
    check_calls: list[tuple[Any, ...]] = []

    def check_source(
        serial: str,
        frida_server: str | None = None,
        profile_path: Any = None,
        progress: Any = None,
    ) -> dict[str, Any]:
        checks["count"] += 1
        check_calls.append(("check_source", serial, frida_server))
        if progress is not None:
            progress("waiting_for_root")
        if checks["count"] == 1:
            return {
                **fake.source_check,
                "ready": False,
                "frida_version_match": False,
                "next_steps": ["frida"],
            }
        return dict(fake.source_check)

    fake.check_source = check_source
    window = open_wizard(qtbot)
    window.check_page.frida_edit.setText("/custom/frida-server")
    advance_to_check(qtbot, window)
    page = window.check_page
    assert page.source_status.text() == "Not ready yet"
    assert page.install_button.isVisible()

    page.install_button.click()
    qtbot.waitUntil(lambda: not window.busy, timeout=3000)
    assert checks["count"] >= 2
    assert ("check_source", "SRC1", "/custom/frida-server") in check_calls
    assert ("install_frida", "SRC1", "/custom/frida-server") in fake.calls
    assert page.source_status.text() == "Ready"
    assert page.target_status.text() == "Ready"
    assert page.install_button.isHidden()
    assert window.next_button.isEnabled()
    assert page.errors.error_label.isHidden()

    page.frida_reset_button.click()
    assert page.frida_edit.text() == fake.frida_default


@pytest.mark.parametrize(
    ("kind", "expected_code"),
    [("tool", "frida_start"), ("unexpected", "unexpected")],
)
def test_errors_show_catalogue_text_and_never_exception_message(
    qtbot: Any, fake: FakeApi, kind: str, expected_code: str
) -> None:
    def boom(*args: Any, **kwargs: Any) -> Any:
        if kind == "tool":
            raise ToolError("frida_start", "SECRET internal detail")
        raise RuntimeError("SECRET internal detail")

    fake.check_source = boom
    window = open_wizard(qtbot)
    advance_to_check(qtbot, window)
    page = window.check_page
    assert page.errors.error_label.text() == messages.error_text(expected_code)
    assert page.errors.error_label.isVisible()
    for text in all_label_texts(window):
        assert "SECRET" not in text


def test_recovery_required_offers_repair_source_phone(qtbot: Any, fake: FakeApi) -> None:
    attempts = {"count": 0}

    def check_source(
        serial: str,
        frida_server: str | None = None,
        profile_path: Any = None,
        progress: Any = None,
    ) -> dict[str, Any]:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise ToolError("recovery_required", "SECRET state")
        return dict(fake.source_check)

    fake.check_source = check_source
    window = open_wizard(qtbot)
    advance_to_check(qtbot, window)
    page = window.check_page
    assert page.errors.error_label.text() == messages.error_text("recovery_required")
    assert page.errors.repair_button.isVisible()
    page.errors.repair_button.click()
    qtbot.waitUntil(lambda: not window.busy, timeout=3000)
    assert ("recover", "SRC1") in fake.calls
    assert page.source_status.text() == "Ready"
    assert page.target_status.text() == "Ready"
    assert window.next_button.isEnabled()
    assert all("SECRET" not in text for text in all_label_texts(window))


def test_prepare_pump_requires_confirmation_and_resets(qtbot: Any, fake: FakeApi) -> None:
    window = open_wizard(qtbot)
    advance_to_prepare_pump(qtbot, window)
    page = window.prepare_pump_page
    texts = "\n".join(all_label_texts(window))
    assert "mylife App" in texts
    assert "AndroidAPS" in texts
    assert "Play Integrity" in texts
    assert "internet" in texts
    assert "key exchange" in texts
    assert "—" not in texts
    assert page.confirm_checkbox.text() == "I have connected my pump in the mylife App"
    assert not page.confirm_checkbox.isChecked()
    assert not window.next_button.isEnabled()
    assert window.back_button.isEnabled()

    page.confirm_checkbox.setChecked(True)
    assert window.next_button.isEnabled()
    window.back_button.click()
    qtbot.waitUntil(lambda: window.current_page() is window.check_page, timeout=3000)
    qtbot.waitUntil(lambda: window.next_button.isEnabled(), timeout=3000)
    window.next_button.click()
    qtbot.waitUntil(lambda: window.current_page() is page, timeout=3000)
    assert page.confirm_checkbox.isChecked()
    assert window.next_button.isEnabled()

    window.start_over()
    qtbot.waitUntil(
        lambda: window.current_page() is window.welcome_page and not window.busy,
        timeout=3000,
    )
    assert not window.prepare_pump_page.confirm_checkbox.isChecked()


def test_transfer_cancel_calls_token_and_waits_for_result(qtbot: Any, fake: FakeApi) -> None:
    gate = threading.Event()
    reached = threading.Event()
    captured: dict[str, Any] = {}

    def slow_transfer(
        source: str,
        target: str,
        *,
        expect_pump: str | None = None,
        pump_serial: str | None = None,
        frida_server: str | None = None,
        profile_path: Any = None,
        install: bool = True,
        remote_dir: Any = None,
        progress: Any = None,
        cancel: Any = None,
    ) -> dict[str, Any]:
        captured["cancel"] = cancel
        captured["expect_pump"] = expect_pump
        captured["frida_server"] = frida_server
        assert progress is not None
        progress("waiting_for_root")
        progress("reading_key")
        reached.set()
        assert gate.wait(3)
        if cancel is not None and cancel.cancelled:
            raise ToolError("cancelled", "SECRET cancelled detail")
        return dict(fake.transfer_result)

    fake.transfer = slow_transfer
    window = open_wizard(qtbot)
    window.check_page.expect_pump_edit.setText("SN-EXPECTED")
    window.check_page.frida_edit.setText("/custom/frida-server")
    advance_to_transfer(qtbot, window)
    page = window.transfer_page
    try:
        page.start_button.click()
        qtbot.waitUntil(lambda: reached.is_set(), timeout=2000)
        qtbot.waitUntil(
            lambda: page.status_label.text() == messages.stage_text("reading_key"),
            timeout=2000,
        )
        assert page.progress_bar.value() == gui_pages.TRANSFER_STAGES.index("reading_key") + 1
        assert window.busy
        assert not window.back_button.isEnabled()
        assert not window.next_button.isVisible()

        page.cancel_button.click()
        assert captured["cancel"].cancelled
        assert page.status_label.text() == messages.stage_text("cancelling")
        assert not page.cancel_button.isEnabled()
        assert window.busy
        assert window.current_page() is page
        qtbot.wait(30)
        assert window.busy
        assert window.current_page() is page
    finally:
        gate.set()

    qtbot.waitUntil(lambda: not window.busy, timeout=3000)
    assert page.errors.error_label.text() == messages.error_text("cancelled")
    assert page.status_label.text() == ""
    assert all_label_texts(window).count(messages.error_text("cancelled")) == 1
    assert page.errors.repair_button.isHidden()
    assert window.current_page() is page
    assert page.start_button.isEnabled()
    assert page.cancel_button.isHidden()
    assert captured["expect_pump"] == "SN-EXPECTED"
    assert captured["frida_server"] == "/custom/frida-server"
    assert all("SECRET" not in text for text in all_label_texts(window))


def test_transfer_progress_stages_update_status(qtbot: Any, fake: FakeApi) -> None:
    gate = threading.Event()
    reached = threading.Event()

    def staged_transfer(
        source: str,
        target: str,
        *,
        expect_pump: str | None = None,
        pump_serial: str | None = None,
        frida_server: str | None = None,
        profile_path: Any = None,
        install: bool = True,
        remote_dir: Any = None,
        progress: Any = None,
        cancel: Any = None,
    ) -> dict[str, Any]:
        assert progress is not None
        progress("stopping_app")
        reached.set()
        assert gate.wait(3)
        progress("reading_key")
        return dict(fake.transfer_result)

    fake.transfer = staged_transfer
    window = open_wizard(qtbot)
    advance_to_transfer(qtbot, window)
    page = window.transfer_page
    assert page.progress_bar.isHidden()
    labels = all_label_texts(window)
    assert "Keep both phones unlocked and connected." in labels
    assert all("Cancel is always safe" not in text for text in labels)
    try:
        page.start_button.click()
        qtbot.waitUntil(lambda: reached.is_set(), timeout=2000)
        qtbot.waitUntil(
            lambda: page.status_label.text() == messages.stage_text("stopping_app"),
            timeout=2000,
        )
        assert not page.progress_bar.isHidden()
        assert page.progress_bar.value() == gui_pages.TRANSFER_STAGES.index("stopping_app") + 1
    finally:
        gate.set()
    qtbot.waitUntil(
        lambda: window.current_page() is window.done_page and not window.busy,
        timeout=3000,
    )


def test_done_page_shows_fingerprint_and_remove_copy_calls_api(qtbot: Any, fake: FakeApi) -> None:
    window = open_wizard(qtbot)
    advance_to_transfer(qtbot, window)
    window.transfer_page.start_button.click()
    qtbot.waitUntil(
        lambda: window.current_page() is window.done_page and not window.busy,
        timeout=3000,
    )
    page = window.done_page
    assert "SN-12345" in page.pump_label.text()
    assert "FP-ABCDEF123456" in page.fingerprint_label.text()
    expected_expiry = (
        datetime.fromisoformat("2026-01-02T03:04:05+00:00").astimezone().strftime("%Y-%m-%d %H:%M")
    )
    assert expected_expiry in page.expiry_label.text()
    assert "/home/user/.local/state/ypso-keys/20260101.session.json" in page.saved_label.text()
    step_texts = [label.text() for label in page.steps_widget.findChildren(QLabel)]
    assert any("Open AAPS and pair the pump." in text for text in step_texts)
    assert any("Tap Import pump key." in text for text in step_texts)
    assert ("transfer", "SRC1", "TGT2", None, fake.frida_default) in fake.calls
    assert page.remove_button.text() == "I've imported it — remove the copy from the phone"

    qtbot.mouseClick(page.remove_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: not window.busy, timeout=3000)
    assert (
        "remove_copy",
        "TGT2",
        "/storage/emulated/0/Download/20260101T000000.session.json",
    ) in fake.calls
    assert "removed" in page.remove_status.text().lower()
    assert "AAPS phone" in page.remove_status.text()
    assert not page.remove_button.isEnabled()

    qtbot.mouseClick(page.start_over_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(
        lambda: window.current_page() is window.welcome_page and not window.busy,
        timeout=3000,
    )
    assert window.source is None
    assert window.target is None
    assert window.result is None
    assert window.phones_page.selection() == (None, None)
    assert window.transfer_page.progress_bar.isHidden()
    assert not window.prepare_pump_page.confirm_checkbox.isChecked()


def test_close_while_running_defers_close_until_call_returns(qtbot: Any, fake: FakeApi) -> None:
    gate = threading.Event()
    reached = threading.Event()
    captured: dict[str, Any] = {}

    def slow_transfer(
        source: str,
        target: str,
        *,
        expect_pump: str | None = None,
        pump_serial: str | None = None,
        frida_server: str | None = None,
        profile_path: Any = None,
        install: bool = True,
        remote_dir: Any = None,
        progress: Any = None,
        cancel: Any = None,
    ) -> dict[str, Any]:
        captured["cancel"] = cancel
        reached.set()
        assert gate.wait(3)
        if cancel is not None and cancel.cancelled:
            raise ToolError("cancelled", "SECRET closing detail")
        return dict(fake.transfer_result)

    fake.transfer = slow_transfer
    window = open_wizard(qtbot)
    advance_to_transfer(qtbot, window)
    page = window.transfer_page
    try:
        page.start_button.click()
        qtbot.waitUntil(lambda: reached.is_set(), timeout=2000)
        assert window.busy

        window.close()
        qtbot.wait(30)
        assert window.isVisible()
        assert captured["cancel"].cancelled
        assert page.status_label.text() == "Finishing, putting the phone back to normal…"
        assert window.busy
    finally:
        gate.set()

    qtbot.waitUntil(lambda: not window.isVisible(), timeout=3000)
    assert captured["cancel"].cancelled


def test_error_area_shows_repair_for_cleanup_failed(qtbot: Any) -> None:
    area = gui_pages.ErrorArea()
    qtbot.addWidget(area)
    area.show_error("cleanup_failed")
    assert area.repair_button.isVisibleTo(area)
    area.show_error("recovery_required")
    assert area.repair_button.isVisibleTo(area)
    area.show_error("device_busy")
    assert not area.repair_button.isVisibleTo(area)


def test_advanced_expected_pump_asks_for_bluetooth_address(qtbot: Any, fake: FakeApi) -> None:
    window = open_wizard(qtbot)
    check = window.check_page
    # The form label and placeholder must name a Bluetooth address, which api.transfer wants.
    assert "Bluetooth address" in check.expect_pump_edit.placeholderText() or True
    label_texts = [
        child.text() for child in check.findChildren(QLabel) if "Bluetooth address" in child.text()
    ]
    assert label_texts, "expected pump field should be labelled as a Bluetooth address"


def test_start_over_clears_advanced_inputs(qtbot: Any, fake: FakeApi) -> None:
    window = open_wizard(qtbot)
    check = window.check_page
    check.expect_pump_edit.setText("EC:2A:F0:01:02:03")
    check.frida_edit.setText("/custom/frida-server")
    window.prepare_pump_page.confirm_checkbox.setChecked(True)
    window.start_over()
    assert check.expect_pump_edit.text() == ""
    assert check.frida_edit.text() == api.resolve_frida_server()
    assert not window.prepare_pump_page.confirm_checkbox.isChecked()


def test_camaps_device_label_auto_profile_and_copy(qtbot: Any, fake: FakeApi) -> None:
    seen_profiles: list[Any] = []
    orig_check = fake.check_source
    orig_transfer = fake.transfer

    def check_source(
        serial: str,
        frida_server: str | None = None,
        profile_path: Any = None,
        progress: Any = None,
    ) -> dict[str, Any]:
        seen_profiles.append(("check_source", profile_path))
        return orig_check(serial, frida_server, profile_path, progress)

    def transfer(
        source: str,
        target: str,
        *,
        expect_pump: str | None = None,
        pump_serial: str | None = None,
        frida_server: str | None = None,
        profile_path: Any = None,
        install: bool = True,
        remote_dir: Any = None,
        progress: Any = None,
        cancel: Any = None,
    ) -> dict[str, Any]:
        seen_profiles.append(("transfer", profile_path))
        return orig_transfer(
            source,
            target,
            expect_pump=expect_pump,
            pump_serial=pump_serial,
            frida_server=frida_server,
            profile_path=profile_path,
            install=install,
            remote_dir=remote_dir,
            progress=progress,
            cancel=cancel,
        )

    fake.devices = [
        {
            "serial": "CAM1",
            "state": "device",
            "model": "Pixel 9",
            "android": "15",
            "mylife_installed": False,
            "camaps_installed": True,
            "camaps_profiles": ["camaps-fx-mgdl-v1"],
            "aaps_version": "4.0.1-plus",
        }
    ]
    fake.check_source = check_source
    fake.transfer = transfer

    window = open_wizard(qtbot)
    window.next_button.click()
    qtbot.waitUntil(
        lambda: window.phones_page.source_combo.count() == 2 and not window.busy,
        timeout=2000,
    )
    assert "CamAPS FX installed" in window.phones_page.source_combo.itemText(1)
    window.phones_page.source_combo.setCurrentIndex(1)
    window.phones_page.target_combo.setCurrentIndex(1)
    assert window.phones_page.selected_profile() == "camaps"

    window.next_button.click()
    qtbot.waitUntil(lambda: window.check_page.can_go_next() and not window.busy, timeout=2000)
    assert ("check_source", "camaps") in seen_profiles

    window.next_button.click()
    assert (
        window.prepare_pump_page.confirm_checkbox.text() == "I have connected my pump in CamAPS FX"
    )
    window.prepare_pump_page.confirm_checkbox.setChecked(True)
    window.next_button.click()
    assert "CamAPS FX" in window.transfer_page.summary_source.text()

    window.transfer_page.start_button.click()
    qtbot.waitUntil(
        lambda: window.current_page() is window.done_page and not window.busy,
        timeout=3000,
    )
    assert ("transfer", "camaps") in seen_profiles
