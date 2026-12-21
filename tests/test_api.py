from dataclasses import replace

import pytest

from ypso_keys import api
from ypso_keys import frida_server as frida_install
from ypso_keys.errors import ToolError
from ypso_keys.storage import write_private


@pytest.fixture(autouse=True)
def private_state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.delenv("YPSO_KEYS_FRIDA_SERVER", raising=False)
    monkeypatch.delenv("YPSO_KEYS_STATE_DIR", raising=False)


def test_frida_server_defaults_to_managed_path(monkeypatch):
    assert api.resolve_frida_server() == frida_install.default_path()
    monkeypatch.setenv("YPSO_KEYS_FRIDA_SERVER", "/data/local/tmp/fs")
    assert api.resolve_frida_server() == "/data/local/tmp/fs"
    assert api.resolve_frida_server("/x/y") == "/x/y"


def test_push_refuses_identity_aaps_would_reject(session, tmp_path, monkeypatch):
    path = tmp_path / "bad.session.json"
    write_private(path, replace(session, pump_serial="12345678").document())

    def unexpected(*args, **kwargs):
        raise AssertionError("must not touch the phone")

    monkeypatch.setattr(api, "push_session", unexpected)
    with pytest.raises(ToolError) as error:
        api.push(path, "target456")
    assert error.value.code == "aaps_identity_mismatch"


def test_push_reports_import_steps_without_key(session, tmp_path, monkeypatch):
    path = tmp_path / "good.session.json"
    write_private(path, session.document())
    monkeypatch.setattr(
        api, "push_session", lambda adb, data, name, remote: f"/sdcard/Download/{name}"
    )
    result = api.push(path, "target456")
    assert result["remote_path"] == "/sdcard/Download/good.session.json"
    assert result["aaps_import"] and result["remove_after_import"]
    assert session.shared_key.hex() not in str(result)


class FakePhone:
    def __init__(self, serial, root="su-c"):
        self.serial = serial
        self.root_strategy = root

    def ready(self):
        pass

    def detect_root(self):
        return self.root_strategy

    def root(self, command):
        if self.root_strategy is None:
            raise ToolError("root_required", "approve the root prompt")
        return b"0"

    def shell(self, command, *, data=None):
        if command.startswith("pm path"):
            return b"package:/data/app/base.apk"
        raise AssertionError(command)

    def bluetooth_on(self):
        return True


def test_check_source_lists_next_steps(monkeypatch):
    monkeypatch.setattr(api, "Adb", FakePhone)
    monkeypatch.setattr(
        frida_install,
        "status",
        lambda adb, path: {"path": path, "present": False, "version": None, "matches": False},
    )
    checks = api.check_source("source123")
    assert checks["root"] and checks["root_method"] == "su-c"
    assert checks["app_installed"]
    assert not checks["ready"]
    assert checks["next_steps"] == ["frida"]


def test_check_source_without_root_does_not_probe_frida(monkeypatch):
    monkeypatch.setattr(api, "Adb", lambda serial: FakePhone(serial, root=None))

    def unexpected(*args):
        raise AssertionError("frida status needs root")

    monkeypatch.setattr(frida_install, "status", unexpected)
    checks = api.check_source("source123")
    assert checks["root"] is False and checks["ready"] is False
    assert checks["next_steps"] == ["root"]


def test_transfer_installs_frida_then_extracts_then_pushes(session, tmp_path, monkeypatch):
    order = []
    monkeypatch.setattr(api, "Adb", FakePhone)
    monkeypatch.setattr(api, "check_target", lambda serial: {"ready": True})
    monkeypatch.setattr(frida_install, "status", lambda adb, path: {"matches": False})
    monkeypatch.setattr(
        frida_install,
        "install",
        lambda adb, path, binary=None, progress=None, cancel=None: order.append("install"),
    )
    output = tmp_path / "x.session.json"

    def fake_extract(serial, **kwargs):
        order.append("extract")
        write_private(output, session.document())
        return {"output": str(output)}

    monkeypatch.setattr(api, "extract", fake_extract)
    monkeypatch.setattr(
        api, "push_session", lambda adb, data, name, remote: order.append("push") or "/r/x"
    )
    stages = []
    result = api.transfer("source123", "target456", progress=stages.append)
    assert order == ["install", "extract", "push"]
    assert result["frida_installed"] is True
    assert result["source_serial"] == "source123"
    assert stages == ["installing_frida", "copying_to_aaps"]


def test_transfer_stops_when_target_not_ready(monkeypatch):
    monkeypatch.setattr(api, "check_target", lambda serial: {"ready": False})
    with pytest.raises(ToolError) as error:
        api.transfer("source123", "target456")
    assert error.value.code == "aaps_not_ready"


