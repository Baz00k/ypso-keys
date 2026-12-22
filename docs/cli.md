# Command line

The [apps](../README.md#get-the-app) do the same job and are easier to use. The command line needs the same [phone setup and `adb`](desktop.md#what-you-need) as the desktop app.

## Install

With Python 3.11 or newer and [uv](https://docs.astral.sh/uv/), clone this repository and run:

```sh
uv tool install .
```

## Copy the key

1. Find the phones' serial numbers. Source is the rooted phone, target is the one with AAPS. They can be the same.

   ```sh
   ypso-keys devices --details
   ```

2. Check both phones:

   ```sh
   ypso-keys doctor --source SOURCE_SERIAL --target TARGET_SERIAL
   ```

3. Stop AAPS from connecting to the pump: force-stop it, or turn off Bluetooth if it runs on a separate phone. Then connect the pump in the mylife App or CamAPS so that it gets a key.

4. Copy the key. This installs `frida-server` on the source phone if needed, saves a session file on the computer and copies it to the target phone's `Download` folder.

   ```sh
   ypso-keys transfer --source SOURCE_SERIAL --target TARGET_SERIAL
   ```

5. In AAPS, open the YpsoPump screen and pair the pump, or tap **Import pump key** if it is already paired. Tap **Open pump key file** and pick the file.

6. Delete the phone's copy, using the `remote_path` that `transfer` printed:

   ```sh
   ypso-keys remove-aaps-copy --target TARGET_SERIAL REMOTE_PATH
   ```

**Session files contain the key in plain text.** The copy on the computer stays there until you delete it.

## CamAPS FX / HX

The default source is the mylife App. For CamAPS, add `--profile camaps` to `doctor`, `transfer` and `extract`:

```sh
ypso-keys transfer --source SOURCE_SERIAL --target TARGET_SERIAL --profile camaps
```

This detects the installed variant. To name one yourself, or to read another app, see [profiles](profiles.md).

## All commands

| Command | Purpose |
| --- | --- |
| `devices` | List connected phones |
| `doctor` | Check the phones without changing anything |
| `transfer` | Read the key and copy it to the target phone |
| `remove-aaps-copy` | Delete the copy from the target phone |
| `recover` | Clean up the source phone after an interrupted run, including its Bluetooth setting |
| `install-frida` | Install `frida-server` only; `--from-file` takes a downloaded `.xz` for offline use |
| `extract` | Save a session file without copying it to a phone; `--expect-pump MAC` rejects any other pump |
| `inspect` | Show a session file's pump, dates and key fingerprint, never the key |
| `push-aaps` | Copy a session file to the target phone |
| `export-aaps`, `import-aaps` | Write AAPS preferences for [old drivers](compatibility.md#destination) |

Run `ypso-keys COMMAND --help` for options. Every command accepts `--json`.

## Environment variables

| Variable | Purpose |
| --- | --- |
| `YPSO_KEYS_ADB` | Path to `adb`, if it isn't found automatically |
| `YPSO_KEYS_STATE_DIR` | Where session files are saved, instead of the private per-user folder |
