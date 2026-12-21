"""Install a checksum-pinned frida-server matching the host Frida on the source phone."""

from __future__ import annotations

import hashlib
import http.client
import io
import lzma
import os
import re
import secrets
import shlex
import stat
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

import frida

from .adb import Adb
from .errors import ToolError
from .paths import cache_dir, device_lock
from .progress import CancelToken, Progress, Reporter
from .storage import write_private

REMOTE_DIR = "/data/local/tmp/ypso-keys"
MAX_ARCHIVE = 100 * 1024 * 1024
MAX_BINARY = 200 * 1024 * 1024
TIMEOUT = 60
CHUNK = 256 * 1024
RELEASE_URL = "https://github.com/frida/frida/releases/download"

DIGESTS: dict[str, dict[str, str]] = {
    "17.32.1": {
        "arm": "76694e10a8b5213e0241fcaa0f196dccbb0b519b367bab60b3d17fae99b5f596",
        "arm64": "c417116ac5903bc8c0e5941abe43d5d88bf86f61837ee3c8c78b1c743c54c276",
        "x86": "156041b376a3ac4c124837a2b40c7519efe277596e57cb612346abaefb7d0b15",
        "x86_64": "8f3ae0a4218fb02122ff5a193597d65c301538010ecceaa30b6e2a342c6dd2bb",
    },
}

ABIS = {
    "arm64-v8a": "arm64",
    "armeabi-v7a": "arm",
    "armeabi": "arm",
    "x86": "x86",
    "x86_64": "x86_64",
}


def default_path(version: str = frida.__version__) -> str:
    return f"{REMOTE_DIR}/frida-server-{version}"


def arch(adb: Adb) -> str:
    abi = adb.shell("getprop ro.product.cpu.abi").decode("utf-8", errors="replace").strip()
    target = ABIS.get(abi)
    if target is None:
        raise ToolError("unsupported_abi", "Source phone CPU architecture is not supported.")
    return target


def _pin(target_arch: str, version: str) -> str:
    pin = DIGESTS.get(version, {}).get(target_arch)
    if pin is None:
        raise ToolError(
            "frida_digest_unknown",
            "No pinned checksum is available for this Frida version and phone architecture.",
        )
    return pin


def _read_cache(path: Path) -> bytes | None:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return None
    try:
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return None
            data = stream.read(MAX_ARCHIVE + 1)
    except OSError:
        return None
    if len(data) > MAX_ARCHIVE:
        return None
    return data


def _write_cache(path: Path, data: bytes) -> None:
    try:
        fd, name = tempfile.mkstemp(prefix=".frida-server-", dir=str(path.parent))
    except OSError:
        raise ToolError("file_write", "Cannot cache verified Frida server download.") from None
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise ToolError("file_write", "Cannot cache verified Frida server download.") from None


def _length(response: Any) -> int | None:
    headers = getattr(response, "headers", None)
    value = headers.get("Content-Length") if headers is not None else None
    if isinstance(value, str) and value.isdigit() and 0 < int(value) <= MAX_ARCHIVE:
        return int(value)
    return None


def _download(url: str, urlopen: Callable[..., Any], reporter: Reporter | None = None) -> bytes:
    reporter = reporter or Reporter()
    response: Any = None
    data = bytearray()
    try:
        response = urlopen(url, timeout=TIMEOUT)
        total = _length(response)
        reporter.transferred("downloading", 0, total)
        while len(data) <= MAX_ARCHIVE:
            reporter.check()
            chunk = response.read(CHUNK)
            if not chunk:
                break
            data += chunk
            reporter.transferred("downloading", len(data), total)
    except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException):
        raise ToolError(
            "frida_download_failed",
            "Could not download Frida server; check the internet connection or pass a downloaded file.",
        ) from None
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass
    if len(data) > MAX_ARCHIVE:
        raise ToolError(
            "frida_download_failed",
            "Frida server download exceeded the size limit; check the internet connection or pass a downloaded file.",
        )
    return bytes(data)


def _decompress(archive: bytes) -> bytes:
    try:
        with lzma.open(io.BytesIO(archive), "rb") as stream:
            binary = stream.read(MAX_BINARY + 1)
    except (lzma.LZMAError, EOFError, OSError):
        raise ToolError("frida_download_corrupt", "Frida server archive is corrupt.") from None
    if len(binary) > MAX_BINARY:
        raise ToolError("frida_download_corrupt", "Frida server archive exceeds the size limit.")
    return binary


def fetch(
    arch: str,
    version: str = frida.__version__,
    *,
    urlopen: Callable[..., Any] = urllib.request.urlopen,
    reporter: Reporter | None = None,
) -> bytes:
    pin = _pin(arch, version)
    cache = cache_dir() / f"frida-server-{version}-android-{arch}.xz"
    cached = _read_cache(cache)
    if cached is not None and hashlib.sha256(cached).hexdigest() == pin:
        return _decompress(cached)
    url = f"{RELEASE_URL}/{version}/frida-server-{version}-android-{arch}.xz"
    archive = _download(url, urlopen, reporter)
    if hashlib.sha256(archive).hexdigest() != pin:
        raise ToolError(
            "frida_download_corrupt", "Frida server download failed checksum verification."
        )
    _write_cache(cache, archive)
    return _decompress(archive)


