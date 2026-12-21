# ypso-keys

A tool that copies the session key of a YpsoPump from the mylife App on a rooted Android phone and hands it to the YpsoPump driver in AndroidAPS (AAPS). The session key is the secret the app and the pump share to talk to each other over Bluetooth.

> Research software, not a medical device. Reading a key does not prove the pump still accepts it, and this tool cannot renew it. AAPS checks the key with the pump before it uses it.

Only the mylife App is supported (version 2.6.1.001 on Android 15 is the one verified). CamAPS is not supported.

## Download the desktop app

Ready-to-run builds are attached to each [GitHub Release](../../releases/latest). They include everything the app needs, so you do not install Python or anything else from this project.

| System | Download | Run |
| --- | --- | --- |
| Windows 10/11 (64-bit) | `ypso-keys-VERSION-windows-x64.zip` | Extract it, open the `ypso-keys` folder, double-click `ypso-keys.exe`. |
| macOS (Apple silicon) | `ypso-keys-VERSION-macos-arm64.dmg` | Open it, drag `ypso-keys` to Applications, open it from there. |
| Linux (64-bit) | `ypso-keys-VERSION-linux-x64.tar.gz` | `tar -xzf` it, then run `ypso-keys/ypso-keys`. |

Keep the extracted folder together; the program needs the files next to it. `SHA256SUMS.txt` on the release lists checksums if you want to verify the download.

Two things to know:

- You still need Android platform-tools (`adb`) on the computer. It is not bundled. Install [SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools) or Android Studio; the app looks on your `PATH` and in the usual SDK folders, or you can set `YPSO_KEYS_ADB` to the full path of `adb`.
- The Windows and macOS builds are not code-signed yet, so the first launch shows a warning. On Windows, SmartScreen: click **More info → Run anyway**. On macOS: try to open the app once, then go to **System Settings → Privacy & Security** and click **Open Anyway**.

The phone requirements below apply to the desktop app as well. The rest of this README covers the command-line tool.

## What you need

- A computer running Windows, macOS or Linux, with Android platform-tools (`adb`, the program that lets the computer control a phone over USB). The tool finds `adb` on your `PATH` or in the usual Android SDK folders; otherwise set `YPSO_KEYS_ADB` to its full path. The command-line tool also needs Python 3.11 or newer; the desktop app does not.
- A rooted Android phone, called the source, with the mylife App installed and signed in. Magisk, KernelSU, APatch, `adb root` builds and emulator `su` all work. With Magisk or KernelSU, allow root for **Shell** when the phone asks.
- A phone running AAPS with the YpsoPump driver, called the target. It needs neither root nor a debuggable build. It can be the same phone as the source.
- Internet access once, so the tool can download the matching `frida-server` (the helper it runs on the source phone). The download is checked against a pinned checksum.

USB debugging must be on for both phones, and each phone must have accepted the computer's "Allow USB debugging?" prompt.

## Install

```sh
uv tool install .
ypso-keys devices --details
```

## Quick start

`ypso-keys devices --details` lists connected phones with their serial numbers, model, and whether mylife or AAPS is installed. You always pick the serials yourself; the tool never guesses which phone is which.

```sh
ypso-keys doctor   --source SOURCE_SERIAL --target TARGET_SERIAL
ypso-keys transfer --source SOURCE_SERIAL --target TARGET_SERIAL
```

`doctor` changes nothing and lists the next steps if something is missing. `transfer` does the whole job:

1. installs the matching `frida-server` on the source phone if it is missing (the only step that uses the internet),
2. reads the key from the mylife App and saves a private session file on the computer,
3. copies that file to the `Download` folder of the AAPS phone.

Then, on the AAPS phone, open the YpsoPump screen, pair the pump (or choose **Import key** if it is already paired), and at the key step tap **Open session file** and pick the file from `Download`. AAPS checks the key with the pump before it uses it.

Afterwards delete the copy from the phone; `transfer` prints its `remote_path`:

```sh
ypso-keys remove-aaps-copy --target TARGET_SERIAL REMOTE_PATH
```

