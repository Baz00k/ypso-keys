"""Operations a front end drives: the CLI today, a graphical app later.

Every function takes plain values, returns a JSON-serialisable dict, and raises
``ToolError`` with a stable ``code`` on failure. Nothing here prints, exits, reads
``sys.argv`` or prompts. Long operations accept ``progress``, a callable that receives
short stage names (see ``capture.STAGES`` and ``STAGES`` below) and, while downloading,
byte counts; ``progress.Progress`` documents the call. ``cancel`` takes a
``progress.CancelToken``; a cancelled run puts the phone back and raises
``ToolError("cancelled")``. ``messages`` turns codes, stages and next steps into text.
Return shapes are in ``results``.

Calls block, so a GUI should run them on a worker thread. Two calls on the same phone
never run at once: the second fails with ``device_busy``. The first root command on a
phone can show a root prompt (Magisk and similar) that the user must approve within a
few seconds; the ``waiting_for_root`` stage is reported just before it.

Secrets never appear in return values: sessions are summarised by fingerprint only.
"""

from __future__ import annotations

import os
import re
import shlex
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast

import frida

from . import frida_server as frida_install
from .aaps import (
    DEFAULT_PACKAGE,
    DOWNLOADS,
    aaps_version,
    import_ready,
    push_session,
    remove_pushed,
)
from .adb import Adb, devices
from .capture import capture
from .capture import recover as recover_source
from .errors import ToolError
from .model import Session, mac_address, normalize
from .paths import state_dir
from .profiles import CAMAPS_PROFILES, is_camaps_profile, profile
from .progress import CancelToken, Progress, Reporter
from .results import (
    Device,
    DeviceDetails,
    Extracted,
    FridaInstall,
    Pushed,
    Recovered,
    Removed,
    SessionSummary,
    SourceCheck,
    TargetCheck,
    Transferred,
)
from .storage import read_private, write_private

# Extra stages reported by api functions, around the capture and frida_server stages.
STAGES = ("waiting_for_root", "installing_frida", "saving_session", "copying_to_aaps")

AAPS_IMPORT_STEPS = (
    "In AAPS open the YpsoPump screen and pair the pump, or tap Import pump key.",
    "At the key step tap Open pump key file and pick the file from Downloads.",
    "AAPS checks the key with the pump before it uses it.",
)


def _root_method(adb: Adb, reporter: Reporter) -> str | None:
    """Detect root, telling the UI first when a root prompt may appear on the phone."""
    if adb.root_strategy is None:
        reporter.stage("waiting_for_root")
    return adb.detect_root()


def resolve_frida_server(explicit: str | None = None) -> str:
    """frida-server path on the source phone: argument, YPSO_KEYS_FRIDA_SERVER, or default.

    The default is the folder ``install_frida`` manages, so most users never pick one.
    """
    return explicit or os.environ.get("YPSO_KEYS_FRIDA_SERVER") or frida_install.default_path()


