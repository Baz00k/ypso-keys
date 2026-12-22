import base64
import json

import pytest

from ypso_keys.errors import ToolError
from ypso_keys.model import Session, key_bytes, normalize
from ypso_keys.profiles import profile


def source():
    return {
        "shared_key": bytes(range(32)).hex(),
        "created_at": "1767225600000",
        "reboot_counter": "16",
        "pump_uuid": "00000000-0000-0000-0000-aabbccddeeff",
        "pump_serial": "12345678",
        "app_version": "2.6.1.001",
    }


def test_live_contract_normalizes_identity_date_and_counter():
    value = normalize(source(), profile(), "aa:bb:cc:dd:ee:ff")
    assert value.pump_mac == "AA:BB:CC:DD:EE:FF"
    assert value.created_at.year == 2026
    assert value.reboot_counter == 16
    assert value.shared_key == bytes(range(32))


def test_wrong_expected_pump_is_rejected():
    with pytest.raises(ToolError, match="does not match"):
        normalize(source(), profile(), "11:22:33:44:55:66")


@pytest.mark.parametrize(
    "value",
    [None, "", "00" * 32, "ab" * 31, "ab" * 33, "zz" * 32, "ab " * 32, [1] * 32, "ab" * 32 + "\n"],
)
def test_invalid_keys_are_rejected_without_echo(value):
    with pytest.raises(ToolError) as error:
        key_bytes(value)
    assert "zzzz" not in str(error.value)


def test_base64_requires_explicit_encoding():
    value = base64.b64encode(bytes(range(32))).decode()
    assert key_bytes(value, "base64") == bytes(range(32))
    with pytest.raises(ToolError):
        key_bytes(value)


@pytest.mark.parametrize(
    "field,value",
    [
        ("created_at", None),
        ("created_at", "9999999999999"),
        ("created_at", "2026-01-01"),
        ("reboot_counter", "-1"),
        ("reboot_counter", "2147483648"),
        ("reboot_counter", True),
        ("pump_uuid", "garbage"),
        ("pump_serial", "<xml>"),
        ("app_version", "bad\nlog"),
    ],
)
def test_malformed_source_metadata_fails_closed(field, value):
    raw = source()
    raw[field] = value
    with pytest.raises(ToolError):
        normalize(raw, profile())


def test_round_trip_and_redaction(session):
    loaded = Session.load(session.document())
    assert loaded == session
    for text in (repr(session), json.dumps(session.summary())):
        assert session.shared_key.hex() not in text
        assert "write_counter" not in text
    assert set(session.summary()) == {
        "schema_version",
        "pump",
        "key_fingerprint",
        "created_at",
        "expires_at",
        "captured_at",
        "source",
        "aaps_identity_ok",
    }
    assert session.summary()["expires_at"] == "2026-01-29T00:00:00Z"
    assert session.aaps_identity_ok


@pytest.mark.parametrize(
    "serial, mac, expected",
    [
        # These vectors come from AndroidAPS-plus YpsoKeyImportTest/YpsoIdentity and must
        # stay in lockstep with the driver, or push-aaps would accept files it rejects.
        ("10123456", "EC:2A:F0:01:E2:40", True),
        ("10123456", "ec:2a:f0:01:e2:40", True),
        ("10000001", "EC:2A:F0:00:00:01", True),
        ("10000000", "EC:2A:F0:00:00:00", True),
        ("10123456", "EC:2A:F0:01:E2:41", False),
        ("20123456", "EC:2A:F0:01:E2:40", False),
        ("12345678", "AA:BB:CC:DD:EE:FF", False),
        ("1017598", "EC:2A:F0:02:AF:6F", False),
    ],
)
def test_aaps_identity_rule_matches_driver(serial, mac, expected):
    from ypso_keys.model import aaps_identity_ok

    assert aaps_identity_ok(serial, mac) is expected


@pytest.mark.parametrize(
    "mutation",
    [
        lambda v: v.update(schema_version=2),
        lambda v: v.update(schema_version=True),
        lambda v: v.update(write_counter=123),
        lambda v: v.update(reboot_counter=True),
        lambda v: v.update(created_at="2026-01-01T00:00:00"),
        lambda v: v.update(captured_at="2025-01-01T00:00:00Z"),
        lambda v: v["pump"].update(mac="AA:BBCC:DD:EE:FF"),
        lambda v: v["source"].update(private_key="should not be allowed"),
    ],
)
def test_session_schema_rejects_unsafe_documents(session, mutation):
    value = json.loads(session.document())
    mutation(value)
    with pytest.raises(ToolError):
        Session.load(json.dumps(value).encode())


def test_explicit_profile_needs_both_identity_fields():
    config = profile()
    config["identity"] = "explicit"
    with pytest.raises(ToolError, match="requires"):
        normalize(source(), config)


def test_explicit_profile_has_no_app_specific_identity_storage(tmp_path):
    config = profile()
    config["identity"] = "explicit"
    config["identity_config"] = None
    config["preferences"] = "prefs"
    config["preferences_path"] = "shared_prefs/prefs.xml"
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(config))
    assert profile(path)["identity_config"] is None


