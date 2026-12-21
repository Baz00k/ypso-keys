#!/usr/bin/env python3
"""Build the windowed ypso-keys desktop app into dist/ with PyInstaller."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    spec = root / "packaging" / "ypso-keys.spec"
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", str(spec), "--noconfirm"],
        cwd=root,
        check=True,
    )


if __name__ == "__main__":
    main()
