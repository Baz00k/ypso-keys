from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ToolError

# How a command reaches uid 0 on a phone. Probed once per Adb object, in this order:
# "direct": adbd itself runs as root (adb root on userdebug/eng builds, LineageOS).
# "su-c": Magisk, KernelSU, APatch and SuperSU accept `su -c COMMAND`.
# "su-0": AOSP/emulator su only accepts `su UID COMMAND...`.
ROOT_STRATEGIES = ("direct", "su-c", "su-0")


def adb_candidates() -> list[Path]:
    """Places an Android SDK or platform-tools install usually puts adb."""
    exe = "adb.exe" if sys.platform == "win32" else "adb"
    roots = [os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT")]
    home = Path.home()
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
        roots += [str(Path(local) / "Android" / "Sdk"), str(home / "platform-tools")]
    elif sys.platform == "darwin":
        roots += [str(home / "Library" / "Android" / "sdk"), "/opt/homebrew", "/usr/local"]
    else:
        roots += [str(home / "Android" / "Sdk"), "/usr/lib/android-sdk"]
    found = []
    for root in roots:
        if not root:
            continue
        base = Path(root)
        for candidate in (base / "platform-tools" / exe, base / "bin" / exe, base / exe):
            if candidate not in found:
                found.append(candidate)
    return found


def adb_executable() -> str:
    """Resolve adb: YPSO_KEYS_ADB, then PATH, then common SDK folders."""
    configured = os.environ.get("YPSO_KEYS_ADB")
    if configured:
        if not Path(configured).is_file():
            raise ToolError("adb_missing", "YPSO_KEYS_ADB does not point to an adb executable.")
        return configured
    on_path = shutil.which("adb")
    if on_path:
        return on_path
    for candidate in adb_candidates():
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    raise ToolError(
        "adb_missing",
        "adb was not found. Install Android platform-tools, or set YPSO_KEYS_ADB to its path.",
    )


# On Windows a GUI app would flash a console window for every adb call without this.
NO_WINDOW: int = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run(args: list[str], *, data: bytes | None = None, timeout: float = 15) -> bytes:
    if args and args[0] == "adb":
        args = [adb_executable(), *args[1:]]
    try:
        result = subprocess.run(
            args, input=data, capture_output=True, timeout=timeout, creationflags=NO_WINDOW
        )
    except FileNotFoundError:
        raise ToolError(
            "dependency_missing", "Required executable was not found on PATH."
        ) from None
    except subprocess.TimeoutExpired:
        raise ToolError(
            "timeout", "External command timed out; inspect device connectivity."
        ) from None
    if result.returncode:
        # ADB/Frida can echo secrets in errors. Never forward stdout/stderr or argv.
        raise ToolError("command_failed", "External command failed; run doctor for diagnostics.")
    return result.stdout


def devices() -> list[dict[str, str]]:
    result = []
    for line in run(["adb", "devices", "-l"]).decode().splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2:
            continue
        item = {"serial": parts[0], "state": parts[1]}
        for part in parts[2:]:
            if ":" in part:
                key, value = part.split(":", 1)
                item[key] = value
        result.append(item)
    return result


BLUETOOTH_STATE = re.compile(r"^\s*state:\s+([A-Z_]+)\s*$", re.M | re.I)
# BLE_ON is "classic Bluetooth off, BLE scanning kept for location". Apps see STATE_OFF.
BLUETOOTH_OFF = {"OFF", "BLE_ON"}
BLUETOOTH_ON = {"ON"}


def listening(proc_net_tcp: bytes, port: int) -> bool:
    """True if /proc/net/tcp{,6} text shows a socket in LISTEN state on port."""
    suffix = f":{port:04X}"
    for line in proc_net_tcp.decode(errors="replace").splitlines():
        fields = line.split()
        if len(fields) > 3 and fields[1].upper().endswith(suffix) and fields[3] == "0A":
            return True
    return False


@dataclass
class Adb:
    serial: str
    root_strategy: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_.:-]+", self.serial) or self.serial.startswith("-"):
            raise ToolError("invalid_serial", "Use an explicit serial from the devices command.")

    def call(self, *args: str, data: bytes | None = None, timeout: float = 15) -> bytes:
        return run(["adb", "-s", self.serial, *args], data=data, timeout=timeout)

    def shell(self, command: str, *, data: bytes | None = None) -> bytes:
        # shell -T propagates the remote exit code, unlike exec-out on some ADB versions.
        return self.call("shell", "-T", command, data=data)

    def _wrap(self, strategy: str, command: str) -> str:
        if strategy == "direct":
            return command
        if strategy == "su-c":
            return "su -c " + shlex.quote(command)
        return "su 0 sh -c " + shlex.quote(command)

    def detect_root(self) -> str | None:
        """Find how this phone grants root, or None. Magisk may show a prompt on screen."""
        if self.root_strategy is not None:
            return self.root_strategy
        for strategy in ROOT_STRATEGIES:
            try:
                if self.shell(self._wrap(strategy, "id -u")).strip() == b"0":
                    self.root_strategy = strategy
                    return strategy
            except ToolError:
                continue
        return None

    def root(self, command: str) -> bytes:
        strategy = self.detect_root()
        if strategy is None:
            raise ToolError(
                "root_required",
                "Root access was refused. Unlock the phone and approve the root prompt "
                "(in Magisk or KernelSU, allow root for Shell), then try again.",
            )
        return self.shell(self._wrap(strategy, command))

    def ready(self) -> None:
        if self.call("get-state").strip() != b"device":
            raise ToolError("device_unavailable", "Selected phone is not authorized and online.")
        if self.shell("am get-current-user").strip() != b"0":
            raise ToolError("android_user", "Switch the selected phone to Android user 0.")

    def stop(self, package: str) -> None:
        self.shell(f"am force-stop --user 0 {shlex.quote(package)}")
        pids = self.shell(f"pidof {shlex.quote(package)} || true").strip()
        if pids:
            raise ToolError("app_not_stopped", "Donor app could not be force-stopped.")

    def port_listening(self, port: int) -> bool:
        return listening(self.root("cat /proc/net/tcp /proc/net/tcp6 2>/dev/null || true"), port)

    def bluetooth_on(self) -> bool:
        status = self.shell("dumpsys bluetooth_manager").decode(errors="replace")
        match = BLUETOOTH_STATE.search(status)
        if match is not None:
            state = match[1].upper()
            if state in BLUETOOTH_ON:
                return True
            if state in BLUETOOTH_OFF:
                return False
            raise ToolError("bluetooth_state", "Bluetooth state is unknown or transitional.")
        # Older or vendor dumps without a state line: fall back to the global setting.
        setting = self.shell("settings get global bluetooth_on").strip()
        if setting in (b"0", b"1"):
            return setting == b"1"
        raise ToolError("bluetooth_state", "Bluetooth state is unknown or transitional.")

    def set_bluetooth(self, enabled: bool) -> None:
        verb = "enable" if enabled else "disable"
        try:
            self.shell("svc bluetooth " + verb)
        except ToolError:
            self.shell("cmd bluetooth_manager " + verb)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                if self.bluetooth_on() == enabled:
                    return
            except ToolError:
                pass
            time.sleep(0.2)
        raise ToolError("bluetooth_state", "Could not confirm requested Bluetooth state.")
