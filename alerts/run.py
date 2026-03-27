"""
Daily signal scan — cron entry point.

Reads config.yaml, checks every ticker for Golden/Dead Cross signals,
sends Slack alerts for new signals (duplicate suppression via state.json).

Usage (manual test):
    .venv/bin/python alerts/run.py

Cron (Mon-Fri 5:05 PM local time, after US market close):
    5 17 * * 1-5  /path/to/.venv/bin/python /path/to/alerts/run.py >> /path/to/logs/alerts.log 2>&1
"""

import sys
import os
import logging
import yaml
from datetime import datetime

# ── Path setup ───────────────────────────────────────────────────────────────
# Derive the absolute project root from this file's location.
# This is required when cron runs the script — cron does NOT set cwd to the
# project folder, so relative imports would fail without this.
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _PROJECT_ROOT)  # ensures "from alerts.signals import ..." works in cron

from alerts.signals  import detect_signal, detect_vix_spike
from alerts.notifier import send_signal, send_vix_signal
from alerts.state    import is_duplicate, record_signal

# ── Logging ──────────────────────────────────────────────────────────────────
# Write to both a persistent log file (for history) and stdout (for cron email / terminal)
_LOG_DIR  = os.path.join(_PROJECT_ROOT, "logs")
_LOG_FILE = os.path.join(_LOG_DIR, "alerts.log")
os.makedirs(_LOG_DIR, exist_ok=True)  # create logs/ directory if it doesn't exist yet

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    handlers=[
        logging.FileHandler(_LOG_FILE),    # persistent file for reviewing past runs
        logging.StreamHandler(sys.stdout), # visible in terminal / cron email output
    ],
)
log = logging.getLogger(__name__)


def _load_config() -> dict:
    # Load alerts/config.yaml — the single place to edit tickers and MA parameters
    config_path = os.path.join(_PROJECT_ROOT, "alerts", "config.yaml")
    with open(config_path, "r") as f:
        return yaml.safe_load(f)


def _ma_params(ticker: str, config: dict) -> tuple[int, int]:
    """Return (fast_ma, slow_ma) — SPY gets 50/200, everything else 20/60."""
    if ticker == "SPY":
        # SPY tracks the S&P 500 index; the standard cross setup uses longer windows
        return config["spy_config"]["fast_ma"], config["spy_config"]["slow_ma"]
    # All other tickers use the default windows from config
    d = config["defaults"]
    return d["fast_ma"], d["slow_ma"]


def run() -> None:
    log.info(f"=== Scan started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===")

    # Step 1: Load config and flatten the two portfolio buckets into one ticker list
    config = _load_config()
    tickers = (
        config["tickers"].get("long_term",   []) +  # e.g. SPY, BND, VYM, SCHD
        config["tickers"].get("medium_term", [])    # e.g. AAPL, MSFT, NVDA ...
    )

    sent   = 0  # count of successfully delivered Slack alerts this run
    errors = 0  # count of failures (signal errors or Slack delivery failures)

    # Step 2: Check each ticker independently
    for ticker in tickers:
        try:
            # Determine the correct MA windows for this ticker
            fast_ma, slow_ma = _ma_params(ticker, config)
            log.info(f"Checking {ticker:6s}  (MA{fast_ma}/MA{slow_ma}) ...")

            # Step 2a: Run signal detection (downloads fresh data from Yahoo Finance)
            result = detect_signal(
                ticker,
                fast_ma=fast_ma,
                slow_ma=slow_ma,
                bb_window=config["defaults"]["bb_window"],
                volume_window=config["defaults"]["volume_window"],
            )

            # No crossover today → move on to the next ticker
            if result is None:
                log.info(f"  {ticker}: no signal")
                continue

            signal = result["signal"]

            # Step 2b: Deduplication check — don't send the same signal twice in a row
            if is_duplicate(ticker, signal):
                log.info(f"  {ticker}: {signal} suppressed (same as last alert)")
                continue

            # Step 2c: Send the Slack alert
            ok = send_signal(result)
            if ok:
                # Only record the signal in state after a confirmed successful delivery
                record_signal(ticker, signal)
                log.info(f"  {ticker}: {signal} sent")
                sent += 1
            else:
                log.error(f"  {ticker}: Slack delivery failed")
                errors += 1

        except Exception as exc:
            # Catch-all so one broken ticker (e.g. bad data from Yahoo) doesn't
            # abort the entire scan — other tickers still get checked
            log.error(f"  {ticker}: EXCEPTION — {exc}", exc_info=True)
            errors += 1

    # Step 3: VIX spike check — market-wide signal, separate from individual tickers
    # Fires once when VIX crosses above the threshold (e.g. 30), not every day it stays there
    vix_threshold = config["defaults"].get("vix_threshold", 30)
    log.info(f"Checking ^VIX  (threshold: {vix_threshold}) ...")
    try:
        vix_result = detect_vix_spike(threshold=vix_threshold)

        if vix_result is None:
            log.info(f"  ^VIX: no spike (threshold not crossed)")
        elif is_duplicate("^VIX", "vix_spike"):
            log.info(f"  ^VIX: vix_spike suppressed (same as last alert)")
        else:
            # Pass the long-term tickers so the Slack message lists what to accumulate
            long_term = config["tickers"].get("long_term", [])
            ok = send_vix_signal(vix_result, long_term)
            if ok:
                record_signal("^VIX", "vix_spike")
                log.info(f"  ^VIX: vix_spike sent (VIX={vix_result['vix']})")
                sent += 1
            else:
                log.error(f"  ^VIX: Slack delivery failed")
                errors += 1

    except Exception as exc:
        log.error(f"  ^VIX: EXCEPTION — {exc}", exc_info=True)
        errors += 1

    # Step 4: Summary line — useful for quickly scanning the log file
    log.info(f"=== Scan done. Sent: {sent}, Errors: {errors} ===\n")


if __name__ == "__main__":
    run()
