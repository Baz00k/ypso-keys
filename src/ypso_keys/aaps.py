from __future__ import annotations

import hashlib
import re
import secrets
import shlex
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .adb import Adb
from .errors import ToolError
from .model import Session
from .paths import device_lock
from .storage import write_private

DEFAULT_PACKAGE = "info.nightscout.androidaps"
DEFAULT_PREFERENCES = "ypso_ble_state"
DOWNLOADS = "/sdcard/Download"
KEY = "ypso_shared_key"
MAC = "ypso_pump_mac"
REBOOT = "ypso_reboot_counter"
COUNTERS = {"writeCounter", "ypso_write_counter", "readCounter", "ypso_read_counter"}
REMOTE_DIR = re.compile(r"/[A-Za-z0-9_./-]+")
# Android shared storage roots; remove_pushed never deletes outside them.
SHARED_STORAGE = ("/sdcard/", "/storage/emulated/0/", "/storage/self/primary/")
REMOTE_NAME = re.compile(r"[A-Za-z0-9_.-]{1,120}")


def push_session(adb: Adb, data: bytes, name: str, remote_dir: str = DOWNLOADS) -> str:
    """Copy a validated session file to shared storage for the AAPS driver's picker.

    The YpsoPump driver reads canonical schema-v1 session files through Android's
    document picker (YpsoPump Preferences -> Pump connection setup -> Import file
    from ypso-keys). This route needs neither root nor a debuggable AAPS build.
    """
    if (
        not REMOTE_DIR.fullmatch(remote_dir)
        or ".." in remote_dir.split("/")
        or not remote_dir.strip("/")
    ):
        raise ToolError(
            "invalid_remote_dir", "Downloads folder must be an absolute path without '..'."
        )
    if not REMOTE_NAME.fullmatch(name) or name in (".", ".."):
        raise ToolError(
            "invalid_remote_name",
            "Session filename may contain only letters, digits, dot, dash and underscore.",
        )
    base = remote_dir.rstrip("/")
    remote = f"{base}/{name}"
    temporary = f"{base}/.{name}.part-{secrets.token_hex(4)}"
    quoted_dir, quoted_remote, quoted_temporary = (
        shlex.quote(value) for value in (remote_dir, remote, temporary)
    )
    with device_lock(adb.serial):
        adb.ready()
        if adb.shell(f"if test -d {quoted_dir}; then echo yes; fi").strip() != b"yes":
            raise ToolError(
                "aaps_downloads_missing", f"{remote_dir} does not exist on the AAPS phone."
            )
        if adb.shell(f"if test -e {quoted_remote}; then echo yes; fi").strip() == b"yes":
            raise ToolError(
                "output_exists", "Target file already exists; remove it or choose another name."
            )
        with tempfile.TemporaryDirectory(prefix="ypso-keys-") as directory:
            local = Path(directory) / name
            write_private(local, data)
            try:
                adb.call("push", str(local), temporary)
                adb.shell(f"mv -f {quoted_temporary} {quoted_remote}")
            except ToolError:
                try:
                    adb.shell(f"rm -f {quoted_temporary}")
                except ToolError:
                    pass
                raise
        expected = hashlib.sha256(data).hexdigest()
        try:
            actual = adb.shell(f"sha256sum {quoted_remote}").split(b" ", 1)[0].decode()
        except ToolError:
            actual = None
        if actual is not None:
            verified = actual == expected
        else:
            try:
                size = adb.shell(f"wc -c < {quoted_remote}").strip()
            except ToolError:
                size = b""
            verified = size == str(len(data)).encode()
        if not verified:
            raise ToolError(
                "transfer_verification", "The copied file differs; delete it and try again."
            )
        media_scan(adb, remote)
    return remote


def media_scan(adb: Adb, remote: str) -> None:
    """Ask MediaStore to index (or forget) a shared file so pickers list it promptly.

    Files pushed over ADB are not indexed until the next scan, and some phones'
    Downloads view only lists indexed files. Best effort: failure is not an error.
    """
    try:
        adb.shell(
            "am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d "
            + shlex.quote("file://" + remote)
        )
    except ToolError:
        pass


def remove_pushed(adb: Adb, remote: str) -> bool:
    """Delete a session copy that push_session placed in shared storage.

    Only ``*.session.json`` files in the phone's shared storage (where push_session
    writes) are touched. Returns False if the file was already gone.
    """
    base, _, name = remote.rpartition("/")
    if (
        not remote.startswith(SHARED_STORAGE)
        or not REMOTE_DIR.fullmatch(base or "/")
        or ".." in base.split("/")
        or not base.strip("/")
        or not REMOTE_NAME.fullmatch(name)
        or not name.endswith(".session.json")
    ):
        raise ToolError(
            "invalid_remote_name", "Only a pushed .session.json file can be removed this way."
        )
    quoted = shlex.quote(remote)
    with device_lock(adb.serial):
        adb.ready()
        if adb.shell(f"if test -e {quoted}; then echo yes; fi").strip() != b"yes":
            return False
        adb.shell(f"rm -f {quoted}")
        if adb.shell(f"if test -e {quoted}; then echo yes; fi").strip() == b"yes":
            raise ToolError("remove_failed", "Could not delete the session copy on the phone.")
        media_scan(adb, remote)
    return True


