# ypso-keys

Copies your YpsoPump key from the mylife App or CamAPS FX / HX to AndroidAPS (AAPS), so AAPS can connect to the pump. You need a rooted Android phone.

> **Research software, not a medical device.**

## Get the app

Pick the platform that suits you. Every version does the same job with a step-by-step wizard.

| Platform | Download from the [latest release](../../releases/latest) | How it works |
| --- | --- | --- |
| Android 10+ (64-bit ARM) | `android-arm64.apk` | Runs on the rooted phone itself, no computer needed |
| Windows 10/11 (x64) | `windows-x64.zip` | Connects to your phones over USB |
| macOS (Apple silicon) | `macos-arm64.dmg` | Connects to your phones over USB |
| Linux (x64) | `linux-x64.tar.gz` | Connects to your phones over USB |

On a computer, you also need `adb` and USB debugging. The [desktop guide](docs/desktop.md) covers setup and the first-launch warning.

## Copy your key

You need the mylife App or CamAPS FX / HX signed in on the rooted phone, and [AAPS+](https://github.com/Baz00k/AndroidAPS-plus) on the same phone or another one.

1. Open the app and follow the wizard. It tells you when to pause AAPS and connect your pump, then saves a key file to the phone's `Download` folder.
2. In AAPS, open the YpsoPump screen and pair the pump, or tap **Import pump key** if it is already paired. Tap **Open pump key file** and pick the file.
3. Once AAPS accepts the key, use the button on the wizard's last screen to delete the file.

If AAPS is on a second phone, the desktop app copies the file there for you. With the Android app, you copy it yourself.

**Keep the key file private.** It contains your pump key in plain text, and other apps with storage access can read it until you delete it. The desktop app also keeps a copy on the computer and shows you where.

A key lasts 28 days from when the mylife App or CamAPS created it. Copying it again doesn't extend that. To get a new one, connect the pump in that app again, then repeat the steps.

## Will it work with my phone?

| Source app | Status |
| --- | --- |
| mylife App | Tested with version 2.6.1.001 on Android 15 |
| CamAPS FX / HX | Not yet tested on a real phone |

Other versions may work but are untested. See [compatibility](docs/compatibility.md) for details.

<details>
<summary><b>Something went wrong</b></summary>

- **The app says an earlier reading was interrupted, or Bluetooth stayed off:** in the Android app, tap **Restore phone state**. In the desktop app, reconnect the phone and click **Repair source phone** when it is offered.
- **Root access fails:** in Magisk, KernelSU or APatch, allow **Ypso Keys** (Android app) or **Shell** (desktop app), then check again.
- **The mylife App or CamAPS can't get a key:** check that the phone is online and passes at least device-level Play Integrity.
- **AAPS doesn't accept the key:** the pump may have a newer one. Pause AAPS, connect the pump in the mylife App or CamAPS again, and make a new file.

</details>

<details>
<summary><b>What it does to your phone</b></summary>

- It never contacts the pump or the makers of the source app. The Android app has no internet permission. The desktop app only goes online to download a helper for the rooted phone.
- It turns Bluetooth off and pauses the source app while it reads the key, then restores Bluetooth.
- It stops if the source app's stored data changes, or if it can't find exactly one key and one pump.
- It never exports your login details.

The [security model](docs/security.md) covers this in full, including the remaining risks.

</details>

## More

- [Desktop guide](docs/desktop.md)
- [Command line](docs/cli.md), the older way to run it
- [Contributing](CONTRIBUTING.md): building, testing and developer docs
- [License](LICENSE) (Apache 2.0) and [third-party notices](THIRD_PARTY_NOTICES.md)
