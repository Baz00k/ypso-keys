"""Shapes of the dicts ``api`` returns, so a front end can rely on exact keys.

They are plain dicts at run time (JSON-ready); the types exist for editors and mypy.
None of them ever holds a key: sessions are described by fingerprint only.
"""

from __future__ import annotations

from typing import TypedDict


class Device(TypedDict, total=False):
    serial: str  # always present
    state: str  # always present: "device", "unauthorized", "offline", ...
    model: str | None
    product: str
    device: str
    transport_id: str
    usb: str
    android: str | None
    sdk: str | None
    abi: str | None
    mylife_installed: bool
    camaps_installed: bool
    camaps_profiles: list[str]
    aaps_version: str | None


class DeviceDetails(TypedDict):
    model: str | None
    android: str | None
    sdk: str | None
    abi: str | None
    mylife_installed: bool
    camaps_installed: bool
    camaps_profiles: list[str]
    aaps_version: str | None


class SourceCheck(TypedDict):
    source: str
    profile: str
    root_method: str | None
    root: bool
    frida_server: str
    host_frida: str
    frida_present: bool
    frida_version: str | None
    frida_version_match: bool
    app_installed: bool
    bluetooth_on: bool | None
    ready: bool
    next_steps: list[str]  # codes; see messages.NEXT_STEPS


class TargetCheck(TypedDict):
    target: str
    aaps_package: str
    aaps_version: str | None
    aaps_import_available: bool
    ready: bool
    next_steps: list[str]  # codes; see messages.NEXT_STEPS


class FridaInstall(TypedDict, total=False):
    path: str  # always present
    installed: bool  # always present
    already_present: bool  # always present
    version: str | None  # always present
    arch: str  # only when installed


class Pump(TypedDict):
    mac: str
    serial: str | None


class SessionSummary(TypedDict):
    schema_version: int
    pump: Pump
    key_fingerprint: str
    created_at: str
    expires_at: str
    captured_at: str
    source: dict[str, str]
    aaps_identity_ok: bool


class Extracted(SessionSummary):
    output: str
    source_app_stopped: bool


class Pushed(SessionSummary):
    target: str
    remote_path: str
    aaps_import: list[str]
    remove_after_import: bool


class Transferred(Pushed):
    frida_installed: bool
    output: str
    source_serial: str


class Removed(TypedDict):
    target: str
    remote_path: str
    removed: bool


class Recovered(TypedDict, total=False):
    recovered: bool  # always present
    reason: str
    source_app_stopped: bool
    bluetooth_restored: bool