def aaps_version(adb: Adb, package: str = DEFAULT_PACKAGE) -> str | None:
    """versionName of the installed AAPS build, or None if it is not installed."""
    try:
        output = adb.shell(f"dumpsys package {shlex.quote(package)}").decode(errors="replace")
    except ToolError:
        return None
    match = re.search(r"^\s*versionName=([A-Za-z0-9_.+-]{1,64})\s*$", output, re.M)
    return match[1] if match else None


def import_ready(adb: Adb, package: str = DEFAULT_PACKAGE, remote_dir: str = DOWNLOADS) -> bool:
    try:
        installed = adb.shell(f"pm path --user 0 {shlex.quote(package)}").startswith(b"package:")
        writable = (
            adb.shell(f"if test -w {shlex.quote(remote_dir)}; then echo yes; fi").strip() == b"yes"
        )
        return installed and writable
    except ToolError:
        return False


def merge_preferences(existing: bytes, session: Session) -> bytes:
    try:
        if b"<!DOCTYPE" in existing.upper() or b"<!ENTITY" in existing.upper():
            raise ValueError
        root = ET.fromstring(existing) if existing.strip() else ET.Element("map")
        if root.tag != "map":
            raise ValueError
        names = [child.get("name") for child in root]
        if None in names or len(names) != len(set(names)):
            raise ValueError
        for child in list(root):
            if child.get("name") in COUNTERS | {KEY, MAC, REBOOT}:
                root.remove(child)
        ET.SubElement(root, "string", name=KEY).text = session.shared_key.hex()
        ET.SubElement(root, "string", name=MAC).text = session.pump_mac
        if session.reboot_counter is not None:
            ET.SubElement(root, "int", name=REBOOT, value=str(session.reboot_counter))
        return bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))
    except (ET.ParseError, ValueError):
        raise ToolError(
            "invalid_preferences", "AAPS preferences are malformed or contain duplicate names."
        ) from None


def debug_access(adb: Adb, package: str = DEFAULT_PACKAGE) -> bool:
    try:
        return b"uid=" in adb.shell(f"run-as {shlex.quote(package)} id")
    except ToolError:
        return False


def import_session(
    adb: Adb,
    session: Session,
    backup: Path,
    package: str = DEFAULT_PACKAGE,
    preferences: str = DEFAULT_PREFERENCES,
) -> None:
    if not re.fullmatch(r"[a-zA-Z]\w*(?:\.[a-zA-Z]\w*)+", package):
        raise ToolError("invalid_package", "AAPS package name is invalid.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", preferences):
        raise ToolError("invalid_preferences_name", "AAPS preferences name is invalid.")
    prefs = f"shared_prefs/{preferences}.xml"
    with device_lock(adb.serial):
        adb.ready()
        if not debug_access(adb, package):
            raise ToolError(
                "aaps_not_debuggable",
                "Installed AAPS does not permit run-as. This legacy preferences import needs a "
                "debuggable build; use push-aaps and Import pump key on the AAPS "
                "YpsoPump screen instead. No preferences were changed.",
            )
        # Import is an explicit status-only operation; leave AAPS force-stopped.
        adb.stop(package)
        read_script = f"if test -e {prefs}; then cat {prefs}; fi"
        existing = adb.shell(f"run-as {package} sh -c {shlex.quote(read_script)}")
        merged = merge_preferences(existing, session)
        write_private(backup, existing or b'<?xml version="1.0"?><map />')
        # Input goes over stdin, never argv or public /sdcard storage.
        script = (
            f"set -eu; umask 077; mkdir -p shared_prefs; "
            f"test ! -L {prefs}; "
            "tmp=$(mktemp shared_prefs/.ypso-keys-XXXXXX); "
            'trap \'rm -f "$tmp"\' EXIT; cat > "$tmp"; '
            f'chmod 600 "$tmp"; mv "$tmp" {prefs}; rm -f {prefs}.bak'
        )
        adb.shell(f"run-as {package} sh -c {shlex.quote(script)}", data=merged)
        actual = adb.shell(f"run-as {package} cat {prefs}")
        if actual != merged:
            raise ToolError(
                "import_verification",
                "AAPS preference read-back differs; app remains stopped and original backup is available.",
            )
        if not re.fullmatch(rb"\s*", adb.shell(f"pidof {package} || true")):
            adb.stop(package)
            raise ToolError(
                "aaps_restarted", "AAPS restarted during import; inspect preferences before use."
            )
