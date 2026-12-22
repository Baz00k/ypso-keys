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

`agent.js`, `data/` (the built-in source profiles and the shared error codes) and the
package metadata are bundled as package data; frida's native extension is included.
`agent.js` and the built-in profiles are read with `importlib.resources`. User-supplied
profiles stay external files.

## adb is not bundled

`adb` (Android platform-tools) is deliberately not shipped: redistributing it means
shipping Google's platform-specific binaries and their licence terms, and it updates
independently of this app. At runtime the app looks for `YPSO_KEYS_ADB`, then `adb` on
`PATH`, then the usual Android SDK/platform-tools folders (`adb.adb_candidates()`).
Users install Android SDK Platform-Tools (or Android Studio) or set `YPSO_KEYS_ADB`.
Likewise `frida-server` for the phone is downloaded at runtime with pinned checksums,
not bundled.

## Publishing a release

Releases are created from a GitHub Release, not by pushing a tag. Pushing a `v*` tag
on its own builds and publishes nothing.

1. Bump `version` in `pyproject.toml`, merge it, and wait for CI to pass.
2. On GitHub, open **Releases → Draft a new release**. Choose or create the tag there
   (for example `v0.3.0`, targeting the commit you want), write the release notes, and
   click **Publish release**. Saving a draft does not start a build.
3. Publishing triggers [`.github/workflows/package.yml`](../.github/workflows/package.yml).
   It checks that the tag matches the `pyproject.toml` version (`v0.3.0` or `0.3.0` for
   version `0.3.0`) and fails without uploading anything if it does not.
4. It builds desktop packages on `ubuntu-latest`, `macos-latest` and `windows-latest`
   with Python 3.13 (running the frozen worker smoke test), builds the ARM64 Android APK
   (`build-android`, signed with the release keystore secrets documented in
   [`android/README.md`](../android/README.md#release-signing)), and then the `publish`
   job attaches all archives, the APK, and a `SHA256SUMS.txt` to the release with
   `gh release upload --clobber`. Re-running the workflow replaces the assets.

Only the `publish` job gets `contents: write`; everything else runs with read-only
permissions.

Release assets (`<version>` is the release tag):

| OS | Asset | What the user does |
| --- | --- | --- |
| Android 10+ (ARM64) | `ypso-keys-<version>-android-arm64.apk` | Install on the rooted source phone and open **Ypso Keys** |
| Windows x64 | `ypso-keys-<version>-windows-x64.zip` | Extract, open the `ypso-keys` folder, run `ypso-keys.exe` |
| macOS (Apple silicon) | `ypso-keys-<version>-macos-arm64.dmg` | Open, drag `ypso-keys.app` to Applications, open it |
| Linux x64 | `ypso-keys-<version>-linux-x64.tar.gz` | `tar -xzf`, run `ypso-keys/ypso-keys` |

The Linux `.tar.gz` and the macOS `.dmg` keep executable bits and the `.app` bundle's
symlinks, which GitHub's artifact zips do not. The workflow checks each archive after
creating it: the Linux archive is extracted and its launcher must still be executable,
the disk image is verified, mounted read-only and the worker smoke test is run from it,
and the Windows zip must contain `ypso-keys/ypso-keys.exe`. The macOS build targets
the Apple silicon `macos-latest` runner; there is no Intel macOS build.

Users can check a download with `sha256sum -c SHA256SUMS.txt --ignore-missing`
(macOS: `shasum -a 256 -c SHA256SUMS.txt --ignore-missing`; Windows:
`Get-FileHash <file>` and compare).

## Test builds

Run the `package` workflow from the **Actions** tab (`workflow_dispatch`). It does the
same build, smoke test and packaging, labels the archives
`<pyproject version>-dev.<run number>-<short sha>`, and uploads them only as workflow
artifacts named `package-<platform>` (each wraps the archive in GitHub's own zip;
unzip it to get the `.tar.gz`/`.dmg`/`.zip`). Nothing is published to a release.

## Signing TODOs

Windows and macOS builds are unsigned for now. Marked TODO blocks in `package.yml`
name the secrets to use:

- Windows Authenticode: `WINDOWS_CERTIFICATE`, `WINDOWS_CERTIFICATE_PASSWORD`
  (optionally `WINDOWS_TIMESTAMP_URL`), signing `dist/ypso-keys/ypso-keys.exe`.
- macOS Developer ID + notarization: `MACOS_CERTIFICATE`,
  `MACOS_CERTIFICATE_PASSWORD`, `MACOS_KEYCHAIN_PASSWORD`, `APPLE_ID`,
  `APPLE_TEAM_ID`, `APPLE_APP_SPECIFIC_PASSWORD`.
