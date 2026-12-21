import hashlib
import lzma
import re
import shlex
import urllib.error
from pathlib import Path

import frida
import pytest

from ypso_keys import frida_server
from ypso_keys.errors import ToolError

VERSION = "9.9.9"
ARCHIVE_NAME = "frida-server-{version}-android-{arch}.xz"
RELEASE_URL = "https://github.com/frida/frida/releases/download/{version}/{name}"


class FakeResponse:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.offset = 0

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            chunk = self.data[self.offset :]
        else:
            chunk = self.data[self.offset : self.offset + size]
        self.offset += len(chunk)
        return chunk

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def opener_for(data: bytes):
    calls: list[tuple[str, float | None]] = []

    def opener(url: str, timeout: float | None = None) -> FakeResponse:
        calls.append((url, timeout))
        return FakeResponse(data)

    return opener, calls


def fake_release(
    monkeypatch: pytest.MonkeyPatch,
    *,
    target_arch: str = "arm64",
    version: str = VERSION,
    payload: bytes = b"fake frida server binary",
) -> tuple[bytes, bytes, str]:
    archive = lzma.compress(payload)
    pin = hashlib.sha256(archive).hexdigest()
    monkeypatch.setattr(frida_server, "DIGESTS", {version: {target_arch: pin}})
    return archive, payload, pin


class FakeAdb:
    serial = "source123"

    def __init__(self, abi: str = "arm64-v8a", version: str = frida.__version__) -> None:
        self.abi = abi
        self.version = version
        self.present = False
        self.uid = b"0"
        self.files: dict[str, bytes] = {}
        self.pending: dict[str, bytes] = {}
        self.shells: list[str] = []
        self.roots: list[str] = []
        self.calls: list[tuple[str, ...]] = []
        self.call_timeouts: list[float] = []
        self.ready_called = False
        self.fail_push: ToolError | None = None
        self.fail_move: ToolError | None = None
        self.remote_digest: str | None = None

    def ready(self) -> None:
        self.ready_called = True

    def shell(self, command: str) -> bytes:
        self.shells.append(command)
        if command == "getprop ro.product.cpu.abi":
            return (self.abi + "\n").encode()
        raise AssertionError(command)

    def root(self, command: str) -> bytes:
        self.roots.append(command)
        if command == "id -u":
            return self.uid + b"\n"
        if command.endswith(" --version"):
            return (self.version + "\n").encode() if self.present else b""
        if command.startswith("if test -x "):
            return b"yes\n" if self.present else b""
        if command.startswith("mkdir -p "):
            if self.fail_move is not None:
                raise self.fail_move
            match = re.fullmatch(
                r"mkdir -p (\S+) && chmod 755 (\S+) && "
                r"mv -f (\S+) (\S+) && chmod 755 (\S+)",
                command,
            )
            assert match is not None, command
            directory, checked_directory, tmp, target, checked_target = match.groups()
            assert directory == checked_directory
            assert target == checked_target
            self.files[target] = self.pending.pop(tmp)
            self.present = True
            return b""
        if command.startswith("sha256sum "):
            target = shlex.split(command)[1]
            if self.remote_digest is not None:
                return f"{self.remote_digest}  {target}\n".encode()
            if target not in self.files:
                raise ToolError("command_failed", "missing file")
            digest = hashlib.sha256(self.files[target]).hexdigest()
            return f"{digest}  {target}\n".encode()
        if command.startswith("rm -f "):
            self.pending.pop(shlex.split(command)[2], None)
            return b""
        raise AssertionError(command)

    def call(self, *args: str, timeout: float = 15) -> bytes:
        self.calls.append(args)
        self.call_timeouts.append(timeout)
        if args and args[0] == "push":
            if self.fail_push is not None:
                raise self.fail_push
            assert len(args) == 3
            with open(args[1], "rb") as stream:
                self.pending[args[2]] = stream.read()
            return b""
        raise AssertionError(args)


