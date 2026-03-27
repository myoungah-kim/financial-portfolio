"""
Deduplication: tracks the last-sent signal per ticker in a JSON file.
Prevents the same signal firing twice in a row for the same ticker.

Schema of data/signal_state.json:
    {"AAPL": "golden_cross", "SPY": "dead_cross", ...}

All paths are absolute (derived from __file__) so cron can find the file
regardless of its working directory.
"""

import json
import os

# Build absolute path to the state file so this works from any cwd (e.g. cron)
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_STATE_FILE   = os.path.join(_PROJECT_ROOT, "data", "signal_state.json")


def _load() -> dict:
    # Return empty dict if the file doesn't exist yet (first-ever run)
    if not os.path.exists(_STATE_FILE):
        return {}
    try:
        with open(_STATE_FILE, "r") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        # If the file is corrupt or unreadable, start fresh rather than crashing
        return {}


def _save(state: dict) -> None:
    # Create the data/ directory if it doesn't exist yet
    os.makedirs(os.path.dirname(_STATE_FILE), exist_ok=True)
    # Write with indent so the file is human-readable for debugging
    with open(_STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def is_duplicate(ticker: str, signal: str) -> bool:
    """Return True if this exact signal was the last one sent for ticker.

    Example: if state.json has {"AAPL": "golden_cross"} and we just detected
    another golden_cross for AAPL, return True → skip sending to avoid spam.
    """
    return _load().get(ticker) == signal


def record_signal(ticker: str, signal: str) -> None:
    """Persist the signal so future runs can detect duplicates.

    Called only after a successful Slack delivery, so state stays in sync
    with what was actually sent.
    """
    state = _load()
    state[ticker] = signal  # overwrite the previous signal for this ticker
    _save(state)
