#!/usr/bin/env python3
"""
ETL: SQLite (data/codef_raw.db) → Parquet on S3 → Hive tables via Trino.

Usage:
    pip install pandas pyarrow boto3 trino
    cp analytics/.env.example analytics/.env   # fill in real keys
    python -m analytics.load_to_hive
"""

import io
import os
import sqlite3
import sys
from pathlib import Path

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent / ".env")

import boto3
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import trino

# ── Config ────────────────────────────────────────────────────────────────────
SQLITE_PATH  = Path(__file__).parent.parent / "data" / "codef_raw.db"
BUCKET       = "dw-portfolio-hive"
S3_PREFIX    = "warehouse/codef"
REGION       = "ap-northeast-2"

TRINO_HOST   = "localhost"
TRINO_PORT   = 8081
HIVE_CATALOG = "hive"
HIVE_SCHEMA  = "codef"

TABLES = ["account_list", "balance_items", "deposit_flist", "balance_raw"]

# Columns to drop — large blobs that don't belong in columnar storage
DROP_COLS = ["_raw_json"]


# ── Helpers ───────────────────────────────────────────────────────────────────

def _s3_client():
    return boto3.client(
        "s3",
        region_name=REGION,
        aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
    )


def _trino_conn():
    return trino.dbapi.connect(
        host=TRINO_HOST,
        port=TRINO_PORT,
        user="admin",
        catalog=HIVE_CATALOG,
        schema=HIVE_SCHEMA,
    )


def _pandas_to_hive_type(dtype) -> str:
    if pd.api.types.is_integer_dtype(dtype):
        return "BIGINT"
    if pd.api.types.is_float_dtype(dtype):
        return "DOUBLE"
    return "VARCHAR"


# ── Core ETL ──────────────────────────────────────────────────────────────────

def load_table(table: str, s3: boto3.client, cur) -> None:
    print(f"\n── {table} ──────────────────────────")

    # 1. Read SQLite
    with sqlite3.connect(SQLITE_PATH) as con:
        df = pd.read_sql(f"SELECT * FROM {table}", con)
    df.drop(columns=[c for c in DROP_COLS if c in df.columns], inplace=True)
    # Ensure string columns don't contain None mixed with str (Parquet friendlier)
    for col in df.select_dtypes(include="object").columns:
        df[col] = df[col].astype(str).replace("None", "")
    print(f"  {len(df)} rows  ×  {len(df.columns)} columns")

    # 2. Serialize to Parquet in memory
    arrow_table = pa.Table.from_pandas(df, preserve_index=False)
    buf = io.BytesIO()
    pq.write_table(arrow_table, buf, compression="snappy")
    buf.seek(0)

    # 3. Upload to S3
    key = f"{S3_PREFIX}/{table}/data.parquet"
    s3.put_object(Bucket=BUCKET, Key=key, Body=buf.getvalue())
    print(f"  Uploaded  s3://{BUCKET}/{key}")

    # 4. Build CREATE TABLE DDL
    col_defs = ",\n  ".join(
        f"{col} {_pandas_to_hive_type(df[col].dtype)}" for col in df.columns
    )
    location = f"s3a://{BUCKET}/{S3_PREFIX}/{table}"
    ddl = f"""
CREATE TABLE {HIVE_CATALOG}.{HIVE_SCHEMA}.{table} (
  {col_defs}
) WITH (
  format = 'PARQUET',
  external_location = '{location}'
)
""".strip()

    # 5. (Re)create table in Hive via Trino
    cur.execute(f"DROP TABLE IF EXISTS {HIVE_CATALOG}.{HIVE_SCHEMA}.{table}")
    cur.execute(ddl)

    cur.execute(f"SELECT COUNT(*) FROM {HIVE_CATALOG}.{HIVE_SCHEMA}.{table}")
    count = cur.fetchone()[0]
    print(f"  Trino row count: {count}")


def main() -> None:
    if not SQLITE_PATH.exists():
        sys.exit(f"SQLite DB not found: {SQLITE_PATH}\nRun tracker/codef_dump.py first.")

    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        if not os.environ.get(key):
            sys.exit(f"Missing env var: {key}  (copy .env.example → .env and fill in keys)")

    s3  = _s3_client()
    con = _trino_conn()
    cur = con.cursor()

    # Ensure schema exists
    cur.execute(f"CREATE SCHEMA IF NOT EXISTS {HIVE_CATALOG}.{HIVE_SCHEMA} "
                f"WITH (location = 's3a://{BUCKET}/{S3_PREFIX}/')")

    for table in TABLES:
        load_table(table, s3, cur)

    print("\nDone. Query example:")
    print(f"  trino --server localhost:8080 --catalog hive --schema codef")
    print(f"  SELECT brokerage, account_no, result_code, result_msg FROM balance_raw;")


if __name__ == "__main__":
    main()
