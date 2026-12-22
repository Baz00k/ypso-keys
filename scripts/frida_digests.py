#!/usr/bin/env python3
"""Print the frida-server DIGESTS entry for a Frida release version."""

from __future__ import annotations

import http.client
import json
import re
import sys
import urllib.error
import urllib.request

ARCHES = ("arm", "arm64", "x86", "x86_64")
RELEASE_API = "https://api.github.com/repos/frida/frida/releases/tags/{version}"
SHA256 = re.compile(r"sha256:([0-9a-f]{64})")


def digests(version: str, binary: str = "frida-server") -> dict[str, str]:
    request = urllib.request.Request(
        RELEASE_API.format(version=version),
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "ypso-keys-frida-digests",
        },
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        release = json.load(response)
    assets = release.get("assets") if isinstance(release, dict) else None
    if not isinstance(assets, list):
        raise ValueError("release response has no asset list")
    found: dict[str, str] = {}
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = asset.get("name")
        digest = asset.get("digest")
        for target_arch in ARCHES:
            if name == f"{binary}-{version}-android-{target_arch}.xz":
                match = SHA256.fullmatch(digest) if isinstance(digest, str) else None
                if match is None:
                    raise ValueError(f"asset {name} has no sha256 digest")
                found[target_arch] = match.group(1)
    missing = [target_arch for target_arch in ARCHES if target_arch not in found]
    if missing:
        raise ValueError("missing assets: " + ", ".join(missing))
    return found


def main(argv: list[str]) -> int:
    binary = "frida-server"
    args = argv[1:]
    if args and args[0] == "--inject":
        binary = "frida-inject"
        args = args[1:]
    if len(args) != 1 or not re.fullmatch(r"[0-9A-Za-z.+_-]+", args[0]):
        print("usage: scripts/frida_digests.py [--inject] VERSION", file=sys.stderr)
        return 2
    version = args[0]
    try:
        values = digests(version, binary=binary)
    except (
        urllib.error.URLError,
        http.client.HTTPException,
        OSError,
        ValueError,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f'    "{version}": {{')
    for target_arch in ARCHES:
        print(f'        "{target_arch}": "{values[target_arch]}",')
    print("    },")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
