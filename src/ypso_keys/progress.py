"""Progress reports and cancellation shared by every long operation.

A front end passes ``progress``, a callable that receives a stage name and, for
downloads, ``done`` and ``total`` byte counts (``total`` is None when unknown). A
callback that takes only the stage name still works; it just misses byte counts.
Nothing a callback does, including raising, can stop a run or skip cleanup.

A front end passes ``cancel``, a ``CancelToken``, to stop a run from another thread.
Operations check it only between steps that are safe to stop at, never during
cleanup, so a cancelled run always leaves the phone the way it found it and then
raises ``ToolError("cancelled")``.
"""

from __future__ import annotations

import threading
from typing import Protocol

from .errors import ToolError


class Progress(Protocol):
    def __call__(self, stage: str, /) -> None: ...


class CancelToken:
    """Thread-safe flag a UI sets when the user presses Cancel."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        if self._event.is_set():
            raise ToolError("cancelled", "Stopped on request.")


class Reporter:
    """Wraps an optional callback and cancel token so callers need no None checks."""

    def __init__(self, progress: Progress | None = None, cancel: CancelToken | None = None) -> None:
        self.progress = progress
        self.cancel = cancel

    def stage(self, name: str) -> None:
        """Stop here if cancelled, else report the stage that is about to start."""
        self.check()
        self.note(name)

    def note(self, name: str) -> None:
        """Report without checking for cancellation (used during cleanup)."""
        if self.progress is not None:
            try:
                self.progress(name)
            except Exception:
                pass

    def transferred(self, name: str, done: int, total: int | None) -> None:
        if self.progress is not None:
            try:
                self.progress(name, done, total)  # type: ignore[call-arg]
            except Exception:
                pass

    def check(self) -> None:
        if self.cancel is not None:
            self.cancel.check()

    @property
    def cancelled(self) -> bool:
        return self.cancel is not None and self.cancel.cancelled
