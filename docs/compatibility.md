# Compatibility

## Verified source

| Adapter | Application | App version | Android | Frida | Status |
|---|---|---:|---:|---:|---|
| `mylife-maui-v1` | mylife App | 2.6.1.001 | 15 | 17.17.0 / 17.32.1 | Repeated captures worked on desktop (`frida-server`) and Android app (`frida-inject` 17.32.1, arm64, Magisk 31.1); encrypted preferences unchanged |
| `camaps-fx-*-v1` / `camaps-hx-*-v1` | CamAPS FX / HX | 1.4(189).101 – 1.4(193).201 | — | 17.32.1 | Storage layout verified from APKs; pending physical-device verification |

The desktop tool pins and installs Frida 17.32.1 (`frida-server` on the source phone must match, handled by `install-frida`). The Android app bundles a checksum-pinned `frida-inject` 17.32.1 (`arm64-v8a`) binary and requires Android 10+ (API 29+), 64-bit ARM, the main Android user, and root (`su` via Magisk, KernelSU, APatch, or LineageOS). The desktop device-side steps (root detection, `frida-server` install, the Bluetooth and listening-port checks, and the Frida spawn/attach/kill lifecycle) were also exercised on an Android 17 device; the mylife capture itself is verified on the row above.

Phone make and model do not matter. What matters is the app's storage layout and the Android and Frida versions.

The tool checks its prerequisites but cannot confirm that other app, Android, or Frida versions work. Treat any other version as untested.

## Destination

The YpsoPump driver in [`Baz00k/AndroidAPS-plus`](https://github.com/Baz00k/AndroidAPS-plus) imports the canonical schema-v1 `.session.json` produced by `extract` through its pairing wizard:

**YpsoPump screen → pair the pump (or Import key) → Open session file**

`push-aaps` copies the file to the phone's `Download` folder for that picker, which accepts `application/json`. This needs plain ADB only: the AAPS phone does not need root, `run-as`, or a debuggable build. The driver reads the file with [`YpsoKeyImport.kt`](https://github.com/Baz00k/AndroidAPS-plus/blob/main/pump/ypsopump/src/main/kotlin/app/aaps/pump/ypsopump/driver/YpsoKeyImport.kt), checks the pump identity against the paired pump, and installs the key only after the pump answers an encrypted status request.

What the AAPS+ driver reads from the file: `schema_version` (must be `1`), `pump.serial`, `pump.mac`, and `shared_key`. It ignores other fields rather than rejecting them, and it also accepts a bare 64-character hex key pasted into the same field. It requires the serial and address to belong together (serial `10xxxxxx`, address `EC:2A:F0` plus the serial minus 10,000,000 in hex); `inspect` reports this as `aaps_identity_ok`, and `push-aaps` refuses a file that fails it. The whole document `extract` writes (`schema_version`, `pump`, `shared_key`, `created_at`, `captured_at`, `reboot_counter`, `source`) is `Session.document()`. Do not hand-edit it.

> The exact AAPS+ wizard wording and screenshots will be confirmed once that driver is finished. The older `Baz00k/AndroidAPS` driver reads the same file through a separate document (`YpsoSessionDocument.kt`) but rejects unknown fields; the file this tool writes works with both.

`export-aaps` and `import-aaps` are legacy. They write the old preference keys `ypso_shared_key`, `ypso_pump_mac`, and optionally `ypso_reboot_counter`, which the current driver does not read. `import-aaps` also needs `run-as` access to a debuggable AAPS build. Use them only with a driver known to read those preferences.

## Session key lifetime

A session key lasts at most 28 days.

- `created_at` is the app's `sharedKeyDate`, the closest value available to when the key was generated.
- `captured_at` is when you extracted the key. Extracting or re-exporting does not renew the key.

The key expires at `created_at` plus 28 days. The pump does not report an expiry time, so the session file carries none; `inspect` and the other summaries compute `expires_at` for your convenience only.

## Not verified

- CamAPS FX / HX extraction on physical hardware (storage layout verified statically from APKs `1.4(189).101`–`1.4(193).201`)
- Other mylife versions or Android releases
- A fresh key exchange between the backend and the pump
- The file-import route on every AAPS build and YpsoPump driver version
- Legacy preferences import on every AAPS flavor and signing setup

A successful extraction only shows that the app's stored data was read and passed validation. Whether the pump accepts the key must be checked separately.