def default_output() -> Path:
    """New file name for an extracted session in the private state folder."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    return state_dir() / (stamp + ".session.json")


def list_devices(details: bool = False) -> list[Device]:
    """Connected phones. ``details`` adds what each one looks like (no root prompt).

    ``state`` other than ``device`` means the phone needs attention: ``unauthorized``
    means the USB debugging prompt on the phone has not been accepted yet.
    """
    found = [cast(Device, item) for item in devices()]
    if details:
        for item in found:
            if item.get("state") == "device":
                try:
                    item.update(describe_device(item["serial"]))  # type: ignore[typeddict-item]
                except ToolError:
                    pass
    return found


def describe_device(serial: str, package: str = DEFAULT_PACKAGE) -> DeviceDetails:
    """Facts a front end can use to suggest roles. It never chooses a device itself."""
    adb = Adb(serial)
    props: dict[str, str | None] = {}
    for name, prop in (
        ("model", "ro.product.model"),
        ("android", "ro.build.version.release"),
        ("sdk", "ro.build.version.sdk"),
        ("abi", "ro.product.cpu.abi"),
    ):
        value = adb.shell("getprop " + prop).decode(errors="replace").strip()
        props[name] = value if re.fullmatch(r"[A-Za-z0-9 _.,()+-]{1,80}", value) else None
    source_package = profile()["package"]
    camaps_found = [
        profile_id for profile_id, cfg in CAMAPS_PROFILES.items() if _installed(adb, cfg["package"])
    ]
    return {
        "model": props["model"],
        "android": props["android"],
        "sdk": props["sdk"],
        "abi": props["abi"],
        "mylife_installed": _installed(adb, source_package),
        "camaps_installed": bool(camaps_found),
        "camaps_profiles": camaps_found,
        "aaps_version": aaps_version(adb, package),
    }


def _installed(adb: Adb, package: str) -> bool:
    try:
        return adb.shell(f"pm path --user 0 {shlex.quote(package)}").startswith(b"package:")
    except ToolError:
        return False


def _is_camaps_auto(profile_path: Path | str | None) -> bool:
    if isinstance(profile_path, str):
        return profile_path == "camaps"
    if isinstance(profile_path, Path):
        return (
            len(profile_path.parts) == 1
            and profile_path.name == "camaps"
            and not profile_path.exists()
        )
    return False


def _resolve_profile(adb: Adb, profile_path: Path | str | None) -> dict[str, Any]:
    if _is_camaps_auto(profile_path):
        found = [
            profile_id
            for profile_id, cfg in CAMAPS_PROFILES.items()
            if _installed(adb, cfg["package"])
        ]
        if len(found) == 1:
            return profile(found[0])
        if len(found) > 1:
            raise ToolError(
                "ambiguous_profile",
                "Multiple CamAPS variants are installed ("
                + ", ".join(found)
                + "); pass an explicit --profile.",
            )
        return profile("camaps-fx-mgdl-v1")
    return profile(profile_path)


def check_source(
    serial: str,
    frida_server: str | None = None,
    profile_path: Path | str | None = None,
    progress: Progress | None = None,
) -> SourceCheck:
    """Read-only readiness checks for the rooted source phone, with next-step codes."""
    server = resolve_frida_server(frida_server)
    adb = Adb(serial)
    adb.ready()
    config = _resolve_profile(adb, profile_path)
    checks: dict[str, Any] = {"source": serial, "profile": config["id"]}
    checks["root_method"] = _root_method(adb, Reporter(progress))
    checks["root"] = checks["root_method"] is not None
    checks["frida_server"] = server
    checks["host_frida"] = frida.__version__
    status: dict[str, Any] = {"present": False, "version": None, "matches": False}
    if checks["root"]:
        try:
            status = frida_install.status(adb, server)
        except ToolError:
            pass
    checks["frida_present"] = bool(status["present"])
    checks["frida_version"] = status["version"]
    checks["frida_version_match"] = bool(status["matches"])
    checks["app_installed"] = _installed(adb, config["package"])
    try:
        checks["bluetooth_on"] = adb.bluetooth_on()
    except ToolError:
        checks["bluetooth_on"] = None
    checks["ready"] = all(checks[n] for n in ("root", "frida_version_match", "app_installed"))
    steps = []
    if not checks["root"]:
        steps.append("root")
    elif not checks["frida_version_match"]:
        steps.append("frida")
    if not checks["app_installed"]:
        steps.append("camaps" if is_camaps_profile(config) else "mylife")
    checks["next_steps"] = steps
    return cast(SourceCheck, checks)


def check_target(serial: str, package: str = DEFAULT_PACKAGE) -> TargetCheck:
    """Checks for the AAPS phone. Needs neither root nor a debuggable build."""
    adb = Adb(serial)
    adb.ready()
    version = aaps_version(adb, package)
    ready = import_ready(adb, package)
    steps = []
    if version is None:
        steps.append("aaps")
    elif not ready:
        steps.append("download_folder")
    return {
        "target": serial,
        "aaps_package": package,
        "aaps_version": version,
        "aaps_import_available": ready,
        "ready": ready,
        "next_steps": steps,
    }


def install_frida(
    serial: str,
    frida_server: str | None = None,
    local_file: Path | None = None,
    progress: Progress | None = None,
    cancel: CancelToken | None = None,
) -> FridaInstall:
    """Put the frida-server matching this tool on the source phone (downloads once)."""
    adb = Adb(serial)
    binary = None
    if local_file is not None:
        binary = frida_install.load_local(local_file, frida_install.arch(adb))
    _root_method(adb, Reporter(progress, cancel))
    result = frida_install.install(
        adb, resolve_frida_server(frida_server), binary, progress=progress, cancel=cancel
    )
    return cast(FridaInstall, result)


def extract(
    serial: str,
    *,
    expect_pump: str | None = None,
    pump_serial: str | None = None,
    output: Path | None = None,
    frida_server: str | None = None,
    profile_path: Path | str | None = None,
    progress: Progress | None = None,
    cancel: CancelToken | None = None,
    _adb: Adb | None = None,
) -> Extracted:
    """Read the stored session from the source phone into a new private file.

    ``_adb`` lets a caller that already prepared the phone (``transfer``) reuse its
    connection so root is not detected, and the root prompt not reported, a second time.
    """
    expected = mac_address(expect_pump) if expect_pump else None
    target = output or default_output()
    if target.exists() or target.is_symlink():
        raise ToolError("output_exists", "Output already exists; choose a new filename.")
    if not target.parent.is_dir():
        raise ToolError("output_directory", "Create the output parent directory before extracting.")
    server = resolve_frida_server(frida_server)
    reporter = Reporter(progress, cancel)
    adb = _adb if _adb is not None else Adb(serial)
    config = _resolve_profile(adb, profile_path)
    _root_method(adb, reporter)
    raw = capture(adb, config, server, progress, cancel, expected_mac=expected)
    session = normalize(raw, config, expected, pump_serial)
    # The phone is already back to normal; from here on the run is not cancelled.
    reporter.note("saving_session")
    write_private(target, session.document())
    summary: dict[str, Any] = session.summary()
    return cast(Extracted, {**summary, "output": str(target), "source_app_stopped": True})


def inspect(path: Path) -> SessionSummary:
    return cast(SessionSummary, Session.load(read_private(path)).summary())


def push(
    path: Path,
    target: str,
    remote_dir: str = DOWNLOADS,
    progress: Progress | None = None,
    cancel: CancelToken | None = None,
) -> Pushed:
    """Copy a session file to the AAPS phone's Downloads for the driver's file picker."""
    session = Session.load(read_private(path))
    if not session.aaps_identity_ok:
        raise ToolError(
            "aaps_identity_mismatch",
            "The pump serial and Bluetooth address in this session do not belong together, "
            "so AAPS would reject it. Nothing was copied.",
        )
    Reporter(progress, cancel).stage("copying_to_aaps")
    remote = push_session(Adb(target), session.document(), path.name, remote_dir)
    summary: dict[str, Any] = session.summary()
    return cast(
        Pushed,
        {
            **summary,
            "target": target,
            "remote_path": remote,
            "aaps_import": list(AAPS_IMPORT_STEPS),
            "remove_after_import": True,
        },
    )


def remove_copy(target: str, remote_path: str) -> Removed:
    """Delete the session copy from the AAPS phone once AAPS has imported it."""
    removed = remove_pushed(Adb(target), remote_path)
    return {"target": target, "remote_path": remote_path, "removed": removed}


def recover(serial: str) -> Recovered:
    """Finish the cleanup of an extraction that was interrupted (``recovery_required``)."""
    return cast(Recovered, recover_source(Adb(serial)))


def transfer(
    source: str,
    target: str,
    *,
    expect_pump: str | None = None,
    pump_serial: str | None = None,
    frida_server: str | None = None,
    profile_path: Path | str | None = None,
    install: bool = True,
    remote_dir: str = DOWNLOADS,
    progress: Progress | None = None,
    cancel: CancelToken | None = None,
) -> Transferred:
    """The whole job in one call: prepare the source, extract, copy to AAPS.

    With ``install`` and no matching frida-server, one is installed first; that is the
    only step that may use the internet. Source and target may be the same phone.
    Cancelling after the key was read still leaves a saved session file, but nothing is
    copied to the AAPS phone.
    """
    reporter = Reporter(progress, cancel)
    if not check_target(target)["ready"]:
        raise ToolError(
            "aaps_not_ready", "The AAPS phone is not ready; run doctor with --target for details."
        )
    frida_installed = False
    server = resolve_frida_server(frida_server)
    source_adb = Adb(source)
    source_adb.ready()
    if _root_method(source_adb, reporter) is None:
        source_adb.root("id -u")  # Raises the root_required explanation.
    if install and not frida_install.status(source_adb, server)["matches"]:
        reporter.stage("installing_frida")
        frida_install.install(source_adb, server, progress=progress, cancel=cancel)
        frida_installed = True
    extracted = extract(
        source,
        expect_pump=expect_pump,
        pump_serial=pump_serial,
        frida_server=server,
        profile_path=profile_path,
        progress=progress,
        cancel=cancel,
        _adb=source_adb,
    )
    pushed: dict[str, Any] = dict(
        push(Path(extracted["output"]), target, remote_dir, progress, cancel)
    )
    return cast(
        Transferred,
        {
            **pushed,
            "frida_installed": frida_installed,
            "output": extracted["output"],
            "source_serial": source,
        },
    )
