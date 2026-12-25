"""Tests for order-block detection and mitigation tracking."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from htf_suite import Config
from htf_suite.order_blocks import active_order_blocks, detect_order_blocks, order_block_factor_series
from htf_suite.types import OrderBlock


def _df(opens, highs, lows, closes):
    n = len(closes)
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC"),
            "open": opens, "high": highs, "low": lows, "close": closes,
            "volume": np.ones(n) * 10.0,
        }
    )


def _bullish_ob_frame(mitigation_low=None, n=7):
    # i=0 bearish local-low candle: body [9.7, 10.0], low 9.5.
    # i=1 bullish follow-through closing 10.1 > body high 10.0 -> confirmed BOS.
    opens = [10.0, 9.6, 10.1, 10.1, 10.2, 10.2, 10.2]
    closes = [9.7, 10.1, 10.1, 10.2, 10.3, 10.3, 10.3]
    highs = [10.1, 10.2, 10.3, 10.4, 10.5, 10.5, 10.5]
    lows = [9.5, 9.55, 9.95, 9.95, 9.95, 9.95, 9.95]
    if mitigation_low is not None:
        for idx, val in mitigation_low.items():
            lows[idx] = val
    n = len(opens)
    return _df(opens[:n], highs[:n], lows[:n], closes[:n])


def test_bullish_order_block_detected_with_mitigation():
    df = _bullish_ob_frame(mitigation_low={4: 9.8})
    blocks = detect_order_blocks(df, lookback=5, require_break=True)
    assert len(blocks) == 1
    ob = blocks[0]
    assert ob.direction == "bullish"
    assert ob.index == 0
    assert ob.top == pytest.approx(10.0)
    assert ob.bottom == pytest.approx(9.7)
    assert ob.mid == pytest.approx(9.85)
    assert ob.confirmed_at == 1
    assert ob.mitigated is True
    assert ob.mitigated_at == 4  # low 9.8 first trades through mid 9.85 at bar 4
    d = ob.to_dict()
    assert d["mid"] == pytest.approx(9.85) and d["mitigated"] is True


def test_mitigation_must_not_be_confirmation_bar():
    # Bar 1 wick would pierce the mid, but mitigation scanning starts at i+2.
    df = _bullish_ob_frame(mitigation_low={1: 9.8})
    blocks = detect_order_blocks(df, lookback=5)
    assert len(blocks) == 1
    assert blocks[0].mitigated is False
    assert blocks[0].mitigated_at is None


def test_unmitigated_block_and_max_age():
    df = _bullish_ob_frame()
    blocks = detect_order_blocks(df, lookback=5)
    assert len(blocks) == 1
    ob = blocks[0]
    factor = order_block_factor_series(blocks, len(df), max_age=300)
    # Active from confirmation bar until the end of data.
    assert factor[0] == 0.0
    assert (factor[1:] == 1.0).all()
    active = active_order_blocks(blocks, len(df), max_age=300)
    assert active == [ob]
    # Age cap: originating candle index 0 can only stay active up to index max_age.
    aged = order_block_factor_series(blocks, 20, max_age=5)
    assert (aged[1:6] == 1.0).all()
    assert (aged[6:] == 0.0).all()
    assert active_order_blocks(blocks, 20, max_age=5) == []


def test_require_break_flag_changes_detection():
    # Next candle bullish but fails to close above bearish body high 10.0.
    df = _df([10.0, 9.6, 10.0], [10.1, 10.0, 10.1], [9.5, 9.55, 9.9], [9.7, 9.95, 10.05])
    assert detect_order_blocks(df, lookback=5, require_break=True) == []
    relaxed = detect_order_blocks(df, lookback=5, require_break=False)
    assert len(relaxed) == 1 and relaxed[0].direction == "bullish"


def test_bearish_order_block_detected():
    # i=0 bullish local-high body [10.0, 10.3]; i=1 bearish closes 9.9 < 10.0.
    opens = [10.0, 10.2, 9.8, 9.8, 9.8]
    closes = [10.3, 9.9, 9.8, 9.8, 9.8]
    highs = [10.4, 10.3, 9.95, 10.2, 9.9]  # bar 3 wick 10.2 > mid 10.15 -> mitigated
    lows = [9.9, 9.8, 9.7, 9.7, 9.7]
    df = _df(opens, highs, lows, closes)
    blocks = detect_order_blocks(df, lookback=5)
    bear = [b for b in blocks if b.direction == "bearish"]
    assert len(bear) == 1
    ob = bear[0]
    assert ob.index == 0 and ob.top == pytest.approx(10.3) and ob.bottom == pytest.approx(10.0)
    assert ob.mitigated_at == 3
    factor = order_block_factor_series(blocks, len(df), max_age=100)
    # Active at bars 1 and 2; bar 3 mitigates it.
    assert factor[1] == factor[2] == -1.0
    assert factor[3] == 0.0


def test_factor_prefers_latest_active_block():
    ts = pd.Timestamp("2024-01-01", tz="UTC")
    blocks = [
        OrderBlock(index=0, timestamp=ts, direction="bullish", top=10.0, bottom=9.5, mitigated=True,
                   volume=1.0, confirmed_at=1, mitigated_at=5),
        OrderBlock(index=2, timestamp=ts, direction="bearish", top=11.0, bottom=10.5, mitigated=False,
                   volume=1.0, confirmed_at=3, mitigated_at=None),
    ]
    factor = order_block_factor_series(blocks, 8, max_age=100)
    assert list(factor) == [0.0, 1.0, 1.0, -1.0, -1.0, -1.0, -1.0, -1.0]
    assert len(active_order_blocks(blocks, 8, max_age=100)) == 1


def test_order_blocks_on_synthetic_data(demo_df):
    blocks = detect_order_blocks(demo_df.iloc[:600], config=Config(verbose=False))
    assert blocks
    assert {b.direction for b in blocks} <= {"bullish", "bearish"}
    for b in blocks:
        assert b.top > b.bottom > 0
        assert b.confirmed_at == b.index + 1
        assert b.mitigated == (b.mitigated_at is not None)
        if b.mitigated_at is not None:
            assert b.mitigated_at >= b.index + 2
        assert b.mitigated is False or b.mitigated_at is not None
    assert detect_order_blocks(demo_df.iloc[:2]) == []
