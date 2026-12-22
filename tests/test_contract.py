"""Checks for the data files shared with the Android app.

The JSON files under ``src/ypso_keys/data`` and ``shared/fixtures`` are read by both apps.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from ypso_keys import capture, messages
from ypso_keys.errors import ToolError
from ypso_keys.model import Session, aaps_identity_ok, iso, normalize
from ypso_keys.profiles import BUILTIN_PROFILES, MYLIFE, profile

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "src" / "ypso_keys" / "data"


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


ERROR_CODES = read_json(DATA / "error-codes.json")
FIXTURES = read_json(ROOT / "shared" / "fixtures" / "sessions.json")


def cases(group: str) -> Any:
    return pytest.mark.parametrize("case", FIXTURES[group], ids=lambda case: case["name"])


def check_session(session: Session, expected: dict[str, Any]) -> None:
    actual = {
        "pump_mac": session.pump_mac,
        "pump_serial": session.pump_serial,
        "key_fingerprint": session.fingerprint,
        "created_at": iso(session.created_at),
        "expires_at": iso(session.expires_at),
        "captured_at": iso(session.captured_at),
        "reboot_counter": session.reboot_counter,
        "aaps_identity_ok": session.aaps_identity_ok,
        "canonical_source": session.source,
    }
    assert {name: actual[name] for name in expected} == expected


def test_builtin_profile_matches_shared_json() -> None:
    path = DATA / "mylife-maui-v1.json"
    assert MYLIFE == read_json(path)
    assert profile() == MYLIFE
    assert profile(path) == MYLIFE
    json_profiles = {p.stem for p in DATA.glob("*-v1.json")}
    assert json_profiles == set(BUILTIN_PROFILES)
    for profile_id, builtin in BUILTIN_PROFILES.items():
        profile_path = DATA / f"{profile_id}.json"
        assert builtin == read_json(profile_path)
        assert profile(profile_id) == builtin
        assert profile(profile_path) == builtin


def test_builtin_profile_copies_are_independent() -> None:
    profile()["fields"]["shared_key"] = "changed"
    assert profile() == MYLIFE == read_json(DATA / "mylife-maui-v1.json")
    for profile_id in BUILTIN_PROFILES:
        loaded = profile(profile_id)
        loaded["fields"]["shared_key"] = "changed"
        assert profile(profile_id) == read_json(DATA / f"{profile_id}.json")


def test_error_codes_are_sorted_unique_and_scoped() -> None:
    assert set(ERROR_CODES) == {"schema_version", "codes", "extraction_detail_codes"}
    assert ERROR_CODES["schema_version"] == 1
    codes = [entry["code"] for entry in ERROR_CODES["codes"]]
    assert codes == sorted(set(codes))
    for entry in ERROR_CODES["codes"]:
        assert set(entry) == {"code", "scopes"}
        assert entry["scopes"] in (["desktop", "android"], ["desktop"], ["android"])


def test_desktop_error_codes_match_messages() -> None:
    desktop = {entry["code"] for entry in ERROR_CODES["codes"] if "desktop" in entry["scopes"]}
    assert desktop == set(messages.ERRORS)


def test_android_only_error_codes_are_unknown_to_desktop() -> None:
    android = {entry["code"] for entry in ERROR_CODES["codes"] if entry["scopes"] == ["android"]}
    assert android == {"downloads_delete_failed", "downloads_write_failed", "helper_binary_missing"}


def test_extraction_detail_codes_match_capture() -> None:
    details = ERROR_CODES["extraction_detail_codes"]
    assert len(details) == len(set(details))
    assert set(details) == capture.EXTRACTION_DETAIL_CODES


def test_fixture_schema_version() -> None:
    assert FIXTURES["schema_version"] == 1


@cases("valid_sessions")
def test_valid_session(case: dict[str, Any]) -> None:
    session = Session.load(json.dumps(case["document"]).encode())
    check_session(session, case["expected"])
    canonical = json.loads(session.document())
    assert canonical["source"] == case["expected"]["canonical_source"]
    assert Session.load(session.document()) == session


@cases("invalid_sessions")
def test_invalid_session(case: dict[str, Any]) -> None:
    with pytest.raises(ToolError) as error:
        Session.load(json.dumps(case["document"]).encode())
    assert error.value.code == case["expected_error"]


@cases("normalize_cases")
def test_normalize(case: dict[str, Any]) -> None:
    cfg = profile(case.get("profile"))
    check_session(normalize(case["raw"], cfg, case["expected_mac"]), case["expected"])


@cases("normalize_invalid_cases")
def test_normalize_invalid(case: dict[str, Any]) -> None:
    cfg = profile(case.get("profile"))
    with pytest.raises(ToolError) as error:
        normalize(case["raw"], cfg, case.get("expect_pump"))
    assert error.value.code == case["expected_error"]


@pytest.mark.parametrize("case", FIXTURES["aaps_identity_cases"])
def test_aaps_identity(case: dict[str, Any]) -> None:
    assert aaps_identity_ok(case["serial"], case["mac"]) is case["expected"]
