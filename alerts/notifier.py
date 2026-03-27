"""
Slack Incoming Webhook sender.

Sends color-coded Block Kit messages:
  - Golden Cross → green left bar  (#2ECC71)
  - Dead Cross   → red left bar    (#E74C3C)

Requires SLACK_WEBHOOK_URL in .env (loaded automatically via python-dotenv).
Uses requests (already installed) — no slack-sdk needed.
"""

import os
import requests
from dotenv import load_dotenv

# Load .env from project root regardless of cwd (important for cron)
# __file__ gives us the absolute path to this file, so we can find the project root reliably
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_PROJECT_ROOT, ".env"))

# Read the webhook URL once at import time; send_signal() will check it's not empty
_WEBHOOK_URL = os.environ.get("SLACK_WEBHOOK_URL", "")

# Visual metadata per signal type — drives colors, labels, and emojis in the message
# VIX spike uses its own payload builder (_build_vix_payload) and is not in this dict
_SIGNAL_META = {
    "golden_cross": {
        "title":  "GOLDEN CROSS",
        "action": "BUY signal",
        "color":  "#2ECC71",   # green sidebar in Slack
        "icon":   ":chart_with_upwards_trend:",
    },
    "dead_cross": {
        "title":  "DEAD CROSS",
        "action": "SELL signal",
        "color":  "#E74C3C",   # red sidebar in Slack
        "icon":   ":chart_with_downwards_trend:",
    },
}


def _build_payload(s: dict) -> dict:
    """
    Build a Slack Block Kit attachment payload.

    Rendered layout in Slack:
    ┌─ [colored bar] ──────────────────────────────────┐
    │  GOLDEN CROSS  :chart_with_upwards_trend:         │
    │  *AAPL*  •  BUY signal  •  2026-03-09             │
    │  ─────────────────────────────────────────────    │
    │  Price $178.52        MA20  175.31                 │
    │  MA60  172.18         BB Midline  176.44           │
    │  Volume  52,000,000  (avg 45,000,000 · above avg)  │
    └───────────────────────────────────────────────────┘
    """
    # Look up display metadata for this signal type (golden_cross or dead_cross)
    meta = _SIGNAL_META[s["signal"]]

    # Volume context: label whether today's volume is above or below the rolling average
    vol_tag   = "above avg" if s["volume"] > s["avg_volume"] else "below avg"
    # Volume ratio (e.g. 1.2x) gives a sense of how much above/below average it is
    vol_ratio = s["volume"] / s["avg_volume"] if s["avg_volume"] else 0

    return {
        "attachments": [
            {
                # The colored left sidebar — green for buy, red for sell
                "color": meta["color"],
                "blocks": [
                    # Block 1 — Header: signal name + emoji
                    {
                        "type": "header",
                        "text": {
                            "type": "plain_text",
                            "text": f"{meta['title']}  {meta['icon']}",
                            "emoji": True,  # allow Slack emoji codes like :chart_with_upwards_trend:
                        },
                    },
                    # Block 2 — Subtitle: ticker, action type, and date
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": (
                                f"*{s['ticker']}*  •  {meta['action']}  •  {s['date']}"
                            ),
                        },
                    },
                    # Block 3 — Visual separator line
                    {"type": "divider"},
                    # Block 4 — Data fields grid: price, MAs, BB midline, volume
                    {
                        "type": "section",
                        "fields": [
                            # Current closing price
                            {
                                "type": "mrkdwn",
                                "text": f"*Price*\n${s['price']:,.2f}",
                            },
                            # Fast moving average value (e.g. MA20)
                            {
                                "type": "mrkdwn",
                                "text": f"*{s['fast_label']}*\n{s['ma_fast']:,.2f}",
                            },
                            # Slow moving average value (e.g. MA60)
                            {
                                "type": "mrkdwn",
                                "text": f"*{s['slow_label']}*\n{s['ma_slow']:,.2f}",
                            },
                            # Bollinger Band midline (20-day SMA of close)
                            {
                                "type": "mrkdwn",
                                "text": f"*BB Midline*\n{s['bb_mid']:,.2f}",
                            },
                            # Volume with comparison to rolling average
                            {
                                "type": "mrkdwn",
                                "text": (
                                    f"*Volume*\n{s['volume']:,}\n"
                                    f"_(avg {s['avg_volume']:,} · "
                                    f"{vol_ratio:.1f}x · {vol_tag})_"
                                ),
                            },
                        ],
                    },
                ],
            }
        ]
    }


