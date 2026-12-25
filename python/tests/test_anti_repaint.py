"""Critical anti-repaint / look-ahead-bias regression tests.

Signals and factor values on any bar must be identical whether or not future
bars exist in the input. If any of these tests fail, the engine is leaking
future information and backtest results cannot be trusted.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from htf_suite import Config, DataLoader, FACTOR_COLUMNS, FACTOR_NAMES, run_pipeline
from htf_suite.htf import anti_repaint_check

TRACKED_COLUMNS = [
    "score",
    "long_signal",
    "short_signal",
    "signal",
    *[FACTOR_COLUMNS[name] for name in FACTOR_NAMES],
    "htf_close",
    "htf_ema20",
    "htf_atr14",
    "htf_trend_flag",
    "position_pct",
    "zone",
]


def _assert_prefix_identical(full: pd.DataFrame, short: pd.DataFrame, columns=TRACKED_COLUMNS):
    common = len(short)
    for col in columns:
        a = full[col].iloc[:common].reset_index(drop=True)
        b = short[col].reset_index(drop=True)
        if pd.api.types.is_float_dtype(a) and pd.api.types.is_float_dtype(b):
            np.testing.assert_allclose(a.to_numpy(), b.to_numpy(), rtol=0, atol=1e-12, equal_nan=True,
                                       err_msg=f"repaint in {col}")
        else:
            assert a.equals(b), f"repaint in {col}"


def test_prd_acceptance_anti_repaint_long_signal():
    """PRD section 18.5.3: identical long signals after removing the last 50 bars."""

    df = DataLoader.synthetic(n=1000, freq="15min", seed=42)
    cfg = Config(ltf="15min", htf="4h", verbose=False, use_rust=False)

    result_full = run_pipeline(df, cfg)
    signals_full = result_full["df_signals"]["long_signal"].copy()

    df_short = df.iloc[:-50]
    result_short = run_pipeline(df_short, cfg)
    signals_short = result_short["df_signals"]["long_signal"]

    common_len = len(signals_short)
    assert common_len == 950
    assert (signals_full.iloc[:common_len].reset_index(drop=True) == signals_short.reset_index(drop=True)).all(), (
        "REPAINT DETECTED: signals changed when future data removed"
    )
    assert signals_full.sum() >= signals_short.sum()


@pytest.mark.parametrize("cut", [1, 2, 5, 16, 17, 50, 120, 300])
def test_anti_repaint_all_tracked_columns(cut):
    df = DataLoader.synthetic(n=900, freq="15min", seed=123)
    cfg = Config(ltf="15min", htf="4h", swing_lookback=4, verbose=False, use_rust=False, cooldown_bars=3)
    full = run_pipeline(df, cfg, include_backtest=False)
    short = run_pipeline(df.iloc[:-cut].reset_index(drop=True), cfg, include_backtest=False)
    _assert_prefix_identical(full["df_signals"], short["df_signals"])


def test_anti_repaint_signals_prefix():
    df = DataLoader.synthetic(n=800, freq="15min", seed=5)
    cfg = Config(ltf="15min", htf="4h", verbose=False, use_rust=False, cooldown_bars=4)
    full = run_pipeline(df, cfg, include_backtest=False)
    short = run_pipeline(df.iloc[:-90].reset_index(drop=True), cfg, include_backtest=False)
    n_short = len(short["df_signals"])
    full_sigs = [s for s in full["signals"] if s.index < n_short]
    short_sigs = short["signals"]
    assert [(s.index, s.direction, round(s.score, 12)) for s in full_sigs] == [
        (s.index, s.direction, round(s.score, 12)) for s in short_sigs
    ]
    assert full_sigs, "expected some signals in the shared prefix"


def test_anti_repaint_detected_structures_do_not_change():
    df = DataLoader.synthetic(n=800, freq="15min", seed=17)
    cfg = Config(ltf="15min", htf="4h", swing_lookback=3, verbose=False, use_rust=False)
    cut = 120
    n_short = len(df) - cut
    full = run_pipeline(df, cfg, include_backtest=False)
    short = run_pipeline(df.iloc[:n_short].reset_index(drop=True), cfg, include_backtest=False)
    # Swings confirmed strictly before the cutoff must be identical.
    full_swings = [(s.index, s.kind, s.price, s.confirmed_at) for s in full["swings"] if s.confirmed_at < n_short - 1]
    short_swings = [(s.index, s.kind, s.price, s.confirmed_at) for s in short["swings"] if s.confirmed_at < n_short - 1]
    assert full_swings == short_swings
    # Structure events before the cutoff are identical.
    full_events = [(e.index, e.kind, e.direction, e.broken_level) for e in full["structure_events"] if e.index < n_short]
    short_events = [(e.index, e.kind, e.direction, e.broken_level) for e in short["structure_events"]]
    assert full_events == short_events
    # Order blocks confirmed before the cutoff keep their origin, zone and any
    # mitigation that happened before the cutoff.
    def ob_sig(blocks):
        return {
            (b.index, b.direction): (b.top, b.bottom, b.confirmed_at,
                                     b.mitigated_at if b.mitigated_at is not None and b.mitigated_at < n_short else None)
            for b in blocks if (b.confirmed_at or b.index + 1) < n_short
        }

    assert ob_sig(full["order_blocks"]) == ob_sig(short["order_blocks"])
    # Liquidity levels confirmed before the cutoff keep price/side/confirmation and
    # sweeps before cutoff stay identical.
    def lv_sig(levels):
        return {
            (lv.side, round(lv.price, 10), lv.confirmed_at): (
                lv.swept_at if lv.swept_at is not None and lv.swept_at < n_short else None
            )
            for lv in levels if lv.confirmed_at is not None and lv.confirmed_at < n_short
        }

    assert lv_sig(full["liquidity_levels"]) == lv_sig(short["liquidity_levels"])
    full_sweeps = [(s.index, s.side, s.level) for s in full["sweeps"] if s.index < n_short]
    short_sweeps = [(s.index, s.side, s.level) for s in short["sweeps"]]
    assert full_sweeps == short_sweeps


def test_anti_repaint_helper_true():
    df = DataLoader.synthetic(n=1000, seed=42)
    cfg = Config(ltf="15min", htf="4h", verbose=False, use_rust=False)
    assert anti_repaint_check(df, cfg, cut_bars=50) is True
    assert anti_repaint_check(df, cfg, cut_bars=17) is True


def test_htf_merge_is_causal_on_merged_frame():
    df = DataLoader.synthetic(n=800, seed=9)
    cfg = Config(ltf="15min", htf="4h", verbose=False, use_rust=False)
    result = run_pipeline(df, cfg, include_backtest=False)
    merged = result["df"]
    visible = merged[merged["htf_available_at"].notna()]
    assert (visible["htf_available_at"] <= visible["timestamp"]).all()
    assert (visible["htf_timestamp"] < visible["htf_available_at"]).all()
    # Any row whose HTF candle is not yet available has no HTF values at all.
    hidden = merged[merged["htf_available_at"].isna()]
    # Raw merged HTF columns (not the "htf_trend"/"htf_candle" confluence
    # factors, which legitimately default to 0 when no HTF data exists yet).
    raw_htf_cols = ["htf_open", "htf_high", "htf_low", "htf_close", "htf_volume",
                    "htf_ema20", "htf_ema50", "htf_atr14", "htf_trend_flag"]
    assert hidden[raw_htf_cols].isna().all().all()


def test_no_signal_uses_incomplete_htf_candle():
    df = DataLoader.synthetic(n=600, seed=31)
    cfg = Config(ltf="15min", htf="4h", verbose=False, use_rust=False, cooldown_bars=0)
    result = run_pipeline(df, cfg, include_backtest=False)
    df_signals = result["df_signals"]
    first_ready = int(df_signals["htf_close"].notna().idxmax())
    assert first_ready == 16  # first 4h candle closes at 04:00 = index 16
    assert not df_signals["long_signal"].iloc[:first_ready].any()
    assert not df_signals["short_signal"].iloc[:first_ready].any()


def test_changing_future_bars_does_not_change_past_scores():
    df = DataLoader.synthetic(n=700, seed=77)
    cfg = Config(ltf="15min", htf="4h", swing_lookback=4, verbose=False, use_rust=False, cooldown_bars=2)
    cut = 650
    mutated = df.copy()
    rng = np.random.default_rng(0)
    # Wildly mutate everything after bar 650.
    scale = 1.0 + rng.uniform(-0.3, 0.5, size=len(df) - cut)
    for col in ("open", "high", "low", "close"):
        mutated.loc[cut:, col] = mutated.loc[cut:, col].to_numpy() * scale
    mutated.loc[cut:, "volume"] = mutated.loc[cut:, "volume"].to_numpy() * 25.0
    mutated["high"] = mutated[["open", "high", "low", "close"]].max(axis=1)
    mutated["low"] = mutated[["open", "high", "low", "close"]].min(axis=1)

    base = run_pipeline(df, cfg, include_backtest=False)
    alt = run_pipeline(mutated, cfg, include_backtest=False)
    for col in ("score", "long_signal", "short_signal", "signal", *FACTOR_COLUMNS.values()):
        a = base["df_signals"][col].iloc[:cut].reset_index(drop=True)
        b = alt["df_signals"][col].iloc[:cut].reset_index(drop=True)
        if pd.api.types.is_float_dtype(a) and pd.api.types.is_float_dtype(b):
            np.testing.assert_allclose(a.to_numpy(), b.to_numpy(), rtol=0, atol=1e-12, equal_nan=True)
        else:
            assert a.equals(b), f"future mutation leaked into {col}"
    # And the mutated future is actually used (not silently ignored).
    assert not base["df_signals"]["close"].iloc[cut:].reset_index(drop=True).equals(
        alt["df_signals"]["close"].iloc[cut:].reset_index(drop=True)
    )