@pytest.mark.parametrize("relative", ["/absolute/prefs.xml", "../prefs.xml", "files/../prefs.xml"])
def test_profile_rejects_unsafe_relative_paths(tmp_path, relative):
    config = profile()
    config["preferences_path"] = relative
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(config))
    with pytest.raises(ToolError):
        profile(path)


@pytest.mark.parametrize(
    ("spec", "expected_id", "expected_pkg"),
    [
        ("mylife", "mylife-maui-v1", "net.sinovo.mylife.app"),
        ("camaps-fx-mgdl-v1", "camaps-fx-mgdl-v1", "com.camdiab.fx_alert.mgdl"),
        ("camaps-mgdl", "camaps-fx-mgdl-v1", "com.camdiab.fx_alert.mgdl"),
        ("camaps-fx-mmoll-v1", "camaps-fx-mmoll-v1", "com.camdiab.fx_alert.mmoll"),
        ("camaps-mmoll", "camaps-fx-mmoll-v1", "com.camdiab.fx_alert.mmoll"),
        ("camaps-fx-mmoll-ca-v1", "camaps-fx-mmoll-ca-v1", "com.camdiab.fx_alert.mmoll.ca"),
        ("camaps-mmoll-ca", "camaps-fx-mmoll-ca-v1", "com.camdiab.fx_alert.mmoll.ca"),
        ("camaps-hx-mgdl-v1", "camaps-hx-mgdl-v1", "com.camdiab.fx_alert.hx.mgdl"),
        ("camaps-hx-mmoll-v1", "camaps-hx-mmoll-v1", "com.camdiab.fx_alert.hx.mmoll"),
    ],
)
def test_builtin_profiles_and_aliases(spec, expected_id, expected_pkg):
    cfg = profile(spec)
    assert cfg["id"] == expected_id
    assert cfg["package"] == expected_pkg


def test_camaps_custom_profile_validation(tmp_path):
    cfg = profile("camaps-fx-mgdl-v1")
    cfg["id"] = "camaps-custom-v1"
    path = tmp_path / "camaps.json"
    path.write_text(json.dumps(cfg))
    assert profile(path)["identity"] == "camaps-pstore-v1"

    bad = dict(cfg, preferences_path="shared_prefs/arbitrary*.xml")
    path.write_text(json.dumps(bad))
    with pytest.raises(ToolError) as err:
        profile(path)
    assert err.value.code == "invalid_profile"


def test_camaps_pstore_identity_and_normalize():
    from ypso_keys.model import pstore_hash_for_mac, resolve_camaps_pstore_identity

    # Serial 10000042 -> offset 42 (0x00002A) -> EC:2A:F0:00:00:2A
    mac = "EC:2A:F0:00:00:2A"
    pstore_hash = pstore_hash_for_mac(mac)
    assert len(pstore_hash) == 64
    assert resolve_camaps_pstore_identity(pstore_hash) == (mac, "10000042")
    assert resolve_camaps_pstore_identity(pstore_hash.lower(), expected_mac=mac) == (
        mac,
        "10000042",
    )

    with pytest.raises(ToolError) as err:
        resolve_camaps_pstore_identity(pstore_hash, expected_mac="EC:2A:F0:00:00:2B")
    assert err.value.code == "pump_mismatch"

    cfg = profile("camaps-fx-mgdl-v1")
    raw = {
        "shared_key": "22" * 32,
        "created_at": "1771000000000",
        "reboot_counter": "7",
        "pstore_hash": pstore_hash,
        "app_version": "1.4(193).111",
    }
    session = normalize(raw, cfg)
    assert session.pump_mac == mac
    assert session.pump_serial == "10000042"
    assert session.aaps_identity_ok is True
    assert session.reboot_counter == 7
    assert session.source == {
        "profile": "camaps-fx-mgdl-v1",
        "package": "com.camdiab.fx_alert.mgdl",
        "app_version": "1.4(193).111",
        "identity": "camaps-pstore-v1",
    }


def test_camaps_pstore_unresolvable_hash_fails_invalid_source():
    cfg = profile("camaps-fx-mgdl-v1")
    raw = {
        "shared_key": "22" * 32,
        "created_at": "1771000000000",
        "reboot_counter": None,
        "pstore_hash": "00" * 32,
        "app_version": "1.4(193).111",
    }
    with pytest.raises(ToolError) as err:
        normalize(raw, cfg)
    assert err.value.code == "invalid_source"


def test_camaps_pstore_identities_resolves_multiple_in_one_pass():
    from ypso_keys.model import pstore_hash_for_mac, resolve_camaps_pstore_identities

    h1 = pstore_hash_for_mac("EC:2A:F0:00:00:05")
    h2 = pstore_hash_for_mac("EC:2A:F0:00:00:0A")
    resolved = resolve_camaps_pstore_identities([h1.lower(), h2, "not-a-hash"])
    assert resolved == {
        h1: ("EC:2A:F0:00:00:05", "10000005"),
        h2: ("EC:2A:F0:00:00:0A", "10000010"),
    }
