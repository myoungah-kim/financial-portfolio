# Portfolio Tracker & Viewer

Streamlit dashboard that aggregates holdings from two Korean brokerage accounts — 한국투자증권 (KIS API) and 미래에셋증권 (via CODEF API aggregator) — into a single portfolio view with history tracking.

---

## Why CODEF for 미래에셋증권?

미래에셋증권 does **not** offer a public REST API for retail investors. "M-STOCK" is just the name of their mobile app, not a developer API. CODEF (codef.io) is a Korean financial data aggregator (similar to Plaid in the US) that can pull data from 300+ Korean financial institutions, including brokerages, by securely storing your login credentials and issuing a `connectedId` for future API calls.

---

## File Structure

```
financial-portfolio/
├── tracker/
│   ├── __init__.py           # empty package marker
│   ├── config.yaml           # display settings, sector cache TTL
│   ├── kis_client.py         # 한국투자증권 REST API client
│   ├── codef_client.py       # CODEF API client → 미래에셋증권 holdings
│   ├── sector_mapper.py      # Fetch sector via yfinance, cache locally
│   ├── portfolio.py          # Aggregate both accounts + save to SQLite
│   └── app.py                # Streamlit dashboard entry point
└── data/
    ├── portfolio_history.db  # SQLite: snapshot history (auto-created)
    └── sector_cache.json     # Cached sector lookups (auto-created)
```

---

## Architecture

```
app.py (Streamlit, http://localhost:8501)
   │
   ├── portfolio.fetch_all() ──▶ codef_client.get_holdings()
   │                         │     returns (holdings, deposits)
   │                         ├──▶ sector_mapper.py ──▶ yfinance (sector enrichment)
   │                         └──▶ SQLite DB ──▶ data/portfolio_history.db
   │   (kis_client.py kept for reference but currently disabled)
   │
   └── Dashboard sections:
       ① Summary metrics (total value, invested, P&L, gain% — KRW + USD)
       ② 예수금 (Cash Deposit) — per account: total / invested / cash + percentages
       ③ Holdings table (sortable, color-coded Gain %, formatted with ₩/$ signs)
       ④ Allocation pie charts (by stock, by sector)
       ⑤ Portfolio value history (line chart)
```

---

## Dashboard Layout

```
┌─ Sidebar ──────────────┐  ┌─ Main ─────────────────────────────────────┐
│  [🔄 Refresh]          │  │  Summary                                   │
│                        │  │  ₩28,450,000 / $12,300  (total value)      │
│  View:                 │  │  P&L: +₩2,100,000 (+8.2%) / +$300 (+2.5%) │
│  ○ All Accounts        │  │  Invested: ₩26,350,000 / $11,000           │
│  ○ KIS (한국투자)      │  ├────────────────────────────────────────────┤
│  ○ Mirae (미래에셋)    │  │  예수금 (Cash Deposit)    [per account]    │
│                        │  │  Total: ₩31,450,000                        │
│  Last updated:         │  │  Invested: ₩28,450,000   90.5% of total   │
│  2026-03-09 17:05      │  │  예수금: ₩3,000,000       9.5% of total   │
│                        │  ├────────────────────────────────────────────┤
│                        │  │  Holdings Table                            │
│                        │  │  Acct Name│Ticker│Qty│Price│Avg Cost│Value │
│                        │  │  P&L │ Gain% │ Weight% │ Sector │ CCY     │
│                        │  │  (₩/$ signs, comma-formatted, 2 decimals) │
│                        │  ├──────────────────┬─────────────────────────┤
│                        │  │  By Stock        │  By Sector              │
│                        │  │  [Pie chart]     │  [Pie chart]            │
│                        │  ├────────────────────────────────────────────┤
│                        │  │  Portfolio Value Over Time                 │
│                        │  │  [Line chart — KIS / Mirae / Total]        │
└────────────────────────┘  └────────────────────────────────────────────┘
```

---

## Normalized Holding Schema

`codef_client._normalize()` produces a common dict; `portfolio.py` fills in `weight` and `sector`:

```python
{
    "account":       "MIRAE" | "KIS",       # brokerage label from .env var name
    "account_no":    "1234567890",           # actual account number from CODEF
    "ticker":        "AAPL" | "005930",
    "name":          "Apple Inc." | "삼성전자",
    "quantity":      100.0,
    "current_price": 178.52,
    "avg_price":     160.00,
    "current_value": 17852.00,   # quantity × current_price
    "invested":      16000.00,   # quantity × avg_price
    "profit":        1852.00,    # current_value − invested
    "gain_pct":      11.58,      # profit / invested × 100
    "weight":        8.5,        # % of total combined portfolio value (filled by portfolio.py)
    "sector":        "Technology",           # filled by sector_mapper.py
    "currency":      "USD" | "KRW",
}
```

## Deposit Schema

`codef_client.get_holdings()` also returns a separate deposits list:

```python
[
    {"account": "MIRAE", "deposit": 3000000.0, "currency": "KRW"},
    {"account": "KIS",   "deposit": 500000.0,  "currency": "KRW"},
]
```

The 예수금 section in the dashboard computes:
- `total = sum(current_value for holdings) + deposit`
- `% invested = invested_val / total × 100`
- `% deposit  = deposit / total × 100`

---

## SQLite History Schema

Every time you click Refresh, a snapshot of all holdings is saved:

