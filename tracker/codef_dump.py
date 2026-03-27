"""
Dump raw CODEF API responses to SQLite for manual inspection.

Calls account-list and balance-inquiry for every configured brokerage
and writes 3 tables to data/codef_raw.db:

  account_list   — one row per account  (from /account-list)
  balance_items  — one row per holding  (from /balance-inquiry items list)
  deposit_flist  — one row per deposit entry (from resDepositReceivedFList)

Each run appends rows with a timestamp so you can compare across runs.

Usage:
    .venv/bin/python tracker/codef_dump.py

Then query:
    sqlite3 data/codef_raw.db
    .tables
    SELECT * FROM account_list;
    SELECT * FROM balance_items;
    SELECT * FROM deposit_flist;
"""

import os
import json
import sqlite3
from datetime import datetime

import pandas as pd

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DB_FILE = os.path.join(_PROJECT_ROOT, "data", "codef_raw.db")

# Import internal helpers from codef_client
from tracker.codef_client import _discover_brokerages, _get_accounts, _post


def _conn() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(_DB_FILE), exist_ok=True)
    return sqlite3.connect(_DB_FILE)


def _save(conn: sqlite3.Connection, table: str, rows: list[dict]) -> None:
    if not rows:
        print(f"  [{table}] no rows to save")
        return
    df = pd.DataFrame(rows)
    df.to_sql(table, conn, if_exists="append", index=False)
    print(f"  [{table}] saved {len(df)} rows")


def dump_all() -> None:
    ts = datetime.now().isoformat(timespec="seconds")
    brokerages = _discover_brokerages()
    if not brokerages:
        raise SystemExit("No brokerages configured in .env")

    conn = _conn()

    for b in brokerages:
        label = b["label"]
        org   = b["org_code"]
        cid   = b["connected_id"]
        print(f"\n=== {label} (org={org}) ===")

        # ── account-list ──────────────────────────────────────────────────────
        raw_accounts = _get_accounts(org, cid)
        account_rows = []
        for acct in raw_accounts:
            row = {"ts": ts, "brokerage": label, "_raw_json": json.dumps(acct, ensure_ascii=False)}
            row.update(acct)
            account_rows.append(row)
        _save(conn, "account_list", account_rows)

        # ── balance-inquiry per account ───────────────────────────────────────
        for acct in raw_accounts:
            account_no = acct.get("resAccount", "")
            result = _post("/v1/kr/stock/a/account/balance-inquiry", {
                "organization":    org,
                "connectedId":     cid,
                "account":         account_no,
                "accountPassword": "",
                "id":              "",
                "add_password":    "",
            })
            data = result.get("data", {})
            result_meta = result.get("result", {})
            print(f"  balance-inquiry {account_no}: code={result_meta.get('code')} msg={result_meta.get('message', '')[:60]}")

            # ── balance_items: find the holdings list ─────────────────────────
            items = []
            if isinstance(data, list):
                items = data
            elif isinstance(data, dict):
                for key in ("resItemList", "resList", "resStock", "resBalanceList"):
                    if key in data and isinstance(data[key], list):
                        items = data[key]
                        print(f"    holdings key: '{key}', count: {len(items)}")
                        break

            item_rows = []
            for item in items:
                row = {
                    "ts": ts, "brokerage": label, "account_no": account_no,
                    "_raw_json": json.dumps(item, ensure_ascii=False),
                }
                row.update(item)
                item_rows.append(row)
            _save(conn, "balance_items", item_rows)

            # ── deposit_flist: resDepositReceivedFList entries ─────────────────
            deposit_rows = []
            if isinstance(data, dict):
                for fx in data.get("resDepositReceivedFList", []):
                    row = {
                        "ts": ts, "brokerage": label, "account_no": account_no,
                        "_raw_json": json.dumps(fx, ensure_ascii=False),
                    }
                    row.update(fx)
                    deposit_rows.append(row)
            _save(conn, "deposit_flist", deposit_rows)

            # ── balance_raw: full response blob for this account ───────────────
            _save(conn, "balance_raw", [{
                "ts":         ts,
                "brokerage":  label,
                "account_no": account_no,
                "result_code": result_meta.get("code", ""),
                "result_msg":  result_meta.get("message", ""),
                "_raw_json":  json.dumps(result, ensure_ascii=False),
            }])

    conn.close()
    print(f"\nDone. DB: {_DB_FILE}")
    print("Query with:  sqlite3 data/codef_raw.db")


if __name__ == "__main__":
    dump_all()
