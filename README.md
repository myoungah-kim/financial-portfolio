# Financial Portfolio

A personal financial analysis toolkit for Korean and US stock markets, built with Python.

## What's Inside

| Module | Description |
|--------|-------------|
| `utils/stocks.ipynb` | Jupyter notebook for market analysis — candlestick charts, ETF holdings, Kelly Criterion sizing |
| `tracker/` | Streamlit dashboard aggregating Korean brokerage holdings via CODEF API |
| `alerts/` | Signal detection and Slack/notification alerting system |
| `analytics/` | SQL-based analytics using Trino + Hive |

---

## Portfolio Tracker

A real-time dashboard that pulls holdings from Korean brokerages (미래에셋, 한국투자증권, etc.) via the [CODEF API](https://codef.io).

### Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # or install manually — see CLAUDE.md
```

Create a `.env` file:

```env
CODEF_CLIENT_ID=
CODEF_CLIENT_SECRET=
CODEF_URL=https://development.codef.io

# Add one block per brokerage — no code changes needed
CODEF_MIRAE_ORG_CODE=0238
CODEF_MIRAE_CONNECTED_ID=

CODEF_KIS_ORG_CODE=0243
CODEF_KIS_CONNECTED_ID=
```

Register a brokerage (one-time):

```bash
.venv/bin/python tracker/register_codef_account.py
```

Run the dashboard:

```bash
.venv/bin/streamlit run tracker/app.py
```

### Dashboard

- **Summary** — Total value, invested, P&L, gain % (KRW and USD separately)
- **Holdings table** — All positions with color-coded gain %, per account
- **Allocation** — Pie charts by stock and by sector
- **History** — Portfolio value over time (SQLite-backed)

### Adding a New Brokerage

No code changes needed — just add two lines to `.env`:

```env
CODEF_<NAME>_ORG_CODE=<org_code>
CODEF_<NAME>_CONNECTED_ID=<connected_id>
```

Then run `register_codef_account.py` to register credentials with CODEF.

---

## Notebook (`utils/stocks.ipynb`)

Jupyter-based analysis pipeline:

- Candlestick charts via `plotly` and `mplfinance`
- SPY ETF holdings breakdown
- US SEC company dataset (9,729 companies)
- Market cap batch fetching (Yahoo Finance, Alpha Vantage, FinnHub, IEX, Polygon)
- **Kelly Criterion** portfolio sizing — 1-year daily returns, 4.3% risk-free rate, $10K capital, 25% cap per position

```bash
jupyter notebook utils/stocks.ipynb
```

---

## Tech Stack

`Python` · `Streamlit` · `yfinance` · `pandas` · `plotly` · `SQLite` · `CODEF API` · `Trino` · `Hive`
