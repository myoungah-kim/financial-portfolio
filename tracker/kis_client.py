"""
한국투자증권 (Korea Investment & Securities) API client.

Fetches domestic (KRW) and overseas (USD) stock holdings using the
KIS Developers Open API: https://apiportal.koreainvestment.com

Authentication flow:
  1. POST /oauth2/tokenP with appkey + appsecret → access_token (valid 24h)
  2. Use access_token in Authorization header for all subsequent calls

Endpoints used:
  - Domestic holdings: GET /uapi/domestic-stock/v1/trading/inquire-balance
  - Overseas holdings: GET /uapi/overseas-stock/v1/trading/inquire-balance

Returns a normalized list of holding dicts (same schema as codef_client.py).
"""

import os
import time
import requests
from dotenv import load_dotenv

# Load .env from project root so credentials are found regardless of cwd
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_PROJECT_ROOT, ".env"))

# ── Credentials from .env ─────────────────────────────────────────────────────
_APPKEY        = os.environ.get("KIS_APPKEY", "")
_APPSECRET     = os.environ.get("KIS_APPSECRET", "")
_ACCOUNT_NO    = os.environ.get("KIS_ACCOUNT_NO", "")       # 8-digit account number
_ACCOUNT_PROD  = os.environ.get("KIS_ACCOUNT_PROD_CODE", "01")
_IS_REAL       = os.environ.get("KIS_IS_REAL", "false").lower() == "true"

# ── Base URLs: paper trading testbed vs real account ─────────────────────────
_BASE_URL = (
    "https://openapi.koreainvestment.com:9443"        # real account
    if _IS_REAL else
    "https://openapivts.koreainvestment.com:29443"    # paper trading (safe for testing)
)

# ── In-memory token cache (avoids fetching a new token on every call) ─────────
_token_cache: dict = {"token": "", "expires_at": 0}


def _get_access_token() -> str:
    """
    Fetch or return a cached access token.
    KIS tokens are valid for 24 hours; we refresh 60 seconds before expiry.
    """
    # Return cached token if it's still valid
    if _token_cache["token"] and time.time() < _token_cache["expires_at"] - 60:
        return _token_cache["token"]

    # Request a new token using appkey + appsecret
    url = f"{_BASE_URL}/oauth2/tokenP"
    payload = {
        "grant_type": "client_credentials",
        "appkey":     _APPKEY,
        "appsecret":  _APPSECRET,
    }
    resp = requests.post(url, json=payload, timeout=10)
    resp.raise_for_status()

    data = resp.json()
    _token_cache["token"]      = data["access_token"]
    # access_token_token_expired is a string like "2026-03-10 17:00:00"; use 23h to be safe
    _token_cache["expires_at"] = time.time() + 23 * 3600
    return _token_cache["token"]


def _auth_headers(tr_id: str) -> dict:
    """Build the common headers required for all KIS trading API calls."""
    return {
        "Content-Type":  "application/json; charset=utf-8",
        "authorization": f"Bearer {_get_access_token()}",
        "appkey":        _APPKEY,
        "appsecret":     _APPSECRET,
        "tr_id":         tr_id,       # transaction ID identifies the specific API operation
        "custtype":      "P",         # P = individual (personal) customer
    }


