"""
Signal detection: Golden Cross and Dead Cross.

Rules (from PRD):
  General tickers : fast = MA20, slow = MA60
  SPY             : fast = MA50, slow = MA200

  Golden Cross — BUY : fast MA crosses ABOVE slow MA (unconditional)
  Dead Cross   — SELL: fast MA crosses BELOW slow MA, AND
                       (volume > 20-day avg volume  OR  price < BB midline)

Returns a signal dict, or None if no signal today.
"""

from __future__ import annotations

import pandas as pd
import numpy as np
import yfinance as yf
from typing import Optional


def fetch_ohlcv(ticker: str, period: str = "2y") -> pd.DataFrame:
    """Fetch daily OHLCV data via yfinance (same pattern as stocks.ipynb)."""
    # Download up to 2 years of daily candles — enough history to compute MA200
    df = yf.Ticker(ticker).history(period=period)
    if df.empty:
        raise ValueError(f"No data returned for {ticker}")
    # Remove timezone info from the DatetimeIndex so pandas operations stay simple
    df.index = df.index.tz_localize(None)
    return df


def compute_indicators(
    df: pd.DataFrame,
    fast_ma: int,
    slow_ma: int,
    bb_window: int = 20,
    volume_window: int = 20,
) -> pd.DataFrame:
    """Add indicator columns to a copy of df."""
    # Work on a copy so we never mutate the caller's DataFrame
    df = df.copy()
    close = df["Close"]

    # Fast moving average (e.g. MA20 for stocks, MA50 for SPY)
    df["ma_fast"]    = close.rolling(fast_ma).mean()
    # Slow moving average (e.g. MA60 for stocks, MA200 for SPY)
    df["ma_slow"]    = close.rolling(slow_ma).mean()
    # Bollinger Band midline — same as a 20-day SMA; used to judge if price is "low"
    df["bb_mid"]     = close.rolling(bb_window).mean()
    # Rolling average volume — used to detect abnormal trading activity
    df["avg_volume"] = df["Volume"].rolling(volume_window).mean()
    return df


def detect_vix_spike(threshold: float = 30.0) -> Optional[dict]:
    """
    Check if VIX has just crossed above the fear threshold (default 30).

    Fires only on the crossing moment (prev ≤ threshold AND curr > threshold),
    not every day VIX stays elevated — deduplication in state.py handles the rest.

    Returns a dict on spike, None otherwise:
    {
        "signal":    "vix_spike",
        "vix":       32.5,        # today's VIX closing value
        "threshold": 30.0,        # the configured trigger level
        "date":      "2026-03-09",
    }
    """
    # VIX is traded as the ticker ^VIX on Yahoo Finance; 1 month is enough history
    df = fetch_ohlcv("^VIX", period="1mo")

    # Need at least 2 rows to detect a threshold crossing
    if len(df) < 2:
        return None

    prev_vix = float(df["Close"].iloc[-2])  # yesterday's VIX close
    curr_vix = float(df["Close"].iloc[-1])  # today's VIX close

    # Only fire when VIX crosses UP through the threshold, not while it stays above
    # This prevents the same spike from sending a new alert every single day
    crossed_above = prev_vix <= threshold and curr_vix > threshold
    if not crossed_above:
        return None

    return {
        "signal":    "vix_spike",
        "vix":       round(curr_vix, 2),
        "threshold": threshold,
        "date":      str(df.index[-1].date()),
    }


def detect_signal(
    ticker: str,
    fast_ma: int,
    slow_ma: int,
    bb_window: int = 20,
    volume_window: int = 20,
) -> Optional[dict]:
    """
    Check today's data for a Golden Cross or Dead Cross.

    Returns a dict on signal, None otherwise:
    {
        "ticker":      "AAPL",
        "signal":      "golden_cross" | "dead_cross",
        "price":       178.52,
        "ma_fast":     175.31,
        "ma_slow":     172.18,
        "fast_label":  "MA20",
        "slow_label":  "MA60",
        "volume":      52_000_000,
        "avg_volume":  45_000_000,
        "bb_mid":      176.44,
        "date":        "2026-03-09",
    }
    """
    # Step 1: Download price history and compute all indicators
    df = fetch_ohlcv(ticker)
    df = compute_indicators(df, fast_ma, slow_ma, bb_window, volume_window)

    # Step 2: Drop rows where MAs are NaN (not enough history yet, e.g. first 200 days)
    # Need at least 2 rows with valid MAs to detect a crossover
    valid = df.dropna(subset=["ma_fast", "ma_slow"])
    if len(valid) < 2:
        return None

    # Step 3: Compare yesterday vs today to detect the crossover moment
    prev = valid.iloc[-2]  # yesterday's row
    curr = valid.iloc[-1]  # today's row

    prev_fast, prev_slow = prev["ma_fast"], prev["ma_slow"]
    curr_fast, curr_slow = curr["ma_fast"], curr["ma_slow"]

    # Golden Cross: fast MA was BELOW slow MA yesterday, but is now AT OR ABOVE it
    golden = prev_fast < prev_slow and curr_fast >= curr_slow
    # Dead Cross: fast MA was ABOVE slow MA yesterday, but is now AT OR BELOW it
    dead   = prev_fast > prev_slow and curr_fast <= curr_slow

    # Step 4: Exit early if neither crossover happened today
    if not golden and not dead:
        return None

    # Step 5: Dead Cross extra filter to reduce false signals (가짜 신호 주의)
    # Only fire if EITHER: unusual volume spike OR price already below the BB midline
    if dead:
        vol_spike  = curr["Volume"] > curr["avg_volume"]  # selling pressure confirmed by volume
        below_bb   = curr["Close"]  < curr["bb_mid"]      # price already in weak territory
        if not (vol_spike or below_bb):
            return None  # weak dead cross — skip to avoid overtrading

    # Step 6: Build and return the signal dict (used by notifier and state modules)
    return {
        "ticker":     ticker,
        "signal":     "golden_cross" if golden else "dead_cross",
        "price":      round(float(curr["Close"]), 2),
        "ma_fast":    round(float(curr_fast), 2),
        "ma_slow":    round(float(curr_slow), 2),
        "fast_label": f"MA{fast_ma}",           # e.g. "MA20" or "MA50"
        "slow_label": f"MA{slow_ma}",           # e.g. "MA60" or "MA200"
        "volume":     int(curr["Volume"]),
        "avg_volume": int(curr["avg_volume"]),
        "bb_mid":     round(float(curr["bb_mid"]), 2),
        "date":       str(curr.name.date()),    # curr.name is the DatetimeIndex value
    }
