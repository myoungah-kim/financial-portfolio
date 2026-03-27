"""
Sector lookup for portfolio holdings.

Neither KIS nor CODEF provides sector classification in their holdings APIs.
This module:
  1. Tries yfinance to get the sector for each ticker
  2. Falls back to a manual mapping in config.yaml for known Korean tickers
  3. Caches all results in data/sector_cache.json (refreshed every 30 days)
     to avoid slow repeated yfinance calls on every dashboard load
"""

import json
import os
import yaml
from datetime import datetime, timedelta

import yfinance as yf

# Absolute paths so this works from any cwd (e.g. when called from Streamlit)
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CACHE_FILE   = os.path.join(_PROJECT_ROOT, "data", "sector_cache.json")
_CONFIG_FILE  = os.path.join(_PROJECT_ROOT, "tracker", "config.yaml")


def _load_config() -> dict:
    """Load tracker/config.yaml for manual sector overrides and TTL setting."""
    with open(_CONFIG_FILE, "r") as f:
        return yaml.safe_load(f)


def _load_cache() -> dict:
    """
    Load the sector cache from disk.
    Schema: { "AAPL": {"sector": "Technology", "cached_at": "2026-03-09"}, ... }
    """
    if not os.path.exists(_CACHE_FILE):
        return {}
    try:
        with open(_CACHE_FILE, "r") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def _save_cache(cache: dict) -> None:
    """Write the sector cache to disk."""
    os.makedirs(os.path.dirname(_CACHE_FILE), exist_ok=True)
    with open(_CACHE_FILE, "w") as f:
        json.dump(cache, f, indent=2)


def _is_stale(cached_at: str, ttl_days: int) -> bool:
    """Return True if the cached entry is older than ttl_days."""
    try:
        cached_date = datetime.strptime(cached_at, "%Y-%m-%d").date()
        return (datetime.now().date() - cached_date) > timedelta(days=ttl_days)
    except (ValueError, TypeError):
        return True  # treat unparseable dates as stale


def _lookup_yfinance(ticker: str) -> str:
    """
    Try to get sector from yfinance.
    Returns the sector string, or "Unknown" if yfinance can't find it.
    """
    try:
        info = yf.Ticker(ticker).info
        return info.get("sector") or "Unknown"
    except Exception:
        # yfinance can fail for Korean tickers (.KS) or rate-limit; fail gracefully
        return "Unknown"


def get_sector(ticker: str) -> str:
    """
    Return the sector for a ticker, using cache → manual override → yfinance.

    Lookup priority:
      1. In-memory/disk cache (if not stale)
      2. Manual override in config.yaml (for known Korean tickers)
      3. yfinance live lookup (result is then cached)
    """
    config   = _load_config()
    ttl_days = config.get("sector", {}).get("cache_ttl_days", 30)
    manual   = config.get("korean_sectors", {})

    # Check manual override first — these are authoritative and never stale
    if ticker in manual:
        return manual[ticker]

    # Check disk cache
    cache = _load_cache()
    if ticker in cache:
        entry = cache[ticker]
        if not _is_stale(entry.get("cached_at", ""), ttl_days):
            return entry["sector"]  # cache hit

    # Cache miss or stale — fetch from yfinance
    sector = _lookup_yfinance(ticker)

    # Write result back to cache with today's date
    cache[ticker] = {"sector": sector, "cached_at": str(datetime.now().date())}
    _save_cache(cache)

    return sector


def enrich_with_sectors(holdings: list[dict]) -> list[dict]:
    """
    Add 'sector' field to each holding dict in-place.
    Batches cache loads/saves for efficiency rather than hitting disk per ticker.
    """
    config   = _load_config()
    ttl_days = config.get("sector", {}).get("cache_ttl_days", 30)
    manual   = config.get("korean_sectors", {})

    cache   = _load_cache()
    updated = False  # track whether we need to write the cache back to disk

    for holding in holdings:
        ticker = holding.get("ticker", "")
        if not ticker:
            holding["sector"] = "Unknown"
            continue

        # Priority 1: manual override (always up to date)
        if ticker in manual:
            holding["sector"] = manual[ticker]
            continue

        # Priority 2: valid cache entry
        if ticker in cache:
            entry = cache[ticker]
            if not _is_stale(entry.get("cached_at", ""), ttl_days):
                holding["sector"] = entry["sector"]
                continue

        # Priority 3: live yfinance lookup
        sector = _lookup_yfinance(ticker)
        holding["sector"] = sector
        cache[ticker] = {"sector": sector, "cached_at": str(datetime.now().date())}
        updated = True

    # Only write to disk if we fetched any new sectors (avoid unnecessary I/O)
    if updated:
        _save_cache(cache)

    return holdings
