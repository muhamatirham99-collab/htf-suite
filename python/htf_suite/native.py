"""Optional native extension loader.

The Python package is fully functional without compiled extensions. When the
Rust PyO3 module (``htf_native``) is installed, swing and FVG detection are
delegated to it with a transparent Python fallback.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any, Optional

try:  # pragma: no cover - depends on compiled extension
    import htf_native as _native  # type: ignore
except Exception:  # pragma: no cover
    _native = None


def get_native() -> Optional[Any]:
    """Return the compiled ``htf_native`` module, or ``None`` if unavailable."""

    return _native


def native_available() -> bool:
    return _native is not None


def native_version() -> Optional[str]:
    if _native is None:
        return None
    try:
        return str(getattr(_native, "__version__", None) or _native.native_version())
    except Exception:
        return "unknown"


def cpp_binary() -> Optional[Path]:
    """Locate the compiled C++ grid-search binary, if present."""

    env = os.environ.get("HTF_CPP_BIN")
    if env and Path(env).exists():
        return Path(env)
    for name in ("htf_grid", "htf_grid.exe"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def cpp_version() -> Optional[str]:
    binary = cpp_binary()
    return "native" if binary is not None else None


def native_benchmark(func_name: str, *args, **kwargs) -> Any:
    """Call a native function, raising a clear error when the module is absent."""

    if _native is None or not hasattr(_native, func_name):
        raise RuntimeError(
            f"htf_native.{func_name} is unavailable; build the Rust extension with "
            "'maturin develop --release --manifest-path rust/Cargo.toml'"
        )
    return getattr(_native, func_name)(*args, **kwargs)


__all__ = [
    "get_native",
    "native_available",
    "native_version",
    "native_benchmark",
    "cpp_binary",
    "cpp_version",
]
