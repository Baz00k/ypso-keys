# Android app development

For developers. To install and use the app, see the [main README](../README.md#get-the-app).

The Android app shares its version number, Frida agent and data files with the desktop app in this repository.

## Prerequisites

- JDK 21.
- Android SDK Platform 36. Set `ANDROID_HOME`, or put `sdk.dir=/path/to/sdk` in `android/local.properties` (not committed).
- To run the app: a rooted ARM64 phone with Android 10 or newer and CamAPS FX / HX or the mylife App installed and connected to your pump. The tested app and Android versions are in [compatibility.md](../docs/compatibility.md).

You do not need to install Gradle; the wrapper downloads the pinned version. Run the commands below from `android/`. On Windows, use `gradlew.bat`.

## Test and lint

```sh
./gradlew testDebugUnitTest lintDebug
```

The unit tests run on the computer and need no phone. CI runs the same command on every push and pull request.

## Build

```sh
./gradlew assembleDebug
./gradlew assembleRelease
```

| Build | APK in `app/build/outputs/apk/` |
| --- | --- |
| Debug | `debug/app-debug.apk` |
| Release, with a keystore | `release/app-release.apk` |
| Release, without a keystore | `release/app-release-unsigned.apk` |

Android will not install the unsigned APK. For local testing, use the debug build: `adb install -r app/build/outputs/apk/debug/app-debug.apk`.

The version name comes from `pyproject.toml`.

## Files shared with the desktop app

Do not copy these files into `android/`. Edit the originals, and both apps pick up the change.

| File | Used for |
| --- | --- |
| `src/ypso_keys/agent.js` | The Frida agent. It is generated: edit the source in `agent/`, then run `npm run build:agent` from the repository root. |
| `src/ypso_keys/data/*-v1.json` | The built-in mylife and CamAPS FX / HX source profiles. |
| `src/ypso_keys/data/error-codes.json` | Stable error codes and which app uses each one. |
| `shared/fixtures/sessions.json` | Synthetic test sessions with the expected result of each. Not included in the APK. |

The `syncSharedContractAssets` Gradle task copies the first three into the APK's assets on every build. The Kotlin tests and `tests/test_contract.py` read the same data files and fixtures, so a change that only one app handles fails CI. After changing a shared file, run both test suites:

```sh
./gradlew testDebugUnitTest
(cd .. && uv run pytest -q tests/test_contract.py)
```

## Release signing

Gradle signs the release APK when `YPSO_KEYSTORE_PATH` is set. The `package` workflow fills these variables from repository secrets:

| Gradle variable | GitHub Actions secret | Value |
| --- | --- | --- |
| `YPSO_KEYSTORE_PATH` | `ANDROID_KEYSTORE_BASE64` | Path to the keystore. The secret holds the file itself, base64-encoded. |
| `YPSO_KEYSTORE_PASSWORD` | `ANDROID_KEYSTORE_PASSWORD` | Keystore password. |
| `YPSO_KEY_ALIAS` | `ANDROID_KEY_ALIAS` | Alias of the signing key. |
| `YPSO_KEY_PASSWORD` | `ANDROID_KEY_PASSWORD` | Key password. For a PKCS12 keystore (the `keytool` default), the same as the keystore password. |

Create a keystore once, outside the repository:

```sh
keytool -genkeypair -v -keystore ~/ypso-keys-release.jks -alias ypso-keys \
  -keyalg RSA -keysize 4096 -validity 10000
```

Back it up along with its passwords. Android only accepts an update signed with the same key, so if you lose it, users must uninstall the app before they can install a new version.

To add the keystore to GitHub (`base64 -w0` is the Linux form; on macOS use `base64 -i FILE`):

```sh
base64 -w0 ~/ypso-keys-release.jks | gh secret set ANDROID_KEYSTORE_BASE64
gh secret set ANDROID_KEYSTORE_PASSWORD
gh secret set ANDROID_KEY_ALIAS
gh secret set ANDROID_KEY_PASSWORD
```

To sign locally, export the four `YPSO_*` variables with an absolute keystore path and run `./gradlew assembleRelease --no-configuration-cache`. The flag keeps Gradle from storing the passwords in its configuration cache.

What the workflow does:

- Publishing a GitHub Release requires the secrets. Without them the Android job fails and nothing is attached to the release, including the desktop archives.
- A manual run (`workflow_dispatch`) without the secrets shows a warning and uploads an APK whose name ends in `-unsigned.apk`.

## Security

- The app works offline. The manifest does not request the `INTERNET` permission.
- It requests no storage permission. Session files are written to the shared `Downloads` folder through MediaStore, where the AAPS file picker can find them. They hold the key in plain text, so delete the file after importing it.
- Before an extraction changes anything on the phone, a crash-recovery journal records what cleanup needs: the source app's package name, the helper's path and process ID, and whether Bluetooth was on. It holds no key or pump data.
- Android backup is off (`allowBackup="false"`).

Do not add a network or storage permission without updating this section and [security.md](../docs/security.md).
