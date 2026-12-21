from __future__ import annotations

import os
import stat
import sys
import tempfile
from pathlib import Path

from .errors import ToolError

MAX_SIZE = 1024 * 1024
NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
NONBLOCK = getattr(os, "O_NONBLOCK", 0)


def _private(info: os.stat_result) -> bool:
    if not stat.S_ISREG(info.st_mode):
        return False
    if sys.platform == "win32":
        # Windows has no owner/mode bits here; files live under the per-user profile.
        return True
    return info.st_uid == os.getuid() and not info.st_mode & 0o077


def read_private(path: Path) -> bytes:
    try:
        if path.is_symlink():
            raise ToolError(
                "file_permissions",
                "Secret input must be a regular file owned by you with mode 0600.",
            )
        fd = os.open(path, os.O_RDONLY | NOFOLLOW | NONBLOCK | getattr(os, "O_BINARY", 0))
        with os.fdopen(fd, "rb") as stream:
            if not _private(os.fstat(stream.fileno())):
                raise ToolError(
                    "file_permissions",
                    "Secret input must be a regular file owned by you with mode 0600.",
                )
            data = stream.read(MAX_SIZE + 1)
            if len(data) > MAX_SIZE:
                raise ToolError("file_too_large", "Secret input exceeds the 1 MiB limit.")
            return data
    except OSError:
        raise ToolError(
            "file_read", "Cannot read secret file; check path, ownership and permissions."
        ) from None


def _fsync_directory(directory: Path) -> None:
    if sys.platform == "win32":
        return  # Directories cannot be opened for fsync on Windows.
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_exclusive(path: Path, data: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | NOFOLLOW | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        path.unlink(missing_ok=True)
        raise


def write_private(path: Path, data: bytes) -> None:
    """Publish a complete 0600 file atomically, without overwriting even symlinks."""
    temporary: str | None = None
    try:
        fd, temporary = tempfile.mkstemp(prefix=".ypso-keys-", dir=path.parent)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            if os.link in os.supports_follow_symlinks:
                os.link(temporary, path, follow_symlinks=False)
            else:
                os.link(temporary, path)
        except FileExistsError:
            raise
        except OSError:
            # Filesystems without hard links (FAT, exFAT, some network shares):
            # exclusive create still refuses to overwrite or follow a symlink.
            _write_exclusive(path, data)
        _fsync_directory(path.parent)
    except FileExistsError:
        raise ToolError("output_exists", "Output already exists; choose a new filename.") from None
    except OSError:
        raise ToolError(
            "file_write", "Cannot publish secret output; check destination directory."
        ) from None
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass
