import hashlib
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from ypso_keys.aaps import (
    aaps_version,
    import_session,
    merge_preferences,
    push_session,
    remove_pushed,
)
from ypso_keys.errors import ToolError


def test_merge_preserves_unrelated_settings_and_removes_stale_counters(session):
    existing = b"""<map><string name="unrelated">keep &amp; preserve</string>
    <string name="ypso_shared_key">old</string><int name="ypso_reboot_counter" value="9" />
    <long name="ypso_write_counter" value="42"/><long name="writeCounter" value="43"/>
    <long name="readCounter" value="44"/><long name="ypso_read_counter" value="45"/></map>"""
    merged = ET.fromstring(merge_preferences(existing, session))
    values = {v.get("name"): v for v in merged}
    assert values["unrelated"].text == "keep & preserve"
    assert values["ypso_shared_key"].text == session.shared_key.hex()
    assert values["ypso_pump_mac"].text == session.pump_mac
    assert values["ypso_reboot_counter"].get("value") == "16"
    assert (
        not {"writeCounter", "ypso_write_counter", "readCounter", "ypso_read_counter"}
        & values.keys()
    )


@pytest.mark.parametrize(
    "xml",
    [
        b"permission denied",
        b"<wrong/>",
        b'<map><int name="x"/><int name="x"/></map>',
        b'<!DOCTYPE map [<!ENTITY x "secret">]><map/>',
    ],
)
def test_bad_existing_preferences_never_silently_replaced(xml, session):
    with pytest.raises(ToolError):
        merge_preferences(xml, session)


class FakeTarget:
    serial = "target456"

    def __init__(self, debuggable=True, mismatch=False):
        self.debuggable = debuggable
        self.mismatch = mismatch
        self.calls = []
        self.written = None

    def ready(self):
        pass

    def stop(self, package):
        self.calls.append("stop")

    def shell(self, command, *, data=None):
        self.calls.append(command)
        if command.endswith(" id"):
            if not self.debuggable:
                raise ToolError("command_failed", "no debug")
            return b"uid=1234"
        if "if test" in command:
            return b'<map><string name="other">value</string></map>'
        if data is not None:
            self.written = data
            return b""
        if " cat " in command:
            return b"wrong" if self.mismatch else self.written
        if "pidof" in command:
            return b""
        raise AssertionError(command)


