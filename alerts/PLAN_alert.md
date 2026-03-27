# Slack Stock Signal Alert System

Daily alert system that detects Golden Cross / Dead Cross signals and sends color-coded Slack messages via Incoming Webhook. Runs via macOS cron after market close.

---

## File Structure

```
financial-portfolio/
├── .env                          # SLACK_WEBHOOK_URL (gitignored)
├── alerts/
│   ├── __init__.py               # empty package marker
│   ├── config.yaml               # tickers + MA parameters (edit this to customize)
│   ├── signals.py                # signal detection logic
│   ├── notifier.py               # Slack webhook sender
│   ├── state.py                  # deduplication via JSON
│   └── run.py                    # cron entry point
├── data/
│   └── signal_state.json         # auto-created on first run
└── logs/
    └── alerts.log                # auto-created on first run
```

---

## Signal Rules

| Signal | Tickers | Condition |
|--------|---------|-----------|
| Golden Cross (BUY) | All except SPY | MA20 crosses above MA60 — unconditional |
| Golden Cross (BUY) | SPY | MA50 crosses above MA200 — unconditional |
| Dead Cross (SELL) | All except SPY | MA20 crosses below MA60 **AND** (volume > avg OR price < BB midline) |
| Dead Cross (SELL) | SPY | MA50 crosses below MA200 — same Dead Cross filter |
| VIX Spike (BUY) | Long-term bucket | VIX crosses above 30 — accumulate SPY, BND, VYM, SCHD |

The Dead Cross filter (volume spike OR below BB midline) prevents false signals (가짜 신호 주의).

---

## Configuration (`alerts/config.yaml`)

Edit this file to add/remove tickers — no Python changes needed.

```yaml
defaults:
  fast_ma: 20
  slow_ma: 60
  bb_window: 20
  volume_window: 20

spy_config:
  fast_ma: 50
  slow_ma: 200

tickers:
  long_term:   [SPY, BND, VYM, SCHD]            # 쌀농사 (50%)
  medium_term: [AAPL, MSFT, GOOGL, NVDA, AMZN,  # 장미농사 (30%)
                META, TSLA, JPM, V, ORCL]
```

---

## Architecture

```
run.py  ──load──>  config.yaml
   │
   ├── detect_signal()  ──yfinance──>  Yahoo Finance API
   │       └── compute_indicators(): MA fast/slow, BB midline, avg volume
   │
   ├── is_duplicate()   ──read──>   data/signal_state.json
   │
   ├── send_signal()    ──POST──>   Slack Incoming Webhook
   │       └── Block Kit payload: green (golden) / red (dead)
   │
   └── record_signal()  ──write──>  data/signal_state.json
```

---

## Setup

### 1. Install dependencies

```bash
.venv/bin/pip install python-dotenv pyyaml
```

(Already done. `requests`, `yfinance`, `pandas`, `numpy` were pre-installed.)

### 2. Create a Slack Incoming Webhook

1. Go to [https://api.slack.com/apps](https://api.slack.com/apps) → **Create New App** → From scratch
2. **Features** → **Incoming Webhooks** → Activate → **Add New Webhook to Workspace**
3. Choose a channel (e.g. `#stock-alerts`) → Allow
4. Copy the webhook URL

### 3. Add the webhook URL to `.env`

```
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/T.../B.../xxxx
```

### 4. Manual test run

```bash
.venv/bin/python alerts/run.py
```

Check `logs/alerts.log` for output.

### 5. Install the cron job

Run `crontab -e` and add:

```
5 17 * * 1-5  /Users/mengakim/github-myoungah-kim/financial-portfolio/.venv/bin/python /Users/mengakim/github-myoungah-kim/financial-portfolio/alerts/run.py >> /Users/mengakim/github-myoungah-kim/financial-portfolio/logs/alerts.log 2>&1
```

This runs Mon–Fri at 5:05 PM, after US market close (adjust if not in Eastern timezone).

> **macOS note**: Grant `cron` Full Disk Access in **System Settings → Privacy & Security → Full Disk Access**.

---

## Verification Checklist

- [ ] `SLACK_WEBHOOK_URL` is set in `.env`
- [ ] Manual test run completes without errors: `.venv/bin/python alerts/run.py`
- [ ] Slack channel receives a message (force a signal by temporarily setting `fast_ma` higher than `slow_ma` in config)
- [ ] Second run for same ticker logs "suppressed (same as last alert)" — deduplication working
- [ ] `crontab -l` shows the cron entry
- [ ] Check `logs/alerts.log` the next trading day at ~5:10 PM

---

## Slack Message Format

```
┌─ [colored bar] ──────────────────────────────────┐
│  GOLDEN CROSS  📈                                 │
│  *AAPL*  •  BUY signal  •  2026-03-09             │
│  ─────────────────────────────────────────────    │
│  Price $178.52        MA20  175.31                 │
│  MA60  172.18         BB Midline  176.44           │
│  Volume  52,000,000  (avg 45,000,000 · 1.2x · above avg)  │
└───────────────────────────────────────────────────┘
```

- Golden Cross → green left bar (#2ECC71)
- Dead Cross → red left bar (#E74C3C)

---

## Future Signals (not yet implemented)

From the PRD — planned for later phases:

- **Bollinger Band mean reversion**: price touches lower band → BUY; upper band → partial SELL
- **Trailing Stop**: -5% from recent high → SELL alert
- **Grid Trading**: buy at -3%/-6%/-9% dips, sell at +5%/+10% gains
- **Partial sell levels**: 10% / 20% / 30% profit targets
- **Momentum strategy**: RSI + MACD confirmation for experimental bucket
