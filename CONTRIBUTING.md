# Contributing

Read the [rules for contributors](docs/spec.md#rules-for-contributors) first. They cover handling keys safely in code, tests and logs.

## Desktop app and CLI

```sh
uv sync --locked --extra gui --group gui-dev
uv run --no-sync ypso-keys-gui    # start the desktop app
```

Run the checks before opening a pull request:

```sh
uv run --no-sync pytest -q
uv run --no-sync mypy src
uv run --no-sync ruff check src tests scripts packaging
uv run --no-sync ruff format --check src tests scripts packaging
```

## Android app

```sh
(cd android && ./gradlew testDebugUnitTest lintDebug)
```

See [android/README.md](android/README.md) for setup, builds and signing.

## Frida

After changing the script in `agent/`, run `npm ci && npm run build:agent` and commit the result. CI fails if it is out of date.

After bumping the Frida version, update both sets of checksums:

| Command | Update the result in |
| --- | --- |
| `python scripts/frida_digests.py VERSION` | `src/ypso_keys/frida_server.py` |
| `python scripts/frida_digests.py --inject VERSION` | `android/app/build.gradle.kts` and `FridaBinaryManager.kt` |

## Developer docs

- [Architecture](docs/architecture.md)
- [Product contract](docs/spec.md)
- [Desktop app internals](docs/ui.md)
- [Source profiles](docs/profiles.md)
- [Packaging and releases](docs/packaging.md)
- [Research sources](docs/sources.md)
