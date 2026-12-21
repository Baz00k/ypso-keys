# Planned graphical app

The goal is that an average user copies a key with a few clicks, never touching a terminal. This is not built yet. This note records the plan so the code stays ready for it.

## What is already in place

- All operations live in [`src/ypso_keys/api.py`](../src/ypso_keys/api.py), not in the CLI. A front end imports `ypso_keys.api` and calls plain functions that return JSON-ready dicts and raise `ToolError` with a stable `code`. Nothing in `api` prints, exits, reads `sys.argv`, or prompts.
- Long operations take a `progress` callback that receives short stage names (`capture.STAGES`, `frida_server` stages, `api.STAGES`). A UI maps them to a progress bar or status line. A callback that raises cannot break a run or skip cleanup.
- `api.list_devices(details=True)` and `api.describe_device` give enough to show a device picker: serial, model, Android version, and whether mylife or AAPS is installed. The tool still never chooses a device for the user.
- `frida-server` is installed and version-matched automatically (`api.install_frida`), with a pinned-checksum download, so the UI needs no "frida path" field for the common case. An advanced screen can still set one.
- `api.resolve_frida_server` shows the default/override order, so an advanced settings screen can pre-fill the field.

## Screens the UI will need

1. **Devices** — a refreshable list from `list_devices(details=True)`. The user assigns two roles, source and target (which may be the same device). Show what USB debugging / root prompts to approve.
2. **Check** — run `check_source` and `check_target` on a worker thread; render `ready` and the `next_steps` list. Offer an **Install frida-server** button wired to `install_frida` when `frida_version_match` is false.
3. **Transfer** — one button calling `api.transfer`, with a progress bar driven by the stage callback. On success show the import steps (`result["aaps_import"]`) and a **Remove copy from phone** button wired to `api.remove_copy(target, result["remote_path"])`.
4. **Advanced** (optional) — explicit `frida_server` path, `--expect-pump`, custom profile, custom state/Download folders.

## Rules a front end must keep

- Call `api` functions on a background thread; they block on USB and the network.
- Never display or log the key. Show only what `summary()` returns (fingerprint, pump, dates, `aaps_identity_ok`). The session file on disk holds the key in plain text; treat its path as sensitive.
- Map `ToolError.code` to friendly text, but never show raw output from external commands (the library already keeps it out).
- Two operations on one phone cannot run at once; a second returns `device_busy`. Disable the button while one runs.
- Only `install_frida`/`transfer` touch the internet. Make that explicit in the UI.

## Toolkit

Not decided. A desktop toolkit that ships Python (for example a small Qt or web-view app) fits, because `frida` is a Python dependency. Whatever is chosen, it depends only on `ypso_keys.api`; keep logic out of the UI layer. For a packaged (frozen) build, the app's entry point must call `ypso_keys.worker.run_if_requested()` before anything else, so the isolated Frida worker subprocess can start (see `capture.worker_command`).
