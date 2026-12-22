# Architecture

```text
front end (CLI or graphical app)
 └─ api: the operations a front end drives
     ├─ profile validation
     ├─ frida-server install (checksum-pinned download, cached, pushed to source)
     ├─ Android lifecycle capture ─ bounded Frida worker ─ source adapter
     ├─ canonical Session validation
     ├─ private session storage
     └─ destination adapter (AndroidAPS): session file to shared Downloads
        └─ legacy SharedPreferences writer for old drivers
```

`api.py` holds every operation as a plain function: it takes plain values, returns a
JSON-ready dict, raises `ToolError` with a stable `code`, and never prints, exits, reads
`sys.argv`, or prompts. The CLI (`cli.py`) only parses arguments and prints; the
graphical app calls the same `api` functions. Long operations take a `progress` callback
of short stage names. See [ui.md](ui.md).

`paths.py` resolves the per-user state and cache folders on Windows, macOS and Linux and
holds the device lock. `adb.py` finds `adb`, detects how a phone grants root (direct
`adb root`, `su -c` for Magisk/KernelSU, `su 0` for AOSP), and reads Bluetooth and
listening-port state in a way that holds across Android versions.

The only worker so far reads AndroidX EncryptedSharedPreferences. It starts the source app paused and installs its hooks (small pieces of code that watch the app) before the app resumes. It holds the app's main thread before `Application.attach`, so the app never starts normally, and it reads only the values the profile names. The query that finds which pump the key belongs to depends on the source app.

ADB handles starting and stopping the app and cleanup. Frida runs in a separate process on the computer, so every call to it has a hard time limit. A private journal lets cleanup finish even if the computer was interrupted.

The tool finds the app's data folders at runtime from the installed package. The source profile lists which files inside the app to use. The matching `frida-server` is downloaded against a pinned SHA-256, cached, and pushed to the source phone (`frida_server.py`); an advanced user may still supply a path instead. Sessions are saved in a private per-user folder by default.

A session holds the pump's Bluetooth address, the 32-byte shared key, the key date from the source app, the capture date, an optional reboot counter, and adapter details that do not identify a device. It never holds source-device identifiers, credentials, private keys, or read and write counters.

The destination is the schema-v1 session file itself. The AAPS YpsoPump driver parses that file in its own process, so the tool only has to place a validated copy where Android's document picker can see it. `push-aaps` writes it to the target phone's shared `Download` folder over ADB and verifies the copy. The older preferences XML writer remains for drivers that still read `ypso_ble_state`, and is not the current handoff.

## Android app and shared contract

The native Kotlin / Material 3 Android app in [`android/`](../android) performs the same single-phone workflow without a computer or ADB: it invokes a checksum-pinned `frida-inject` binary directly over `su` (preferring the global mount namespace so other apps' data folders are visible on Android 11+), runs the same `agent.js` via `rpc.exports.init` + `send()`, validates the canonical schema-v1 session, and writes it to `Downloads` via MediaStore.

Both apps read the same files, so neither keeps its own copy:

- `src/ypso_keys/agent.js`: built from `agent/read-preferences.js`, supporting both desktop `rpc.exports.read` and Android `rpc.exports.init` + `send()`.
- `src/ypso_keys/data/*-v1.json`: the built-in mylife and CamAPS FX / HX source profiles, loaded by `profiles.py` and bundled into the Android app's assets.
- `src/ypso_keys/data/error-codes.json`: every stable error code and which app uses it, plus the detail codes an extraction failure can carry.
- `shared/fixtures/sessions.json`: synthetic sessions and raw extraction results with the expected outcome of each. The `normalize` cases use the named built-in profile (defaulting to `mylife-maui-v1`); `expected_mac` and `expect_pump` are the pump address the caller asked for.

`tests/test_contract.py` and `android/.../ContractFixturesTest.kt` check both apps against these files in CI.

## Why Python

The tool is written in Python because Frida's maintained bindings are Python. A Rust version would still need Frida, plus an extra binding and packaging layer.
