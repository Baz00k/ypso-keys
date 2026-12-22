import json
import subprocess

import frida
import pytest

from ypso_keys import capture as capture_module
from ypso_keys.capture import (
    app_data_dir,
    capture,
    device_lock,
    journal,
    recover,
    recovery_path,
    stop_server,
    worker_response,
)
from ypso_keys.errors import ToolError
from ypso_keys.profiles import profile
from ypso_keys.storage import write_private

SERVER = "/opt/tools/frida-server"


class FakeDonor:
    serial = "donor123"

    def __init__(self, bluetooth=True):
        self.bt = bluetooth
        self.listening = False
        self.calls = []
        self.fail_stop = False
        self.fail_disable = False

    def ready(self):
        self.calls.append("ready")

    def root(self, command):
        self.calls.append(command)
        if command == "id -u":
            return b"0"
        if "--version" in command:
            return frida.__version__.encode()
        if "sha256sum" in command:
            return b"a" * 64 + b"  prefs.xml"
        if "echo $!" in command:
            self.listening = True
            return b"123"
        if "/proc/123/cmdline" in command:
            return (
                b"\0".join([SERVER.encode(), b"-l", b"127.0.0.1:27083", b""])
                if self.listening
                else b""
            )
        if command == "kill 123":
            self.listening = False
            return b""
        raise AssertionError(command)

    def shell(self, command):
        self.calls.append(command)
        if command.startswith("dumpsys package"):
            return b"  dataDir=/data/user/0/net.sinovo.mylife.app\n"
        if command.startswith("pm path"):
            return b"package:/data/app/base.apk"
        raise AssertionError(command)

    def bluetooth_on(self):
        return self.bt

    def port_listening(self, port):
        assert port == 27083
        self.calls.append("port_listening")
        return self.listening

    def set_bluetooth(self, enabled):
        self.calls.append(("bluetooth", enabled))
        if self.fail_disable and not enabled:
            raise ToolError("bluetooth_state", "cannot disable")
        self.bt = enabled

    def stop(self, package):
        self.calls.append("stop")
        if self.fail_stop:
            raise ToolError("app_not_stopped", "cannot stop")

    def call(self, *args):
        self.calls.append(args)
        if args == ("forward", "tcp:0", "tcp:27083"):
            return b"4567"
        if args == ("forward", "--remove", "tcp:4567"):
            return b""
        if args == ("forward", "--list"):
            return b"donor123 tcp:4567 tcp:27083\n"
        raise AssertionError(args)


@pytest.fixture(autouse=True)
def private_state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))


def test_explicit_application_state_directory(tmp_path, monkeypatch):
    configured = tmp_path / "custom-state"
    monkeypatch.setenv("YPSO_KEYS_STATE_DIR", str(configured))
    assert recovery_path("source123").parent == configured


def success(*args, **kwargs):
    return subprocess.CompletedProcess(
        args, 0, json.dumps({"ok": True, "data": {"synthetic": True}}).encode()
    )


@pytest.mark.parametrize("initial_bt", [True, False])
def test_capture_order_and_cleanup(initial_bt, monkeypatch):
    donor = FakeDonor(initial_bt)

    def worker(*args, **kwargs):
        assert donor.bt is False
        assert donor.listening
        assert donor.calls.index("stop") < donor.calls.index(("bluetooth", False))
        return success(*args, **kwargs)

    monkeypatch.setattr(capture_module, "run_worker", worker)
    assert capture(donor, profile(), SERVER) == {"synthetic": True}
    assert donor.bt == initial_bt
    assert not donor.listening
    assert donor.calls.count("stop") == 2
    assert ("forward", "--remove", "tcp:4567") in donor.calls
    assert not recovery_path(donor.serial).exists()


def test_mismatched_frida_version_never_starts_capture(monkeypatch):
    donor = FakeDonor()
    original = donor.root

    def root(command):
        if "--version" in command:
            return b"0.0.0"
        return original(command)

    def unexpected(*args, **kwargs):
        raise AssertionError("worker must not start")

    donor.root = root
    monkeypatch.setattr(capture_module, "run_worker", unexpected)
    with pytest.raises(ToolError) as error:
        capture(donor, profile(), SERVER)
    assert error.value.code == "frida_version"
    assert "stop" not in donor.calls
    assert ("bluetooth", False) not in donor.calls
    assert not donor.listening
    assert donor.bt
    assert not recovery_path(donor.serial).exists()