def _fetch_domestic_holdings() -> list[dict]:
    """
    Fetch Korean (domestic) stock holdings.
    TR_ID TTTC8434R = 주식잔고조회 (stock balance inquiry).
    Paginates automatically if more than 20 holdings.
    """
    url   = f"{_BASE_URL}/uapi/domestic-stock/v1/trading/inquire-balance"
    tr_id = "TTTC8434R" if _IS_REAL else "VTTC8434R"  # V-prefix = virtual/testbed

    holdings = []
    ctx_area_fk100 = ""   # pagination cursor (empty = first page)
    ctx_area_nk100 = ""

    while True:
        params = {
            "CANO":            _ACCOUNT_NO,       # account number
            "ACNT_PRDT_CD":   _ACCOUNT_PROD,     # account product code (usually "01")
            "AFHR_FLPR_YN":   "N",               # after-hours price flag
            "OFL_YN":         "",
            "INQR_DVSN":      "02",              # inquiry division
            "UNPR_DVSN":      "01",              # unit price division
            "FUND_STTL_ICLD_YN": "N",
            "FNCG_AMT_AUTO_RDPT_YN": "N",
            "PRCS_DVSN":      "01",
            "CTX_AREA_FK100": ctx_area_fk100,    # pagination: pass cursor from previous response
            "CTX_AREA_NK100": ctx_area_nk100,
        }
        resp = requests.get(url, headers=_auth_headers(tr_id), params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()

        if data.get("rt_cd") != "0":
            # KIS returns rt_cd "0" for success; anything else is an error
            raise RuntimeError(f"KIS domestic holdings error: {data.get('msg1')}")

        # output1 contains individual stock rows; output2 is the account summary total
        for row in data.get("output1", []):
            qty = int(row.get("hldg_qty", 0))       # holdings quantity
            if qty == 0:
                continue  # skip zero-quantity rows (settled but not yet cleared)

            avg_price     = float(row.get("pchs_avg_pric", 0))   # average purchase price
            current_price = float(row.get("prpr", 0))             # current market price

            holdings.append({
                "account":       "KIS",
                "ticker":        row.get("pdno", ""),             # stock code (e.g. "005930")
                "name":          row.get("prdt_name", ""),        # Korean stock name
                "quantity":      qty,
                "current_price": current_price,
                "avg_price":     avg_price,
                "current_value": float(row.get("evlu_amt", 0)),   # evaluated (current) value
                "invested":      float(row.get("pchs_amt", 0)),   # total purchase amount
                "profit":        float(row.get("evlu_pfls_amt", 0)),  # unrealized P&L
                "gain_pct":      float(row.get("evlu_pfls_rt", 0)),   # P&L as percentage
                "currency":      "KRW",
                "sector":        None,  # filled later by sector_mapper
                "weight":        None,  # filled later by portfolio.py
            })

        # Check if there are more pages (tr_cont "F" or "M" = more data)
        tr_cont = resp.headers.get("tr_cont", "")
        if tr_cont not in ("F", "M"):
            break  # no more pages

        # Set cursors for the next page request
        ctx_area_fk100 = data.get("ctx_area_fk100", "")
        ctx_area_nk100 = data.get("ctx_area_nk100", "")

    return holdings


def _fetch_overseas_holdings() -> list[dict]:
    """
    Fetch US / overseas stock holdings.
    TR_ID TTTS3012R = 해외주식 잔고 조회 (overseas stock balance inquiry).
    """
    url   = f"{_BASE_URL}/uapi/overseas-stock/v1/trading/inquire-balance"
    tr_id = "TTTS3012R" if _IS_REAL else "VTTS3012R"

    params = {
        "CANO":           _ACCOUNT_NO,
        "ACNT_PRDT_CD":  _ACCOUNT_PROD,
        "OVRS_EXCG_CD":  "NASD",   # exchange: NASD=NASDAQ, NYSE=NYSE, AMEX=AMEX, etc.
        "TR_CRCY_CD":    "USD",    # transaction currency
        "CTX_AREA_FK200": "",
        "CTX_AREA_NK200": "",
    }
    resp = requests.get(url, headers=_auth_headers(tr_id), params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()

    if data.get("rt_cd") != "0":
        raise RuntimeError(f"KIS overseas holdings error: {data.get('msg1')}")

    holdings = []
    for row in data.get("output1", []):
        qty = int(row.get("ovrs_cblc_qty", 0))   # overseas balance quantity
        if qty == 0:
            continue

        avg_price     = float(row.get("pchs_avg_pric", 0))
        current_price = float(row.get("now_pric2", 0))       # current overseas price

        holdings.append({
            "account":       "KIS",
            "ticker":        row.get("ovrs_pdno", ""),        # e.g. "AAPL", "MSFT"
            "name":          row.get("ovrs_item_name", ""),
            "quantity":      qty,
            "current_price": current_price,
            "avg_price":     avg_price,
            "current_value": float(row.get("ovrs_stck_evlu_amt", 0)),
            "invested":      avg_price * qty,
            "profit":        float(row.get("frcr_evlu_pfls_amt", 0)),  # foreign currency P&L
            "gain_pct":      float(row.get("evlu_pfls_rt", 0)),
            "currency":      "USD",
            "sector":        None,
            "weight":        None,
        })

    return holdings


def get_holdings() -> list[dict]:
    """
    Public entry point. Returns all KIS holdings (domestic + overseas) combined.
    Raises RuntimeError if credentials are missing or the API call fails.
    """
    # Check credentials before making any network calls
    if not all([_APPKEY, _APPSECRET, _ACCOUNT_NO]):
        raise RuntimeError(
            "KIS credentials missing. Set KIS_APPKEY, KIS_APPSECRET, "
            "KIS_ACCOUNT_NO in .env"
        )

    domestic = _fetch_domestic_holdings()
    overseas = _fetch_overseas_holdings()
    return domestic + overseas
