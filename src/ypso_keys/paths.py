"""Per-user folders and device locks, on Linux, macOS and Windows."""

from __future__ import annotations

import hashlib
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .errors import ToolError


def _base(kind: str) -> Path:
    """Platform folder for "state" (sessions, journals, locks) or "cache" (downloads)."""
    home = Path.home()
    xdg = os.environ.get("XDG_CACHE_HOME" if kind == "cache" else "XDG_STATE_HOME")
    if xdg:  # Honoured on every platform when set explicitly.
        return Path(xdg) / "ypso-keys"
    if sys.platform == "win32":
        root = os.environ.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
        return Path(root) / "ypso-keys" / ("Cache" if kind == "cache" else "State")
    if sys.platform == "darwin":
        if kind == "cache":
            return home / "Library" / "Caches" / "ypso-keys"
        return home / "Library" / "Application Support" / "ypso-keys"
    if kind == "cache":
        return home / ".cache" / "ypso-keys"
    return home / ".local" / "state" / "ypso-keys"


def _private_dir(path: Path) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise ToolError("state_permissions", "Application folder must be a real directory.")
    if sys.platform != "win32":  # Windows relies on the per-user profile ACL.
        info = path.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ToolError(
                "state_permissions", "Application folder must be owned by you with mode 0700."
            )
    return path


def state_dir() -> Path:
    """Private folder for sessions, recovery journals and locks.

    ``YPSO_KEYS_STATE_DIR`` overrides it.
    """
    configured = os.environ.get("YPSO_KEYS_STATE_DIR")
    return _private_dir(Path(configured).expanduser() if configured else _base("state"))


def cache_dir() -> Path:
    """Private folder for verified downloads. ``YPSO_KEYS_CACHE_DIR`` overrides it."""
    configured = os.environ.get("YPSO_KEYS_CACHE_DIR")
    return _private_dir(Path(configured).expanduser() if configured else _base("cache"))


def _lock(fd: int) -> None:
    if sys.platform == "win32":  # pragma: no cover - exercised on Windows CI
        import msvcrt

        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            raise BlockingIOError from None
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def device_lock(serial: str) -> Iterator[None]:
    """Exclusive, non-blocking lock so two runs never drive the same phone."""
    name = hashlib.sha256(serial.encode()).hexdigest()[:24]
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(state_dir() / (name + ".lock"), flags, 0o600)
    try:
        try:
            _lock(fd)
        except BlockingIOError:
            raise ToolError("device_busy", "Another ypso-keys operation owns this phone.") from None
        yield
    finally:
        os.close(fd)
