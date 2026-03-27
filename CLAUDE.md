# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Setup

```bash
cd github-myoungah-kim/financial-portfolio
python3 -m venv .venv
source .venv/bin/activate
pip install yfinance plotly mplfinance nbformat pandas numpy requests alpha_vantage finnhub iexfinance polygon-api-client
```

## Running the Notebook

Open `utils/stocks.ipynb` in Jupyter and run cells sequentially:

```bash
jupyter notebook utils/stocks.ipynb
```

## Project Overview

A Jupyter-notebook-based financial analysis toolkit (`utils/stocks.ipynb`) covering:

- **Candlestick charting** — fetches OHLCV data via `yfinance`, renders with `plotly` and `mplfinance`
- **ETF holdings analysis** — SPY composition breakdown via `yfinance`
- **US SEC company listings** — full 9,729-company dataset from SEC
- **Market cap tracking** — batch fetches from multiple APIs with `time.sleep(0.5)` rate-limiting
- **Kelly Criterion portfolio sizing** — computes optimal position sizes using 1-year daily returns, 4.3% risk-free rate, $10K capital, 25% per-position cap
- **Geographic routing** — logistics distance/duration via NAVER Directions API (unrelated to finance)

## Architecture

The notebook is the entire application — no separate modules, no CLI, no tests. Code is organized as a sequential data pipeline:

1. Imports and API client initialization
2. API connectivity checks
3. Data fetching (Yahoo Finance → Alpha Vantage → FinnHub → IEX → Polygon, depending on cell)
4. Pandas transformations
5. Plotly/mplfinance visualization

## API Keys

Keys are hardcoded in the notebook cells. Required for full functionality:
- **Alpha Vantage** — already present in notebook
- **FinnHub** — replace placeholder `"YOUR_API_KEY"`
- **IEX Cloud** — requires valid token
- **NAVER Maps** — client ID/secret already present in notebook

## Kelly Criterion Parameters (current)

| Parameter | Value |
|-----------|-------|
| Target date | 2026-02-27 |
| Lookback | 1 year daily returns |
| Risk-free rate | 4.3% |
| Total capital | $10,000 |
| Max position | 25% |

---

## Portfolio Tracker (tracker/)

A Streamlit dashboard aggregating Korean brokerage holdings from CODEF API.

### Running the Dashboard

```bash
.venv/bin/streamlit run tracker/app.py
# Opens at http://localhost:8501
```

### Key Files

| File | Purpose |
|------|---------|
| `tracker/app.py` | Streamlit dashboard — all UI logic |
| `tracker/portfolio.py` | Aggregation: calls CODEF, enriches sectors, saves SQLite snapshots. `fetch_all()` returns `(holdings, errors, deposits)` |
| `tracker/codef_client.py` | CODEF API client. `get_holdings()` returns `(all_holdings, deposits)`. Auto-discovers brokerages from `.env` |
| `tracker/sector_mapper.py` | Sector enrichment via yfinance; cached in `data/sector_cache.json` |
| `tracker/kis_client.py` | KIS direct API client (kept for reference, currently disabled) |
| `data/portfolio_history.db` | SQLite snapshot history (auto-created) |

### Dashboard Sections

1. **Summary** — KPI cards: total value, invested, P&L, gain% (KRW + USD separately)
2. **예수금 (Cash Deposit)** — per-account cash balance with % invested / % deposit of total. Only shown if CODEF returns a non-zero deposit value.
3. **Holdings table** — all positions with ₩/$ currency signs, comma-formatted numbers (2 decimal places), color-coded Gain %, "Account Name" column
4. **Allocation** — pie charts by stock and by sector
5. **Portfolio Value Over Time** — line chart from SQLite history

### Normalized Holding Dict

```python
{
    "account":       "MIRAE",        # brokerage label (from .env var name)
    "account_no":    "1234567890",   # actual account number
    "ticker":        "005930",
    "name":          "삼성전자",
    "quantity":      10.0,
    "current_price": 75000.0,
    "avg_price":     70000.0,
    "current_value": 750000.0,
    "invested":      700000.0,
    "profit":        50000.0,
    "gain_pct":      7.14,
    "weight":        8.5,            # filled by portfolio.py
    "sector":        "Technology",   # filled by sector_mapper.py
    "currency":      "KRW",
}
```

### Adding a New Brokerage

Add two lines to `.env` (no code changes needed):
```
CODEF_<NAME>_ORG_CODE=<org_code>
CODEF_<NAME>_CONNECTED_ID=<connected_id>
```
Then run `register_codef_account.py` for one-time credential registration.

### Credentials Required (`.env`)

```
CODEF_CLIENT_ID=
CODEF_CLIENT_SECRET=
CODEF_MIRAE_ORG_CODE=0238
CODEF_MIRAE_CONNECTED_ID=

# KIS (optional, disabled by default)
KIS_APPKEY=
KIS_APPSECRET=
KIS_ACCOUNT_NO=
KIS_ACCOUNT_PROD_CODE=01
KIS_IS_REAL=false
```

### Known Limitations

- 예수금 source: `resDepositReceivedFList` from balance-inquiry response — list of `{resAmount, resAccountCurrency}`. All amounts summed into a single deposit figure.
- KIS integration is wired but requires separate CODEF registration (`CODEF_KIS_CONNECTED_ID`).
- All CODEF accounts assumed to be KRW. Deposits are not currency-converted.
