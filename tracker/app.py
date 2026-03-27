"""
Portfolio Tracker — Streamlit dashboard.

Run with:
    .venv/bin/streamlit run tracker/app.py

Opens at http://localhost:8501

Layout:
  Sidebar : Refresh button + account filter + last-updated timestamp
  Main    : ① Summary KPIs  ② Holdings table  ③ Allocation pies  ④ History chart
"""

import sys
import os

# Ensure the project root is on sys.path so "from tracker.portfolio import ..." works
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _PROJECT_ROOT)

import pandas as pd
import plotly.express as px
import streamlit as st
from datetime import datetime

from tracker.portfolio import fetch_all, get_summary, load_history

# ── Page configuration ────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Portfolio Tracker",
    page_icon="📊",
    layout="wide",               # use full browser width
    initial_sidebar_state="expanded",
)

# ── Session state: holdings cache + last fetch time ───────────────────────────
# st.session_state persists data across Streamlit reruns (button clicks, filter changes)
# without re-fetching from the API every time
if "holdings" not in st.session_state:
    st.session_state.holdings   = []
if "deposits" not in st.session_state:
    st.session_state.deposits   = []
if "errors" not in st.session_state:
    st.session_state.errors     = []
if "last_updated" not in st.session_state:
    st.session_state.last_updated = None


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("📊 Portfolio Tracker")
    st.markdown("---")

    # Refresh button — triggers a live API fetch when clicked
    if st.button("🔄 Refresh", use_container_width=True):
        with st.spinner("Fetching holdings..."):
            holdings, errors, deposits = fetch_all()
            st.session_state.holdings     = holdings
            st.session_state.errors       = errors
            st.session_state.deposits     = deposits
            st.session_state.last_updated = datetime.now().strftime("%Y-%m-%d %H:%M")

    # Account filter — built dynamically from whatever brokerages are in the data
    st.markdown("### View")
    available_accounts = sorted(set(h["account"] for h in st.session_state.holdings))
    account_filter = st.radio(
        label="Account",
        options=["All"] + available_accounts,
        label_visibility="collapsed",
    )

    # Show when data was last fetched
    if st.session_state.last_updated:
        st.markdown("---")
        st.caption(f"Last updated: {st.session_state.last_updated}")

# ── Main area ─────────────────────────────────────────────────────────────────
st.title("📈 My Portfolio")

# ── Error banner (non-blocking) ───────────────────────────────────────────────
# Show errors at the top but don't abort — partial data is still shown
for err in st.session_state.errors:
    st.error(f"⚠️  {err}")

# ── Empty state guidance ──────────────────────────────────────────────────────
if not st.session_state.holdings:
    st.info(
        "No data yet. Click **🔄 Refresh** in the sidebar to fetch your holdings.\n\n"
        "Make sure your API credentials are set in `.env` first — see "
        "`tracker/PLAN.md` for setup instructions."
    )
    st.stop()  # don't render the rest of the dashboard until data is loaded

# ── Apply account filter ──────────────────────────────────────────────────────
all_holdings = st.session_state.holdings
if account_filter == "All":
    filtered = all_holdings
else:
    filtered = [h for h in all_holdings if h["account"] == account_filter]

# ── Section 1: Summary KPI cards ─────────────────────────────────────────────
summary = get_summary(filtered)

st.subheader("Summary")
col1, col2, col3, col4 = st.columns(4)

# KRW portfolio total
col1.metric(
    label="Total Value (KRW)",
    value=f"₩{summary['total_value_krw']:,.0f}",
    delta=f"₩{summary['profit_krw']:+,.0f}  ({summary['gain_pct_krw']:+.2f}%)",
)
# USD portfolio total
col2.metric(
    label="Total Value (USD)",
    value=f"${summary['total_value_usd']:,.2f}",
    delta=f"${summary['profit_usd']:+,.2f}  ({summary['gain_pct_usd']:+.2f}%)",
)
# Invested KRW
col3.metric(
    label="Invested (KRW)",
    value=f"₩{summary['total_invested_krw']:,.0f}",
)
# Invested USD
col4.metric(
    label="Invested (USD)",
    value=f"${summary['total_invested_usd']:,.2f}",
)

st.markdown("---")

# ── Section 1b: 예수금 (Cash Deposit) ─────────────────────────────────────────
deposits_data = st.session_state.deposits
if account_filter == "All":
    deposits_filtered = deposits_data
else:
    deposits_filtered = [d for d in deposits_data if d["account"] == account_filter]

if deposits_filtered:
    st.subheader("예수금 (Cash Deposit)")
    dep_cols = st.columns(len(deposits_filtered))
    for col, dep in zip(dep_cols, deposits_filtered):
        acct    = dep["account"]
        deposit = dep.get("deposit", 0.0)
        ccy     = dep.get("currency", "KRW")
        sign    = "₩" if ccy == "KRW" else "$"

        # Sum current market value of all holdings for this account
        acct_holdings = [h for h in filtered if h["account"] == acct]
        invested_val  = sum(h.get("current_value", 0) for h in acct_holdings)
        total         = invested_val + deposit

        pct_invested = round(invested_val / total * 100, 1) if total else 0.0
        pct_deposit  = round(deposit      / total * 100, 1) if total else 0.0

        col.markdown(f"**{acct}**")
        col.metric("Total",         f"{sign}{total:,.0f}")
        col.metric("Invested",      f"{sign}{invested_val:,.0f}", f"{pct_invested:.1f}% of total")
        col.metric("예수금 (Cash)", f"{sign}{deposit:,.0f}",      f"{pct_deposit:.1f}% of total")

    st.markdown("---")

