# Packaging the desktop app

The GUI is packaged with PyInstaller as a windowed one-dir application. One-dir is
intentional: the GUI starts its own executable as a separate Frida worker for every
extraction, and a one-file build would unpack the whole bundle on each worker start.

The build is defined in [`packaging/ypso-keys.spec`](../packaging/ypso-keys.spec) with
entry point [`packaging/launch.py`](../packaging/launch.py); both are platform-neutral
and must be built on the target OS (PyInstaller does not cross-compile).

## Local build

From the repository root:

```sh
uv sync --locked --extra gui --group package
uv run --extra gui --group package python scripts/build_app.py
```

The equivalent direct command is:

```sh
uv run --extra gui --group package pyinstaller packaging/ypso-keys.spec --noconfirm
```

- **Linux**: output is `dist/ypso-keys/ypso-keys`. Install Qt's runtime dependencies
  first if missing (Debian/Ubuntu: `sudo apt-get install libegl1 libxkbcommon0 libgl1`;
  an X11 desktop also needs the usual xcb libraries).
- **Windows**: output is `dist\ypso-keys\ypso-keys.exe`; double-click it. The executable
  is built for the GUI subsystem (no console window).
- **macOS**: output is `dist/ypso-keys.app` (plus the one-dir `dist/ypso-keys/`
  folder). The `.app` bundle uses the placeholder identifier `io.github.ypso-keys`.
  No icon is configured and builds are unsigned.

Headless smoke test on Linux:

```sh
QT_QPA_PLATFORM=offscreen timeout 5 dist/ypso-keys/ypso-keys   # exits 124 on timeout
printf '{}' | dist/ypso-keys/ypso-keys --ypso-keys-worker
# {"ok": false, "code": "KeyError"} with exit status 1
```

Only `PySide6.QtCore`, `PySide6.QtGui` and `PySide6.QtWidgets` are bundled. If the GUI
starts importing another Qt module, update `NEEDED_QT_MODULES` and
`EXCLUDED_QT_MODULES` in the spec.

## Worker subprocess constraint

In a frozen app `capture.worker_command()` starts the app again with
`--ypso-keys-worker`. `ypso_keys.gui.app:main()` calls
`ypso_keys.worker.run_if_requested()` before importing Qt or creating a UI; that call
must stay first in the entry point. The worker reads one JSON request from stdin, does
the Frida work, prints exactly one JSON response line on stdout, and exits 0 on success
or 1 on failure. stdout is a protocol pipe, so nothing else may be written there.

Windowed PyInstaller executables on Windows can have `sys.stdin` and `sys.stdout` set
to `None` even when the parent passed pipes. In that case `worker.main()` falls back to
the raw inherited descriptors 0 and 1 (`os.fdopen(..., closefd=False)`) and uses the
same one-line JSON protocol.

`agent.js` (read with `importlib.resources`) and the package metadata are bundled as
package data; frida's native extension is included. The built-in source profile is
Python code, and user-supplied profiles stay external files.

## adb is not bundled

`adb` (Android platform-tools) is deliberately not shipped: redistributing it means
shipping Google's platform-specific binaries and their licence terms, and it updates
independently of this app. At runtime the app looks for `YPSO_KEYS_ADB`, then `adb` on
`PATH`, then the usual Android SDK/platform-tools folders (`adb.adb_candidates()`).
Users install Android SDK Platform-Tools (or Android Studio) or set `YPSO_KEYS_ADB`.
Likewise `frida-server` for the phone is downloaded at runtime with pinned checksums,
not bundled.

## CI builds

[`.github/workflows/package.yml`](../.github/workflows/package.yml) runs on manual
`workflow_dispatch` and on `v*` tags. It builds on `ubuntu-latest`, `macos-latest` and
`windows-latest` with Python 3.13, runs the frozen worker smoke test, and uploads
`dist/` as an artifact named `ypso-keys-<OS>` (GitHub zips the artifact). It does not
create GitHub releases. Note that GitHub's zip artifacts do not preserve executable
bits, so a downloaded Linux/macOS artifact may need `chmod +x` or repackaging before
double-clicking.

## Signing TODOs

Windows and macOS builds are unsigned for now. Marked TODO blocks in `package.yml`
name the secrets to use:

- Windows Authenticode: `WINDOWS_CERTIFICATE`, `WINDOWS_CERTIFICATE_PASSWORD`
  (optionally `WINDOWS_TIMESTAMP_URL`), signing `dist/ypso-keys/ypso-keys.exe`.
- macOS Developer ID + notarization: `MACOS_CERTIFICATE`,
  `MACOS_CERTIFICATE_PASSWORD`, `MACOS_KEYCHAIN_PASSWORD`, `APPLE_ID`,
  `APPLE_TEAM_ID`, `APPLE_APP_SPECIFIC_PASSWORD`.