def test_transfer_explains_missing_root(monkeypatch):
    monkeypatch.setattr(api, "Adb", lambda serial: FakePhone(serial, root=None))
    monkeypatch.setattr(api, "check_target", lambda serial: {"ready": True})
    with pytest.raises(ToolError) as error:
        api.transfer("source123", "target456")
    assert error.value.code == "root_required"


def test_progress_callback_errors_are_contained():
    from ypso_keys.progress import Reporter

    def broken(*event):
        raise RuntimeError("ui bug")

    Reporter(broken).stage("saving_session")
    Reporter(broken).transferred("downloading", 1, 2)


def test_root_prompt_hint_only_before_first_root_use(monkeypatch):
    phone = FakePhone("source123", root=None)

    def detect():
        phone.root_strategy = "su-c"
        return "su-c"

    phone.detect_root = detect
    monkeypatch.setattr(api, "Adb", lambda serial: phone)
    monkeypatch.setattr(
        frida_install,
        "status",
        lambda adb, path: {"path": path, "present": True, "version": "x", "matches": True},
    )
    stages = []
    api.check_source("source123", progress=stages.append)
    assert stages == ["waiting_for_root"]


def test_cancelled_transfer_stops_before_touching_the_source(monkeypatch):
    from ypso_keys.progress import CancelToken

    phone = FakePhone("source123")
    monkeypatch.setattr(api, "Adb", lambda serial: phone)
    monkeypatch.setattr(api, "check_target", lambda serial: {"ready": True})
    monkeypatch.setattr(frida_install, "status", lambda adb, path: {"matches": False})

    def unexpected(*args, **kwargs):
        raise AssertionError("must not run after cancel")

    monkeypatch.setattr(frida_install, "install", unexpected)
    monkeypatch.setattr(api, "extract", unexpected)
    token = CancelToken()
    token.cancel()
    with pytest.raises(ToolError) as error:
        api.transfer("source123", "target456", cancel=token)
    assert error.value.code == "cancelled"


def test_every_next_step_and_stage_has_text():
    from ypso_keys import capture, frida_server, messages

    for step in ("root", "frida", "mylife", "aaps", "download_folder"):
        assert step in messages.NEXT_STEPS
    for stage in (*api.STAGES, *capture.STAGES, "checking", "downloading", "pushing", "verifying"):
        assert stage in messages.STAGES
    assert frida_server  # stage names above are the ones install() reports


def test_describe_device_detects_camaps(monkeypatch):
    class CamApsPhone(FakePhone):
        def shell(self, command, *, data=None):
            if command.startswith("getprop "):
                return b"Pixel 9\n"
            if command.startswith("dumpsys package "):
                return b""
            if "com.camdiab.fx_alert.mmoll" in command and "mmoll.ca" not in command:
                return b"package:/data/app/camaps/base.apk\n"
            if command.startswith("pm path"):
                return b""
            return super().shell(command, data=data)

    monkeypatch.setattr(api, "Adb", lambda serial: CamApsPhone(serial))
    details = api.describe_device("S1")
    assert details["mylife_installed"] is False
    assert details["camaps_installed"] is True
    assert details["camaps_profiles"] == ["camaps-fx-mmoll-v1"]


def test_check_source_camaps_auto_detect_and_next_step(monkeypatch):
    from ypso_keys import messages

    class CamApsPhone(FakePhone):
        def __init__(self, serial, installed_packages):
            super().__init__(serial, root="su-c")
            self.installed_packages = installed_packages

        def shell(self, command, *, data=None):
            if command.startswith("pm path"):
                for pkg in self.installed_packages:
                    if command.endswith(pkg):
                        return b"package:/data/app/base.apk\n"
                return b""
            return super().shell(command, data=data)

    monkeypatch.setattr(
        api.frida_install,
        "status",
        lambda adb, path: {"present": True, "version": "17.32.1", "matches": True},
    )

    monkeypatch.setattr(
        api, "Adb", lambda serial: CamApsPhone(serial, ["com.camdiab.fx_alert.mmoll"])
    )
    found = api.check_source("S1", profile_path="camaps")
    assert found["profile"] == "camaps-fx-mmoll-v1"
    assert found["app_installed"] is True
    assert found["ready"] is True

    monkeypatch.setattr(api, "Adb", lambda serial: CamApsPhone(serial, []))
    missing = api.check_source("S1", profile_path="camaps")
    assert missing["app_installed"] is False
    assert missing["next_steps"] == ["camaps"]
    assert "camaps" in messages.NEXT_STEPS

    monkeypatch.setattr(
        api,
        "Adb",
        lambda serial: CamApsPhone(
            serial, ["com.camdiab.fx_alert.mgdl", "com.camdiab.fx_alert.mmoll"]
        ),
    )
    with pytest.raises(ToolError) as err:
        api.check_source("S1", profile_path="camaps")
    assert err.value.code == "ambiguous_profile"
