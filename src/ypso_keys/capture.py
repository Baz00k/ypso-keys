from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import frida

from .adb import NO_WINDOW, Adb
from .errors import ToolError
from .model import pstore_hash_for_mac, resolve_camaps_pstore_identities
from .paths import device_lock, state_dir
from .progress import CancelToken, Progress, Reporter
from .storage import read_private, write_private
from .worker import WORKER_FLAG

PORT = 27083


def app_data_dir(adb: Adb, package: str) -> str:
    output = adb.shell(f"dumpsys package {shlex.quote(package)}").decode()
    matches = re.findall(r"^\s*dataDir=(/[^\s]+)\s*$", output, re.MULTILINE)
    unique = set(matches)
    if len(unique) != 1:
        raise ToolError(
            "app_data_dir", "Cannot resolve a unique private data directory for the source app."
        )
    directory = str(unique.pop())
    if not re.fullmatch(r"/[A-Za-z0-9_./-]+", directory):
        raise ToolError(
            "app_data_dir", "Cannot resolve a unique private data directory for the source app."
        )
    return directory


def preference_digest(adb: Adb, config: dict[str, Any]) -> bytes:
    file = f"{app_data_dir(adb, config['package'])}/{config['preferences_path']}"
    digest = adb.root("sha256sum " + shlex.quote(file)).split()[0]
    if not re.fullmatch(rb"[a-f0-9]{64}", digest):
        raise ToolError("preference_digest", "Cannot fingerprint source encrypted preferences.")
    return digest


def resolve_camaps_pstore(
    adb: Adb, package: str, expected_mac: str | None = None
) -> tuple[str, str, str]:
    """Locate the single ``<64-hex>.pstore.xml`` file in CamAPS's ``shared_prefs``."""
    prefs_dir = f"{app_data_dir(adb, package)}/shared_prefs"
    listing = adb.root("ls -1 " + shlex.quote(prefs_dir) + " 2>/dev/null || true").decode(
        errors="replace"
    )
    matches: list[tuple[str, str]] = []
    for entry in sorted(listing.splitlines()):
        name = entry.strip()
        found = re.fullmatch(r"([0-9A-Fa-f]{64})\.pstore\.xml", name)
        if found:
            matches.append((name, found.group(1)))
    if not matches:
        raise ToolError(
            "capture_failed",
            "Cannot read source preferences (PREFERENCES_MISSING); "
            "check profile, app unlock and Frida compatibility.",
        )
    if expected_mac is not None:
        wanted = pstore_hash_for_mac(expected_mac)
        selected = [(name, stem) for name, stem in matches if stem.upper() == wanted]
        if len(selected) != 1:
            raise ToolError("pump_mismatch", "Stored pump identity does not match --expect-pump.")
        filename, stem = selected[0]
        return f"{stem}.pstore", f"shared_prefs/{filename}", wanted
    if len(matches) != 1:
        resolved = resolve_camaps_pstore_identities(stem for _, stem in matches)
        ypso_matches = [
            (name, stem, resolved[stem.upper()])
            for name, stem in matches
            if stem.upper() in resolved
        ]
        if len(ypso_matches) == 1:
            filename, stem, _ = ypso_matches[0]
            return f"{stem}.pstore", f"shared_prefs/{filename}", stem.upper()
        if len(ypso_matches) > 1:
            pumps = ", ".join(
                f"{mac} (serial {serial})"
                for _, _, (mac, serial) in sorted(ypso_matches, key=lambda item: item[2][1])
            )
            raise ToolError(
                "capture_failed",
                "Cannot read source preferences (AMBIGUOUS_KEY_RECORD); "
                f"multiple pump key stores found ({pumps}); pass --expect-pump to select one.",
            )
        raise ToolError(
            "capture_failed",
            "Cannot read source preferences (AMBIGUOUS_KEY_RECORD); "
            "multiple pump key stores found; pass --expect-pump to select one.",
        )
    filename, stem = matches[0]
    return f"{stem}.pstore", f"shared_prefs/{filename}", stem.upper()


