"""Local session recovery. No pump transport or therapy operations."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("ypso-keys")
except PackageNotFoundError:  # Running from a source tree or a frozen app without metadata.
    __version__ = "0.3.0"
