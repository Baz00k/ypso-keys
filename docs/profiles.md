# Source profile v1

A profile tells the tool where an app keeps its encrypted preferences and how to read them. Pass a built-in profile name or a JSON file path with `--profile` to `doctor`, `extract`, or `transfer`.

Built-in profiles:

- `mylife-maui-v1` (alias `mylife`, default): mylife App (`net.sinovo.mylife.app`)
- `camaps`: auto-detects the single installed CamAPS FX / HX variant on the source phone
- `camaps-fx-mgdl-v1` (alias `camaps-mgdl`): `com.camdiab.fx_alert.mgdl`
- `camaps-fx-mmoll-v1` (alias `camaps-mmoll`): `com.camdiab.fx_alert.mmoll`
- `camaps-fx-mmoll-ca-v1` (alias `camaps-mmoll-ca`): `com.camdiab.fx_alert.mmoll.ca`
- `camaps-hx-mgdl-v1`: `com.camdiab.fx_alert.hx.mgdl`
- `camaps-hx-mmoll-v1`: `com.camdiab.fx_alert.hx.mmoll`

A custom profile is a JSON file with exactly these fields:

```json
{
  "id": "example-encrypted-prefs-v1",
  "package": "org.example.app",
  "preferences": "encrypted_preferences",
  "preferences_path": "shared_prefs/encrypted_preferences.xml",
  "alias": "_androidx_security_master_key_",
  "identity": "explicit",
  "identity_config": null,
  "encoding": "base64",
  "fields": {
    "shared_key": "sharedKey",
    "created_at": "sharedKeyDate",
    "reboot_counter": "rebootCounter"
  }
}
```

This example shows the format only; fill in values verified for your target app and version.

- `identity`: how the tool learns which pump the key belongs to. `mylife-db-v1` reads the mylife database and converts the stored UUID to the pump's Bluetooth address. `camaps-pstore-v1` locates CamAPS FX's `shared_prefs/<SHA256(btAddress)>.pstore.xml` encrypted store (requiring `preferences: "*.pstore"`, `preferences_path: "shared_prefs/*.pstore.xml"`, and `identity_config: null`), reads bare keys (`sharedKey`, `sharedKeyDate`, `rebootCounter`) via a reflectively discovered `EncryptedSharedPreferences` factory (tolerating DexGuard/R8 method and inner scheme-enum renaming), and recovers the pump's serial and Bluetooth address from the filename hash (ignoring non-YpsoPump `.pstore.xml` files and requiring `--expect-pump` if multiple YpsoPump stores exist). `explicit` requires both `--expect-pump` and `--pump-serial` on the command line and records that.
- `preferences_path`: path to the encrypted file inside the app's data folder. It is only used to confirm the file did not change. It must be relative and cannot contain `..`.
- `identity_config`: `null` for explicit identity. The built-in mylife adapter keeps its database path and fixed read-only query here. A custom profile that uses `mylife-db-v1` must repeat the built-in query exactly. Any other SQL is rejected, and a different database schema needs a new, reviewed identity strategy in the code.
- `encoding`: `hex` or `base64`, nothing else. The tool does not guess the encoding or scan memory.
- `fields`: must contain exactly `shared_key`, `created_at`, and `reboot_counter`. Their values are the preference name endings to look for, and each must be different. The tool finds the one stored entry whose name ends with the `shared_key` name, then reads the other two fields with the same prefix. No match, or more than one, is an error.
- Key date: a 13-digit Unix timestamp in milliseconds. Other formats need a separately tested converter. The tool never guesses dates.
- Reboot counter: a decimal string, or `null` if absent. AAPS accepts 0 to 2147483647.
- The preferences file, both Tink keysets (the encryption keys AndroidX uses), and the master key alias must already exist. The tool never creates a master key or app key storage.

Profiles hold only paths inside the app. They contain no executable paths and no absolute paths specific to one phone, because the tool finds the app's data folder from the installed package.

## Adding a new source

Write a separate, bounded worker behind `capture()` that returns the raw fields `normalize()` expects. Keep Android-specific code out of `model.py`, secret storage in `storage.py`, and the AAPS handoff in `aaps.py`.

Add tests that inject failures, and test on real hardware, before calling an adapter supported. When you upgrade the host, server, or bridge versions, pin them and rerun the unchanged-storage check.
