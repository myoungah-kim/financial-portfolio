"""
CODEF API client — supports any number of Korean brokerages with zero code changes.

To add a new brokerage, simply add two lines to .env:
    CODEF_<NAME>_ORG_CODE=<org_code>
    CODEF_<NAME>_CONNECTED_ID=<connected_id>

The client auto-discovers all configured brokerages at startup.
<NAME> becomes the account label in the holding schema (e.g. MIRAE, KIS).

Registration (one-time per brokerage):
    .venv/bin/python tracker/register_codef_account.py
"""

import os
import base64
import json
import time
import requests
from urllib import parse
from dotenv import load_dotenv

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_PROJECT_ROOT, ".env"))

_CLIENT_ID     = os.environ.get("CODEF_CLIENT_ID", "")
_CLIENT_SECRET = os.environ.get("CODEF_CLIENT_SECRET", "")
_BASE_URL      = os.environ.get("CODEF_URL", "https://development.codef.io")

# Reserved env-var segments that are NOT brokerage names
_RESERVED = {"CLIENT", "PUBLIC", "URL", "SANDBOX"}

# In-memory token cache (valid ~7 days)
_token_cache: dict = {"token": "", "expires_at": 0}


# ── Brokerage discovery ───────────────────────────────────────────────────────

def _discover_brokerages() -> list[dict]:
    """
    Scan environment for CODEF_<NAME>_ORG_CODE / CODEF_<NAME>_CONNECTED_ID pairs.
    Returns only fully-configured brokerages (both values non-empty).
    """
    brokerages = []
    for key, org_code in os.environ.items():
        if not (key.startswith("CODEF_") and key.endswith("_ORG_CODE") and org_code):
            continue
        name = key[len("CODEF_"):-len("_ORG_CODE")]
        if name in _RESERVED:
            continue
        connected_id = os.environ.get(f"CODEF_{name}_CONNECTED_ID", "")
        if connected_id:
            brokerages.append({"label": name, "org_code": org_code, "connected_id": connected_id})
    return brokerages


# ── Auth ──────────────────────────────────────────────────────────────────────

def _get_access_token() -> str:
    if _token_cache["token"] and time.time() < _token_cache["expires_at"] - 3600:
        return _token_cache["token"]

    b64_auth = base64.b64encode(f"{_CLIENT_ID}:{_CLIENT_SECRET}".encode()).decode()
    resp = requests.post(
        "https://oauth.codef.io/oauth/token",
        data="grant_type=client_credentials&scope=read",
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": f"Basic {b64_auth}",
        },
        timeout=10,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"CODEF token request failed: {resp.text}")

    data = resp.json()
    _token_cache["token"] = data["access_token"]
    _token_cache["expires_at"] = time.time() + data.get("expires_in", 604800)
    return _token_cache["token"]


def _post(endpoint: str, parameter: dict) -> dict:
    resp = requests.post(
        _BASE_URL + endpoint,
        json=parameter,
        headers={"Accept": "application/json", "Authorization": f"Bearer {_get_access_token()}"},
        timeout=20,
    )
    try:
        return resp.json()
    except Exception:
        return json.loads(parse.unquote(resp.text))


# ── Core fetch logic ──────────────────────────────────────────────────────────

def _get_accounts(org_code: str, connected_id: str) -> list[dict]:
    result = _post("/v1/kr/stock/a/account/account-list", {
        "organization": org_code,
        "connectedId":  connected_id,
        "id":           "",
        "add_password": "",
    })
    accounts = result.get("data", [])
    return accounts if isinstance(accounts, list) else []


def _get_balance(org_code: str, connected_id: str, account_no: str) -> tuple[list[dict], float]:
    """Returns (holdings_items, deposit_amount). Deposit is 예수금 (cash in account)."""
    result = _post("/v1/kr/stock/a/account/balance-inquiry", {
        "organization":    org_code,
        "connectedId":     connected_id,
        "account":         account_no,
        "accountPassword": "",
        "id":              "",
        "add_password":    "",
    })
    data = result.get("data", {})

    deposit = 0.0
    items: list[dict] = []

    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        # 예수금: sum all entries in resDepositReceivedFList [{resAmount, resAccountCurrency}]
        for fx in data.get("resDepositReceivedFList", []):
            deposit += float(fx.get("resAmount") or "0")

        for key in ("resItemList", "resList", "resStock", "resBalanceList"):
            if key in data and isinstance(data[key], list):
                items = data[key]
                break

    return items, deposit