@pytest.mark.parametrize("failure", ["timeout", "worker", "malformed", "interrupt"])
def test_every_worker_failure_cleans_up(failure, monkeypatch):
    donor = FakeDonor()

    def worker(*args, **kwargs):
        if failure == "timeout":
            raise ToolError(
                "capture_timeout", "Extraction timed out; source cleanup was attempted."
            )
        if failure == "interrupt":
            raise KeyboardInterrupt
        if failure == "malformed":
            return subprocess.CompletedProcess(args, 0, b"invalid json SECRET")
        return subprocess.CompletedProcess(args, 1, b'{"ok":false,"code":"SECRET"}')

    monkeypatch.setattr(capture_module, "run_worker", worker)
    with pytest.raises((ToolError, KeyboardInterrupt)) as error:
        capture(donor, profile(), SERVER)
    if failure == "interrupt":
        assert isinstance(error.value, KeyboardInterrupt)
    else:
        assert isinstance(error.value, ToolError)
        expected_code = {
            "timeout": "capture_timeout",
            "worker": "capture_failed",
            "malformed": "capture_protocol",
        }[failure]
        assert error.value.code == expected_code
    assert "SECRET" not in str(error.value)
    assert not donor.listening
    assert donor.bt
    assert not recovery_path(donor.serial).exists()


@pytest.mark.parametrize(
    "data",
    [
        b"{",
        b"[]",
        b"null",
        b"{}",
        b'{"package":5}',
        b'{"package":"org.example.app","server":"/server","bluetooth_was_on":true,"pid":true}',
    ],
)
def test_malformed_recovery_is_stable_and_never_touches_phone(data):
    donor = FakeDonor()
    path = recovery_path(donor.serial)
    write_private(path, data)
    with pytest.raises(ToolError) as error:
        recover(donor)
    assert error.value.code == "invalid_recovery"
    assert path.read_bytes() == data
    assert not donor.calls


@pytest.mark.parametrize(
    "data",
    [
        b"{",
        b"[]",
        b"null",
        b'{"ok":true}',
        b'{"ok":false}',
        b'{"ok":true,"data":[]}',
        b'{"ok":false,"code":[]}',
        b'{"ok":1,"data":{}}',
    ],
)
def test_malformed_worker_response_has_stable_code(data):
    with pytest.raises(ToolError) as error:
        worker_response(data)
    assert error.value.code == "capture_protocol"


def test_failed_app_stop_never_restores_bluetooth_and_keeps_recovery(monkeypatch):
    donor = FakeDonor()

    def worker(*args, **kwargs):
        donor.fail_stop = True
        return success(*args, **kwargs)

    monkeypatch.setattr(capture_module, "run_worker", worker)
    with pytest.raises(ToolError, match="Cleanup incomplete"):
        capture(donor, profile(), SERVER)
    assert donor.bt is False
    assert not donor.listening
    assert recovery_path(donor.serial).exists()
    with pytest.raises(ToolError, match="interrupted"):
        capture(donor, profile(), SERVER)
    donor.fail_stop = False
    assert recover(donor)["recovered"]
    assert donor.bt is True
    assert not recovery_path(donor.serial).exists()


def test_no_spawn_when_bluetooth_cannot_be_disabled(monkeypatch):
    donor = FakeDonor()
    donor.fail_disable = True

    def unexpected(*args, **kwargs):
        raise AssertionError("worker must not start")

    monkeypatch.setattr(capture_module, "run_worker", unexpected)
    with pytest.raises(ToolError, match="cannot disable"):
        capture(donor, profile(), SERVER)
    assert not donor.listening


def test_lock_prevents_concurrent_capture():
    with device_lock("donor123"):
        with pytest.raises(ToolError, match="Another"):
            with device_lock("donor123"):
                pass


def test_app_data_directory_is_resolved_from_package_metadata():
    source = FakeDonor()
    assert app_data_dir(source, "net.sinovo.mylife.app") == "/data/user/0/net.sinovo.mylife.app"


def test_ambiguous_app_data_directory_fails_closed():
    source = FakeDonor()
    source.shell = lambda command: b" dataDir=/data/user/0/app\n dataDir=/data/user/10/app\n"
    with pytest.raises(ToolError) as error:
        app_data_dir(source, "org.example.app")
    assert error.value.code == "app_data_dir"


def test_missing_app_data_directory_fails_closed():
    source = FakeDonor()
    source.shell = lambda command: b"Package metadata without a data directory"
    with pytest.raises(ToolError) as error:
        app_data_dir(source, "org.example.app")
    assert error.value.code == "app_data_dir"


def test_malformed_server_identity_becomes_domain_error():
    source = FakeDonor()
    source.root = lambda command: b"\xff\0-l\0127.0.0.1:27083\0"
    with pytest.raises(ToolError) as error:
        stop_server(source, 123, SERVER)
    assert error.value.code == "server_identity"