```sql
CREATE TABLE snapshots (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,   -- ISO 8601 timestamp, e.g. "2026-03-09T17:05:00"
    account    TEXT NOT NULL,   -- "KIS" or "Mirae"
    ticker     TEXT NOT NULL,
    name       TEXT,
    quantity   REAL,
    price      REAL,            -- current price at time of snapshot
    value      REAL,            -- total value at time of snapshot
    currency   TEXT             -- "KRW" or "USD"
);
```

The history line chart rolls up `SUM(value)` per `ts` per `account` to show portfolio value over time.

---

## Setup: Credentials You Need

### Step 1 — KIS Developers (한국투자증권)

1. Go to [https://apiportal.koreainvestment.com](https://apiportal.koreainvestment.com) → **이용신청**
2. Register a new app → receive `appkey` and `appsecret`
3. Also register for **모의투자 (paper trading)** testbed — lets you test safely before using your real account
4. Add to `.env`:
   ```
   KIS_APPKEY=your_appkey
   KIS_APPSECRET=your_appsecret
   KIS_ACCOUNT_NO=your_8digit_account_number
   KIS_ACCOUNT_PROD_CODE=01
   KIS_IS_REAL=false    # switch to true when ready for real account
   ```

KIS endpoints:
- **Testbed**: `https://openapivts.koreainvestment.com:29443`
- **Real trading**: `https://openapi.koreainvestment.com:9443`

### Step 2 — CODEF API (for 미래에셋증권)

1. Go to [https://codef.io](https://codef.io) → sign up → get `client_id` and `client_secret`
2. **Verify 미래에셋증권 is in the supported institutions list**: [https://developer.codef.io/products/stock/overview](https://developer.codef.io/products/stock/overview)
3. Register your 미래에셋증권 login credentials via CODEF API → receive a `connectedId`
4. Add to `.env`:
   ```
   CODEF_CLIENT_ID=your_client_id
   CODEF_CLIENT_SECRET=your_client_secret
   CODEF_MIRAE_CONNECTED_ID=your_connected_id
   ```

> **Security note**: CODEF encrypts your brokerage credentials with RSA before storing. Your raw password is never stored in plaintext by CODEF. The `connectedId` is an opaque token that represents your registered credentials.

---

## API Flow Details

### KIS API
```
POST /oauth2/tokenP   (appkey + appsecret)
  → access_token  (valid 24h)

GET /uapi/domestic-stock/v1/trading/inquire-balance   TR_ID: TTTC8434R
  → Korean stock holdings (list of up to 20; paginate if more)

GET /uapi/overseas-stock/v1/trading/inquire-balance   TR_ID: TTTS3012R
  → US/overseas stock holdings
```

### CODEF API
```
POST https://oauth.codef.io/oauth/token   (client_id + client_secret)
  → access_token  (valid 1 week)

POST /v1/kr/stock/a/account/account-list
  body: { organization, connectedId }
  → list of accounts (resAccount, resValuationAmt, ...)

POST /v1/kr/stock/a/account/balance-inquiry
  body: { organization, connectedId, account }
  → data.resItemList  — individual stock holdings
  → data.resDepositReceivedFList — 예수금 list [{resAmount, resAccountCurrency}]; amounts summed for total deposit
```

### Sector Data
- Neither KIS nor CODEF provides sector classification
- `sector_mapper.py` calls `yf.Ticker(ticker).info.get("sector")`
- Results cached in `data/sector_cache.json` (refreshed monthly) to avoid slow repeated lookups
- For Korean tickers (`.KS`) that yfinance doesn't know: defaults to "Unknown"

---

## Installation

```bash
# Already installed:
#   yfinance, pandas, numpy, plotly, requests, python-dotenv, pyyaml

# New packages:
.venv/bin/pip install streamlit pykis cryptography
```

## Run

```bash
.venv/bin/streamlit run tracker/app.py
# Opens at http://localhost:8501
```

---

## Verification Checklist

- [ ] KIS API keys added to `.env`
- [ ] Manual KIS fetch works: `.venv/bin/python -c "from tracker.kis_client import get_holdings; print(get_holdings())"`
- [ ] CODEF API keys + `connectedId` added to `.env`
- [ ] Manual CODEF fetch returns tuple: `.venv/bin/python -c "from tracker.codef_client import get_holdings; h,d=get_holdings(); print(len(h),'holdings,', d)"`
- [ ] Dashboard loads: `streamlit run tracker/app.py` → http://localhost:8501
- [ ] Refresh button fetches live data and updates all sections
- [ ] Holdings table shows ₩/$ signs, comma-formatted numbers, 2 decimal places
- [ ] 예수금 section appears (only visible if deposit > 0 is returned from CODEF)
- [ ] 예수금 field name: if section doesn't appear, log `data.keys()` in `_get_balance` to find the correct field
- [ ] SQLite DB grows with each refresh: `sqlite3 data/portfolio_history.db "SELECT COUNT(*) FROM snapshots;"`
- [ ] History line chart shows multiple data points after 2+ refreshes
- [ ] Account filter (All / KIS / Mirae) correctly scopes table, pie charts, and 예수금 section

---

## Future Enhancements

- Dividend tracking (KIS API has dividend history endpoints)
- Target allocation vs actual allocation alert
- Export holdings as CSV
- Deploy to a local server (e.g. `launchd` on macOS) so the dashboard auto-starts on login
