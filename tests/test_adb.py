import os
import stat

import pytest

from ypso_keys import adb as adb_module
from ypso_keys.adb import Adb, adb_executable, listening
from ypso_keys.errors import ToolError

ANDROID_17 = b"""Bluetooth Status:
  State:         ON
  Address:       XX:XX:XX:XX:00:02

BluetoothManagerService:
  mEnable:true
  MediaControlService instance current state:
"""
ANDROID_15 = b"""Bluetooth Status:
  enabled: false
  state: OFF
"""
BLE_ONLY = b"  state: BLE_ON\n"
TRANSITIONAL = b"  state: TURNING_ON\n"


class FakeShell(Adb):
    def __init__(self, replies):
        super().__init__("source123")
        self.replies = {"cat x": b"", **replies}
        self.commands = []

    def shell(self, command, *, data=None):
        self.commands.append(command)
        for prefix, reply in self.replies.items():
            if command.startswith(prefix):
                if isinstance(reply, Exception):
                    raise reply
                return reply
        raise AssertionError(command)


@pytest.mark.parametrize(
    "dump, expected",
    [(ANDROID_17, True), (ANDROID_15, False), (BLE_ONLY, False)],
)
def test_bluetooth_state_formats(dump, expected):
    assert FakeShell({"dumpsys bluetooth_manager": dump}).bluetooth_on() is expected


def test_bluetooth_transitional_is_an_error():
    with pytest.raises(ToolError) as error:
        FakeShell({"dumpsys bluetooth_manager": TRANSITIONAL}).bluetooth_on()
    assert error.value.code == "bluetooth_state"


@pytest.mark.parametrize("setting, expected", [(b"1\n", True), (b"0\n", False)])
def test_bluetooth_falls_back_to_global_setting(setting, expected):
    phone = FakeShell(
        {"dumpsys bluetooth_manager": b"no state here\n", "settings get global": setting}
    )
    assert phone.bluetooth_on() is expected


def test_bluetooth_unknown_without_state_or_setting():
    phone = FakeShell({"dumpsys bluetooth_manager": b"nothing\n", "settings get global": b"null\n"})
    with pytest.raises(ToolError):
        phone.bluetooth_on()


FAILED = ToolError("command_failed", "x")


@pytest.mark.parametrize(
    "replies, strategy, wrapped",
    [
        ({"id -u": b"0\n"}, "direct", "cat x"),
        ({"id -u": b"2000\n", "su -c": b"0\n"}, "su-c", "su -c 'cat x'"),
        (
            {"id -u": b"2000\n", "su -c": FAILED, "su 0 sh -c": b"0\n"},
            "su-0",
            "su 0 sh -c 'cat x'",
        ),
    ],
)
def test_root_strategy_is_detected_once(replies, strategy, wrapped):
    phone = FakeShell(replies)
    phone.root("cat x")
    assert phone.root_strategy == strategy
    assert phone.commands[-1] == wrapped
    probes = len(phone.commands)
    phone.root("cat x")
    assert len(phone.commands) == probes + 1


def test_root_refused_explains_the_prompt():
    phone = FakeShell({"id -u": b"2000\n", "su -c": FAILED, "su 0 sh -c": FAILED})
    with pytest.raises(ToolError) as error:
        phone.root("id -u")
    assert error.value.code == "root_required"
    assert "root prompt" in str(error.value)


PROC_NET_TCP = b"""  sl  local_address rem_address   st tx_queue
   0: 0100007F:69CB 00000000:0000 0A 00000000:00000000 00:00000000 00000000 0
   1: 1002000A:8486 0476D9AC:01BB 08 00000000:00000082 00:00000000 00000000 1
"""


def test_listening_reads_proc_net_tcp():
    assert listening(PROC_NET_TCP, 27083)
    assert not listening(PROC_NET_TCP, 27042)
    established = PROC_NET_TCP.replace(b" 0A ", b" 01 ")
    assert not listening(established, 27083)


def test_adb_from_environment(tmp_path, monkeypatch):
    fake = tmp_path / "adb"
    fake.write_bytes(b"")
    monkeypatch.setenv("YPSO_KEYS_ADB", str(fake))
    assert adb_executable() == str(fake)
    monkeypatch.setenv("YPSO_KEYS_ADB", str(tmp_path / "missing"))
    with pytest.raises(ToolError) as error:
        adb_executable()
    assert error.value.code == "adb_missing"


def test_adb_found_in_sdk_folder(tmp_path, monkeypatch):
    monkeypatch.delenv("YPSO_KEYS_ADB", raising=False)
    monkeypatch.setattr(adb_module.shutil, "which", lambda name: None)
    monkeypatch.setenv("ANDROID_HOME", str(tmp_path))
    tools = tmp_path / "platform-tools"
    tools.mkdir()
    exe = tools / ("adb.exe" if os.name == "nt" else "adb")
    exe.write_bytes(b"")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    assert adb_executable() == str(exe)


def test_adb_missing_has_install_hint(tmp_path, monkeypatch):
    monkeypatch.delenv("YPSO_KEYS_ADB", raising=False)
    monkeypatch.setattr(adb_module.shutil, "which", lambda name: None)
    monkeypatch.setattr(adb_module, "adb_candidates", lambda: [tmp_path / "nope"])
    with pytest.raises(ToolError) as error:
        adb_executable()
    assert "platform-tools" in str(error.value)