def _build_vix_payload(s: dict, long_term_tickers: list[str]) -> dict:
    """
    Build a Slack Block Kit payload for a VIX spike alert.

    Rendered layout in Slack:
    ┌─ [orange bar] ────────────────────────────────────┐
    │  VIX SPIKE  :warning:                              │
    │  Fear Index crossed 30 — 2026-03-09                │
    │  ─────────────────────────────────────────────     │
    │  VIX Now  32.5          Threshold  30.0            │
    │  Action: Accumulate long-term holdings             │
    │  Tickers: SPY · BND · VYM · SCHD                  │
    └────────────────────────────────────────────────────┘
    """
    # Comma-separated ticker list for display (e.g. "SPY · BND · VYM · SCHD")
    tickers_str = "  ·  ".join(long_term_tickers)

    return {
        "attachments": [
            {
                # Orange sidebar — distinct from green (buy) and red (sell) signals
                "color": "#F39C12",
                "blocks": [
                    # Block 1 — Header with warning icon
                    {
                        "type": "header",
                        "text": {
                            "type": "plain_text",
                            "text": "VIX SPIKE  :warning:",
                            "emoji": True,
                        },
                    },
                    # Block 2 — Subtitle: what happened and when
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"*Fear Index crossed {s['threshold']:.0f}*  •  {s['date']}",
                        },
                    },
                    {"type": "divider"},
                    # Block 3 — VIX level fields
                    {
                        "type": "section",
                        "fields": [
                            # Today's VIX closing value
                            {
                                "type": "mrkdwn",
                                "text": f"*VIX Now*\n{s['vix']:.2f}",
                            },
                            # The threshold that was breached
                            {
                                "type": "mrkdwn",
                                "text": f"*Threshold*\n{s['threshold']:.0f}",
                            },
                        ],
                    },
                    # Block 4 — Action guidance and affected tickers
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": (
                                f"*Action:* Accumulate long-term holdings\n"
                                f"*Tickers:* {tickers_str}"
                            ),
                        },
                    },
                ],
            }
        ]
    }


def send_vix_signal(signal_data: dict, long_term_tickers: list[str]) -> bool:
    """
    POST a VIX spike alert to Slack. Returns True on success, False on failure.
    """
    # Guard: webhook URL must be set in .env before this will work
    if not _WEBHOOK_URL:
        print("ERROR: SLACK_WEBHOOK_URL not set in .env")
        return False

    payload = _build_vix_payload(signal_data, long_term_tickers)
    try:
        # Send JSON payload to Slack; timeout=10s prevents hanging the cron job
        response = requests.post(_WEBHOOK_URL, json=payload, timeout=10)
    except requests.RequestException as e:
        print(f"ERROR: Slack request failed for VIX spike: {e}")
        return False

    # Slack returns HTTP 200 with body "ok" on success; anything else is an error
    if response.status_code != 200:
        print(f"ERROR: Slack webhook returned {response.status_code} for VIX spike: {response.text}")
        return False

    return True


def send_signal(signal_data: dict) -> bool:
    """
    POST the signal to Slack. Returns True on success, False on failure.
    Errors are printed so they appear in cron logs.
    """
    # Guard: webhook URL must be set in .env before this will work
    if not _WEBHOOK_URL:
        print("ERROR: SLACK_WEBHOOK_URL not set in .env")
        return False

    payload = _build_payload(signal_data)
    try:
        # Send JSON payload to Slack; timeout=10s prevents hanging the cron job
        response = requests.post(_WEBHOOK_URL, json=payload, timeout=10)
    except requests.RequestException as e:
        # Network error, DNS failure, timeout, etc.
        print(f"ERROR: Slack request failed for {signal_data['ticker']}: {e}")
        return False

    # Slack returns HTTP 200 with body "ok" on success; anything else is an error
    if response.status_code != 200:
        print(
            f"ERROR: Slack webhook returned {response.status_code} "
            f"for {signal_data['ticker']}: {response.text}"
        )
        return False

    return True
