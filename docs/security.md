# Security model

The tool assumes you own and trust the rooted phone (and, for desktop use, the computer). Root access and instrumentation can read everything in the source app. The tool limits what it does itself but cannot make a compromised device safe.

## What the tool protects

- Keys are never printed, logged, included in exceptions, or passed on the command line. The default `.gitignore` patterns keep session files out of Git.
- Writing to the phone's `Download` folder (`push-aaps` on desktop, MediaStore `Downloads` on Android) is the deliberate exception to keeping keys off shared storage: the AAPS driver's file picker reads the session file from there. Any app with shared-storage access can read that copy, and AAPS does not delete it. Remove it after the import using the delete button in the Android or desktop app, or `remove-aaps-copy` on the CLI — each only deletes a `*.session.json` file it owns/targets.
- **Desktop network boundary:** `frida-server` is the only thing downloaded. It comes from Frida's GitHub releases over HTTPS and is checked against a SHA-256 pinned in the source for the Frida version this tool ships. A download that fails the checksum is discarded, not cached and not pushed. No key, pump identity, or device detail ever leaves your computer.
- **Android app offline boundary:** The Android app requests no `INTERNET` permission and no legacy storage permissions, disables Android cloud and device-transfer backups (`allowBackup="false"`), and bundles a SHA-256-pinned `frida-inject` `.xz` archive verified at both build time and runtime before unpacking to `/data/local/tmp/ypso-keys/`.
- **Crash recovery & process ownership:** Before mutating Bluetooth or app state, a private recovery journal records what cleanup needs (package name, helper path/PID, original Bluetooth state) with no key or pump data. On Android, cleanup verifies `/proc/<pid>/cmdline` before stopping only its own `frida-inject` PID (`SIGTERM` then `SIGKILL`) and resumes any stopped untraced `zygote`/`zygote64` process.
- Desktop session and backup files must be regular files readable only by you, kept in a per-user private folder (mode 0700 where the OS supports it).
- During extraction, Bluetooth on the source phone is off and the source app is held paused.
- The source app's encrypted preferences must stay unchanged (checked by SHA-256 before and after).
- Unclear or malformed state stops the run.
- The legacy preferences import leaves AAPS stopped and excludes read and write counters.

## Remaining risks

- An update to the source app or to Android can break the tool's assumptions.
- If the desktop tool is killed, the computer crashes, or the USB cable is pulled, cleanup waits until the phone reconnects (`recover`). If the Android app is force-killed or the phone reboots mid-extraction, reopen Ypso Keys and tap **Restore phone state**.
- The key stored in the app may not be the one the pump currently uses.
- Malware on the phone or computer, shell history, root manager command logs, backups, and filesystem compromise are outside what the tool can protect (keys are never placed in shell commands, so root logs never see key bytes).
- The link between the key and a pump is inferred from the app's local storage (the mylife database or the CamAPS `.pstore` filename hash). The tool does not verify it cryptographically. `--expect-pump` (or the Android app's **Expected pump Bluetooth address** field) only compares against the stored identity.

After an interruption, run `recover` (or **Restore phone state** in the Android app). Then confirm the session works: AAPS checks the key with the pump before it uses it.
