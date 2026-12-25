"""Publication-quality candlestick + confluence visualisations (matplotlib)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Mapping, Optional

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402

from .config import FACTOR_NAMES  # noqa: E402
from .fvg import active_fvgs  # noqa: E402
from .order_blocks import active_order_blocks  # noqa: E402

THEMES: Dict[str, Dict[str, str]] = {
    "dark": {
        "fig_bg": "#070b14",
        "ax_bg": "#0d1424",
        "grid": "#1c2740",
        "text": "#e6edf7",
        "muted": "#8fa3bf",
        "up": "#22c7a9",
        "down": "#ff5c7a",
        "up_fill": "#22c7a9",
        "down_fill": "#ff5c7a",
        "ob_bull": "#14b8a6",
        "ob_bear": "#f43f5e",
        "fvg_bull": "#38bdf8",
        "fvg_bear": "#fb923c",
        "liquidity_buy": "#fbbf24",
        "liquidity_sell": "#a78bfa",
        "score": "#e2e8f0",
        "threshold": "#64748b",
        "signal_long": "#34d399",
        "signal_short": "#fb7185",
        "volume": "#334155",
    },
    "light": {
        "fig_bg": "#f8fafc",
        "ax_bg": "#ffffff",
        "grid": "#e2e8f0",
        "text": "#0f172a",
        "muted": "#64748b",
        "up": "#0d9488",
        "down": "#e11d48",
        "up_fill": "#14b8a6",
        "down_fill": "#f43f5e",
        "ob_bull": "#0d9488",
        "ob_bear": "#e11d48",
        "fvg_bull": "#0284c7",
        "fvg_bear": "#ea580c",
        "liquidity_buy": "#d97706",
        "liquidity_sell": "#7c3aed",
        "score": "#1e293b",
        "threshold": "#94a3b8",
        "signal_long": "#059669",
        "signal_short": "#dc2626",
        "volume": "#cbd5e1",
    },
}


def _price_ylim(ax, low: float, high: float) -> None:
    span = max(high - low, abs(high) * 0.002, 1e-9)
    ax.set_ylim(low - span * 0.06, high + span * 0.10)


def plot_analysis(
    result: Mapping[str, Any],
    path: str | Path | None = None,
    *,
    max_bars: int = 160,
    dpi: int = 110,
    theme: str = "dark",
    figsize: tuple[float, float] = (15.0, 9.0),
) -> Path:
    """Render candles with order blocks, FVGs, liquidity, signals and score.

    Returns the written image path (PNG or SVG based on the extension).
    """

    if theme not in THEMES:
        raise ValueError(f"unknown theme {theme!r}; choose from {sorted(THEMES)}")
    colors = THEMES[theme]
    df = result["df_signals"].reset_index(drop=True)
    n = len(df)
    if n == 0:
        raise ValueError("cannot plot empty analysis")
    window = int(max(1, min(max_bars, n)))
    first = n - window
    view = df.iloc[first:].reset_index(drop=True)
    x = np.arange(len(view), dtype=float)
    cfg = result.get("config", {})
    stats = result.get("stats", {})
    summary = result.get("summary", {})
    meta = result.get("meta", {})

    # ------------------------------------------------------------------ figure
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9,
            "axes.edgecolor": colors["grid"],
            "axes.labelcolor": colors["muted"],
            "xtick.color": colors["muted"],
            "ytick.color": colors["muted"],
            "text.color": colors["text"],
        }
    )
    fig = plt.figure(figsize=figsize, dpi=dpi, facecolor=colors["fig_bg"])
    gs = fig.add_gridspec(
        3, 1, height_ratios=[5.2, 1.15, 1.65], hspace=0.07,
        left=0.055, right=0.975, top=0.885, bottom=0.075,
    )
    ax_price = fig.add_subplot(gs[0])
    ax_vol = fig.add_subplot(gs[1], sharex=ax_price)
    ax_score = fig.add_subplot(gs[2], sharex=ax_price)

    for ax in (ax_price, ax_vol, ax_score):
        ax.set_facecolor(colors["ax_bg"])
        ax.grid(True, color=colors["grid"], linewidth=0.7, alpha=0.65, zorder=0)
        ax.tick_params(colors=colors["muted"], labelsize=8.5, length=3)
        for spine in ax.spines.values():
            spine.set_color(colors["grid"])
            spine.set_linewidth(0.8)

    # ------------------------------------------------------------------ overlays: zones first
    price_low = float(view["low"].min())
    price_high = float(view["high"].max())
    y_floor = price_low - (price_high - price_low) * 0.08

    # Fair value gaps first (lighter, dashed), then order blocks on top.
    gaps = result.get("fvgs", [])
    active_gaps = active_fvgs(gaps, n, int(cfg.get("fvg_max_age", 200)))
    active_gaps = sorted(active_gaps, key=lambda g: g.index)[-5:]
    for gap in active_gaps:
        start = max(gap.index, first)
        if start > n - 1:
            continue
        end = n - 1 + 2
        is_bull = gap.direction == "bullish"
        color = colors["fvg_bull"] if is_bull else colors["fvg_bear"]
        x0 = start - first - 0.2
        width = (end - start) + 0.4
        rect = Rectangle(
            (x0, gap.bottom), width, gap.top - gap.bottom,
            facecolor=color, edgecolor=color, linewidth=0.9, linestyle=(0, (4, 3)), alpha=0.75, zorder=2,
        )
        rect.set_facecolor(matplotlib.colors.to_rgba(color, 0.07))
        ax_price.add_patch(rect)

    # active order blocks at the end of the data (most recent four)
    obs = result.get("order_blocks", [])
    active_obs = active_order_blocks(obs, n, int(cfg.get("ob_max_age", 300)))
    active_obs = sorted(active_obs, key=lambda b: b.index)[-4:]
    for ob in active_obs:
        if ob.index > n - 1:
            continue
        start = max(ob.index, first)
        if start > n - 1 or (ob.mitigated_at is not None and ob.mitigated_at < first):
            continue
        end_idx = n - 1 + 2
        if ob.top < y_floor or ob.bottom > price_high * 1.15:
            continue
        is_bull = ob.direction == "bullish"
        color = colors["ob_bull"] if is_bull else colors["ob_bear"]
        x0 = start - first - 0.35
        width = (end_idx - start) + 0.7
        rect = Rectangle(
            (x0, ob.bottom), width, ob.top - ob.bottom,
            facecolor=color, edgecolor=color, linewidth=0.9, alpha=0.22, zorder=3,
        )
        ax_price.add_patch(rect)
        ax_price.hlines(ob.mid, x0, x0 + width, color=color, linewidth=0.7, alpha=0.6,
                        linestyle=(0, (2, 3)), zorder=3)

    # liquidity lines
    levels = result.get("liquidity_levels", [])
    drawn_levels = 0
    for lv in levels:
        if lv.last_index < first - 60:
            continue
        if lv.price < y_floor or lv.price > price_high * 1.12:
            continue
        start = max(first, lv.last_index)
        end_abs = lv.swept_at if lv.swept_at is not None else n - 1
        end = min(n - 1, max(end_abs, start))
        if end < first:
            continue
        color = colors["liquidity_buy"] if lv.side == "buy" else colors["liquidity_sell"]
        ax_price.hlines(
            lv.price, start - first - 0.4, end - first + 0.4,
            color=color, linewidth=1.0, linestyle=(0, (1, 2.2)), alpha=0.85, zorder=3,
        )
        drawn_levels += 1
        if drawn_levels >= 16:
            break

    # ------------------------------------------------------------------ candles
    up = view["close"].to_numpy(dtype=float) >= view["open"].to_numpy(dtype=float)
    candle_colors = np.where(up, colors["up"], colors["down"])
    body_span = max(price_high - price_low, 1e-9)
    min_body = body_span * 0.0008
    for i in range(len(view)):
        o, h, l, c = (float(view["open"].iloc[i]), float(view["high"].iloc[i]),
                      float(view["low"].iloc[i]), float(view["close"].iloc[i]))
        col = candle_colors[i]
        ax_price.vlines(i, l, h, color=col, linewidth=0.9, alpha=0.95, zorder=4)
        bottom = min(o, c)
        height = max(abs(c - o), min_body)
        ax_price.add_patch(
            Rectangle((i - 0.31, bottom), 0.62, height, facecolor=col, edgecolor=col,
                      linewidth=0.6, alpha=0.95, zorder=5)
        )

    _price_ylim(ax_price, price_low, price_high)
    if drawn_levels:
        lo, hi = ax_price.get_ylim()
        if hi > price_high:
            # don't let far-away liquidity lines flatten candles
            if hi > price_high + 1.5 * body_span:
                ax_price.set_ylim(lo, price_high + 0.12 * body_span)

    # sweeps
    sweeps = [s for s in result.get("sweeps", []) if first <= s.index < n]
    for sw in sweeps:
        i = sw.index - first
        if sw.side == "buy":
            y = float(view["high"].iloc[i]) + body_span * 0.018
            ax_price.scatter([i], [y], marker="v", s=46, color=colors["liquidity_buy"], edgecolor=colors["ax_bg"],
                             linewidth=0.8, zorder=8)
        else:
            y = float(view["low"].iloc[i]) - body_span * 0.018
            ax_price.scatter([i], [y], marker="^", s=46, color=colors["liquidity_sell"], edgecolor=colors["ax_bg"],
                             linewidth=0.8, zorder=8)

    # signals
    signals = [s for s in result.get("signals", []) if first <= s.index < n]
    for sig in signals:
        i = sig.index - first
        if sig.direction == "long":
            y = float(view["low"].iloc[i]) - body_span * 0.045
            ax_price.annotate(
                "", xy=(i, y), xytext=(i, y - body_span * 0.055),
                arrowprops=dict(arrowstyle="-|>", color=colors["signal_long"], lw=1.6, mutation_scale=12),
                zorder=10,
            )
            ax_price.scatter([i], [y + body_span * 0.004], marker="^", s=16, color=colors["signal_long"], zorder=10)
        else:
            y = float(view["high"].iloc[i]) + body_span * 0.045
            ax_price.annotate(
                "", xy=(i, y), xytext=(i, y + body_span * 0.055),
                arrowprops=dict(arrowstyle="-|>", color=colors["signal_short"], lw=1.6, mutation_scale=12),
                zorder=10,
            )
            ax_price.scatter([i], [y - body_span * 0.004], marker="v", s=16, color=colors["signal_short"], zorder=10)

    # legend + annotations
    legend_handles = [
        Patch(facecolor=colors["ob_bull"], alpha=0.35, edgecolor=colors["ob_bull"], label="Bullish OB"),
        Patch(facecolor=colors["ob_bear"], alpha=0.35, edgecolor=colors["ob_bear"], label="Bearish OB"),
        Patch(facecolor=colors["fvg_bull"], alpha=0.25, edgecolor=colors["fvg_bull"], linestyle="--", label="Bullish FVG"),
        Patch(facecolor=colors["fvg_bear"], alpha=0.25, edgecolor=colors["fvg_bear"], linestyle="--", label="Bearish FVG"),
        Line2D([0], [0], color=colors["liquidity_buy"], lw=1.2, linestyle=(0, (1, 2)), label="Buy-side liquidity"),
        Line2D([0], [0], color=colors["liquidity_sell"], lw=1.2, linestyle=(0, (1, 2)), label="Sell-side liquidity"),
        Line2D([0], [0], marker="^", color=colors["signal_long"], lw=0, markersize=7, label="Long signal"),
        Line2D([0], [0], marker="v", color=colors["signal_short"], lw=0, markersize=7, label="Short signal"),
    ]
    leg = ax_price.legend(
        handles=legend_handles, loc="upper left", ncol=4, fontsize=7.6, frameon=True,
        facecolor=colors["ax_bg"], edgecolor=colors["grid"], framealpha=0.82, borderpad=0.5,
        columnspacing=1.0, handlelength=1.5,
    )
    for text in leg.get_texts():
        text.set_color(colors["text"])

    last_close = float(view["close"].iloc[-1])
    ax_price.axhline(last_close, color=colors["muted"], linewidth=0.6, alpha=0.45, linestyle=":", zorder=1)
    price_tag = ax_price.text(
        1.004, last_close, f"{last_close:,.2f}", transform=ax_price.get_yaxis_transform(),
        color=colors["fig_bg"], fontsize=8, fontweight="bold", va="center", ha="left",
        bbox=dict(boxstyle="round,pad=0.28", facecolor=colors["muted"], edgecolor="none"), clip_on=False,
    )
    price_tag.set_clip_on(False)

    # ------------------------------------------------------------------ volume
    vol = view["volume"].to_numpy(dtype=float)
    vol_ma = df["volume"].rolling(20, min_periods=1).mean().iloc[first:].to_numpy(dtype=float)
    ax_vol.bar(x, vol, width=0.66, color=candle_colors, alpha=0.42, zorder=3)
    ax_vol.plot(x, vol_ma, color=colors["muted"], linewidth=0.9, alpha=0.9, zorder=4)
    ax_vol.set_ylabel("Volume", color=colors["muted"], fontsize=8.5)
    ax_vol.tick_params(labelbottom=False)
    ax_vol.grid(axis="x", visible=False)
    ax_vol.margins(x=0.008)

    # ------------------------------------------------------------------ confluence score
    score = pd.to_numeric(view["score"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
    threshold = float(cfg.get("confluence_threshold", 0.55))
    ax_score.axhline(0.0, color=colors["grid"], linewidth=0.9, zorder=1)
    ax_score.axhline(threshold, color=colors["signal_long"], linewidth=0.9, linestyle="--", alpha=0.65, zorder=1)
    ax_score.axhline(-threshold, color=colors["signal_short"], linewidth=0.9, linestyle="--", alpha=0.65, zorder=1)
    ax_score.fill_between(x, score, threshold, where=score >= threshold, color=colors["signal_long"], alpha=0.22, step="mid", zorder=2)
    ax_score.fill_between(x, score, -threshold, where=score <= -threshold, color=colors["signal_short"], alpha=0.22, step="mid", zorder=2)
    ax_score.plot(x, score, color=colors["score"], linewidth=1.25, zorder=4, label="Confluence score")
    long_x = [s.index - first for s in signals if s.direction == "long"]
    short_x = [s.index - first for s in signals if s.direction == "short"]
    long_y = [float(score[int(i)]) for i in long_x] if long_x else []
    short_y = [float(score[int(i)]) for i in short_x] if short_x else []
    if long_x:
        ax_score.scatter(long_x, long_y, marker="^", s=34, color=colors["signal_long"], edgecolor=colors["ax_bg"], linewidth=0.7, zorder=6)
    if short_x:
        ax_score.scatter(short_x, short_y, marker="v", s=34, color=colors["signal_short"], edgecolor=colors["ax_bg"], linewidth=0.7, zorder=6)
    ax_score.set_ylim(-1.08, 1.08)
    ax_score.set_yticks([-1, -threshold, 0, threshold, 1])
    ax_score.set_yticklabels(["-1", f"-{threshold:.2f}", "0", f"+{threshold:.2f}", "+1"], fontsize=8)
    ax_score.set_ylabel("Confluence", color=colors["muted"], fontsize=8.5)
    ax_score.text(
        0.006, 0.92, f"score {score[-1]:+.2f}  ·  zone {str(view['zone'].iloc[-1]).upper() if 'zone' in view else 'n/a'}",
        transform=ax_score.transAxes, fontsize=8.2, color=colors["muted"], va="top", ha="left",
    )
    ax_score.grid(axis="x", visible=False)
    ax_score.margins(x=0.008)

    # x axis ticks as dates
    ts = pd.to_datetime(view["timestamp"], utc=True)
    tick_count = min(8, max(2, window // 22))
    tick_pos = np.linspace(0, len(view) - 1, tick_count).round().astype(int)
    tick_labels = [ts.iloc[i].strftime("%d %b\n%H:%M") for i in tick_pos]
    ax_score.set_xticks(tick_pos)
    ax_score.set_xticklabels(tick_labels, fontsize=8)
    ax_price.tick_params(labelbottom=False)
    ax_vol.tick_params(labelbottom=False)

    # ------------------------------------------------------------------ titles
    symbol = meta.get("symbol", "UNKNOWN")
    ltf, htf = meta.get("ltf", cfg.get("ltf", "?")), meta.get("htf", cfg.get("htf", "?"))
    win_rate = float(stats.get("win_rate", 0.0)) * 100.0
    pf = stats.get("profit_factor", 0.0)
    pf_text = "∞" if isinstance(pf, float) and np.isinf(pf) else f"{pf:.2f}"
    fig.text(
        0.055, 0.962, "HTF TRADING SUITE", fontsize=10.5, fontweight="bold",
        color=colors["up"] if theme == "dark" else colors["up"], va="center",
    )
    fig.text(
        0.055, 0.935, f"{symbol}  ·  {ltf} → {htf}  ·  Higher-Timeframe Confluence Map",
        fontsize=17, fontweight="bold", color=colors["text"], va="center",
    )
    subtitle = (
        f"Anti-repaint merge  |  {summary.get('n_bars', n):,} LTF bars  ·  {summary.get('n_htf_bars', 0)} HTF bars  ·  "
        f"{summary.get('n_signals', 0)} signals  ·  {summary.get('n_trades', 0)} trades  |  "
        f"Win {win_rate:.1f}%  ·  PF {pf_text}  ·  Net {float(stats.get('net_pnl_pct', 0.0)):+.2f}%  ·  "
        f"Max DD {float(stats.get('max_drawdown_pct', 0.0)):.2f}%  ·  Sharpe {float(stats.get('sharpe', 0.0)):.2f}"
    )
    fig.text(0.055, 0.908, subtitle, fontsize=8.8, color=colors["muted"], va="center")
    fig.text(
        0.975, 0.962, f"run {meta.get('run_id', result.get('run_id', ''))[:12]}  ·  v{meta.get('version', '')}",
        fontsize=8.5, color=colors["muted"], ha="right", va="center",
    )
    # thin accent rule
    accent = Line2D([0.055, 0.975], [0.897, 0.897], transform=fig.transFigure,
                    color=colors["up"], linewidth=1.2, alpha=0.8)
    fig.add_artist(accent)

    if path is None:
        path = "htf_chart.png"
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=dpi, facecolor=colors["fig_bg"], edgecolor="none", bbox_inches="tight", pad_inches=0.25)
    plt.close(fig)
    return out


__all__ = ["plot_analysis", "THEMES"]
