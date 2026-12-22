# Desktop guide

For Windows, macOS and Linux.

Reads the key from a rooted phone over USB and copies the key file to the phone that runs AAPS. Both can be the same phone.

## What you need

- `adb` on the computer, from Google's [platform-tools](https://developer.android.com/tools/releases/platform-tools)
- a rooted phone with the mylife App or CamAPS FX / HX signed in, and root access allowed for **Shell**
- a phone with [AAPS+](https://github.com/Baz00k/AndroidAPS-plus) (no root needed)
- USB debugging turned on, and allowed for this computer, on each phone
- an internet connection the first time, to download a helper for the rooted phone

## Install

Download the file for your computer from the [latest release](../../../releases/latest):

| System | File | How to open it |
| --- | --- | --- |
| Windows 10/11 (x64) | `windows-x64.zip` | Extract everything, run `ypso-keys.exe` |
| macOS (Apple silicon) | `macos-arm64.dmg` | Drag to Applications, open |
| Linux (x64) | `linux-x64.tar.gz` | Extract everything, run `ypso-keys/ypso-keys` |

The app isn't signed, so the first launch shows a warning:

- **Windows:** click **More info → Run anyway**.
- **macOS:** try to open the app once, then click **Open Anyway** in **System Settings → Privacy & Security**.

## Copy the key

1. Connect the phones and open the app.
2. Follow the wizard. It checks the phones, tells you when to stop AAPS and connect your pump, then copies the key file to `Download` on the AAPS phone.
3. In AAPS, open the YpsoPump screen and pair the pump, or tap **Import pump key** if it is already paired. Tap **Open pump key file** and pick the file.
4. Once AAPS accepts the key, click **I've imported it — remove the copy from the phone**.

The app also keeps a copy on the computer and shows where on the last screen. **It contains your pump key in plain text**, so keep it private or delete it.

## If something goes wrong

- **`adb` isn't found:** set the `YPSO_KEYS_ADB` environment variable to the full path of the `adb` program.
- **A phone is missing from the list:** unlock it, allow USB debugging, then refresh the list.
- **A run was interrupted:** reconnect the phone and click **Repair source phone** when the app offers it.

See also [compatibility](compatibility.md) and the [security model](security.md).
