-- Run with: sqlite3 data/codef_raw.db
-- Or paste individual queries into: sqlite3 data/codef_raw.db "SELECT ..."

-- ── Latest run timestamp ──────────────────────────────────────────────────────
SELECT MAX(ts) AS latest_run FROM account_list;

-- ── All accounts (latest run) ─────────────────────────────────────────────────
SELECT ts, brokerage, resAccount, resAccountName, resValuationAmt, resDepositReceived
FROM account_list
WHERE ts = (SELECT MAX(ts) FROM account_list)
ORDER BY brokerage, resAccount;

-- ── Balance-inquiry result codes (check for errors) ───────────────────────────
SELECT ts, brokerage, account_no, result_code, result_msg
FROM balance_raw
WHERE ts = (SELECT MAX(ts) FROM balance_raw)
ORDER BY brokerage, account_no;

-- ── Holdings (balance_items, latest run) ──────────────────────────────────────
SELECT brokerage, account_no, resItemName, resItemCode, resQuantity,
       resCurrentPrice, resPurchaseAmount, resValuationAmount, resEarningsRate
FROM balance_items
WHERE ts = (SELECT MAX(ts) FROM balance_items)
ORDER BY brokerage, account_no, resItemName;

-- ── Deposits (deposit_flist, latest run) ──────────────────────────────────────
SELECT brokerage, account_no, resAmount, resAccountCurrency
FROM deposit_flist
WHERE ts = (SELECT MAX(ts) FROM deposit_flist)
ORDER BY brokerage, account_no;

-- ── All column names in balance_items (to discover field names) ───────────────
SELECT name FROM pragma_table_info('balance_items');

-- ── All column names in account_list ─────────────────────────────────────────
SELECT name FROM pragma_table_info('account_list');

-- ── Full raw JSON for a specific account (replace account number) ─────────────
-- SELECT _raw_json FROM balance_raw WHERE account_no = '4700763701' ORDER BY ts DESC LIMIT 1;

-- ── All runs (history) ────────────────────────────────────────────────────────
SELECT DISTINCT ts, brokerage FROM account_list ORDER BY ts DESC;

-- ── Row counts per table ──────────────────────────────────────────────────────
SELECT 'account_list'  AS tbl, COUNT(*) AS n FROM account_list
UNION ALL
SELECT 'balance_items' AS tbl, COUNT(*) AS n FROM balance_items
UNION ALL
SELECT 'deposit_flist' AS tbl, COUNT(*) AS n FROM deposit_flist
UNION ALL
SELECT 'balance_raw'   AS tbl, COUNT(*) AS n FROM balance_raw;
