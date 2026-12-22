# Desktop app internals

For developers. To use the app, see the [desktop app guide](desktop.md).

The desktop app is a PySide6 (Qt Widgets) wizard in [`src/ypso_keys/gui/`](../src/ypso_keys/gui). It does the same job as `ypso-keys transfer`, without a terminal.

Run it from a checkout:

```sh
uv sync --locked --extra gui
uv run --extra gui ypso-keys-gui
```

PySide6 is an optional extra, so the CLI doesn't depend on it. See [packaging](packaging.md) for release builds.

## Screens

| Page | What it does |
| --- | --- |
| Welcome | Lists the requirements and checks that `adb` works |
| Phones | Lists connected phones (showing whether mylife, CamAPS FX, or AAPS is installed). The user picks the source, source app (`mylife App` or `CamAPS FX`), and target, which may be the same phone; the app never chooses a phone. |
| Check | Runs `check_source` and `check_target`, shows the next steps and offers to install `frida-server`. **Advanced** sets a `frida-server` path and an expected pump address. |
| Prepare pump | Asks the user to stop AAPS from connecting to the pump and connect it in the selected source app (mylife App or CamAPS FX). **Next** stays disabled until they confirm. |
| Transfer | Runs `api.transfer` with progress and a **Cancel** button |
| Done | Shows the session details and AAPS import steps, and offers to remove the copy from the phone |

After an interrupted run, the error area can offer **Repair source phone**, which calls `api.recover`.

Custom JSON profiles and custom state or `Download` folders are available only in the CLI.

## Code structure

The GUI contains no transfer logic. It uses these modules:

- [`api`](../src/ypso_keys/api.py): all operations, as plain functions. They return JSON-ready dicts and raise `ToolError` with a stable `code`.
- [`messages`](../src/ypso_keys/messages.py): user-facing text for error codes, stages and next steps. A test fails if a new error code has no text.
- [`progress`](../src/ypso_keys/progress.py): the progress callback type and `CancelToken`.
- [`results`](../src/ypso_keys/results.py): a `TypedDict` for each return shape.

Within `gui/`, `wizard.py` handles navigation, `pages.py` the screens and `tasks.py` the background thread.

## Rules for front ends

- Call `api` functions on a background thread; they block on USB and the network. Progress callbacks run on that thread too, so pass updates to the UI thread before touching widgets.
- Never display or log the key. Show only what `summary()` returns. The session file holds the key in plain text, so treat its path as sensitive.
- Turn `ToolError.code` into text with `messages.error_text`. Never show raw output from external commands.
- Run one operation per phone at a time; a second one fails with `device_busy`.
- Tell the user to watch for a root prompt at the `waiting_for_root` stage. Magisk and KernelSU prompts time out within seconds.
- Cancel through `CancelToken`. It stops at the next safe point, never during cleanup, and then raises `ToolError("cancelled")`. If the window is closed mid-run, wait for cleanup to finish before exiting.
- Call `ypso_keys.worker.run_if_requested()` first in the entry point, before importing Qt. Packaged builds start their own executable as the Frida worker (see [packaging](packaging.md#worker-subprocess-constraint)).