@pytest.fixture(autouse=True)
def private_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("YPSO_KEYS_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))


def test_host_frida_version_has_pinned_digests():
    assert frida.__version__ in frida_server.DIGESTS
    pins = frida_server.DIGESTS[frida.__version__]
    assert set(pins) == {"arm", "arm64", "x86", "x86_64"}
    for value in pins.values():
        assert re.fullmatch(r"[0-9a-f]{64}", value)


def test_default_path_matches_version():
    assert frida_server.default_path() == (
        "/data/local/tmp/ypso-keys/frida-server-" + frida.__version__
    )
    assert frida_server.default_path("1.2.3") == "/data/local/tmp/ypso-keys/frida-server-1.2.3"


@pytest.mark.parametrize(
    ("abi", "expected"),
    [
        ("arm64-v8a", "arm64"),
        ("armeabi-v7a", "arm"),
        ("armeabi", "arm"),
        ("x86", "x86"),
        ("x86_64", "x86_64"),
    ],
)
def test_arch_maps_android_abi(abi: str, expected: str):
    adb = FakeAdb(abi=abi)
    assert frida_server.arch(adb) == expected
    assert adb.shells == ["getprop ro.product.cpu.abi"]


def test_arch_rejects_unsupported_abi_without_echoing_device_output():
    adb = FakeAdb(abi="mips-secret")
    with pytest.raises(ToolError) as error:
        frida_server.arch(adb)
    assert error.value.code == "unsupported_abi"
    assert "mips-secret" not in str(error.value)


def test_fetch_downloads_verifies_caches_and_reuses_cache(tmp_path: Path, monkeypatch):
    archive, payload, _ = fake_release(monkeypatch)
    opener, calls = opener_for(archive)
    assert frida_server.fetch("arm64", VERSION, urlopen=opener) == payload
    root = tmp_path / ARCHIVE_NAME.format(version=VERSION, arch="arm64")
    assert root.read_bytes() == archive
    expected_url = RELEASE_URL.format(
        version=VERSION, name=ARCHIVE_NAME.format(version=VERSION, arch="arm64")
    )
    assert calls == [(expected_url, 60)]

    def unexpected(*args: object, **kwargs: object) -> FakeResponse:
        raise AssertionError("network must not be used on a cache hit")

    assert frida_server.fetch("arm64", VERSION, urlopen=unexpected) == payload
    assert root.read_bytes() == archive


def test_fetch_replaces_stale_cache_file(tmp_path: Path, monkeypatch):
    archive, payload, _ = fake_release(monkeypatch)
    cache = tmp_path / ARCHIVE_NAME.format(version=VERSION, arch="arm64")
    cache.write_bytes(b"stale or corrupt")
    opener, _ = opener_for(archive)
    assert frida_server.fetch("arm64", VERSION, urlopen=opener) == payload
    assert cache.read_bytes() == archive


def test_corrupt_download_is_rejected_and_not_cached(tmp_path: Path, monkeypatch):
    fake_release(monkeypatch)
    opener, _ = opener_for(lzma.compress(b"tampered"))
    with pytest.raises(ToolError) as error:
        frida_server.fetch("arm64", VERSION, urlopen=opener)
    assert error.value.code == "frida_download_corrupt"
    assert list(tmp_path.iterdir()) == []


def test_unknown_digest_is_rejected():
    def unexpected(*args: object, **kwargs: object) -> FakeResponse:
        raise AssertionError("network must not be used")

    with pytest.raises(ToolError) as error:
        frida_server.fetch("riscv64", VERSION, urlopen=unexpected)
    assert error.value.code == "frida_digest_unknown"


@pytest.mark.parametrize(
    "failure",
    [
        urllib.error.URLError("offline"),
        TimeoutError("timed out"),
        OSError("connection reset"),
    ],
)
def test_network_errors_become_download_failed(failure: Exception, monkeypatch):
    fake_release(monkeypatch)

    def opener(url: str, timeout: float | None = None) -> FakeResponse:
        raise failure

    with pytest.raises(ToolError) as error:
        frida_server.fetch("arm64", VERSION, urlopen=opener)
    assert error.value.code == "frida_download_failed"
    assert "internet connection or pass a downloaded file" in str(error.value)
    assert "offline" not in str(error.value)


def test_load_local_xz_verifies_and_decompresses(tmp_path: Path, monkeypatch):
    archive, payload, _ = fake_release(monkeypatch)
    path = tmp_path / "frida-server.xz"
    path.write_bytes(archive)
    assert frida_server.load_local(path, "arm64", VERSION) == payload


def test_load_local_xz_mismatch_is_rejected(tmp_path: Path, monkeypatch):
    fake_release(monkeypatch)
    path = tmp_path / "frida-server.xz"
    path.write_bytes(lzma.compress(b"tampered"))
    with pytest.raises(ToolError) as error:
        frida_server.load_local(path, "arm64", VERSION)
    assert error.value.code == "frida_download_corrupt"


def test_load_local_refuses_unverifiable_plain_binary(tmp_path: Path, monkeypatch):
    fake_release(monkeypatch)
    path = tmp_path / "frida-server"
    path.write_bytes(b"\x7fELF fake server")
    with pytest.raises(ToolError) as error:
        frida_server.load_local(path, "arm64", VERSION)
    assert error.value.code == "frida_file_unverifiable"


def test_status_reports_presence_version_and_match():
    adb = FakeAdb()
    adb.present = True
    assert frida_server.status(adb, "/data/local/tmp/frida") == {
        "path": "/data/local/tmp/frida",
        "present": True,
        "version": frida.__version__,
        "matches": True,
    }


def test_status_handles_version_command_failure():
    class BrokenVersionAdb(FakeAdb):
        def root(self, command: str) -> bytes:
            if command.endswith(" --version"):
                self.roots.append(command)
                raise ToolError("command_failed", "unavailable")
            return super().root(command)

    adb = BrokenVersionAdb()
    adb.present = True
    assert frida_server.status(adb, "/data/local/tmp/frida") == {
        "path": "/data/local/tmp/frida",
        "present": True,
        "version": None,
        "matches": False,
    }


def test_install_downloads_pushes_moves_and_verifies(tmp_path: Path, monkeypatch):
    payload = b"fake frida server binary"
    archive = lzma.compress(payload)
    pin = hashlib.sha256(archive).hexdigest()
    monkeypatch.setattr(frida_server, "DIGESTS", {frida.__version__: {"arm64": pin}})
    cache = tmp_path / ARCHIVE_NAME.format(version=frida.__version__, arch="arm64")
    cache.write_bytes(archive)
    adb = FakeAdb()
    stages: list[str] = []
    result = frida_server.install(adb, progress=stages.append)
    expected_path = f"/data/local/tmp/ypso-keys/frida-server-{frida.__version__}"
    assert result == {
        "path": expected_path,
        "installed": True,
        "already_present": False,
        "version": frida.__version__,
        "arch": "arm64",
    }
    assert stages == ["checking", "downloading", "pushing", "verifying"]
    assert adb.ready_called
    assert len(adb.calls) == 1
    _, local, remote = adb.calls[0]
    assert re.fullmatch(r"/data/local/tmp/\.ypso-keys-frida-[0-9a-f]{8}", remote)
    assert adb.call_timeouts == [120]
    assert not Path(local).exists()
    command = (
        "mkdir -p /data/local/tmp/ypso-keys && chmod 755 /data/local/tmp/ypso-keys && "
        f"mv -f {remote} {expected_path} && chmod 755 {expected_path}"
    )
    assert command in adb.roots
    assert f"sha256sum {expected_path}" in adb.roots
    assert adb.files[expected_path] == payload


def test_install_skips_when_matching_version_already_present(monkeypatch):
    adb = FakeAdb()
    adb.present = True

    def unexpected(*args: object, **kwargs: object) -> bytes:
        raise AssertionError("must not download when already installed")

    monkeypatch.setattr(frida_server, "fetch", unexpected)
    result = frida_server.install(adb)
    assert result == {
        "path": f"/data/local/tmp/ypso-keys/frida-server-{frida.__version__}",
        "installed": False,
        "already_present": True,
        "version": frida.__version__,
    }
    assert adb.calls == []
    assert adb.shells == []


def test_install_version_mismatch_after_install():
    adb = FakeAdb(version="0.0.0")
    with pytest.raises(ToolError) as error:
        frida_server.install(adb, binary=b"fake frida server")
    assert error.value.code == "frida_version"
    assert "does not match host Frida" in str(error.value)


def test_install_verification_digest_mismatch():
    adb = FakeAdb()
    adb.remote_digest = "0" * 64
    with pytest.raises(ToolError) as error:
        frida_server.install(adb, binary=b"fake frida server")
    assert error.value.code == "frida_install_verification"


def test_install_requires_root():
    adb = FakeAdb()
    adb.uid = b"2000"
    with pytest.raises(ToolError) as error:
        frida_server.install(adb, binary=b"fake frida server")
    assert error.value.code == "root_required"
    assert adb.calls == []


@pytest.mark.parametrize(
    "path",
    [
        "frida-server",
        "/data/../frida-server",
        "/data/tmp/",
        "/data/frida;rm -rf",
        "/",
        "/data/frida server",
        "/data/$frida",
    ],
)
def test_install_rejects_invalid_paths(path: str):
    adb = FakeAdb()
    with pytest.raises(ToolError) as error:
        frida_server.install(adb, path=path, binary=b"fake frida server")
    assert error.value.code == "invalid_server"
    assert not adb.ready_called
    assert adb.calls == []
    assert adb.shells == []
    assert adb.roots == []


@pytest.mark.parametrize("failure", ["push", "move"])
def test_install_cleans_up_remote_temp_on_failure(failure: str):
    adb = FakeAdb()
    if failure == "push":
        adb.fail_push = ToolError("push_failed", "cannot push")
    else:
        adb.fail_move = ToolError("command_failed", "cannot move")
    with pytest.raises(ToolError) as error:
        frida_server.install(adb, binary=b"fake frida server")
    assert error.value.code == ("push_failed" if failure == "push" else "command_failed")
    push = [call for call in adb.calls if call[0] == "push"][0]
    remote = push[2]
    assert f"rm -f {remote}" in adb.roots
    assert remote not in adb.pending


def test_download_reports_bytes_and_can_be_cancelled(tmp_path: Path, monkeypatch):
    from ypso_keys.progress import CancelToken, Reporter

    monkeypatch.setenv("YPSO_KEYS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(frida_server, "CHUNK", 4)
    archive, payload, _ = fake_release(monkeypatch)

    class Sized(FakeResponse):
        headers = {"Content-Length": str(len(archive))}

    events: list[tuple] = []
    reporter = Reporter(lambda *event: events.append(event))
    result = frida_server.fetch(
        "arm64", VERSION, urlopen=lambda url, timeout=None: Sized(archive), reporter=reporter
    )
    assert result == payload
    assert events[0] == ("downloading", 0, len(archive))
    assert events[-1] == ("downloading", len(archive), len(archive))

    token = CancelToken()

    def cancelling(*event):
        if event[1] > 0:
            token.cancel()

    monkeypatch.setenv("YPSO_KEYS_CACHE_DIR", str(tmp_path / "other"))
    with pytest.raises(ToolError) as error:
        frida_server.fetch(
            "arm64",
            VERSION,
            urlopen=lambda url, timeout=None: Sized(archive),
            reporter=Reporter(cancelling, token),
        )
    assert error.value.code == "cancelled"
    assert not list((tmp_path / "other").glob("*.xz"))


def test_stage_only_callback_ignores_byte_counts(tmp_path: Path, monkeypatch):
    from ypso_keys.progress import Reporter

    monkeypatch.setenv("YPSO_KEYS_CACHE_DIR", str(tmp_path))
    archive, payload, _ = fake_release(monkeypatch)
    seen: list[str] = []
    opener, _ = opener_for(archive)
    assert (
        frida_server.fetch("arm64", VERSION, urlopen=opener, reporter=Reporter(seen.append))
        == payload
    )
    assert seen == []
