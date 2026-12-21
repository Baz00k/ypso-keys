"""Background task runner for the graphical wizard.

Every ``ypso_keys.api`` call runs in a worker thread through :class:`TaskRunner`.
Progress callbacks run on the worker thread and only emit a Qt signal; all widgets
are touched on the GUI thread after Qt queues those signals.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from ..errors import ToolError


class ProgressCallback(Protocol):
    """Progress callable handed to ``api`` functions.

    It accepts a stage name and, for downloads, byte counts (``total`` may be None).
    """

    def __call__(self, stage: str, done: int | None = None, total: int | None = None) -> None: ...


Work = Callable[[ProgressCallback], Any]


class _Signals(QObject):
    progress = Signal(str, object, object)
    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()


class _Job(QRunnable):
    def __init__(self, work: Work) -> None:
        super().__init__()
        # The GUI thread keeps a reference until _on_finished; let it, not the pool, delete us.
        self.setAutoDelete(False)
        self.signals = _Signals()
        self._work = work

    @Slot()
    def run(self) -> None:
        def report(stage: str, done: int | None = None, total: int | None = None) -> None:
            self.signals.progress.emit(stage, done, total)

        try:
            result = self._work(report)
        except ToolError as exc:
            # Only the stable code crosses the thread boundary; never str(exc).
            self.signals.failed.emit(exc.code)
        except Exception:
            self.signals.failed.emit("unexpected")
        else:
            self.signals.succeeded.emit(result)
        finally:
            self.signals.finished.emit()


class TaskRunner(QObject):
    """Runs at most one background call at a time and relays its outcome."""

    progress = Signal(str, object, object)
    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool.globalInstance()
        self._job: _Job | None = None

    @property
    def running(self) -> bool:
        return self._job is not None

    def start(self, work: Work) -> bool:
        if self._job is not None:
            return False
        job = _Job(work)
        job.signals.progress.connect(self.progress)
        job.signals.succeeded.connect(self.succeeded)
        job.signals.failed.connect(self.failed)
        job.signals.finished.connect(self._on_finished)
        self._job = job
        self._pool.start(job)
        return True

    @Slot()
    def _on_finished(self) -> None:
        self._job = None
        self.finished.emit()
