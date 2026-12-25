"""Shared pytest fixtures for the HTF Trading Suite Python engine."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Make the package importable when pytest runs from the repository root.
_PYTHON_DIR = Path(__file__).resolve().parents[1]
if str(_PYTHON_DIR) not in sys.path:
    sys.path.insert(0, str(_PYTHON_DIR))

from htf_suite import Config, DataLoader, run_pipeline  # noqa: E402
from htf_suite.api import store  # noqa: E402


@pytest.fixture(scope="session")
def demo_df():
    """Deterministic 1,200-bar synthetic LTF frame shared across tests."""

    return DataLoader.synthetic(n=1200, freq="15min", seed=42)


@pytest.fixture(scope="session")
def config():
    """Small deterministic config (no cooldown shortening issues)."""

    return Config(
        ltf="15min",
        htf="4h",
        swing_lookback=3,
        verbose=False,
        use_rust=False,
        use_cpp=False,
    )


@pytest.fixture(scope="session")
def pipeline_result(demo_df, config):
    """Full pipeline result for the shared demo frame."""

    return run_pipeline(demo_df, config, symbol="SYNTH")


@pytest.fixture(autouse=True)
def _clean_run_store():
    store.clear()
    yield
    store.clear()
