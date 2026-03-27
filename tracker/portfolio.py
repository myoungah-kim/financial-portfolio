"""
Portfolio aggregation layer + SQLite history.

Responsibilities:
  1. Call both API clients (KIS + CODEF/Mirae)
  2. Enrich holdings with sector data
  3. Compute portfolio weights (% allocation)
  4. Save each fetch as a timestamped snapshot to SQLite
  5. Load history from SQLite for the history chart

SQLite file: data/portfolio_history.db (auto-created on first run)
"""

import os
import sqlite3
from datetime import datetime
from typing import Optional

from tracker.kis_client    import get_holdings as kis_holdings_api   # disabled; kept for reference
from tracker.codef_client  import get_holdings as codef_holdings
from tracker.sector_mapper import enrich_with_sectors

# Absolute path so SQLite can be found regardless of cwd
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DB_FILE      = os.path.join(_PROJECT_ROOT, "data", "portfolio_history.db")


# ── SQLite helpers ────────────────────────────────────────────────────────────

def _get_conn() -> sqlite3.Connection:
    """Open the SQLite database, creating it and its parent directory if needed."""
    os.makedirs(os.path.dirname(_DB_FILE), exist_ok=True)
    conn = sqlite3.connect(_DB_FILE)
    conn.row_factory = sqlite3.Row  # allows accessing columns by name (row["ticker"])
    return conn


def _ensure_table(conn: sqlite3.Connection) -> None:
    """Create the snapshots table if it doesn't already exist."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS snapshots (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            ts       TEXT    NOT NULL,   -- ISO 8601 datetime of the fetch
            account  TEXT    NOT NULL,   -- "KIS" or "Mirae"
            ticker   TEXT    NOT NULL,
            name     TEXT,
            quantity REAL,
            price    REAL,               -- current market price at time of snapshot
            value    REAL,               -- total position value (qty × price)
            currency TEXT
        )
    """)
    conn.commit()


def save_snapshot(holdings: list[dict]) -> None:
    """
    Insert one row per holding into the snapshots table.
    Called automatically after each successful fetch_all().
    """
    ts   = datetime.now().isoformat(timespec="seconds")  # e.g. "2026-03-09T17:05:00"
    conn = _get_conn()
    _ensure_table(conn)

    rows = [
        (
            ts,
            h["account"],
            h["ticker"],
            h.get("name", ""),
            h.get("quantity", 0),
            h.get("current_price", 0),
            h.get("current_value", 0),
            h.get("currency", "KRW"),
        )
        for h in holdings
    ]

    conn.executemany(
        "INSERT INTO snapshots (ts, account, ticker, name, quantity, price, value, currency) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    conn.close()


def load_history() -> list[dict]:
    """
    Load the history of total portfolio value over time from SQLite.

    Returns a list of dicts, one per snapshot timestamp:
    [
        {"ts": "2026-03-09T17:05:00", "KIS": 12300.0, "Mirae": 28450000, "Total": ...},
        ...
    ]
    Used by the history line chart in app.py.
    """
    conn = _get_conn()
    _ensure_table(conn)

    # Aggregate total value per (ts, account) — the history chart rolls up per snapshot
    rows = conn.execute("""
        SELECT ts, account, SUM(value) as total_value
        FROM snapshots
        GROUP BY ts, account
        ORDER BY ts ASC
    """).fetchall()
    conn.close()

    # Pivot into a list of {ts, KIS, Mirae, Total} dicts for easy charting
    pivot: dict[str, dict] = {}
    for row in rows:
        ts = row["ts"]
        if ts not in pivot:
            pivot[ts] = {"ts": ts, "KIS": 0.0, "Mirae": 0.0}
        pivot[ts][row["account"]] = row["total_value"]

    # Compute Total = KIS + Mirae for each timestamp
    result = []
    for ts, entry in pivot.items():
        entry["Total"] = entry["KIS"] + entry["Mirae"]
        result.append(entry)

    return result


# ── Weight computation ─────────────────────────────────────────────────────────

def _compute_weights(holdings: list[dict]) -> list[dict]:
    """
    Fill in the 'weight' field for each holding as % of total combined portfolio value.
    KRW and USD values are summed as-is (no currency conversion per user preference).
    """
    total = sum(h.get("current_value", 0) for h in holdings)
    for h in holdings:
        val = h.get("current_value", 0)
        h["weight"] = round((val / total * 100), 2) if total else 0.0
    return holdings


# ── Main entry point ──────────────────────────────────────────────────────────

def fetch_all() -> tuple[list[dict], list[str], list[dict]]:
    """
    Fetch holdings from all brokerages configured in .env via CODEF,
    enrich with sectors and weights, then save a snapshot to SQLite.

    To add a new brokerage, add CODEF_<NAME>_ORG_CODE + CODEF_<NAME>_CONNECTED_ID
    to .env — no code changes needed.

    Returns:
        (holdings, errors, deposits)
        - holdings: normalized holding dicts (may be partial if one brokerage fails)
        - errors:   human-readable error strings for any failed brokerages
        - deposits: list of {"account", "deposit", "currency"} dicts (예수금 per brokerage)
    """
    holdings: list[dict] = []
    errors:   list[str]  = []
    deposits: list[dict] = []

    try:
        holdings, deposits = codef_holdings()
    except Exception as exc:
        errors.append(f"CODEF: {exc}")

    if not holdings:
        # Nothing fetched — return early, don't save an empty snapshot
        return holdings, errors, deposits

    # Enrich with sector classification (uses cache + yfinance + manual overrides)
    holdings = enrich_with_sectors(holdings)

    # Compute portfolio weight for each position
    holdings = _compute_weights(holdings)

    # Persist this snapshot to SQLite history
    save_snapshot(holdings)

    return holdings, errors, deposits


def get_summary(holdings: list[dict]) -> dict:
    """
    Compute top-level summary metrics for the KPI cards in app.py.

    Returns:
    {
        "total_value_krw": 28_450_000,
        "total_value_usd": 12_300.0,
        "total_invested_krw": 26_000_000,
        "total_invested_usd": 11_000.0,
        "profit_krw": 2_450_000,
        "profit_usd": 1_300.0,
        "gain_pct_krw": 9.42,
        "gain_pct_usd": 11.82,
    }
    """
    krw = [h for h in holdings if h.get("currency") == "KRW"]
    usd = [h for h in holdings if h.get("currency") == "USD"]

    def _sum(rows, field):
        return sum(r.get(field, 0) for r in rows)

    def _gain_pct(value, invested):
        return round((value - invested) / invested * 100, 2) if invested else 0.0

    tv_krw  = _sum(krw, "current_value")
    inv_krw = _sum(krw, "invested")
    tv_usd  = _sum(usd, "current_value")
    inv_usd = _sum(usd, "invested")

    return {
        "total_value_krw":    tv_krw,
        "total_value_usd":    tv_usd,
        "total_invested_krw": inv_krw,
        "total_invested_usd": inv_usd,
        "profit_krw":         tv_krw - inv_krw,
        "profit_usd":         tv_usd - inv_usd,
        "gain_pct_krw":       _gain_pct(tv_krw, inv_krw),
        "gain_pct_usd":       _gain_pct(tv_usd, inv_usd),
    }
