"""Entry point of the graphical app."""

from __future__ import annotations

import sys

from ..worker import run_if_requested


def main() -> None:
    # A packaged build starts its own executable as the isolated Frida worker; that
    # process must become the worker before Qt or anything else is loaded.
    run_if_requested()
    from PySide6.QtWidgets import QApplication, QLabel

    app = QApplication(sys.argv)
    label = QLabel("ypso-keys")
    label.show()
    sys.exit(app.exec())