@pytest.mark.parametrize("failure", ["stop", "server", "forward", "bluetooth"])
def test_recovery_attempts_independent_cleanup_and_retains_journal(failure):
    class FailingDonor(FakeDonor):
        def root(self, command):
            if failure == "server" and command == "kill 123":
                self.calls.append(command)
                raise ToolError("injected", "failure")
            return super().root(command)

        def call(self, *args):
            if failure == "forward" and args == ("forward", "--remove", "tcp:4567"):
                self.calls.append(args)
                raise ToolError("injected", "failure")
            return super().call(*args)

        def set_bluetooth(self, enabled):
            if failure == "bluetooth":
                self.calls.append(("bluetooth", enabled))
                raise ToolError("injected", "failure")
            super().set_bluetooth(enabled)

    donor = FailingDonor(False)
    donor.listening = True
    donor.fail_stop = failure == "stop"
    path = recovery_path(donor.serial)
    journal(
        path,
        {
            "package": "net.sinovo.mylife.app",
            "server": SERVER,
            "bluetooth_was_on": True,
            "pid": 123,
            "port": 4567,
        },
    )
    with pytest.raises(ToolError, match="Recovery incomplete"):
        recover(donor)
    assert "kill 123" in donor.calls
    assert ("forward", "--remove", "tcp:4567") in donor.calls
    assert path.exists()
    if failure == "stop":
        assert not donor.bt
        assert ("bluetooth", True) not in donor.calls
    else:
        assert ("bluetooth", True) in donor.calls


def test_changed_encrypted_storage_prevents_export(monkeypatch):
    donor = FakeDonor()
    original = donor.root
    count = 0

    def root(command):
        nonlocal count
        if "sha256sum" in command:
            count += 1
            return (b"a" if count == 1 else b"b") * 64 + b" prefs.xml"
        return original(command)

    donor.root = root
    monkeypatch.setattr(capture_module, "run_worker", success)
    with pytest.raises(ToolError) as error:
        capture(donor, profile(), SERVER)
    assert error.value.code == "preferences_changed"
    assert not donor.listening
    assert donor.bt


def test_progress_stages_and_broken_callback_never_skip_cleanup(monkeypatch):
    from ypso_keys.capture import STAGES

    donor = FakeDonor()
    monkeypatch.setattr(capture_module, "run_worker", success)
    seen = []
    assert capture(donor, profile(), SERVER, seen.append) == {"synthetic": True}
    assert tuple(seen) == STAGES

    def broken(stage):
        raise RuntimeError("ui bug")

    donor = FakeDonor()
    assert capture(donor, profile(), SERVER, broken) == {"synthetic": True}
    assert not donor.listening and donor.bt
    assert not recovery_path(donor.serial).exists()


def test_frozen_app_starts_worker_by_flag(monkeypatch):
    import sys

    from ypso_keys.capture import worker_command
    from ypso_keys.worker import WORKER_FLAG

    assert worker_command()[1:] == ["-m", "ypso_keys.worker"]
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert worker_command() == [sys.executable, WORKER_FLAG]


def test_cancel_during_read_cleans_up_then_reports_cancelled(monkeypatch):
    from ypso_keys.progress import CancelToken

    donor = FakeDonor()
    token = CancelToken()

    def worker(request, reporter):
        token.cancel()
        reporter.check()

    monkeypatch.setattr(capture_module, "run_worker", worker)
    with pytest.raises(ToolError) as error:
        capture(donor, profile(), SERVER, cancel=token)
    assert error.value.code == "cancelled"
    assert not donor.listening and donor.bt
    assert ("bluetooth", True) in donor.calls
    assert not recovery_path(donor.serial).exists()


def test_cancel_before_start_touches_nothing():
    from ypso_keys.progress import CancelToken

    donor = FakeDonor()
    token = CancelToken()
    token.cancel()
    with pytest.raises(ToolError) as error:
        capture(donor, profile(), SERVER, cancel=token)
    assert error.value.code == "cancelled"
    assert "stop" not in donor.calls
    assert not recovery_path(donor.serial).exists()


def test_run_worker_kills_a_cancelled_worker(monkeypatch):
    import sys
    import time

    from ypso_keys.progress import CancelToken, Reporter

    monkeypatch.setattr(
        capture_module,
        "worker_command",
        lambda: [sys.executable, "-c", "import time; time.sleep(30)"],
    )
    token = CancelToken()
    token.cancel()
    started = time.monotonic()
    with pytest.raises(ToolError) as error:
        capture_module.run_worker(b"{}", Reporter(None, token))
    assert error.value.code == "cancelled"
    assert time.monotonic() - started < 10


def test_run_worker_returns_output(monkeypatch):
    import sys

    from ypso_keys.progress import Reporter

    script = "import sys; sys.stdout.write(sys.stdin.read().upper())"
    monkeypatch.setattr(capture_module, "worker_command", lambda: [sys.executable, "-c", script])
    result = capture_module.run_worker(b"ok", Reporter())
    assert (result.returncode, result.stdout) == (0, b"OK")