def stop_server(adb: Adb, pid: int, server: str) -> None:
    cmdline = adb.root(f"cat /proc/{pid}/cmdline 2>/dev/null || true")
    if not cmdline:
        return
    parts = cmdline.split(b"\0")
    try:
        executable = parts[0].decode("utf-8")
    except UnicodeDecodeError:
        raise ToolError(
            "server_identity", "Recorded server process has malformed identity data."
        ) from None
    if executable != server or f"127.0.0.1:{PORT}".encode() not in parts:
        raise ToolError(
            "server_identity", "Recorded PID has changed identity; inspect server manually."
        )
    adb.root(f"kill {pid}")
    deadline = time.monotonic() + 5
    while adb.root(f"cat /proc/{pid}/cmdline 2>/dev/null || true").strip(b"\0"):
        if time.monotonic() >= deadline:
            raise ToolError("server_stop", "Owned Frida server did not exit.")
        time.sleep(0.1)


def recovery_path(serial: str) -> Path:
    return state_dir() / (hashlib.sha256(serial.encode()).hexdigest()[:24] + ".recovery.json")


def journal(path: Path, value: dict[str, Any]) -> None:
    # Replace only our private journal. Each version is fully written before rename.
    temporary = path.with_suffix(".next")
    if temporary.exists():
        temporary.unlink()
    write_private(temporary, json.dumps(value).encode())
    os.replace(temporary, path)