def test_release_target_reports_limit_before_mutation(session, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    target = FakeTarget(debuggable=False)
    with pytest.raises(ToolError) as error:
        import_session(target, session, tmp_path / "backup")
    assert error.value.code == "aaps_not_debuggable"
    assert "stop" not in target.calls
    assert target.written is None


def test_import_stdin_backup_readback_and_no_launch(session, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    target = FakeTarget()
    backup = tmp_path / "backup"
    import_session(target, session, backup)
    assert b'"other"' in backup.read_bytes()
    if sys.platform != "win32":  # Windows has no POSIX permission bits.
        assert backup.stat().st_mode & 0o777 == 0o600
    assert session.shared_key.hex().encode() in target.written
    assert all(session.shared_key.hex() not in call for call in target.calls)
    assert all("am start" not in call for call in target.calls)


def test_readback_mismatch_is_failure_with_backup(session, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    target = FakeTarget(mismatch=True)
    backup = tmp_path / "backup"
    with pytest.raises(ToolError, match="read-back"):
        import_session(target, session, backup)
    assert backup.exists()


class FakePushTarget:
    serial = "target456"

    def __init__(
        self, exists=False, directory=True, corrupt=False, hash_available=True, keep=False
    ):
        self.keep = keep
        self.scanned = []
        self.exists = exists
        self.directory = directory
        self.corrupt = corrupt
        self.hash_available = hash_available
        self.calls = []
        self.pushed = None

    def ready(self):
        pass

    def shell(self, command, *, data=None):
        self.calls.append(command)
        if "if test -d" in command:
            return b"yes" if self.directory else b""
        if "if test -e" in command:
            return b"yes" if self.exists else b""
        if "sha256sum" in command:
            if not self.hash_available:
                raise ToolError("command_failed", "sha256sum missing")
            digest = b"0" * 64 if self.corrupt else hashlib.sha256(self.pushed).hexdigest().encode()
            return digest + b"  /sdcard/Download/session.json"
        if "wc -c <" in command:
            return str(len(self.pushed)).encode()
        if command.startswith(("mv ", "rm ")):
            if command.startswith("rm ") and not self.keep:
                self.exists = False
            return b""
        if command.startswith("am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE"):
            self.scanned.append(command)
            return b""
        raise AssertionError(command)

    def call(self, *args, data=None, timeout=15):
        self.calls.append(args)
        assert args[0] == "push"
        self.pushed = Path(args[1]).read_bytes()
        return b""


def test_push_copies_canonical_session_to_downloads(session, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    target = FakePushTarget()
    remote = push_session(target, session.document(), "session.json")
    assert remote == "/sdcard/Download/session.json"
    assert target.pushed == session.document()
    assert all(session.shared_key.hex() not in str(call) for call in target.calls)


def test_push_refuses_existing_download(session, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    target = FakePushTarget(exists=True)
    with pytest.raises(ToolError) as error:
        push_session(target, session.document(), "session.json")
    assert error.value.code == "output_exists"
    assert target.pushed is None


def test_push_checks_the_copy(session, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    target = FakePushTarget(corrupt=True)
    with pytest.raises(ToolError) as error:
        push_session(target, session.document(), "session.json")
    assert error.value.code == "transfer_verification"


def test_push_falls_back_to_size_check_without_sha256sum(session, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    target = FakePushTarget(hash_available=False)
    remote = push_session(target, session.document(), "session.json")
    assert remote == "/sdcard/Download/session.json"
    assert any("wc -c <" in call for call in target.calls)


def test_push_rejects_unsafe_remote_paths(session, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    target = FakePushTarget()
    with pytest.raises(ToolError):
        push_session(target, session.document(), "../session.json")
    with pytest.raises(ToolError):
        push_session(target, session.document(), "..")
    with pytest.raises(ToolError):
        push_session(target, session.document(), "session.json", "/sdcard/../Download")
    assert not target.calls


def test_push_asks_media_store_to_index_the_copy(session, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    target = FakePushTarget()
    push_session(target, session.document(), "x.session.json")
    assert target.scanned == [
        "am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE"
        " -d file:///sdcard/Download/x.session.json"
    ]


def test_remove_pushed_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    target = FakePushTarget(exists=True)
    assert remove_pushed(target, "/sdcard/Download/x.session.json") is True
    assert "rm -f /sdcard/Download/x.session.json" in target.calls
    assert target.scanned
    assert remove_pushed(target, "/sdcard/Download/x.session.json") is False


def test_remove_pushed_reports_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    target = FakePushTarget(exists=True, keep=True)
    with pytest.raises(ToolError) as error:
        remove_pushed(target, "/sdcard/Download/x.session.json")
    assert error.value.code == "remove_failed"


@pytest.mark.parametrize(
    "remote",
    [
        "/sdcard/Download/notes.txt",
        "/sdcard/../x.session.json",
        "x.session.json",
        "/x.session.json",
        "/sdcard/Download/a b.session.json",
        "/data/local/tmp/x.session.json",
        "/data/data/info.nightscout.androidaps/x.session.json",
    ],
)
def test_remove_pushed_refuses_other_files(remote, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    target = FakePushTarget(exists=True)
    with pytest.raises(ToolError):
        remove_pushed(target, remote)
    assert not target.calls


class FakeDumpsys:
    def __init__(self, output):
        self.output = output

    def shell(self, command, *, data=None):
        if isinstance(self.output, Exception):
            raise self.output
        return self.output


def test_aaps_version():
    dump = b"Packages:\n  Package [info.nightscout.androidaps]\n    versionName=4.0.1-plus\n"
    assert aaps_version(FakeDumpsys(dump)) == "4.0.1-plus"
    assert aaps_version(FakeDumpsys(b"")) is None
    assert aaps_version(FakeDumpsys(ToolError("command_failed", "x"))) is None