def load_local(path: Path, arch: str, version: str = frida.__version__) -> bytes:
    """Offline install: the official ``.xz`` release asset, checked against the pin.

    Only the archive has a published checksum, so an unpacked binary is refused rather
    than installed unverified. Users with their own server pass ``--frida-server``.
    """
    pin = _pin(arch, version)
    if not path.name.endswith(".xz"):
        raise ToolError(
            "frida_file_unverifiable",
            "Pass the official frida-server .xz release file; an unpacked file cannot be "
            "checked against the pinned checksum.",
        )
    if path.is_symlink():
        raise ToolError("file_permissions", "Frida server file must be a regular file.")
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_ARCHIVE + 1)
    except OSError:
        raise ToolError("file_read", "Cannot read Frida server file.") from None
    if len(data) > MAX_ARCHIVE:
        raise ToolError("file_too_large", "Frida server file exceeds the size limit.")
    if hashlib.sha256(data).hexdigest() != pin:
        raise ToolError(
            "frida_download_corrupt",
            "Local Frida server archive failed checksum verification.",
        )
    return _decompress(data)


def status(adb: Adb, path: str) -> dict[str, Any]:
    quoted = shlex.quote(path)
    try:
        raw = adb.root(f"{quoted} --version")
        version: str | None = raw.decode("utf-8", errors="replace").strip() or None
    except ToolError:
        version = None
    present = adb.root(f"if test -x {quoted}; then echo yes; fi").strip() == b"yes"
    return {
        "path": path,
        "present": present,
        "version": version,
        "matches": version == frida.__version__,
    }


def _valid_path(path: str) -> bool:
    return (
        re.fullmatch(r"/[A-Za-z0-9_./-]+", path) is not None
        and not path.endswith("/")
        and all(part != ".." for part in path.split("/"))
    )


def install(
    adb: Adb,
    path: str | None = None,
    binary: bytes | None = None,
    *,
    progress: Progress | None = None,
    cancel: CancelToken | None = None,
) -> dict[str, Any]:
    """Install and verify frida-server. Cancellation stops before the phone is changed;
    once the copy starts it runs to the end so no half-installed file is left."""
    reporter = Reporter(progress, cancel)
    target = default_path() if path is None else path
    if not _valid_path(target):
        raise ToolError(
            "invalid_server", "Frida server must be an absolute Android executable path."
        )
    with device_lock(adb.serial):
        reporter.stage("checking")
        adb.ready()
        if adb.root("id -u").strip() != b"0":
            raise ToolError(
                "root_required", "Installing Frida server requires root on the source device."
            )
        current = status(adb, target)
        if current["present"] and current["matches"]:
            return {
                "path": target,
                "installed": False,
                "already_present": True,
                "version": current["version"],
            }
        target_arch = arch(adb)
        if binary is None:
            reporter.stage("downloading")
            binary = fetch(target_arch, reporter=reporter)
        if len(binary) > MAX_BINARY:
            raise ToolError("file_too_large", "Frida server binary exceeds the size limit.")
        tmp_remote = f"/data/local/tmp/.ypso-keys-frida-{secrets.token_hex(4)}"
        directory = target.rsplit("/", 1)[0] or "/"
        qtmp = shlex.quote(tmp_remote)
        qtarget = shlex.quote(target)
        qdir = shlex.quote(directory)
        reporter.stage("pushing")
        with tempfile.TemporaryDirectory(prefix="ypso-keys-frida-") as folder:
            local = Path(folder) / "frida-server"
            write_private(local, binary)
            try:
                adb.call("push", str(local), tmp_remote, timeout=120)
                adb.root(
                    f"mkdir -p {qdir} && chmod 755 {qdir} && "
                    f"mv -f {qtmp} {qtarget} && chmod 755 {qtarget}"
                )
            except BaseException:
                try:
                    adb.root(f"rm -f {qtmp}")
                except ToolError:
                    pass
                raise
        reporter.note("verifying")
        expected = hashlib.sha256(binary).hexdigest()
        try:
            output = adb.root(f"sha256sum {qtarget}")
        except ToolError:
            raise ToolError(
                "frida_install_verification",
                "Cannot verify the installed Frida server on the source phone.",
            ) from None
        parts = output.split()
        remote_digest = parts[0].decode("ascii", errors="replace") if parts else ""
        if remote_digest != expected:
            raise ToolError(
                "frida_install_verification",
                "Installed Frida server checksum does not match the downloaded file.",
            )
        final = status(adb, target)
        if not final["present"]:
            raise ToolError(
                "frida_install_verification",
                "Cannot verify the installed Frida server on the source phone.",
            )
        if not final["matches"]:
            raise ToolError(
                "frida_version",
                "Installed Frida server version does not match host Frida.",
            )
        return {
            "path": target,
            "installed": True,
            "already_present": False,
            "version": frida.__version__,
            "arch": target_arch,
        }
