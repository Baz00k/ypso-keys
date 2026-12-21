# Product contract

## Requirements

- Recover an existing YpsoPump session from a rooted Android phone the user owns.
- Require the user to pick the ADB device explicitly. Never choose the first one connected.
- Make no assumptions tied to a specific machine, phone, account, repository owner, or installation.
- Do not hardcode paths to external programs or to Android private data folders.
- Work on Windows, macOS and Linux, and across rooted-phone setups (Magisk, KernelSU, `adb root`) and Android versions.
- Make the common path need few steps and no manual `frida-server` handling: fetch a checksum-pinned server for the phone, and offer a single transfer command.
- Offer a documented CLI with redacted, structured output and stable error codes, and keep all operations in an importable `api` layer so a graphical front end can reuse them.
- Keep source adapters, session validation, secure storage, and destinations separate.
- Test malformed state, partial failures, cleanup, concurrent runs, and secret handling.
- Never print or commit keys. Store them in restrictive local files.
- Keep the key's age. Never suggest that extraction renews or authenticates a session.
- Send no pump commands. Leave the source app's storage unchanged and restore the phone's original state.
- Hand the canonical schema-v1 session file to the AAPS+ YpsoPump driver through shared storage and its file picker, without root or a debuggable target build, and refuse a file whose pump identity that driver would reject.
- Download only `frida-server`, over HTTPS, verified against a pinned checksum; nothing about the key, pump, or device leaves the computer.
- Keep the legacy status-only preferences export and `run-as` import for builds that still read those preferences, clearly marked as legacy.
- Label unsupported sources, including CamAPS, as unsupported instead of guessing.

## Rules for contributors

- Use fixed error messages with no secrets. Never pass on output from external commands or tracebacks.
- Keep secrets out of command-line arguments, console output, tests, fixtures, docs, Git, and CI artifacts.
- Validate identifiers before putting them in a shell command, and quote every external value.
- Stop on unclear or malformed state. Never replace corrupt preferences with an empty set.
- Run every independent cleanup step even if another one fails.
- Hardware tests must be opt-in and never run in CI.
