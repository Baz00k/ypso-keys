# ypso-keys

Copies a YpsoPump session key from the mylife App or CamAPS FX / HX on a rooted Android phone to AndroidAPS (AAPS). The session key is the secret an app shares with the pump to talk to it over Bluetooth.

Run it directly on the rooted phone with the **Android app** (no computer or USB cable needed), or from a computer over USB with the **desktop app** or **CLI**.

> **Research software, not a medical device.** The tool can't renew a key or tell whether the pump still accepts it. AAPS checks that during import.

Supports the **mylife App** (verified on 2.6.1.001 on Android 15, desktop and Android app) and **CamAPS FX / HX** (`--profile camaps` on desktop, source picker on Android; storage layout verified from APKs `1.4(189).101`–`1.4(193).201`, pending hardware verification). See [compatibility](docs/compatibility.md).

## Requirements

- **Source phone:** rooted, with at least device-level Play Integrity and the mylife App or CamAPS FX / HX signed in.
  - For the **Android app**: Android 10+ (API 29+), 64-bit ARM (`arm64-v8a`), main Android user. Allow root for **Ypso Keys** when asked. Works offline once installed; no computer or `adb` needed.
  - For the **desktop app / CLI**: a computer with `adb` ([Android platform-tools](https://developer.android.com/tools/releases/platform-tools); set `YPSO_KEYS_ADB` if not found automatically), USB debugging enabled and authorized on the phone(s), root allowed for **Shell**, and an internet connection on first run to download `frida-server`.
- **Target phone:** AAPS with the YpsoPump driver from [AndroidAPS-plus](https://github.com/Baz00k/AndroidAPS-plus). No root needed. It can be the same phone as the source.

## Install

Download the app from the [latest release](../../releases/latest):

| System | File | Run |
| --- | --- | --- |
| Android 10+ (ARM64, rooted) | `android-arm64.apk` | Install on the rooted source phone, open **Ypso Keys** |
| Windows 10/11 x64 | `windows-x64.zip` | Extract everything, run `ypso-keys.exe` |
| macOS, Apple silicon | `macos-arm64.dmg` | Drag to Applications, open |
| Linux x64 | `linux-x64.tar.gz` | Extract everything, run `ypso-keys/ypso-keys` |

The desktop builds aren't signed, so the first launch shows a warning. On Windows, click **More info → Run anyway**. On macOS, try to open the app once, then click **Open Anyway** in **System Settings → Privacy & Security**.

For the command line, clone this repository and run `uv tool install .` (Python 3.11+). To build the Android app from source, see [android/README.md](android/README.md).

## Usage

First, stop AAPS from connecting to the pump (force-stop it, or turn off Bluetooth if it runs on a separate phone). Then connect the pump in the mylife App or CamAPS FX / HX so that it obtains a key.

- **Android app:** open **Ypso Keys** on the rooted phone. The wizard checks the phone, detects installed source apps (mylife App or CamAPS FX / HX), guides you through pausing AAPS and connecting the pump, saves the `.session.json` file to `Download`, and lets you delete the file once AAPS has imported it.
- **Desktop app:** open `ypso-keys` on your computer and follow the wizard.
- **Command line:**

```sh
ypso-keys devices --details    # find the phones' serial numbers
ypso-keys doctor   --source SOURCE_SERIAL --target TARGET_SERIAL    # check both phones
ypso-keys transfer --source SOURCE_SERIAL --target TARGET_SERIAL
```

For **CamAPS FX / HX** on the command line, pass `--profile camaps` (auto-detects the installed variant) or a specific built-in profile ID such as `camaps-fx-mgdl-v1`, `camaps-fx-mmoll-v1`, or `camaps-fx-mmoll-ca-v1` (see [profiles](docs/profiles.md)):

```sh
ypso-keys doctor   --source SOURCE_SERIAL --target TARGET_SERIAL --profile camaps
ypso-keys transfer --source SOURCE_SERIAL --target TARGET_SERIAL --profile camaps
```

`transfer` installs `frida-server` if needed, saves the key to a session file on the computer and copies that file to the target phone's `Download` folder.

To import it in AAPS:

1. Open the YpsoPump screen and pair the pump, or choose **Import key** if it is already paired.
2. At the key step, tap **Open session file** and pick the file from `Download`.
3. Delete the phone's copy using the button in the Android or desktop app, or with the `remote_path` that `transfer` printed:

   ```sh
   ypso-keys remove-aaps-copy --target TARGET_SERIAL REMOTE_PATH
   ```

**The session file contains the key in plain text.** Keep it private. Until you delete it, any app with storage access on the target phone can read the copy in `Download`.

A key expires 28 days after it was created. Extracting it again doesn't extend that.

### Other commands

| Command | Purpose |
| --- | --- |
| `recover` | Clean up the source phone after an interrupted run, including its Bluetooth setting |
| `install-frida` | Install `frida-server` only; `--from-file` takes a downloaded `.xz` for offline use |
| `extract` | Save a session file without copying it to a phone; `--expect-pump MAC` rejects any other pump |
| `inspect` | Show a session file's pump, dates and key fingerprint, never the key |
| `push-aaps` | Copy a session file to the target phone |
| `export-aaps`, `import-aaps` | Write AAPS preferences for [old drivers](docs/compatibility.md#destination) |

Run `ypso-keys COMMAND --help` for options. Every command accepts `--json`. Session files are saved in a private per-user folder; set `YPSO_KEYS_STATE_DIR` to change it.

## Safety

- Extraction never contacts the pump or any vendor backend. Bluetooth on the source phone is turned off during extraction and restored afterwards.
- The source app is held paused while its data is read. The run fails if its encrypted preferences change, or if it doesn't find exactly one key and one pump.
- Credentials, the app's private keys and read/write counters are never exported.
- The desktop `frida-server` download and the Android app's bundled `frida-inject` helper are both verified against pinned SHA-256 checksums. The Android app requests no `INTERNET` or storage permissions and disables Android backup.

See the [security model](docs/security.md) for the remaining risks.

## Development

```sh
uv sync --locked --extra gui --group gui-dev
uv run --no-sync pytest -q
uv run --no-sync mypy src
uv run --no-sync ruff check src tests scripts packaging
uv run --no-sync ruff format --check src tests scripts packaging
(cd android && ./gradlew testDebugUnitTest lintDebug)
```

After changing the Frida script in `agent/`, run `npm ci && npm run build:agent` and commit the result; CI fails if it is out of date. After bumping Frida, run `python scripts/frida_digests.py VERSION` (for desktop `frida-server` in `src/ypso_keys/frida_server.py`) and `python scripts/frida_digests.py --inject VERSION` (for the Android app's `frida-inject` pin in `android/app/build.gradle.kts` and `FridaBinaryManager.kt`).

Docs: [Android app](android/README.md), [architecture](docs/architecture.md), [GUI](docs/ui.md), [packaging](docs/packaging.md), [profiles for other apps](docs/profiles.md), [sources](docs/sources.md).

## License

[Apache 2.0](LICENSE). See also the [third-party notices](THIRD_PARTY_NOTICES.md).
