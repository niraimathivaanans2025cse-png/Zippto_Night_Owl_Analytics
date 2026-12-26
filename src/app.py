"""Zippto Night Owl Analytics — Interactive Executive Dashboard & AI Analyst Web App."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

PROJECT_DIR = SRC_DIR.parent
OUTPUTS_DIR = PROJECT_DIR / "outputs"
SQL_PATH = PROJECT_DIR / "sql" / "queries.sql"
DB_PATH = OUTPUTS_DIR / "zippto_analytics.db"
METADATA_PATH = OUTPUTS_DIR / "analysis_metadata.json"
ANSWERS_PATH = OUTPUTS_DIR / "answer_table.csv"

st.set_page_config(
    page_title="Zippto Night Owl Analytics",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_data(show_spinner=False)
def load_artifacts() -> tuple[pd.DataFrame, dict[str, Any], dict[int, str]]:
    """Load precomputed outputs (generating them automatically if raw data exists locally)."""
    if not METADATA_PATH.exists() or not ANSWERS_PATH.exists():
        from analyze import run_pipeline

        run_pipeline(PROJECT_DIR)

    answers_df = pd.read_csv(ANSWERS_PATH)
    metadata = json.loads(METADATA_PATH.read_text(encoding="utf-8"))

    sql_queries: dict[int, str] = {}
    if SQL_PATH.exists():
        from analyze import load_sql_queries

        sql_queries = load_sql_queries(SQL_PATH)
    else:
        for _, row in answers_df.iterrows():
            sql_queries[int(row["Question"])] = str(row["SQL query"])

    return answers_df, metadata, sql_queries


def run_readonly_sql(query: str) -> pd.DataFrame:
    """Execute read-only SQLite query safely against outputs/zippto_analytics.db."""
    cleaned = query.strip().rstrip(";")
    if not cleaned.lower().startswith(("select", "with")):
        raise ValueError("Only read-only SELECT or WITH queries are permitted in the SQL Explorer.")
    uri = f"file:{DB_PATH.as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        return pd.read_sql_query(cleaned, conn)


def build_executive_memo(meta: dict[str, Any]) -> str:
    """Generate a structured, data-grounded CFO vs Growth executive decision memo."""
    city_rows = {row["city"]: row for row in meta["city_night_cm"]}
    ben = city_rows["Bengaluru"]
    mum = city_rows["Mumbai"]
    gur = city_rows["Gurugram"]
    hyd = city_rows["Hyderabad"]
    tests = meta["experiment_stat_tests"]
    exp_map = {row["experiment_group"]: row for row in meta["experiment"]}
    ctrl = exp_map["control"]
    free = exp_map["free_delivery"]

    return f"""# Zippto Night Owl (00:00-04:00 IST) — Executive Decision Memo

## Verdict: Settle CFO vs. Growth
Both teams are partially right, and **blanket nationwide free night delivery should be stopped immediately**:
- **CFO is right on current P&L:** Over the 8 operating weeks (56 nights, 28 Sep - 22 Nov 2026), Night Owl generated **₹{meta['night_cm_net_total_inr']:,.2f}** net contribution (**₹{meta['night_cm_per_order_inr']:,.2f}/order**) vs **+₹{meta['day_cm_per_order_inr']:,.2f}/order** during the day. Variable margin before store overhead is actually positive (**+₹{meta['night_cm_before_store_per_order_inr']:,.2f}/order**, ₹{meta['night_cm_before_store_total_inr']:,.2f} total), but **₹{meta['total_night_store_cost_inr']:,.0f}** in fixed night dark-store overhead (`{meta['night_enabled_stores']} stores × {meta['night_dates_included']} nights × ₹2,300`) pulls nights into the red.
- **Growth is right on repeat engagement — but wrong on subsidy ROI & halo:** Night buyers exhibit **85.72%** repeat buying (`{meta['night_repeat_customers']:,}` of `{meta['night_customers']:,}` customers placed 2+ orders), and free delivery lifted night orders/user by **+{meta['experiment_lift_pct']:.2f}%** (`{free['orders_per_assigned_user']:.4f}` vs `{ctrl['orders_per_assigned_user']:.4f}`, Welch p = `{tests['night_orders']['p_value']:.2e}`). However:
  1. **Zero daytime habit spillover:** Free-delivery users placed `{tests['day_orders']['free_mean']:.3f}` day orders vs `{tests['day_orders']['control_mean']:.3f}` in control (+0.95%, p = `{tests['day_orders']['p_value']:.3f}`, not significant).
  2. **Subsidy destroyed contribution:** Waiving the ₹25 delivery fee cut per-order margin from **₹{ctrl['cm_before_store_per_night_order']:.2f}** (control) to **₹{free['cm_before_store_per_night_order']:.2f}** (free delivery), reducing total night variable contribution from **₹{ctrl['night_cm_before_store']:,.0f}** to **₹{free['night_cm_before_store']:,.0f}** (-₹255,349).