class FakeCamApsDonor(FakeDonor):
    def __init__(self, pstore_files: list[str], package: str = "com.camdiab.fx_alert.mgdl"):
        super().__init__()
        self.pstore_files = pstore_files
        self.package = package

    def shell(self, command):
        if command.startswith("dumpsys package "):
            return f"    dataDir=/data/user/0/{self.package}\n".encode()
        return super().shell(command)

    def root(self, command):
        if command.startswith("ls -1 "):
            return ("\n".join(self.pstore_files) + "\n").encode()
        return super().root(command)


def test_camaps_capture_resolves_pstore_and_preserves_digest(monkeypatch):
    from ypso_keys.model import pstore_hash_for_mac

    mac = "EC:2A:F0:00:00:2A"
    pstore_hash = pstore_hash_for_mac(mac)
    donor = FakeCamApsDonor([f"{pstore_hash}.pstore.xml", "proregia_prefs.xml"])
    seen_request: dict[str, object] = {}

    def worker(request, _reporter):
        payload = json.loads(request)
        seen_request.update(payload["config"])
        out = json.dumps(
            {
                "ok": True,
                "data": {
                    "shared_key": "22" * 32,
                    "created_at": "1771000000000",
                    "reboot_counter": "3",
                    "app_version": "1.4(193).111",
                },
            }
        ).encode()
        return subprocess.CompletedProcess([], 0, out, b"")

    monkeypatch.setattr(capture_module, "run_worker", worker)
    data = capture(donor, profile("camaps-fx-mgdl-v1"), SERVER)
    assert seen_request["preferences"] == f"{pstore_hash}.pstore"
    assert seen_request["preferences_path"] == f"shared_prefs/{pstore_hash}.pstore.xml"
    assert data["pstore_hash"] == pstore_hash
    assert donor.bt is True


def test_camaps_capture_missing_pstore_fails():
    donor = FakeCamApsDonor(["proregia_prefs.xml"])
    with pytest.raises(ToolError) as err:
        capture(donor, profile("camaps-fx-mgdl-v1"), SERVER)
    assert err.value.code == "capture_failed"
    assert "PREFERENCES_MISSING" in str(err.value)


def test_camaps_capture_multiple_pstore_requires_expect_pump(monkeypatch):
    from ypso_keys.model import pstore_hash_for_mac

    h1 = pstore_hash_for_mac("EC:2A:F0:00:00:01")
    h2 = pstore_hash_for_mac("EC:2A:F0:00:00:02")
    donor = FakeCamApsDonor([f"{h1}.pstore.xml", f"{h2}.pstore.xml"])

    with pytest.raises(ToolError) as err:
        capture(donor, profile("camaps-fx-mgdl-v1"), SERVER)
    assert err.value.code == "capture_failed"
    assert "AMBIGUOUS_KEY_RECORD" in str(err.value)
    assert "EC:2A:F0:00:00:01 (serial 10000001)" in str(err.value)
    assert "EC:2A:F0:00:00:02 (serial 10000002)" in str(err.value)

    seen_prefs: list[str] = []

    def worker(request, _reporter):
        seen_prefs.append(json.loads(request)["config"]["preferences"])
        out = json.dumps({"ok": True, "data": {"shared_key": "22" * 32}}).encode()
        return subprocess.CompletedProcess([], 0, out, b"")

    monkeypatch.setattr(capture_module, "run_worker", worker)
    data = capture(donor, profile("camaps-fx-mgdl-v1"), SERVER, expected_mac="EC:2A:F0:00:00:02")
    assert seen_prefs == [f"{h2}.pstore"]
    assert data["pstore_hash"] == h2


def test_camaps_capture_ignores_non_ypsopump_pstore(monkeypatch):
    from ypso_keys.model import pstore_hash_for_mac

    ypso_hash = pstore_hash_for_mac("EC:2A:F0:00:00:07")
    other_hash = "00" * 32
    donor = FakeCamApsDonor([f"{other_hash}.pstore.xml", f"{ypso_hash}.pstore.xml"])
    seen_prefs: list[str] = []

    def worker(request, _reporter):
        seen_prefs.append(json.loads(request)["config"]["preferences"])
        out = json.dumps({"ok": True, "data": {"shared_key": "22" * 32}}).encode()
        return subprocess.CompletedProcess([], 0, out, b"")

    monkeypatch.setattr(capture_module, "run_worker", worker)
    data = capture(donor, profile("camaps-fx-mgdl-v1"), SERVER)
    assert seen_prefs == [f"{ypso_hash}.pstore"]
    assert data["pstore_hash"] == ypso_hash
