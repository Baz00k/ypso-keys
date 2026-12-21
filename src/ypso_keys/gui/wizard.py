"""Main window and navigation for the graphical wizard."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import Slot
from PySide6.QtGui import QCloseEvent, QShowEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..progress import CancelToken
from .pages import (
    CheckPage,
    DonePage,
    PhonesPage,
    PreparePumpPage,
    TransferPage,
    WelcomePage,
    WizardPage,
)
from .tasks import TaskRunner, Work

ProgressHandler = Callable[[str, object, object], None]
SuccessHandler = Callable[[Any], None]
ErrorHandler = Callable[[str], None]
DoneHandler = Callable[[], None]


@dataclass
class _Callbacks:
    progress: ProgressHandler | None = None
    success: SuccessHandler | None = None
    error: ErrorHandler | None = None
    done: DoneHandler | None = None


class Wizard(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("YpsoPump key for AAPS")
        self.setMinimumSize(720, 560)

        self.source: str | None = None
        self.target: str | None = None
        self.source_profile: str | None = None
        self.result: dict[str, Any] | None = None

        self.runner = TaskRunner(self)
        self._busy = False
        self._closing = False
        self._entered = False
        self._cancel_token: CancelToken | None = None
        self._callbacks: _Callbacks | None = None

        central = QWidget(self)
        layout = QVBoxLayout(central)
        self.stack = QStackedWidget(central)
        layout.addWidget(self.stack, 1)

        self.welcome_page = WelcomePage(self)
        self.phones_page = PhonesPage(self)
        self.check_page = CheckPage(self)
        self.prepare_pump_page = PreparePumpPage(self)
        self.transfer_page = TransferPage(self)
        self.done_page = DonePage(self)
        for page in (
            self.welcome_page,
            self.phones_page,
            self.check_page,
            self.prepare_pump_page,
            self.transfer_page,
            self.done_page,
        ):
            self.stack.addWidget(page)

        nav = QHBoxLayout()
        self.back_button = QPushButton("Back", central)
        self.back_button.setObjectName("backButton")
        self.back_button.clicked.connect(self.go_back)
        self.next_button = QPushButton("Next", central)
        self.next_button.setObjectName("nextButton")
        self.next_button.clicked.connect(self.go_next)
        nav.addStretch(1)
        nav.addWidget(self.back_button)
        nav.addWidget(self.next_button)
        layout.addLayout(nav)
        self.setCentralWidget(central)

        self.runner.progress.connect(self._on_progress)
        self.runner.succeeded.connect(self._on_success)
        self.runner.failed.connect(self._on_failed)
        self.runner.finished.connect(self._on_finished)
        self._update_nav()

    @property
    def busy(self) -> bool:
        return self._busy

    @property
    def closing(self) -> bool:
        return self._closing

    def source_app_name(self) -> str:
        return "CamAPS FX" if self.source_profile == "camaps" else "mylife App"

    def current_page(self) -> WizardPage:
        page = self.stack.currentWidget()
        assert isinstance(page, WizardPage)
        return page

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._entered:
            self._entered = True
            self.current_page().on_enter()
            self._update_nav()

    def run_task(
        self,
        work: Work,
        *,
        token: CancelToken | None = None,
        progress: ProgressHandler | None = None,
        success: SuccessHandler | None = None,
        error: ErrorHandler | None = None,
        done: DoneHandler | None = None,
    ) -> bool:
        if self._busy or self.runner.running or self._closing:
            return False
        self._busy = True
        self._cancel_token = token
        self._callbacks = _Callbacks(
            progress=progress,
            success=success,
            error=error,
            done=done,
        )
        self._update_nav()
        if not self.runner.start(work):
            self._busy = False
            self._cancel_token = None
            self._callbacks = None
            self._update_nav()
            return False
        return True

    @Slot(str, object, object)
    def _on_progress(self, stage: str, done: object, total: object) -> None:
        if self._closing:
            self.current_page().show_finishing()
            return
        callbacks = self._callbacks
        if callbacks is not None and callbacks.progress is not None:
            callbacks.progress(stage, done, total)

    @Slot(object)
    def _on_success(self, result: object) -> None:
        if self._closing:
            return
        callbacks = self._callbacks
        if callbacks is not None and callbacks.success is not None:
            callbacks.success(result)

    @Slot(str)
    def _on_failed(self, code: str) -> None:
        if self._closing:
            return
        callbacks = self._callbacks
        if callbacks is not None and callbacks.error is not None:
            callbacks.error(code)

    @Slot()
    def _on_finished(self) -> None:
        self._busy = False
        self._cancel_token = None
        callbacks = self._callbacks
        self._callbacks = None
        if self._closing:
            self.close()
            return
        if callbacks is not None and callbacks.done is not None:
            callbacks.done()
        if not self._closing:
            self._update_nav()

    def go_to(self, index: int) -> None:
        if self._busy or self._closing:
            return
        if index < 0 or index >= self.stack.count():
            return
        self.stack.setCurrentIndex(index)
        self.current_page().on_enter()
        self._update_nav()

    def go_next(self) -> None:
        if self._busy or self._closing:
            return
        page = self.current_page()
        if not page.can_go_next():
            return
        if page is self.phones_page:
            source, target = self.phones_page.selection()
            if source is None or target is None:
                return
            self.source = source
            self.target = target
            self.source_profile = self.phones_page.selected_profile()
        index = self.stack.currentIndex()
        if index + 1 < self.stack.count():
            self.go_to(index + 1)

    def go_back(self) -> None:
        if self._busy or self._closing:
            return
        if not self.current_page().can_go_back():
            return
        index = self.stack.currentIndex()
        if index > 0:
            self.go_to(index - 1)

    def nav_changed(self) -> None:
        self._update_nav()

    def finish_transfer(self, result: dict[str, Any]) -> None:
        if self._busy or self._closing:
            return
        self.result = result
        self.go_to(self.stack.indexOf(self.done_page))

    def start_over(self) -> None:
        if self._busy or self._closing:
            return
        self.source = None
        self.target = None
        self.source_profile = None
        self.result = None
        self.phones_page.reset()
        self.check_page.reset()
        self.prepare_pump_page.reset()
        self.transfer_page.reset()
        self.done_page.reset()
        self.go_to(0)

    def _update_nav(self) -> None:
        page = self.stack.currentWidget()
        if not isinstance(page, WizardPage):
            return
        self.back_button.setVisible(page.back_visible())
        self.back_button.setEnabled(not self._busy and page.can_go_back())
        self.next_button.setVisible(page.next_visible())
        self.next_button.setText(page.next_label)
        self.next_button.setEnabled(not self._busy and page.can_go_next())

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.runner.running:
            event.ignore()
            if not self._closing:
                self._closing = True
                if self._cancel_token is not None:
                    self._cancel_token.cancel()
                self.current_page().show_finishing()
                self._update_nav()
            return
        event.accept()