# ── Section 2: Holdings table ─────────────────────────────────────────────────
st.subheader("Holdings")

if filtered:
    # Build a display DataFrame from the holdings list
    df = pd.DataFrame(filtered)

    # ── Format monetary columns with currency sign and commas ──────────────────
    def _fmt_money(val: float, ccy: str, sign_plus: bool = False) -> str:
        sym = "₩" if ccy == "KRW" else "$"
        return f"{sym}{val:+,.2f}" if sign_plus else f"{sym}{val:,.2f}"

    ccy_series = df["currency"] if "currency" in df.columns else pd.Series(["KRW"] * len(df))

    for col in ("current_price", "avg_price", "current_value"):
        if col in df.columns:
            df[col] = [_fmt_money(v, c) for v, c in zip(df[col], ccy_series)]
    if "profit" in df.columns:
        df["profit"] = [_fmt_money(v, c, sign_plus=True) for v, c in zip(df["profit"], ccy_series)]
    if "quantity" in df.columns:
        df["quantity"] = df["quantity"].apply(lambda x: f"{x:,.2f}")

    # Select and rename columns for the table
    display_cols = {
        "account":       "Account Name",
        "ticker":        "Ticker",
        "name":          "Name",
        "quantity":      "Qty",
        "current_price": "Price",
        "avg_price":     "Avg Cost",
        "current_value": "Value",
        "profit":        "P&L",
        "gain_pct":      "Gain %",
        "weight":        "Weight %",
        "sector":        "Sector",
        "currency":      "CCY",
    }
    # Only include columns that actually exist in the DataFrame
    available = [c for c in display_cols if c in df.columns]
    df_display = df[available].rename(columns=display_cols)

    # Color-code the Gain % column: green for positive, red for negative
    def _color_gain(val):
        try:
            color = "green" if val > 0 else ("red" if val < 0 else "gray")
        except (TypeError, ValueError):
            color = "gray"
        return f"color: {color}"

    styled = (
        df_display.style
        .map(_color_gain, subset=["Gain %"])
        .format({"Gain %": "{:+.2f}%", "Weight %": "{:.2f}%"})
    )

    # Show the table — use_container_width fills the full page width
    st.dataframe(styled, use_container_width=True, hide_index=True)
else:
    st.info("No holdings to display for the selected account filter.")

st.markdown("---")

# ── Section 3: Allocation pie charts ─────────────────────────────────────────
st.subheader("Allocation")

if filtered:
    pie_col1, pie_col2 = st.columns(2)

    with pie_col1:
        # Pie chart: allocation by individual stock (top 10, rest grouped as "Other")
        df_pie = pd.DataFrame(filtered)[["name", "current_value"]].copy()
        df_pie = df_pie.groupby("name", as_index=False)["current_value"].sum()
        df_pie = df_pie.sort_values("current_value", ascending=False)

        # Group small positions into "Other" to keep the chart readable
        top_n = 10
        if len(df_pie) > top_n:
            top     = df_pie.head(top_n)
            other   = pd.DataFrame([{"name": "Other", "current_value": df_pie.iloc[top_n:]["current_value"].sum()}])
            df_pie  = pd.concat([top, other], ignore_index=True)

        fig_stock = px.pie(
            df_pie,
            names="name",
            values="current_value",
            title="By Stock",
            hole=0.35,   # donut style
        )
        fig_stock.update_traces(textposition="inside", textinfo="percent+label")
        st.plotly_chart(fig_stock, use_container_width=True)

    with pie_col2:
        # Pie chart: allocation by sector
        df_sector = pd.DataFrame(filtered)[["sector", "current_value"]].copy()
        df_sector["sector"] = df_sector["sector"].fillna("Unknown")
        df_sector = df_sector.groupby("sector", as_index=False)["current_value"].sum()

        fig_sector = px.pie(
            df_sector,
            names="sector",
            values="current_value",
            title="By Sector",
            hole=0.35,
        )
        fig_sector.update_traces(textposition="inside", textinfo="percent+label")
        st.plotly_chart(fig_sector, use_container_width=True)

st.markdown("---")

# ── Section 4: Portfolio value history chart ──────────────────────────────────
st.subheader("Portfolio Value Over Time")

history = load_history()
if len(history) >= 2:
    # Convert to DataFrame and melt for Plotly line chart
    df_hist = pd.DataFrame(history)
    df_hist["ts"] = pd.to_datetime(df_hist["ts"])

    # Show lines for KIS, Mirae, and Total — user can toggle them in Plotly legend
    df_melted = df_hist.melt(id_vars="ts", value_vars=["KIS", "Mirae", "Total"],
                              var_name="Account", value_name="Value")

    fig_hist = px.line(
        df_melted,
        x="ts",
        y="Value",
        color="Account",
        title="Portfolio Value Over Time",
        labels={"ts": "Date", "Value": "Portfolio Value"},
    )
    fig_hist.update_layout(hovermode="x unified")  # show all lines' values on hover
    st.plotly_chart(fig_hist, use_container_width=True)
else:
    # Not enough history yet — guide the user
    st.info(
        "History chart will appear after **2 or more refreshes**. "
        "Click 🔄 Refresh again later to build up your history."
    )
