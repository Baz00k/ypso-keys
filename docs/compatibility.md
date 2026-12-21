# Compatibility

## Verified source

| Adapter | Application | App version | Android | Frida | Status |
|---|---|---:|---:|---:|---|
| `mylife-maui-v1` | mylife App | 2.6.1.001 | 15 | 17.17.0 | Repeated captures worked; encrypted preferences unchanged |

Phone make and model do not matter. What matters is the app's storage layout and the Android and Frida versions.

The tool checks its prerequisites but cannot confirm that other app, Android, or Frida versions work. Treat any other version as untested.

## Destination

The experimental YpsoPump driver in [`Baz00k/AndroidAPS`](https://github.com/Baz00k/AndroidAPS) imports the canonical schema-v1 `.session.json` produced by `extract` directly, through Android's document picker:

**YpsoPump Preferences → Pump connection setup → Import file from ypso-keys**

`push-aaps` copies the file to the phone's `Download` folder for that picker. This needs plain ADB only: the AAPS phone does not need root, `run-as`, or a debuggable build. The driver parses the file with [`YpsoSessionDocument.kt`](https://github.com/Baz00k/AndroidAPS/blob/main/pump/ypsopump/src/main/kotlin/app/aaps/pump/ypsopump/provisioning/YpsoSessionDocument.kt), checks the key and pump identity, and installs the session only after an accepted encrypted status from the pump. See the driver's [connection setup guide](https://github.com/Baz00k/AndroidAPS/blob/main/pump/ypsopump/docs/provisioning.md).

The schema fields are exactly those in `Session.document()`: `schema_version`, `pump` (`mac`, `serial`), `shared_key`, `created_at`, `captured_at`, `reboot_counter`, and `source`. Do not rewrite or re-order the file for AAPS; the driver rejects unknown fields and malformed values.

`export-aaps` and `import-aaps` are legacy. They write the old preference keys `ypso_shared_key`, `ypso_pump_mac`, and optionally `ypso_reboot_counter`, which the current driver does not read. `import-aaps` also needs `run-as` access to a debuggable AAPS build. Use them only with a driver known to read those preferences.

## Session key lifetime

A session key lasts at most 28 days.

- `created_at` is the app's `sharedKeyDate`, the closest value available to when the key was generated.
- `captured_at` is when you extracted the key. Extracting or re-exporting does not renew the key.

The key expires at `created_at` plus 28 days. The pump does not report an expiry time, so the tool exports none.

## Not verified

- CamAPS extraction
- Other mylife versions or Android releases
- A fresh key exchange between the backend and the pump
- The file-import route on every AAPS build and YpsoPump driver version
- Legacy preferences import on every AAPS flavor and signing setup

A successful extraction only shows that the app's stored data was read and passed validation. Whether the pump accepts the key must be checked separately.