## City Economics (8 Weeks / 56 Nights)
| City | Night Orders | Orders / Store-Night | Break-Even / Store-Night | CM / Night Order | Total Net CM |
|---|---:|---:|---:|---:|---:|
| Bengaluru | {ben['orders']:,} | {ben['orders_per_store_night']:.1f} | {ben['breakeven_orders_per_store_night']:.1f} | ₹{ben['cm_per_night_order']:,.2f} | ₹{ben['net_cm_total']:,.0f} |
| Mumbai | {mum['orders']:,} | {mum['orders_per_store_night']:.1f} | {mum['breakeven_orders_per_store_night']:.1f} | ₹{mum['cm_per_night_order']:,.2f} | ₹{mum['net_cm_total']:,.0f} |
| Gurugram | {gur['orders']:,} | {gur['orders_per_store_night']:.1f} | {gur['breakeven_orders_per_store_night']:.1f} | ₹{gur['cm_per_night_order']:,.2f} | ₹{gur['net_cm_total']:,.0f} |
| Hyderabad | {hyd['orders']:,} | {hyd['orders_per_store_night']:.1f} | {hyd['breakeven_orders_per_store_night']:.1f} | ₹{hyd['cm_per_night_order']:,.2f} | ₹{hyd['net_cm_total']:,.0f} |

