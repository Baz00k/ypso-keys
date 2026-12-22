import json
import os
import subprocess
import sys

from ypso_keys.storage import write_private


def cli(*args):
    return subprocess.run([sys.executable, "-m", "ypso_keys.cli", *args], capture_output=True)


def test_inspect_machine_contract_never_contains_secret(session, tmp_path):
    path = tmp_path / "session"
    write_private(path, session.document())
    result = cli("inspect", str(path), "--json")
    assert result.returncode == 0
    value = json.loads(result.stdout)
    assert value["ok"] is True
    assert value["key_fingerprint"] == session.fingerprint
    assert not result.stderr
    assert session.shared_key.hex().encode() not in result.stdout


def test_invalid_argument_is_not_echoed():
    result = cli("--json", "accidentally-pasted-SECRET")
    assert result.returncode == 2
    assert json.loads(result.stdout)["error"]["code"] == "usage"
    assert b"SECRET" not in result.stdout + result.stderr


def test_transfer_requires_explicit_source_and_target():
    for args in (("transfer", "--source", "s1"), ("transfer", "--target", "t1")):
        result = cli(*args, "--json")
        assert result.returncode == 2
        assert json.loads(result.stdout)["error"]["code"] == "usage"


def test_remove_copy_refuses_non_session_files():
    result = cli("remove-aaps-copy", "--target", "t1", "/sdcard/Download/photo.jpg", "--json")
    assert result.returncode == 1
    assert json.loads(result.stdout)["error"]["code"] == "invalid_remote_name"


def test_push_requires_explicit_target(session, tmp_path):
    path = tmp_path / "session"
    write_private(path, session.document())
    result = cli("push-aaps", str(path), "--json")
    assert result.returncode == 2
    assert json.loads(result.stdout)["error"]["code"] == "usage"


def test_export_is_explicit_private_and_counter_free(session, tmp_path):
    path, output = tmp_path / "session", tmp_path / "output"
    write_private(path, session.document())
    refused = cli("export-aaps", str(path), "--output", str(output), "--json")
    assert refused.returncode == 2
    assert not output.exists()
    result = cli("export-aaps", str(path), "--output", str(output), "--status-only", "--json")
    assert result.returncode == 0
    if sys.platform != "win32":  # Windows has no POSIX permission bits.
        assert os.stat(output).st_mode & 0o777 == 0o600
    assert b"write_counter" not in output.read_bytes()
    assert session.shared_key.hex().encode() not in result.stdout + result.stderr


def test_cli_accepts_camaps_profile_on_doctor_extract_and_transfer():
    from ypso_keys.cli import parser

    p = parser()
    for cmd in (
        ["doctor", "--source", "S1", "--profile", "camaps"],
        ["extract", "--source", "S1", "--profile", "camaps-fx-mgdl-v1"],
        ["transfer", "--source", "S1", "--target", "T1", "--profile", "camaps-fx-mmoll-v1"],
    ):
        args = p.parse_args(cmd)
        assert args.profile is not None
