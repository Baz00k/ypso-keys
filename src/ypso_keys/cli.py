"""Command-line front end. All real work lives in ``api``; this only parses and prints."""

from __future__ import annotations

import argparse
import json
import signal
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NoReturn

from . import __version__, api, messages
from .aaps import DEFAULT_PACKAGE, DEFAULT_PREFERENCES, DOWNLOADS, import_session, merge_preferences
from .adb import Adb
from .errors import ToolError
from .model import Session
from .progress import Progress
from .storage import read_private, write_private

# Where the CLI has a command for a next step, say which.
CLI_STEPS = {
    "frida": "Install the matching frida-server: ypso-keys install-frida --source SERIAL",
}

SERVER_HELP = (
    "frida-server path on the source phone; defaults to YPSO_KEYS_FRIDA_SERVER or the "
    "folder install-frida manages"
)


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse echoes invalid user arguments; these may accidentally contain a key.
        raise ToolError("usage", "Invalid arguments. Use ypso-keys --help or COMMAND --help.")


def parser() -> argparse.ArgumentParser:
    p = Parser(
        description="Copy a YpsoPump session key from the mylife App or CamAPS FX to AndroidAPS."
    )
    p.add_argument(
        "--json",
        action="store_true",
        help="Emit one redacted JSON result (also accepted after command)",
    )
    p.add_argument("--version", action="version", version=f"ypso-keys {__version__}")
    commands = p.add_subparsers(dest="command", required=True, parser_class=Parser)
    for name, help_text in (
        ("devices", "List all ADB devices without choosing one"),
        ("doctor", "Read-only source and optional target checks"),
        ("install-frida", "Install the matching frida-server on the source phone"),
        ("transfer", "Do everything: prepare source, extract, copy to the AAPS phone"),
        ("extract", "Recover the existing session; source Bluetooth is temporarily disabled"),
        ("inspect", "Validate a session and show metadata, never its key"),
        ("push-aaps", "Copy a session file to the AAPS phone's Downloads folder"),
        ("remove-aaps-copy", "Delete the session copy from the AAPS phone after import"),
        ("recover", "Finish cleanup after an interrupted source extraction"),
        ("export-aaps", "Legacy: write AAPS preferences for old drivers"),
        ("import-aaps", "Legacy: write AAPS preferences via run-as on a debuggable build"),
    ):
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        if name == "devices":
            sub.add_argument(
                "--details",
                action="store_true",
                help="Show model, Android, mylife, CamAPS and AAPS",
            )
        if name in ("doctor", "extract", "recover", "install-frida", "transfer"):
            sub.add_argument(
                "--source", required=True, help="Exact ADB serial of rooted source device"
            )
        if name in ("doctor", "extract", "transfer"):
            sub.add_argument(
                "--profile",
                help=(
                    "Built-in source profile (mylife, camaps, camaps-fx-mgdl-v1, "
                    "camaps-fx-mmoll-v1, camaps-fx-mmoll-ca-v1) or JSON file path; "
                    "defaults to mylife"
                ),
            )
        if name in ("doctor", "extract", "install-frida", "transfer"):
            sub.add_argument("--frida-server", help=SERVER_HELP)
        if name == "install-frida":
            sub.add_argument(
                "--from-file",
                type=Path,
                help="Use a downloaded frida-server .xz instead of downloading it",
            )
        if name == "doctor":
            sub.add_argument(
                "--target", help="Optional AAPS phone to check for the file-import route"
            )
            sub.add_argument("--aaps-package", default=DEFAULT_PACKAGE)
        if name == "transfer":
            sub.add_argument("--target", required=True, help="Exact ADB serial of the AAPS phone")
            sub.add_argument(
                "--no-install",
                action="store_true",
                help="Fail instead of installing frida-server when it is missing",
            )
        if name in ("extract", "transfer"):
            sub.add_argument("--expect-pump", help="Reject a different pump MAC")
            sub.add_argument(
                "--pump-serial", help="Required only for profiles using explicit identity"
            )
        if name == "extract":
            sub.add_argument(
                "--output",
                type=Path,
                help="New 0600 file; defaults to the configured application state directory",
            )
        if name in ("inspect", "push-aaps", "export-aaps", "import-aaps"):
            sub.add_argument("session", type=Path)
        if name in ("push-aaps", "remove-aaps-copy"):
            sub.add_argument("--target", required=True, help="Exact ADB serial of the AAPS phone")
        if name in ("push-aaps", "transfer"):
            sub.add_argument(
                "--remote-dir",
                default=DOWNLOADS,
                help="Shared folder on the AAPS phone; defaults to /sdcard/Download",
            )
        if name == "remove-aaps-copy":
            sub.add_argument("remote_path", help="remote_path printed by push-aaps or transfer")
        if name in ("export-aaps", "import-aaps"):
            sub.add_argument(
                "--status-only",
                required=True,
                action="store_true",
                help="Export no write/read counters; does not enforce driver therapy restrictions",
            )
        if name == "export-aaps":
            sub.add_argument("--output", required=True, type=Path)
        if name == "import-aaps":
            sub.add_argument("--target", required=True)
            sub.add_argument("--aaps-package", default=DEFAULT_PACKAGE)
            sub.add_argument("--aaps-preferences", default=DEFAULT_PREFERENCES)
            sub.add_argument(
                "--backup",
                required=True,
                type=Path,
                help="New private file for original preferences",
            )
    return p


