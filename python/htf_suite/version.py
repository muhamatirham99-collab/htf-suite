"""Single source of truth for package version metadata."""

from __future__ import annotations

__version__ = "1.0.0"
VERSION_MAJOR = 1
VERSION_MINOR = 0
VERSION_PATCH = 0
VERSION_TUPLE = (VERSION_MAJOR, VERSION_MINOR, VERSION_PATCH)
RELEASE_NAME = "Multi-Language GA"

__all__ = ["__version__", "VERSION_TUPLE", "RELEASE_NAME"]