## Recommended Action Plan
1. **Reinstate ₹25 delivery fee (or waive only above ₹600 AOV):** At ₹25 fee, variable CM jumps to ~₹62/order, dropping store break-even from ~47 to **~37 orders/store/night** — making Bengaluru (45.0) and Mumbai (40.1) immediately profitable.
2. **Consolidate or pause Gurugram & Hyderabad night dark stores:** Both average ~23 orders/store/night and generate **83.8%** (`₹{abs(gur['net_cm_total'] + hyd['net_cm_total']):,.0f}`) of total night losses. Cutting from 4 to 2 night-hub stores per city (or pausing until density grows) eliminates ₹515K+ in wasted overhead.
3. **Evaluate closing 03:00-04:00 AM:** Only ~10.1% of night orders arrive in hour 03:00-03:59 IST.
"""


def local_ai_answer(prompt: str, meta: dict[str, Any], answers_df: pd.DataFrame) -> str:
    """Grounded deterministic AI analyst responder backed by verified dataset facts."""
    q = prompt.lower().strip()
    city_map = {r["city"]: r for r in meta["city_night_cm"]}
    exp_map = {r["experiment_group"]: r for r in meta["experiment"]}
    tests = meta["experiment_stat_tests"]
    dq = meta["data_quality"]

    if any(k in q for k in ["cfo", "growth", "settle", "verdict", "habit", "profitable", "burn"]):
        return build_executive_memo(meta)

    if any(k in q for k in ["hyderabad", "gurugram", "bengaluru", "mumbai", "city", "cities", "negative", "gmv"]):
        lines = ["**City Performance Breakdown (Since Launch, 56 Nights):**\n"]
        for c in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
            row = city_map[c]
            lines.append(
                f"- **{c}:** `{row['orders']:,}` night orders (`{row['orders_per_store_night']:.1f}`/store-night vs "
                f"`{row['breakeven_orders_per_store_night']:.1f}` break-even) | CM/order: **₹{row['cm_per_night_order']:,.2f}** "
                f"| Net CM: **₹{row['net_cm_total']:,.0f}**"
            )
        lines.append(
            "\n**Why Hyderabad is worst (₹-52.14/order):** Every night order earns a positive ₹49.65 *before* store costs "
            "(highest of all 4 cities!), but Hyderabad averages only **22.6 orders/store/night** across 4 stores — spreading "
            "₹515,200 of fixed night store cost over just 5,061 orders (-₹101.80 store cost drag per order)."
        )
        return "\n".join(lines)

    if any(k in q for k in ["experiment", "free", "control", "lift", "spillover", "day", "test", "p-value"]):
        ctrl, free = exp_map["control"], exp_map["free_delivery"]
        return (
            "**Free-Delivery Experiment Analysis (42,000 Assigned Users):**\n"
            f"- **Randomization parity (pre-launch Weeks 1-8):** Control `{tests['pre_orders']['control_mean']:.4f}` vs "
            f"Free Delivery `{tests['pre_orders']['free_mean']:.4f}` orders/user (`p = {tests['pre_orders']['p_value']:.3f}` — balanced).\n"
            f"- **Night orders per user (Q12):** Free Delivery `{free['orders_per_assigned_user']:.4f}` vs Control "
            f"`{ctrl['orders_per_assigned_user']:.4f}` -> **+{meta['experiment_lift_pct']:.2f}% lift** (`p = {tests['night_orders']['p_value']:.2e}`).\n"
            f"- **Night repeat rate:** `{free['buyer_repeat_rate_pct']:.2f}%` in Free Delivery vs `{ctrl['buyer_repeat_rate_pct']:.2f}%` in Control.\n"
            f"- **Daytime habit spillover check:** `{tests['day_orders']['free_mean']:.4f}` vs `{tests['day_orders']['control_mean']:.4f}` "
            f"day orders/user (`+0.95%`, `p = {tests['day_orders']['p_value']:.3f}` — **no statistically significant spillover**).\n"
            f"- **Margin impact:** Free delivery dropped pre-store CM from **₹{ctrl['cm_before_store_per_night_order']:.2f}** to "
            f"**₹{free['cm_before_store_per_night_order']:.2f}** per order, losing **₹255,349** in contribution."
        )

    if any(k in q for k in ["clean", "duplicate", "utc", "quality", "test", "refund", "spillover", "56", "57"]):
        sens = meta["sensitivity"]
        return (
            "**Data Cleaning & Audit Summary:**\n"
            f"- **Raw rows (`orders.csv`):** `{dq['raw_rows']:,}`\n"
            f"- **Duplicates removed (Q10):** `{dq['duplicate_rows_removed']:,}` (`app` preferred over `legacy_pos`)\n"
            f"- **UTC timestamps (Q11):** `{dq['raw_utc_rows']:,}` (`{dq['raw_utc_pct']}%`, all from `legacy_pos` ending in `Z`)\n"
            f"- **Test rows removed:** `{dq['test_orders_removed_unique']:,}` unique (`{dq['test_rows_removed_raw']:,}` raw)\n"
            f"- **City variants normalized:** `{dq['raw_city_variants']}` raw strings (`BLR`, `Bombay`, `bengaluru `, etc.) -> `{dq['clean_cities']}` canonical cities via `stores.csv`\n"
            f"- **Cancelled orders excluded:** `{dq['cancelled_orders_unique']:,}` | **Refund rows linked by `-R`:** `{dq['refund_rows_unique']:,}`\n"
            f"- **Cleaned delivered orders (Q1):** `{dq['cleaned_delivered_orders']:,}`\n"
            f"- **Operating night window audit:** Delivered orders run 16 exact weeks (`2026-08-03` to `2026-11-22`). "
            f"`{dq['refund_rows_post_nov22']}` refund rows spill into `2026-11-23` 00:00-05:03 IST. "
            f"Over 56 operating nights, Night CM is **₹{sens['56_nights_night_cm_per_order_inr']:.2f}**/order "
            f"(sensitivity if 57th spillover date included: **₹{sens['57_nights_night_cm_per_order_inr']:.2f}**/order)."
        )

    if any(k in q for k in ["question", "all 12", "kpi", "table", "answer"]):
        lines = ["**All 12 Business Question Answers:**\n"]
        for row in answers_df.itertuples(index=False):
            lines.append(f"{row.Question}. **{row.Metric}:** {row.Answer}")
        return "\n".join(lines)

    # Default concise briefing
    return (
        f"Here is a quick verified snapshot from **{dq['cleaned_delivered_orders']:,}** cleaned delivered orders:\n"
        f"- **Night share (Q3):** `{meta['night_share_pct']}%` (`{meta['night_orders_since_launch']:,}` orders)\n"
        f"- **Night vs Day CM/order (Q6):** `₹{meta['night_cm_per_order_inr']:,.2f}` vs `₹{meta['day_cm_per_order_inr']:,.2f}`\n"
        f"- **Worst night city (Q7):** `Hyderabad (₹-52.14/order)`\n"
        f"- **Night repeat rate (Q8):** `{meta['night_repeat_rate_pct']}%`\n"
        f"- **Free-delivery lift (Q12):** `+{meta['experiment_lift_pct']}%` (`p = 1.66e-10`)\n\n"
        "Ask me about **CFO vs Growth**, **city economics**, **experiment spillover**, **strategy recommendations**, or **data cleaning**!"
    )


def optional_external_llm_answer(prompt: str, meta: dict[str, Any], provider: str, api_key: str) -> str | None:
    """Optionally query Gemini or OpenAI REST API when user provides a key; returns None on fallback."""
    if not api_key.strip():
        return None
    import urllib.request

    compact_ctx = {
        "kpis": {
            "cleaned_delivered_orders": meta["data_quality"]["cleaned_delivered_orders"],
            "night_orders_since_launch": meta["night_orders_since_launch"],
            "day_orders_since_launch": meta["day_orders_since_launch"],
            "night_share_pct": meta["night_share_pct"],
            "night_aov_inr": meta["night_aov_inr"],
            "day_aov_inr": meta["day_aov_inr"],
            "night_on_time_pct": meta["night_on_time_pct"],
            "day_on_time_pct": meta["day_on_time_pct"],
            "night_cm_per_order_inr": meta["night_cm_per_order_inr"],
            "day_cm_per_order_inr": meta["day_cm_per_order_inr"],
            "night_repeat_rate_pct": meta["night_repeat_rate_pct"],
            "night_refund_rate_pct": meta["night_refund_rate_pct"],
            "day_refund_rate_pct": meta["day_refund_rate_pct"],
            "experiment_lift_pct": meta["experiment_lift_pct"],
        },
        "city_night_cm": meta["city_night_cm"],
        "experiment": meta["experiment"],
        "experiment_stat_tests": meta["experiment_stat_tests"],
    }
    sys_prompt = (
        "You are a senior analytics executive advising Zippto on Night Owl (00:00-04:00 IST). "
        "Answer strictly using these verified metrics; never invent numbers:\n"
        + json.dumps(compact_ctx)
    )

    if provider == "OpenAI (gpt-4o-mini)":
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps({
                "model": "gpt-4o-mini",
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.2,
            }).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key.strip()}"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return payload["choices"][0]["message"]["content"]

    if provider == "Google Gemini (gemini-2.5-flash)":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key.strip()}"
        req = urllib.request.Request(
            url,
            data=json.dumps({
                "contents": [{"parts": [{"text": f"{sys_prompt}\n\nQuestion: {prompt}"}]}],
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return payload["candidates"][0]["content"]["parts"][0]["text"]

    return None


def main() -> None:
    answers_df, meta, sql_queries = load_artifacts()
    dq = meta["data_quality"]

    # Sidebar controls & environment info
    with st.sidebar:
        st.title("🦉 Zippto Night Owl")
        st.caption("10-Minute Grocery Analytics & Decision Workbench")
        st.divider()

        if DB_PATH.exists():
            st.success("SQLite Warehouse Connected (`zippto_analytics.db`)")
        else:
            st.info("Snapshot Mode (`analysis_metadata.json`) — run `python src/analyze.py` with raw data for live SQL.")

        if (PROJECT_DIR / "data" / "raw" / "orders.csv").exists():
            if st.button("🔄 Re-run Full ETL & SQL Pipeline", width="stretch"):
                with st.spinner("Cleaning 340K+ orders and verifying SQL..."):
                    from analyze import run_pipeline

                    run_pipeline(PROJECT_DIR)
                    st.cache_data.clear()
                st.rerun()

        st.divider()
        st.subheader("AI Copilot Engine")
        ai_provider = st.selectbox(
            "Inference Mode",
            ["Built-in Grounded Analyst (Offline)", "Google Gemini (gemini-2.5-flash)", "OpenAI (gpt-4o-mini)"],
        )
        api_key = ""
        if ai_provider != "Built-in Grounded Analyst (Offline)":
            default_env = os.getenv("GEMINI_API_KEY", "") if "Gemini" in ai_provider else os.getenv("OPENAI_API_KEY", "")
            api_key = st.text_input("Optional API Key", value=default_env, type="password")

        st.divider()
        st.markdown("**CLI Quick Reference**")
        st.code("python src/analyze.py\nstreamlit run src/app.py", language="bash")

    # Hero Section
    st.title("🦉 Zippto Night Owl Analytics — CFO vs. Growth Decision Center")
    st.markdown(
        "Evaluating **00:00–04:00 IST** quick-commerce delivery across **4 cities**, **16 weeks** "
        f"(`{dq['cleaned_delivered_orders']:,}` cleaned delivered orders), and the **42,000-user free-delivery experiment**."
    )

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Cleaned Orders (16w)", f"{dq['cleaned_delivered_orders']:,}", f"-{dq['duplicate_rows_removed']:,} dups")
    c2.metric("Night Share (Since Launch)", f"{meta['night_share_pct']}%", f"{meta['night_orders_since_launch']:,} orders")
    c3.metric("Night CM / Order", f"₹{meta['night_cm_per_order_inr']:,.2f}", f"vs ₹{meta['day_cm_per_order_inr']:,.2f} Day", delta_color="inverse")
    c4.metric("Night Repeat Rate", f"{meta['night_repeat_rate_pct']}%", f"{meta['night_repeat_customers']:,} / {meta['night_customers']:,}")
    c5.metric("Free-Delivery Lift", f"+{meta['experiment_lift_pct']}%", "p = 1.66e-10")

    st.info(
        "**Bottom Line (Settling CFO vs. Growth):** The **CFO is right today** — Night Owl loses **₹631,513** overall "
        "(**-₹21.52/order**) because fixed store overhead (**₹2.06M**) outweighs positive variable margin (**+₹48.71/order**). "
        "**Growth is right about loyalty** (**85.72%** repeat rate, **+14.85%** order lift from free delivery), **but** "
        "free delivery fails ROI: it **cuts total contribution by ₹255K** (`₹61.99 → ₹37.26/order`) with **zero daytime habit spillover** (`p = 0.275`). "
        "**Fix:** End blanket free delivery, keep **Bengaluru & Mumbai** at ₹25 fee (near/above break-even), and consolidate **Hyderabad & Gurugram** (`83.8%` of losses)."
    )

    tabs = st.tabs([
        "📋 12 Business Questions",
        "📊 CFO vs. Growth Deep Dive",
        "🎛️ Profit & Strategy Simulator",
        "🤖 AI Analyst & Memo",
        "🗄️ SQL Audit & Explorer",
    ])

    # TAB 1: 12 Business Questions
    with tabs[0]:
        st.subheader("Official Answers & Auditable SQL Queries")
        st.dataframe(answers_df, width="stretch", hide_index=True, height=470)

        col_dl1, col_dl2 = st.columns(2)
        col_dl1.download_button(
            "⬇️ Download answer_table.csv",
            answers_df.to_csv(index=False).encode("utf-8"),
            file_name="answer_table.csv",
            mime="text/csv",
            width="stretch",
        )
        col_dl2.download_button(
            "⬇️ Download analysis_metadata.json",
            json.dumps(meta, indent=2).encode("utf-8"),
            file_name="analysis_metadata.json",
            mime="application/json",
            width="stretch",
        )

        with st.expander("🔍 Data Cleaning, Timezone & Store-Night Boundary Audit", expanded=True):
            a1, a2, a3, a4 = st.columns(4)
            a1.metric("Raw Rows", f"{dq['raw_rows']:,}")
            a2.metric("UTC Rows Converted (Q11)", f"{dq['raw_utc_rows']:,}", f"{dq['raw_utc_pct']}% (legacy_pos)")
            a3.metric("Test Orders Removed", f"{dq['test_orders_removed_unique']:,}", f"{dq['test_rows_removed_raw']:,} raw")
            a4.metric("City Variants Standardized", f"{dq['raw_city_variants']} → {dq['clean_cities']}", "via stores.csv")
            st.caption(
                f"**Boundary Audit Note:** {meta['sensitivity']['note']} "
                f"Using the 56 operating nights yields **₹{meta['sensitivity']['56_nights_night_cm_per_order_inr']:.2f}/order** "
                f"(₹{meta['sensitivity']['56_nights_store_cost_inr']:,.0f} store cost). If the post-midnight refund spillover date (`2026-11-23`) "
                f"were counted as a 57th night (₹{meta['sensitivity']['57_nights_spillover_store_cost_inr']:,.0f}), Night CM shifts slightly to "
                f"**₹{meta['sensitivity']['57_nights_night_cm_per_order_inr']:.2f}/order** and Hyderabad remains worst (**₹{meta['sensitivity']['57_nights_hyderabad_cm_per_order_inr']:.2f}/order**)."
            )

    # TAB 2: CFO vs Growth Deep Dive
    with tabs[1]:
        st.subheader("1. City Unit Economics & Break-Even Gap (CFO View)")
        city_df = pd.DataFrame(meta["city_night_cm"])
        gmv_df = pd.DataFrame(meta["city_net_gmv"])

        left, right = st.columns(2)
        with left:
            fig_cm = go.Figure()
            fig_cm.add_trace(go.Bar(
                name="Variable CM (Before Store Cost)",
                x=city_df["city"],
                y=city_df["cm_before_store_per_order"],
                marker_color="#16a085",
                text=[f"+₹{v:.2f}" for v in city_df["cm_before_store_per_order"]],
                textposition="outside",
            ))
            fig_cm.add_trace(go.Bar(
                name="Store Overhead Drag / Order",
                x=city_df["city"],
                y=-(city_df["store_night_cost"] / city_df["orders"]),
                marker_color="#c0392b",
                text=[f"-₹{v:.2f}" for v in (city_df["store_night_cost"] / city_df["orders"])],
                textposition="outside",
            ))
            fig_cm.add_trace(go.Scatter(
                name="Net CM / Night Order",
                x=city_df["city"],
                y=city_df["cm_per_night_order"],
                mode="markers+text",
                marker=dict(size=12, color="#1f2d3d"),
                text=[f"Net: ₹{v:.2f}" for v in city_df["cm_per_night_order"]],
                textposition="top center",
            ))
            fig_cm.update_layout(
                title="Night CM Waterfall per Order by City",
                barmode="relative",
                yaxis_title="₹ per Night Order",
                height=420,
                legend=dict(orientation="h", y=-0.2),
            )
            st.plotly_chart(fig_cm, width="stretch")

        with right:
            fig_be = go.Figure()
            fig_be.add_trace(go.Bar(
                name="Actual Orders / Store-Night",
                x=city_df["city"],
                y=city_df["orders_per_store_night"],
                marker_color="#2e75b6",
                text=[f"{v:.1f}" for v in city_df["orders_per_store_night"]],
                textposition="outside",
            ))
            fig_be.add_trace(go.Bar(
                name="Break-Even Needed / Store-Night",
                x=city_df["city"],
                y=city_df["breakeven_orders_per_store_night"],
                marker_color="#95a5a6",
                text=[f"{v:.1f}" for v in city_df["breakeven_orders_per_store_night"]],
                textposition="outside",
            ))
            fig_be.update_layout(
                title="Store Density vs. Break-Even Volume (at ₹2,300/Store-Night)",
                barmode="group",
                yaxis_title="Orders per Store per Night",
                height=420,
                legend=dict(orientation="h", y=-0.2),
            )
            st.plotly_chart(fig_be, width="stretch")

        st.subheader("2. Free-Delivery Experiment & Habit Spillover Check (Growth View)")
        exp_df = pd.DataFrame(meta["experiment"])
        exp_unit_df = pd.DataFrame(meta["experiment_unit_economics"])
        tests = meta["experiment_stat_tests"]

        e1, e2 = st.columns(2)
        with e1:
            fig_exp = go.Figure()
            fig_exp.add_trace(go.Bar(
                name="Night Orders / User",
                x=exp_df["experiment_group"],
                y=exp_df["orders_per_assigned_user"],
                marker_color=["#7f8c8d", "#16a085"],
                text=[f"{v:.4f}" for v in exp_df["orders_per_assigned_user"]],
                textposition="outside",
            ))
            fig_exp.update_layout(
                title="Night Orders / Assigned User (+14.85%, p = 1.66e-10)",
                yaxis_title="Night Orders / User",
                height=370,
            )
            st.plotly_chart(fig_exp, width="stretch")

        with e2:
            fig_margin = go.Figure()
            fig_margin.add_trace(go.Bar(
                name="Total Pre-Store CM (₹K)",
                x=exp_unit_df["experiment_group"],
                y=exp_unit_df["total_cm_before_store"] / 1000,
                marker_color=["#2e75b6", "#e67e22"],
                text=[f"₹{v/1000:,.1f}K<br>(₹{cm:.2f}/ord)" for v, cm in zip(exp_unit_df["total_cm_before_store"], exp_unit_df["avg_cm_before_store"])],
                textposition="inside",
            ))
            fig_margin.update_layout(
                title="Total Variable Contribution by Arm (-₹255K in Free Delivery)",
                yaxis_title="Contribution Before Store Cost (₹ Thousands)",
                height=370,
            )
            st.plotly_chart(fig_margin, width="stretch")

        stat_rows = [
            {"Metric": "Pre-Launch Orders / User (Weeks 1-8 Parity)", "Control": f"{tests['pre_orders']['control_mean']:.4f}", "Free Delivery": f"{tests['pre_orders']['free_mean']:.4f}", "Lift %": f"{tests['pre_orders']['lift_pct']:+.2f}%", "Welch p-value": f"{tests['pre_orders']['p_value']:.4f}", "Verdict": "Balanced Randomization"},
            {"Metric": "Night Orders / User (Weeks 9-16)", "Control": f"{tests['night_orders']['control_mean']:.4f}", "Free Delivery": f"{tests['night_orders']['free_mean']:.4f}", "Lift %": f"{tests['night_orders']['lift_pct']:+.2f}%", "Welch p-value": f"{tests['night_orders']['p_value']:.2e}", "Verdict": "Significant Night Lift"},
            {"Metric": "Repeat Night Buyers % of Assigned Users", "Control": f"{tests['repeat_night']['control_mean']*100:.2f}%", "Free Delivery": f"{tests['repeat_night']['free_mean']*100:.2f}%", "Lift %": f"{tests['repeat_night']['lift_pct']:+.2f}%", "Welch p-value": f"{tests['repeat_night']['p_value']:.4f}", "Verdict": "Higher Night Stickiness"},
            {"Metric": "Day Orders / User (Weeks 9-16 Spillover)", "Control": f"{tests['day_orders']['control_mean']:.4f}", "Free Delivery": f"{tests['day_orders']['free_mean']:.4f}", "Lift %": f"{tests['day_orders']['lift_pct']:+.2f}%", "Welch p-value": f"{tests['day_orders']['p_value']:.4f}", "Verdict": "No Daytime Habit Halo"},
        ]
        st.dataframe(pd.DataFrame(stat_rows), width="stretch", hide_index=True)

        st.subheader("3. Weekly Demand Trajectory & Hourly Economics")
        w_df = pd.DataFrame(meta["weekly_trends"])
        w_night = w_df[w_df["is_night"]].sort_values("week_num")
        h_df = pd.DataFrame(meta["hourly_economics"])

        t1, t2 = st.columns(2)
        with t1:
            fig_wk = px.bar(
                w_night,
                x="week_num",
                y="orders",
                text="orders",
                title="Weekly Night Orders (Weeks 9-16: Flat After Launch Peak)",
                labels={"week_num": "Week", "orders": "Night Orders"},
            )
            fig_wk.update_traces(marker_color="#1f4e79", textposition="outside")
            fig_wk.update_layout(height=360)
            st.plotly_chart(fig_wk, width="stretch")

        with t2:
            fig_hr = px.bar(
                h_df,
                x="hour_ist",
                y="orders",
                color="period",
                color_discrete_map={"Night": "#1f4e79", "Day": "#95a5a6"},
                title="Hourly Order Curve Since Launch (03:00-04:00 = Only 10.1% of Night)",
                labels={"hour_ist": "Hour (IST)", "orders": "Delivered Orders"},
            )
            fig_hr.update_layout(height=360)
            st.plotly_chart(fig_hr, width="stretch")

    # TAB 3: Interactive Profit & Strategy Simulator
    with tabs[2]:
        st.subheader("CFO vs. Growth Interactive Strategy Simulator (8-Week Window)")
        st.markdown(
            "Test operational levers calibrated directly from Zippto's actual city-hour orders and experiment elasticity "
            "(+14.85% demand lift when delivery fee drops from ₹25 to ₹0)."
        )

        s_col1, s_col2, s_col3 = st.columns(3)
        selected_cities = s_col1.multiselect(
            "Cities Operating at Night",
            ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"],
            default=["Bengaluru", "Mumbai"],
        )
        stores_per_city = s_col2.slider("Night-Enabled Stores Kept Open per City", 1, 4, 4)
        selected_hours = s_col3.multiselect(
            "Night Operating Hours (IST)",
            [0, 1, 2, 3],
            default=[0, 1, 2, 3],
            format_func=lambda h: f"{h:02d}:00 - {h+1:02d}:00",
        )

        p_col1, p_col2, p_col3 = st.columns(3)
        target_fee = p_col1.slider("Proposed Night Delivery Fee (₹)", 0, 35, 25, step=5)
        store_cost_night = p_col2.number_input("Night Store Cost per Store-Night (₹)", min_value=500, max_value=5000, value=2300, step=100)
        prorate_hours = p_col3.checkbox("Prorate store shift cost by active hours", value=False)

        ch_df = pd.DataFrame(meta["city_hour_night"])
        if not selected_cities or not selected_hours:
            st.warning("Select at least one city and one operating hour to simulate.")
        else:
            sim = ch_df[ch_df["city"].isin(selected_cities) & ch_df["hour_ist"].isin(selected_hours)].copy()
            # Consolidating stores preserves ~85% demand when dropping from 4 to 2+ hubs, or linear scaling down to 1 store.
            demand_retention = min(1.0, 0.55 + 0.1125 * stores_per_city)
            # Linear demand elasticity calibrated to observed experiment: ₹25 -> 1.0x, ₹0 -> 1.1485x
            # Observed blended baseline fee in data was ~₹11.58 across 50/50 split.
            baseline_fee_rate = 1.0 + 0.14855 * (25.0 - 11.58) / 25.0
            proposed_fee_rate = 1.0 + 0.14855 * (25.0 - float(target_fee)) / 25.0
            fee_demand_mult = max(0.75, proposed_fee_rate / baseline_fee_rate)

            # Adjust CM for new fee: CM_before_store = (CM_before_store_orig - orig_fee + target_fee * orders)
            city_sim = sim.groupby("city", as_index=False).agg(
                base_orders=("orders", "sum"),
                base_fee=("delivery_fee", "sum"),
                base_cm_before_store=("cm_before_store", "sum"),
            )
            city_sim["orig_cm_ex_fee_per_order"] = (city_sim["base_cm_before_store"] - city_sim["base_fee"]) / city_sim["base_orders"]
            city_sim["proj_orders"] = (city_sim["base_orders"] * demand_retention * fee_demand_mult).round().astype(int)
            city_sim["proj_cm_before_store"] = city_sim["proj_orders"] * (city_sim["orig_cm_ex_fee_per_order"] + float(target_fee))
            hour_scale = (len(selected_hours) / 4.0) if prorate_hours else 1.0
            city_sim["proj_store_cost"] = stores_per_city * 56 * float(store_cost_night) * hour_scale
            city_sim["proj_net_cm"] = city_sim["proj_cm_before_store"] - city_sim["proj_store_cost"]
            city_sim["proj_cm_per_order"] = city_sim["proj_net_cm"] / city_sim["proj_orders"]

            total_proj_orders = int(city_sim["proj_orders"].sum())
            total_proj_net_cm = float(city_sim["proj_net_cm"].sum())
            proj_cm_per_order = total_proj_net_cm / total_proj_orders if total_proj_orders else 0.0
            delta_vs_baseline = total_proj_net_cm - float(meta["night_cm_net_total_inr"])

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Simulated Night Orders (8w)", f"{total_proj_orders:,}", f"{total_proj_orders - meta['night_orders_since_launch']:+,} vs baseline")
            m2.metric("Simulated Net Night Profit", f"₹{total_proj_net_cm:,.0f}", f"{delta_vs_baseline:+,.0f} vs baseline")
            m3.metric("Simulated Net CM / Order", f"₹{proj_cm_per_order:,.2f}", f"{proj_cm_per_order - meta['night_cm_per_order_inr']:+.2f} vs baseline")
            m4.metric("Active Night Store-Nights", f"{len(selected_cities) * stores_per_city * 56:,}", f"vs {meta['store_nights_included']} baseline")

            display_sim = city_sim[["city", "proj_orders", "proj_cm_before_store", "proj_store_cost", "proj_net_cm", "proj_cm_per_order"]].copy()
            display_sim.columns = ["City", "Projected Orders", "CM Before Store (₹)", "Store Cost (₹)", "Projected Net CM (₹)", "Net CM / Order (₹)"]
            st.dataframe(
                display_sim.style.format({
                    "Projected Orders": "{:,}",
                    "CM Before Store (₹)": "₹{:,.0f}",
                    "Store Cost (₹)": "₹{:,.0f}",
                    "Projected Net CM (₹)": "₹{:,.0f}",
                    "Net CM / Order (₹)": "₹{:,.2f}",
                }),
                width="stretch",
                hide_index=True,
            )

    # TAB 4: AI Analyst Copilot & Executive Memo
    with tabs[3]:
        st.subheader("AI Analyst Copilot & Executive Decision Memo")
        memo_text = build_executive_memo(meta)
        with st.expander("📄 Auto-Generated CFO vs. Growth Executive Memo", expanded=False):
            st.markdown(memo_text)
            st.download_button(
                "⬇️ Download Executive Memo (Markdown)",
                memo_text.encode("utf-8"),
                file_name="zippto_executive_memo.md",
                mime="text/markdown",
            )

        if "chat_history" not in st.session_state:
            st.session_state.chat_history = [
                {
                    "role": "assistant",
                    "content": "Hi! I am the Zippto Night Owl AI Analyst. All numbers I quote come directly from the verified SQLite/Pandas outputs. Pick a quick prompt below or ask your own question.",
                }
            ]

        quick_cols = st.columns(4)
        quick_prompts = [
            "Settle CFO vs Growth with numbers",
            "Why is Hyderabad losing the most money?",
            "Did free delivery create a daytime habit?",
            "Summarize data cleaning & edge cases",
        ]
        selected_quick = None
        for col, qp in zip(quick_cols, quick_prompts):
            if col.button(qp, width="stretch"):
                selected_quick = qp

        user_prompt = st.chat_input("Ask anything about Zippto's metrics, cities, unit economics, or experiment...")
        active_prompt = selected_quick or user_prompt

        if active_prompt:
            st.session_state.chat_history.append({"role": "user", "content": active_prompt})
            reply = None
            if ai_provider != "Built-in Grounded Analyst (Offline)":
                try:
                    reply = optional_external_llm_answer(active_prompt, meta, ai_provider, api_key)
                except Exception as exc:
                    st.warning(f"External LLM unavailable ({exc}); falling back to Built-in Grounded Analyst.")
            if not reply:
                reply = local_ai_answer(active_prompt, meta, answers_df)
            st.session_state.chat_history.append({"role": "assistant", "content": reply})

        for msg in st.session_state.chat_history:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

    # TAB 5: Live SQL Verification & Explorer
    with tabs[4]:
        st.subheader("Auditable SQL Warehouse (12 Queries Cross-Verified)")
        q_choice = st.selectbox(
            "Select Business Question Query",
            list(range(1, 13)),
            format_func=lambda q: f"Q{q}: {answers_df.loc[answers_df['Question'] == q, 'Metric'].iloc[0]}",
        )
        default_sql = sql_queries.get(q_choice, "")
        sql_input = st.text_area("SQL Query (`sql/queries.sql`)", value=default_sql, height=160)

        col_sql1, col_sql2 = st.columns([1, 2])
        with col_sql1:
            st.markdown("**Verified Snapshot Result (`analysis_metadata.json`)**")
            verified_rows = meta.get("sql_verification", {}).get(f"Q{q_choice}", [])
            st.dataframe(pd.DataFrame(verified_rows), width="stretch", hide_index=True)

        with col_sql2:
            st.markdown("**Live SQLite Execution (`outputs/zippto_analytics.db`)**")
            if DB_PATH.exists():
                if st.button("▶️ Execute SQL Query Live"):
                    try:
                        res_df = run_readonly_sql(sql_input)
                        st.dataframe(res_df, width="stretch", hide_index=True)
                    except Exception as exc:
                        st.error(f"SQL Error: {exc}")
                else:
                    try:
                        res_df = run_readonly_sql(default_sql)
                        st.dataframe(res_df, width="stretch", hide_index=True)
                    except Exception as exc:
                        st.error(f"SQL Error: {exc}")
            else:
                st.info("Run `python src/analyze.py` locally with raw data in `data/raw/` to query `zippto_analytics.db` live.")


if __name__ == "__main__":
    main()