def progress_printer(json_mode: bool) -> Progress | None:
    if json_mode:
        return None

    def show(stage: str, *transferred: int | None) -> None:
        if not transferred:  # Byte counts are for graphical progress bars.
            print("... " + messages.stage_text(stage), file=sys.stderr, flush=True)

    return show


def dispatch(args: argparse.Namespace, progress: Progress | None = None) -> Mapping[str, Any]:
    if args.command == "devices":
        return {"devices": api.list_devices(args.details)}
    if args.command == "doctor":
        checks: dict[str, Any] = dict(
            api.check_source(args.source, args.frida_server, args.profile, progress)
        )
        if args.target:
            target = api.check_target(args.target, args.aaps_package)
            checks["target"] = args.target
            checks["aaps_version"] = target["aaps_version"]
            checks["aaps_import_available"] = target["aaps_import_available"]
            checks["next_steps"] = checks["next_steps"] + target["next_steps"]
        checks["advice"] = [
            CLI_STEPS.get(step) or messages.next_step_text(step) for step in checks["next_steps"]
        ]
        return checks
    if args.command == "install-frida":
        return api.install_frida(args.source, args.frida_server, args.from_file, progress)
    if args.command == "transfer":
        return api.transfer(
            args.source,
            args.target,
            expect_pump=args.expect_pump,
            pump_serial=args.pump_serial,
            frida_server=args.frida_server,
            profile_path=args.profile,
            install=not args.no_install,
            remote_dir=args.remote_dir,
            progress=progress,
        )
    if args.command == "recover":
        return api.recover(args.source)
    if args.command == "extract":
        return api.extract(
            args.source,
            expect_pump=args.expect_pump,
            pump_serial=args.pump_serial,
            output=args.output,
            frida_server=args.frida_server,
            profile_path=args.profile,
            progress=progress,
        )
    if args.command == "remove-aaps-copy":
        return api.remove_copy(args.target, args.remote_path)
    if args.command == "inspect":
        return api.inspect(args.session)
    if args.command == "push-aaps":
        return api.push(args.session, args.target, args.remote_dir, progress)
    session = Session.load(read_private(args.session))
    if args.command == "export-aaps":
        write_private(args.output, merge_preferences(b"", session))
        return {
            "output": str(args.output),
            "key_fingerprint": session.fingerprint,
            "write_counter_included": False,
            "mode": "status-only",
            "legacy": True,
        }
    if args.command == "import-aaps":
        import_session(
            Adb(args.target), session, args.backup, args.aaps_package, args.aaps_preferences
        )
        return {
            "target": args.target,
            "backup": str(args.backup),
            "aaps_launched": False,
            "read_back_verified": True,
            "write_counter_included": False,
            "legacy": True,
        }
    raise ToolError("usage", "Unknown command.")


def interrupted(signum: int, frame: Any) -> None:
    raise KeyboardInterrupt


def fail(json_mode: bool, code: str, message: str, status: int) -> NoReturn:
    result = {"ok": False, "error": {"code": code, "message": message}}
    print(json.dumps(result), file=sys.stdout if json_mode else sys.stderr)
    sys.exit(status)


def main() -> None:
    json_mode = "--json" in sys.argv
    signal.signal(signal.SIGTERM, interrupted)
    try:
        args = parser().parse_args()
        result = {
            "ok": True,
            "command": args.command,
            **dispatch(args, progress_printer(json_mode)),
        }
        print(json.dumps(result, indent=None if json_mode else 2))
    except ToolError as error:
        fail(json_mode, error.code, str(error), 2 if error.code == "usage" else 1)
    except KeyboardInterrupt:
        fail(
            json_mode,
            "interrupted",
            "Interrupted; run recover with the source serial if cleanup was incomplete.",
            130,
        )
    except Exception:
        fail(
            json_mode,
            "unexpected",
            "Unexpected failure; sensitive diagnostics suppressed. Run recover, then doctor.",
            1,
        )


if __name__ == "__main__":
    main()
