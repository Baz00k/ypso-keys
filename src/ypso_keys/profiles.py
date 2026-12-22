from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .errors import ToolError

MYLIFE = {
    "id": "mylife-maui-v1",
    "package": "net.sinovo.mylife.app",
    "preferences": "net.sinovo.mylife.app.microsoft.maui.essentials.preferences",
    "preferences_path": "shared_prefs/net.sinovo.mylife.app.microsoft.maui.essentials.preferences.xml",
    "alias": "net.sinovo.mylife.app.microsoft.maui.essentials.preferences",
    "identity": "mylife-db-v1",
    "identity_config": {
        "database_path": "files/mylifeHealthData.db",
        "query": "SELECT d.SerialNumber, m.UUID FROM \"PATIENT.DEVICE\" d JOIN DEVICE_NAME_MAPPING m ON m.DeviceId=d.DeviceId WHERE d.Active=1 AND m.Name LIKE 'YpsoPump_%'",
    },
    "encoding": "hex",
    "fields": {
        "shared_key": "sharedKey",
        "created_at": "sharedKeyDate",
        "reboot_counter": "rebootCounter",
    },
}

CAMAPS_PREFERENCES = "*.pstore"
CAMAPS_PREFERENCES_PATH = "shared_prefs/*.pstore.xml"


def _camaps_profile(profile_id: str, package: str) -> dict[str, Any]:
    return {
        "id": profile_id,
        "package": package,
        "preferences": CAMAPS_PREFERENCES,
        "preferences_path": CAMAPS_PREFERENCES_PATH,
        "alias": "_androidx_security_master_key_",
        "identity": "camaps-pstore-v1",
        "identity_config": None,
        "encoding": "hex",
        "fields": {
            "shared_key": "sharedKey",
            "created_at": "sharedKeyDate",
            "reboot_counter": "rebootCounter",
        },
    }


CAMAPS_PROFILES: dict[str, dict[str, Any]] = {
    "camaps-fx-mgdl-v1": _camaps_profile("camaps-fx-mgdl-v1", "com.camdiab.fx_alert.mgdl"),
    "camaps-fx-mmoll-v1": _camaps_profile("camaps-fx-mmoll-v1", "com.camdiab.fx_alert.mmoll"),
    "camaps-fx-mmoll-ca-v1": _camaps_profile(
        "camaps-fx-mmoll-ca-v1", "com.camdiab.fx_alert.mmoll.ca"
    ),
    "camaps-hx-mgdl-v1": _camaps_profile("camaps-hx-mgdl-v1", "com.camdiab.fx_alert.hx.mgdl"),
    "camaps-hx-mmoll-v1": _camaps_profile("camaps-hx-mmoll-v1", "com.camdiab.fx_alert.hx.mmoll"),
}

BUILTIN_PROFILES: dict[str, dict[str, Any]] = {
    "mylife-maui-v1": MYLIFE,
    **CAMAPS_PROFILES,
}

PROFILE_ALIASES: dict[str, str] = {
    "mylife": "mylife-maui-v1",
    "camaps-mgdl": "camaps-fx-mgdl-v1",
    "camaps-mmoll": "camaps-fx-mmoll-v1",
    "camaps-mmoll-ca": "camaps-fx-mmoll-ca-v1",
    "camaps-hx-mgdl": "camaps-hx-mgdl-v1",
    "camaps-hx-mmoll": "camaps-hx-mmoll-v1",
}


def is_camaps_profile(config: dict[str, Any]) -> bool:
    return config.get("identity") == "camaps-pstore-v1"


def _copy(value: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(value))  # type: ignore[no-any-return]


def _lookup_builtin(name: str) -> dict[str, Any] | None:
    resolved = PROFILE_ALIASES.get(name, name)
    found = BUILTIN_PROFILES.get(resolved)
    return _copy(found) if found is not None else None


def profile(path: Path | str | None = None) -> dict[str, Any]:
    if path is None:
        return _copy(MYLIFE)
    if isinstance(path, str):
        built_in = _lookup_builtin(path)
        if built_in is not None:
            return built_in
        file_path = Path(path)
    else:
        if len(path.parts) == 1 and not path.exists():
            built_in = _lookup_builtin(path.name)
            if built_in is not None:
                return built_in
        file_path = path
    try:
        value = json.loads(file_path.read_text())
        if not isinstance(value, dict) or set(value) != set(MYLIFE):
            raise ValueError
        for key in ("id", "package", "alias"):
            if not isinstance(value[key], str) or not re.fullmatch(
                r"[A-Za-z0-9_.-]{1,200}", value[key]
            ):
                raise ValueError
        if not re.fullmatch(r"[a-zA-Z]\w*(?:\.[a-zA-Z]\w*)+", value["package"]):
            raise ValueError
        if value["identity"] not in ("mylife-db-v1", "camaps-pstore-v1", "explicit"):
            raise ValueError
        if value["identity"] == "camaps-pstore-v1":
            if (
                value["identity_config"] is not None
                or value["preferences"] != CAMAPS_PREFERENCES
                or value["preferences_path"] != CAMAPS_PREFERENCES_PATH
            ):
                raise ValueError
            paths: tuple[Any, ...] = ()
        else:
            if not isinstance(value["preferences"], str) or not re.fullmatch(
                r"[A-Za-z0-9_.-]{1,200}", value["preferences"]
            ):
                raise ValueError
            if value["identity"] == "mylife-db-v1":
                identity = value["identity_config"]
                if not isinstance(identity, dict) or set(identity) != {"database_path", "query"}:
                    raise ValueError
                built_in_identity = MYLIFE["identity_config"]
                if (
                    not isinstance(built_in_identity, dict)
                    or identity["query"] != built_in_identity["query"]
                ):
                    raise ValueError
                paths = (value["preferences_path"], identity["database_path"])
            else:
                if value["identity_config"] is not None:
                    raise ValueError
                paths = (value["preferences_path"],)
        for relative in paths:
            if (
                not isinstance(relative, str)
                or relative.startswith("/")
                or ".." in relative.split("/")
                or not re.fullmatch(r"[A-Za-z0-9_./-]{1,300}", relative)
            ):
                raise ValueError
        if value["encoding"] not in ("hex", "base64"):
            raise ValueError
        if set(value["fields"]) != set(MYLIFE["fields"]):
            raise ValueError
        for name in value["fields"].values():
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,200}", name):
                raise ValueError
        if len(set(value["fields"].values())) != 3:
            raise ValueError
        return value
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        raise ToolError(
            "invalid_profile", "Profile must match the documented encrypted-preferences schema."
        ) from None