def _normalize(row: dict, label: str, account_no: str = "") -> dict | None:
    qty = float(row.get("resQuantity", "0") or "0")
    if qty == 0:
        return None

    current_price = float(row.get("resPresentAmt",    "0") or "0")
    current_value = float(row.get("resValuationAmt",  "0") or "0")
    invested      = float(row.get("resPurchaseAmount","0") or "0")
    profit        = float(row.get("resValuationPL",   "0") or "0")
    gain_pct      = float(row.get("resEarningsRate",  "0") or "0")
    avg_price     = (invested / qty) if qty else 0

    return {
        "account":       label,
        "account_no":    account_no,
        "ticker":        row.get("resItemCode", ""),
        "name":          row.get("resItemName", "").replace("+", " "),
        "quantity":      qty,
        "current_price": current_price,
        "avg_price":     avg_price,
        "current_value": current_value,
        "invested":      invested,
        "profit":        profit,
        "gain_pct":      round(gain_pct, 2),
        "currency":      row.get("resAccountCurrency", "KRW"),
        "sector":        None,
        "weight":        None,
    }


def _fetch_one(org_code: str, connected_id: str, label: str) -> tuple[list[dict], float]:
    """Fetch + normalize all holdings for one brokerage, merging fractional shares.
    Returns (holdings, total_deposit) where total_deposit is the sum of 예수금 across all accounts."""
    raw: list[dict] = []
    total_deposit = 0.0

    for acct in _get_accounts(org_code, connected_id):
        account_no = acct.get("resAccount", "")
        val_amt = float(acct.get("resValuationAmt", "0") or "0")
        items, deposit = _get_balance(org_code, connected_id, account_no)
        total_deposit += deposit
        if val_amt == 0:
            continue  # skip stock processing but deposit already captured above
        for row in items:
            h = _normalize(row, label, account_no)
            if h:
                raw.append(h)

    # Merge fractional share rows (소수) into their whole-share entry
    merged: dict[tuple, dict] = {}
    for h in raw:
        h["name"] = h["name"].replace("(소수)", "").strip()
        key = (h["ticker"], h["currency"])
        if key not in merged:
            merged[key] = h
        else:
            base = merged[key]
            base["quantity"]      += h["quantity"]
            base["invested"]      += h["invested"]
            base["current_value"] += h["current_value"]
            base["profit"]        += h["profit"]
            base["avg_price"]     = base["invested"] / base["quantity"] if base["quantity"] else 0
            base["gain_pct"]      = round(base["profit"] / base["invested"] * 100, 2) if base["invested"] else 0

    return list(merged.values()), total_deposit


# ── Public entry point ────────────────────────────────────────────────────────

def get_holdings() -> tuple[list[dict], list[dict]]:
    """
    Fetch holdings from ALL configured brokerages in .env.

    Returns:
        (all_holdings, deposits) where deposits is a list of
        {"account": label, "deposit": total_amount, "currency": "KRW"} dicts.

    Raises RuntimeError if no brokerages are configured.
    Per-brokerage errors are re-raised (caller should catch individually if partial data is ok).
    """
    if not all([_CLIENT_ID, _CLIENT_SECRET]):
        raise RuntimeError("Missing CODEF_CLIENT_ID / CODEF_CLIENT_SECRET in .env")

    brokerages = _discover_brokerages()
    if not brokerages:
        raise RuntimeError(
            "No brokerages configured. Add CODEF_<NAME>_ORG_CODE and "
            "CODEF_<NAME>_CONNECTED_ID to .env, then run register_codef_account.py."
        )

    all_holdings: list[dict] = []
    deposits: list[dict] = []
    for b in brokerages:
        holdings, deposit = _fetch_one(b["org_code"], b["connected_id"], b["label"])
        all_holdings.extend(holdings)
        deposits.append({"account": b["label"], "deposit": deposit, "currency": "KRW"})
    return all_holdings, deposits
