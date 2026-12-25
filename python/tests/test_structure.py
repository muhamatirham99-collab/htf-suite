"""Tests for BOS / CHoCH market structure detection."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from htf_suite import DataLoader
from htf_suite.structure import detect_structure, latest_event, structure_bias
from htf_suite.swings import detect_swings
from htf_suite.types import Swing


def _frame(closes, highs=None, lows=None):
    n = len(closes)
    closes = np.asarray(closes, dtype=float)
    highs = np.asarray(highs, dtype=float) if highs is not None else closes + 0.2
    lows = np.asarray(lows, dtype=float) if lows is not None else closes - 0.2
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC"),
            "open": closes.copy(), "high": highs, "low": lows, "close": closes, "volume": np.ones(n),
        }
    )


def _swing(index, price, kind, confirmed_at):
    return Swing(
        index=index,
        timestamp=pd.Timestamp("2024-01-01", tz="UTC") + pd.Timedelta(minutes=15 * index),
        price=price, kind=kind, confirmed_at=confirmed_at,
    )


def test_bos_up_then_choch_down():
    # 12 bars; close path engineered to break a confirmed swing high, then low.
    closes = [9.0, 9.2, 10.5, 9.8, 9.6, 8.5, 8.0, 7.9, 8.0, 8.0, 8.0, 8.0]
    df = _frame(closes)
    swings = [
        _swing(1, 10.0, "high", confirmed_at=2),
        _swing(3, 9.0, "low", confirmed_at=5),
    ]
    events, trend = detect_structure(df, swings)
    assert [e.kind for e in events] == ["BOS", "CHoCH"]
    assert [e.direction for e in events] == ["up", "down"]
    assert events[0].index == 2 and events[0].broken_level == 10.0
    assert events[1].index == 5 and events[1].broken_level == 9.0
    assert all(0.0 <= e.strength <= 1.0 for e in events)
    assert trend[0] == 0.0 and trend[1] == 0.0
    assert trend[2] == 1.0 and trend[4] == 1.0
    assert trend[5] == -1.0 and trend[-1] == -1.0


def test_swing_not_used_before_confirmation():
    # Closes break swing level 10.0 on bars 2 and 3, but the swing only becomes
    # known at bar 4. Bar 4 closes at 10.0 (not above), so the break can only
    # fire at bar 5.
    closes = [9.0, 9.1, 10.5, 10.6, 10.0, 10.2]
    df = _frame(closes)
    swings = [_swing(1, 10.0, "high", confirmed_at=4)]
    events, trend = detect_structure(df, swings)
    assert [e.index for e in events] == [5]
    assert events[0].kind == "BOS" and events[0].direction == "up"
    assert events[0].broken_level == 10.0
    assert (trend[:5] == 0.0).all()
    assert trend[5] == 1.0
    # With no break after confirmation there is no event at all.
    flat_after = _frame([9.0, 9.1, 10.5, 10.6, 10.0, 9.9])
    events2, trend2 = detect_structure(flat_after, swings)
    assert events2 == [] and (trend2 == 0.0).all()


def test_structure_bias_and_latest_event():
    swings = [_swing(1, 10.0, "high", confirmed_at=2)]
    closes = [9.0, 9.1, 10.5, 10.0, 10.1]
    events, _ = detect_structure(_frame(closes), swings)
    assert len(events) == 1
    assert structure_bias(events) == "bull"
    assert latest_event(events) is events[-1]
    assert latest_event(events, at_index=1) is None
    assert latest_event(events, at_index=2) is events[-1]
    assert structure_bias([]) == "neutral"


def test_empty_data():
    events, trend = detect_structure(pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"]), [])
    assert events == []
    assert len(trend) == 0


def test_synthetic_structure_events_are_causal_and_valid(demo_df):
    df = demo_df.iloc[:700].reset_index(drop=True)
    swings = detect_swings(df, lookback=4, use_rust=False)
    events, trend = detect_structure(df, swings)
    assert len(events) > 0
    assert set(e.kind for e in events) <= {"BOS", "CHoCH"}
    assert set(np.unique(trend)) <= {-1.0, 0.0, 1.0}
    by_price = {(round(s.price, 8), s.kind) for s in swings}
    for e in events:
        assert 0 <= e.index < len(df)
        # The broken level must belong to a confirmed swing known at event time.
        matches = [
            s for s in swings
            if abs(s.price - e.broken_level) < 1e-9 and s.confirmed_at <= e.index
            and ((e.direction == "up" and s.kind == "high") or (e.direction == "down" and s.kind == "low"))
        ]
        assert matches, f"event {e} breaks unknown/unconfirmed swing"
    # Trend factor always equals the latest event's direction.
    for t in range(len(df)):
        past = [e for e in events if e.index <= t]
        expected = 0.0 if not past else (1.0 if past[-1].direction == "up" else -1.0)
        assert trend[t] == expected
    assert by_price  # sanity: swings exist