> These AAPS steps describe the driver in [`Baz00k/AndroidAPS-plus`](https://github.com/Baz00k/AndroidAPS-plus). The full guide will be updated when that driver is finished.

## Step by step

`transfer` runs these commands for you. Use them if you want to check each step.

```sh
ypso-keys install-frida --source SOURCE_SERIAL
ypso-keys extract --source SOURCE_SERIAL --expect-pump EC:2A:F0:AA:BB:CC
ypso-keys inspect PATH.session.json
ypso-keys push-aaps PATH.session.json --target TARGET_SERIAL
```

- `install-frida` puts `frida-server` in `/data/local/tmp/ypso-keys/` on the source phone. If the phone is offline-only, download `frida-server-VERSION-android-ARCH.xz` from the [Frida releases](https://github.com/frida/frida/releases) for the version printed by `doctor` and pass that `.xz` file as downloaded (still compressed) with `--from-file`; it is checked against the same pinned checksum. To use a `frida-server` you placed yourself, pass `--frida-server PATH` or set `YPSO_KEYS_FRIDA_SERVER`.
- `extract` saves a new session file that only you can read. By default it goes in the tool's private folder: `~/.local/state/ypso-keys` on Linux (or `$XDG_STATE_HOME/ypso-keys`), `~/Library/Application Support/ypso-keys` on macOS, `%LOCALAPPDATA%\ypso-keys\State` on Windows. Set `YPSO_KEYS_STATE_DIR` to use another folder. The tool never overwrites an existing file. `--expect-pump` is optional; with it, extraction fails if the app holds a different pump.
- `inspect` shows the pump, a key fingerprint, when the key was made and when it expires (28 days later), and `aaps_identity_ok`, which says whether the AAPS driver will accept the file's pump serial and address. It never shows the key.
- `push-aaps` copies the file to the AAPS phone's `Download` folder, checks the copy, and makes it visible to the phone's file picker. It refuses to overwrite an existing file and refuses files AAPS would reject.

Every command accepts `--json` for one machine-readable result. Screen and JSON output show only metadata and a key fingerprint. The session file holds the key in plain text, so keep it private.

If extraction is interrupted (for example, the cable is unplugged), clean up with:

```sh
ypso-keys recover --source SOURCE_SERIAL
```

The tool keeps a small private log of what it changed: the processes it started and the phone's original Bluetooth setting. `recover` uses that log and confirms a process is still the one it started before stopping it.

<details>
<summary>Legacy preferences XML (old drivers only)</summary>

Older or unrelated drivers may read AAPS preferences (`ypso_shared_key`, `ypso_pump_mac`, `ypso_reboot_counter`) instead of the session file. The current YpsoPump driver does not. These commands are kept for those builds and are not part of the normal route:

```sh
ypso-keys export-aaps PATH.session.json --status-only --output aaps.prefs.xml
ypso-keys import-aaps PATH.session.json \
  --target TARGET_SERIAL --status-only --backup aaps-before.xml
```

`--status-only` is required. It leaves out the read and write counters, but it does not switch off therapy features in the AAPS driver. `import-aaps` needs a debuggable AAPS build, because it uses Android's `run-as` feature. Override `--aaps-package` and `--aaps-preferences` if your build differs. It stops AAPS, keeps your other settings, removes old read and write counters, writes the new file, verifies the result, and leaves AAPS stopped.
</details>

## Safety

- Reading the key uses no internet, no mylife backend, no Bluetooth connection to the pump, and sends no pump commands. Only `install-frida` (and `transfer` when it installs) downloads `frida-server`, from Frida's GitHub releases, and checks it against a pinned SHA-256.
- Bluetooth on the source phone is confirmed off before the app resumes, and restored afterwards.
- The app is held paused while its stored settings are read, so it never starts normally.
- The app's encrypted preferences file is hashed before and after extraction. Any change makes the run fail.
- Exactly one key and one pump must be found, or the run fails.
- Login credentials, the app's private keys, and read and write counters are never exported.
- Secret files are private, never overwrite existing files, never follow symlinks, and have a size limit. `push-aaps` is the one deliberate exception: it puts the session file on the AAPS phone's shared `Download` storage because the driver's file picker reads from there. Delete that copy with `remove-aaps-copy` after importing it.
- Timeouts, clear error messages, cleanup logs, and locks that stop two runs on the same phone.
- The key's age is saved as `created_at`. A key lasts at most 28 days from that date. See [Session key lifetime](docs/compatibility.md#session-key-lifetime).

## Other apps

`--profile FILE` accepts a JSON description of another app that stores keys in AndroidX EncryptedSharedPreferences. See [`docs/profiles.md`](docs/profiles.md). The built-in profile is `mylife-maui-v1`. Tested versions are listed in [`docs/compatibility.md`](docs/compatibility.md).

## Development

```sh
uv sync --locked
npm ci
npm run build:agent
uv run pytest -q
uv run mypy src --platform linux && uv run mypy src --platform win32 && uv run mypy src --platform darwin
uv run ruff check src tests
uv run ruff format --check src tests
uv build
```

Node is only needed to rebuild the bundled Frida script. CI rebuilds it and fails if the result differs from the committed copy. Tests use fake keys and simulated devices; CI never touches real hardware. When you bump Frida, run `python scripts/frida_digests.py VERSION` and paste the result into `DIGESTS` in `src/ypso_keys/frida_server.py`; a test fails until you do.

Front ends call [`ypso_keys.api`](src/ypso_keys/api.py), not the CLI. See [docs/ui.md](docs/ui.md) for the planned graphical app. More detail: [architecture](docs/architecture.md), [compatibility](docs/compatibility.md), [security](docs/security.md), [sources](docs/sources.md).

## License

Apache License 2.0. See [`LICENSE`](LICENSE). Third-party notices are in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