def read_journal(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(read_private(path))
        if (
            not isinstance(value, dict)
            or not {"package", "server", "bluetooth_was_on"} <= value.keys()
        ):
            raise ValueError
        if value.keys() - {"package", "server", "bluetooth_was_on", "pid", "port"}:
            raise ValueError
        if (
            not isinstance(value["package"], str)
            or not re.fullmatch(r"[a-zA-Z]\w*(?:\.[a-zA-Z]\w*)+", value["package"])
            or not isinstance(value["server"], str)
            or not re.fullmatch(r"/[A-Za-z0-9_./-]+", value["server"])
            or type(value["bluetooth_was_on"]) is not bool
        ):
            raise ValueError
        pid, port = value.get("pid"), value.get("port")
        if pid is not None and (type(pid) is not int or pid < 2):
            raise ValueError
        if port is not None and (type(port) is not int or not 1 <= port <= 65535):
            raise ValueError
        return value
    except (ValueError, TypeError, KeyError):
        raise ToolError(
            "invalid_recovery", "Recovery journal is malformed; retained for manual inspection."
        ) from None


def worker_response(data: bytes) -> dict[str, Any]:
    try:
        value = json.loads(data)
        if not isinstance(value, dict) or type(value.get("ok")) is not bool:
            raise ValueError
        if value["ok"]:
            if set(value) != {"ok", "data"} or not isinstance(value["data"], dict):
                raise ValueError
        elif set(value) != {"ok", "code"} or not isinstance(value["code"], str):
            raise ValueError
        return value
    except (ValueError, TypeError):
        raise ToolError("capture_protocol", "Invalid response from extraction worker.") from None


def recover(adb: Adb) -> dict[str, Any]:
    with device_lock(adb.serial):
        path = recovery_path(adb.serial)
        if not path.exists():
            return {"recovered": False, "reason": "no_interrupted_capture"}
        value = read_journal(path)
        package, server = value["package"], value["server"]
        pid = value.get("pid")
        port = value.get("port")
        adb.ready()
        failed, stopped = False, False
        try:
            adb.stop(package)
            stopped = True
        except ToolError:
            failed = True
        if pid is not None:
            try:
                stop_server(adb, pid, server)
            except ToolError:
                failed = True
        if port is not None:
            try:
                forwards = adb.call("forward", "--list").decode().splitlines()
                if f"{adb.serial} tcp:{port} tcp:{PORT}" in forwards:
                    adb.call("forward", "--remove", f"tcp:{port}")
            except ToolError:
                failed = True
        if stopped:
            try:
                adb.set_bluetooth(value["bluetooth_was_on"])
            except ToolError:
                failed = True
        if failed:
            raise ToolError(
                "cleanup_failed",
                "Recovery incomplete; independent cleanup was attempted. Reconnect and run recover again.",
            )
        path.unlink()
        return {
            "recovered": True,
            "source_app_stopped": True,
            "bluetooth_restored": value["bluetooth_was_on"],
        }


# Stages reported to an optional progress callback, in order. A UI can map them to text.
STAGES = (
    "checking_source",
    "stopping_app",
    "bluetooth_off",
    "starting_frida",
    "reading_key",
    "cleaning_up",
)


def worker_command() -> list[str]:
    """How to start the isolated Frida worker.

    A packaged app (PyInstaller and similar set ``sys.frozen``) has no ``-m``; its entry
    point must call ``ypso_keys.worker.run_if_requested()`` first thing.
    """
    if getattr(sys, "frozen", False):
        return [sys.executable, WORKER_FLAG]
    return [sys.executable, "-m", "ypso_keys.worker"]


WORKER_TIMEOUT = 45


def run_worker(request: bytes, reporter: Reporter) -> subprocess.CompletedProcess[bytes]:
    """Run the Frida worker; stop it early when the run is cancelled."""
    process = subprocess.Popen(
        worker_command(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=NO_WINDOW,
    )
    deadline = time.monotonic() + WORKER_TIMEOUT
    data: bytes | None = request
    try:
        while True:
            try:
                stdout, _ = process.communicate(data, timeout=0.2)
                return subprocess.CompletedProcess(process.args, process.returncode, stdout, b"")
            except subprocess.TimeoutExpired:
                data = None
            if reporter.cancelled:
                reporter.check()
            if time.monotonic() > deadline:
                raise ToolError(
                    "capture_timeout", "Extraction timed out; source cleanup was attempted."
                )
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()


def capture(
    adb: Adb,
    config: dict[str, Any],
    server: str,
    progress: Progress | None = None,
    cancel: CancelToken | None = None,
    expected_mac: str | None = None,
) -> dict[str, Any]:
    """Read the source app's stored session. Cancellation is honoured between steps and
    while the worker runs; cleanup always runs in full and is never cancelled."""
    reporter = Reporter(progress, cancel)
    report = reporter.stage

    if not re.fullmatch(r"/[A-Za-z0-9_./-]+", server):
        raise ToolError(
            "invalid_server", "Frida server must be an absolute Android executable path."
        )
    package = config["package"]
    with device_lock(adb.serial):
        path = recovery_path(adb.serial)
        if path.exists():
            raise ToolError(
                "recovery_required",
                "A prior extraction was interrupted. Run recover --source SERIAL first.",
            )
        report("checking_source")
        adb.ready()
        if adb.root("id -u").strip() != b"0":
            raise ToolError("root_required", "Extraction requires root on the source device.")
        if adb.root(shlex.quote(server) + " --version").decode().strip() != frida.__version__:
            raise ToolError("frida_version", "Host and source Frida versions must match exactly.")
        if not adb.shell(f"pm path --user 0 {shlex.quote(package)}").startswith(b"package:"):
            raise ToolError(
                "app_missing", "Selected source application is not installed for user 0."
            )
        bt_was_on = adb.bluetooth_on()
        pid: int | None = None
        port: int | None = None
        cleanup_failed = False
        original_digest: bytes | None = None
        preferences_changed = False
        run_config = dict(config)
        pstore_hash: str | None = None
        record = {"package": package, "server": server, "bluetooth_was_on": bt_was_on}
        journal(path, record)
        try:
            # Force-stop before disabling Bluetooth; no app is spawned until OFF is verified.
            report("stopping_app")
            adb.stop(package)
            if run_config["identity"] == "camaps-pstore-v1":
                prefs_name, prefs_path, pstore_hash = resolve_camaps_pstore(
                    adb, package, expected_mac
                )
                run_config["preferences"] = prefs_name
                run_config["preferences_path"] = prefs_path
            original_digest = preference_digest(adb, run_config)
            report("bluetooth_off")
            adb.set_bluetooth(False)
            # Refuse a busy endpoint: we must own the server we later stop.
            if adb.port_listening(PORT):
                raise ToolError("frida_port_busy", "Dedicated Frida port 27083 is already in use.")
            # nohup: some su implementations hang up their children when the shell exits.
            report("starting_frida")
            command = f"nohup {shlex.quote(server)} -l 127.0.0.1:{PORT} >/dev/null 2>&1 & echo $!"
            raw_pid = adb.root(command).strip()
            if not raw_pid.isdigit() or int(raw_pid) < 2:
                raise ToolError("frida_start", "Could not determine owned Frida server PID.")
            pid = int(raw_pid)
            record["pid"] = pid
            journal(path, record)
            port_raw = adb.call("forward", "tcp:0", f"tcp:{PORT}").strip()
            if not port_raw.isdigit():
                raise ToolError("adb_forward", "Could not establish a local Frida tunnel.")
            port = int(port_raw)
            record["port"] = port
            journal(path, record)
            deadline = time.monotonic() + 5
            while not adb.port_listening(PORT):
                if time.monotonic() > deadline:
                    raise ToolError("frida_start", "Frida server did not start listening.")
                time.sleep(0.2)
            request = json.dumps({"address": f"127.0.0.1:{port}", "config": run_config}).encode()
            report("reading_key")
            result = run_worker(request, reporter)
            response = worker_response(result.stdout)
            if bool(result.returncode) == response["ok"]:
                raise ToolError(
                    "capture_protocol", "Worker exit status disagrees with its response."
                )
            if result.returncode:
                known = {
                    "CONTEXT_NOT_READY",
                    "BLUETOOTH_NOT_OFF",
                    "PREFERENCES_MISSING",
                    "KEYSET_MISSING",
                    "MASTER_KEY_MISSING",
                    "PREFERENCE_READ_FAILED",
                    "AMBIGUOUS_KEY_RECORD",
                    "AMBIGUOUS_PUMP_RECORD",
                    "ServerNotRunningError",
                    "ProcessNotFoundError",
                    "NotSupportedError",
                    "TransportError",
                    "PermissionDeniedError",
                    "RPCException",
                    "AttributeError",
                }
                code = response.get("code")
                known.update(
                    "PREFERENCE_READ_FAILED_" + stage
                    for stage in (
                        "context",
                        "bluetooth",
                        "file",
                        "keystore",
                        "classes",
                        "create",
                        "read",
                        "identity",
                    )
                )
                suffix = code if code in known else "unknown"
                raise ToolError(
                    "capture_failed",
                    "Cannot read source preferences ("
                    + suffix
                    + "); check profile, app unlock and Frida compatibility.",
                )
            data = dict(response["data"])
            if pstore_hash is not None:
                data["pstore_hash"] = pstore_hash
            return data
        finally:
            reporter.note("cleaning_up")
            # Attempt every cleanup even if one fails. Never restore BT unless app stop succeeds.
            stopped = False
            try:
                adb.stop(package)
                stopped = True
            except ToolError:
                cleanup_failed = True
            if pid is not None:
                try:
                    stop_server(adb, pid, server)
                except ToolError:
                    cleanup_failed = True
            if port is not None:
                try:
                    adb.call("forward", "--remove", f"tcp:{port}")
                except ToolError:
                    cleanup_failed = True
            if stopped and original_digest is not None:
                try:
                    preferences_changed = preference_digest(adb, run_config) != original_digest
                except ToolError:
                    cleanup_failed = True
            if stopped and bt_was_on:
                try:
                    adb.set_bluetooth(True)
                except ToolError:
                    cleanup_failed = True
            if cleanup_failed:
                raise ToolError(
                    "cleanup_failed",
                    "Cleanup incomplete: force-stop source app and stop the server on port 27083; check source Bluetooth.",
                )
            path.unlink()
            if preferences_changed:
                raise ToolError(
                    "preferences_changed",
                    "Donor encrypted preferences changed during capture; no session was exported. Investigate the source adapter before retrying.",
                )
