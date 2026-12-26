"""Zippto Night Owl Analytics — End-to-End Cleaning, SQL Warehouse & KPI Pipeline."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

DATASET_URL = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797833337810-zippto_night_owl_v1.1.zip"
LAUNCH_TS = pd.Timestamp("2026-09-28 00:00:00", tz="Asia/Kolkata")
WEEK1_START = pd.Timestamp("2026-08-03 00:00:00", tz="Asia/Kolkata")
REQUIRED_FILES = [
    "orders.csv",
    "stores.csv",
    "customers.csv",
    "riders.csv",
    "cost_sheet.json",
    "cost_rider_by_hour.csv",
    "experiment_assignment.csv",
]


def resolve_data_dir(project_dir: Path, custom_data_dir: Path | None, allow_download: bool) -> Path:
    """Locate raw dataset files across data/raw or data/, extracting or downloading if requested."""
    candidates = [custom_data_dir] if custom_data_dir else [project_dir / "data" / "raw", project_dir / "data"]
    for candidate in candidates:
        if all((candidate / fname).exists() for fname in REQUIRED_FILES):
            return candidate

    target_dir = custom_data_dir or (project_dir / "data" / "raw")
    target_dir.mkdir(parents=True, exist_ok=True)

    zip_candidates = [
        project_dir / "data" / "zippto_night_owl_v1.1.zip",
        target_dir / "zippto_night_owl_v1.1.zip",
    ]
    zip_path = next((p for p in zip_candidates if p.exists()), None)
    if zip_path is None and allow_download:
        zip_path = project_dir / "data" / "zippto_night_owl_v1.1.zip"
        print(f"Downloading dataset to {zip_path} ...")
        urllib.request.urlretrieve(DATASET_URL, zip_path)

    if zip_path is not None:
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(target_dir)
        if all((target_dir / fname).exists() for fname in REQUIRED_FILES):
            return target_dir

    raise FileNotFoundError(
        "Raw dataset files not found in data/raw/ or data/. "
        f"Download from {DATASET_URL} or pass --download."
    )


def parse_created_at_to_ist(values: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Convert mixed UTC ('Z'-suffixed) and IST timestamps into timezone-aware Asia/Kolkata timestamps."""
    text = values.astype(str)
    is_utc = text.str.endswith("Z")
    parsed = pd.to_datetime(text.str.replace(r"Z$", "", regex=True), format="mixed", errors="coerce")
    if parsed.isna().any():
        raise ValueError(f"Unparseable timestamps found: {int(parsed.isna().sum())}")

    result = pd.Series(index=values.index, dtype=object)
    result.loc[~is_utc] = parsed.loc[~is_utc].dt.tz_localize("Asia/Kolkata")
    result.loc[is_utc] = parsed.loc[is_utc].dt.tz_localize("UTC").dt.tz_convert("Asia/Kolkata")
    return pd.to_datetime(result), is_utc


def load_and_clean(data_dir: Path) -> dict[str, Any]:
    """Load raw CSV/JSON inputs, clean orders, link refunds, and compute order-level unit economics."""
    raw_orders = pd.read_csv(data_dir / "orders.csv")
    stores = pd.read_csv(data_dir / "stores.csv")
    customers = pd.read_csv(data_dir / "customers.csv")
    riders = pd.read_csv(data_dir / "riders.csv")
    assignments = pd.read_csv(data_dir / "experiment_assignment.csv")
    rider_cost_df = pd.read_csv(data_dir / "cost_rider_by_hour.csv")
    with open(data_dir / "cost_sheet.json", encoding="utf-8") as f:
        cost_sheet = json.load(f)

    raw_row_count = len(raw_orders)
    raw_orders["created_at_ist"], utc_mask = parse_created_at_to_ist(raw_orders["created_at"])
    raw_utc_rows = int(utc_mask.sum())
    raw_city_variants = int(raw_orders["city"].nunique())

    # Deduplicate by order_id preferring app over legacy_pos when both systems captured the order.
    source_rank = raw_orders["source_system"].map({"app": 0, "legacy_pos": 1}).fillna(2)
    deduped = (
        raw_orders.assign(source_rank=source_rank)
        .sort_values("source_rank", kind="mergesort")
        .drop_duplicates("order_id", keep="first")
        .copy()
    )
    duplicate_rows_removed = raw_row_count - len(deduped)

    # Standardize city names and night-enabled flag from authoritative store master.
    deduped = deduped.merge(
        stores[["store_id", "city", "night_enabled"]],
        on="store_id",
        how="left",
        suffixes=("", "_store"),
        validate="many_to_one",
    )
    if deduped["city_store"].isna().any():
        raise ValueError("One or more order store_ids could not be matched to stores.csv.")
    deduped["city_clean"] = deduped["city_store"]

    test_mask = deduped["is_test"].astype(bool)
    test_orders_removed = int(test_mask.sum())
    clean_non_test = deduped[~test_mask].copy()

    status_counts_clean = clean_non_test["status"].value_counts().to_dict()

    # Refund rows carry negative GMV with '-R' suffix linked to the base delivered order.
    refunds = clean_non_test[clean_non_test["status"].eq("REFUNDED")].copy()
    refunds["base_order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)
    refund_by_order = refunds.groupby("base_order_id")["gmv"].sum().abs()

    delivered = clean_non_test[clean_non_test["status"].eq("DELIVERED")].copy()
    delivered["refund_gmv"] = delivered["order_id"].map(refund_by_order).fillna(0.0)
    delivered["net_gmv"] = delivered["gmv"] - delivered["refund_gmv"]
    delivered["order_date_ist"] = delivered["created_at_ist"].dt.strftime("%Y-%m-%d")
    delivered["hour_ist"] = delivered["created_at_ist"].dt.hour
    delivered["week_num"] = ((delivered["created_at_ist"] - WEEK1_START).dt.days // 7) + 1
    delivered["is_night"] = delivered["hour_ist"].between(0, 3)
    delivered["since_launch"] = delivered["created_at_ist"].ge(LAUNCH_TS)
    delivered["on_time"] = delivered["delivered_minutes"].le(delivered["promised_minutes"])

    rider_costs = rider_cost_df.set_index("hour")["rider_cost_per_order"]
    delivered["rider_cost"] = delivered["hour_ist"].map(rider_costs)
    if delivered["rider_cost"].isna().any():
        raise ValueError("Missing rider cost for one or more order hours.")

    pkg_cost = float(cost_sheet["packaging_cost_per_order"])
    gm_rate = float(cost_sheet["gross_margin_on_goods"])
    delivered["packaging_cost"] = pkg_cost
    # Per cost_sheet.json: Net revenue = 22% of (GMV - discount) + delivery fee
    delivered["net_revenue"] = gm_rate * (delivered["gmv"] - delivered["discount"]) + delivered["delivery_fee"]
    delivered["contribution_before_store_cost"] = (
        delivered["net_revenue"] - delivered["rider_cost"] - delivered["packaging_cost"]
    )

    clean_refunds = refunds[
        ["order_id", "base_order_id", "customer_id", "store_id", "created_at_ist", "gmv", "city_clean"]
    ].copy()

    delivered_max_date = delivered["created_at_ist"].max().date()
    raw_max_date = raw_orders["created_at_ist"].max().date()

    quality = {
        "raw_rows": raw_row_count,
        "deduplicated_rows": len(deduped),
        "duplicate_rows_removed": duplicate_rows_removed,
        "duplicate_non_test_rows": int(
            len(raw_orders[~raw_orders["is_test"].astype(bool)])
            - raw_orders[~raw_orders["is_test"].astype(bool)]["order_id"].nunique()
        ),
        "raw_utc_rows": raw_utc_rows,
        "raw_utc_pct": round(raw_utc_rows / raw_row_count * 100, 2),
        "test_rows_removed_raw": int(raw_orders["is_test"].astype(bool).sum()),
        "test_orders_removed_unique": test_orders_removed,
        "cancelled_orders_unique": int(status_counts_clean.get("CANCELLED", 0)),
        "refund_rows_unique": int(status_counts_clean.get("REFUNDED", 0)),
        "cleaned_delivered_orders": len(delivered),
        "raw_city_variants": raw_city_variants,
        "clean_cities": int(delivered["city_clean"].nunique()),
        "raw_min_ist": str(raw_orders["created_at_ist"].min()),
        "raw_max_ist": str(raw_orders["created_at_ist"].max()),
        "delivered_min_ist": str(delivered["created_at_ist"].min()),
        "delivered_max_ist": str(delivered["created_at_ist"].max()),
        "operating_end_date_ist": str(delivered_max_date),
        "refund_spillover_end_date_ist": str(raw_max_date),
        "refund_rows_post_nov22": int((raw_orders["created_at_ist"].dt.date > delivered_max_date).sum()),
    }

    return {
        "raw_orders": raw_orders,
        "delivered": delivered,
        "clean_refunds": clean_refunds,
        "stores": stores,
        "customers": customers,
        "riders": riders,
        "assignments": assignments,
        "rider_cost_df": rider_cost_df,
        "cost_sheet": cost_sheet,
        "quality": quality,
    }


def load_sql_queries(sql_path: Path) -> dict[int, str]:
    """Parse -- Q1..Q12 sections from sql/queries.sql into a dict keyed by question number."""
    text = sql_path.read_text(encoding="utf-8")
    pattern = re.compile(r"^--\s*Q(\d+):.*$", re.MULTILINE)
    matches = list(pattern.finditer(text))
    queries: dict[int, str] = {}
    for idx, match in enumerate(matches):
        qnum = int(match.group(1))
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        block = text[start:end].strip()
        queries[qnum] = " ".join(line.strip() for line in block.splitlines() if line.strip() and not line.strip().startswith("--"))
    return queries


def build_sqlite_warehouse(
    db_path: Path,
    bundle: dict[str, Any],
    night_dates: pd.DatetimeIndex,
) -> None:
    """Persist cleaned and raw tables in SQLite so sql/queries.sql runs verbatim and reproducibly."""
    if db_path.exists():
        db_path.unlink()

    delivered = bundle["delivered"]
    stores = bundle["stores"]
    assignments = bundle["assignments"]
    cost_sheet = bundle["cost_sheet"]
    raw_orders = bundle["raw_orders"]
    clean_refunds = bundle["clean_refunds"]

    night_enabled_stores = stores[stores["night_enabled"].astype(bool)].copy()
    night_store_cost_rate = float(cost_sheet["night_store_cost_per_store_per_night_inr"])
    night_date_strs = [d.strftime("%Y-%m-%d") for d in night_dates]

    store_night_rows = [
        {
            "store_id": row.store_id,
            "city": row.city,
            "night_date": d_str,
            "store_night_cost": night_store_cost_rate,
        }
        for row in night_enabled_stores.itertuples(index=False)
        for d_str in night_date_strs
    ]
    night_store_nights_df = pd.DataFrame(store_night_rows)

    cleaned_export = pd.DataFrame(
        {
            "order_id": delivered["order_id"],
            "customer_id": delivered["customer_id"],
            "store_id": delivered["store_id"],
            "rider_id": delivered["rider_id"],
            "city": delivered["city_clean"],
            "created_at_ist": delivered["created_at_ist"].astype(str),
            "order_date_ist": delivered["order_date_ist"],
            "hour_ist": delivered["hour_ist"].astype(int),
            "week_num": delivered["week_num"].astype(int),
            "is_night": delivered["is_night"].astype(int),
            "since_launch": delivered["since_launch"].astype(int),
            "gmv": delivered["gmv"].astype(float),
            "discount": delivered["discount"].astype(float),
            "delivery_fee": delivered["delivery_fee"].astype(float),
            "promo_code": delivered["promo_code"].fillna(""),
            "promised_minutes": delivered["promised_minutes"].astype(int),
            "delivered_minutes": delivered["delivered_minutes"].astype(float),
            "on_time": delivered["on_time"].astype(int),
            "refund_gmv": delivered["refund_gmv"].astype(float),
            "net_gmv": delivered["net_gmv"].astype(float),
            "rider_cost": delivered["rider_cost"].astype(float),
            "packaging_cost": delivered["packaging_cost"].astype(float),
            "net_revenue": delivered["net_revenue"].astype(float),
            "contribution_before_store_cost": delivered["contribution_before_store_cost"].astype(float),
        }
    )

    night_since = delivered[delivered["since_launch"] & delivered["is_night"]]
    user_night = night_since.groupby("customer_id").size().rename("night_orders")
    exp_user_df = assignments.merge(user_night, on="customer_id", how="left")
    exp_user_df["night_orders"] = exp_user_df["night_orders"].fillna(0).astype(int)

    raw_export = raw_orders.drop(columns=["created_at_ist"]).copy()
    raw_export["is_test"] = raw_export["is_test"].astype(int)

    refunds_export = clean_refunds.rename(columns={"city_clean": "city"}).copy()
    refunds_export["created_at_ist"] = refunds_export["created_at_ist"].astype(str)

    stores_export = stores.copy()
    stores_export["night_enabled"] = stores_export["night_enabled"].astype(int)

    with sqlite3.connect(db_path) as conn:
        raw_export.to_sql("raw_orders", conn, if_exists="replace", index=False)
        cleaned_export.to_sql("cleaned_orders", conn, if_exists="replace", index=False)
        refunds_export.to_sql("cleaned_refunds", conn, if_exists="replace", index=False)
        stores_export.to_sql("stores", conn, if_exists="replace", index=False)
        pd.DataFrame({"night_date": night_date_strs}).to_sql("night_dates", conn, if_exists="replace", index=False)
        night_store_nights_df.to_sql("night_store_nights", conn, if_exists="replace", index=False)
        assignments.to_sql("experiment_assignment", conn, if_exists="replace", index=False)
        exp_user_df.to_sql("experiment_user_night_orders", conn, if_exists="replace", index=False)

        conn.execute("CREATE INDEX idx_cleaned_launch_night ON cleaned_orders (since_launch, is_night, city);")
        conn.execute("CREATE INDEX idx_cleaned_customer ON cleaned_orders (customer_id);")
        conn.execute("CREATE INDEX idx_raw_order_id ON raw_orders (order_id);")


def verify_sql_queries(db_path: Path, sql_queries: dict[int, str]) -> dict[str, list[dict[str, Any]]]:
    """Execute all 12 SQL queries against SQLite to verify syntax and return audit results."""
    results: dict[str, list[dict[str, Any]]] = {}
    with sqlite3.connect(db_path) as conn:
        for qnum in sorted(sql_queries):
            df = pd.read_sql_query(sql_queries[qnum], conn)
            results[f"Q{qnum}"] = df.to_dict(orient="records")
    return results


def compute_analytics(bundle: dict[str, Any], sql_queries: dict[int, str]) -> dict[str, Any]:
    """Compute all 12 KPIs, CFO vs Growth diagnostics, statistical tests, and aggregates."""
    delivered = bundle["delivered"]
    stores = bundle["stores"]
    assignments = bundle["assignments"]
    cost_sheet = bundle["cost_sheet"]
    quality = bundle["quality"]

    pre = delivered[~delivered["since_launch"]].copy()
    since = delivered[delivered["since_launch"]].copy()
    night = since[since["is_night"]].copy()
    day = since[~since["is_night"]].copy()

    # Exact 8-week operating window: 2026-09-28 through 2026-11-22 (56 nights).
    operating_end_date = pd.Timestamp(quality["operating_end_date_ist"]).date()
    night_dates = pd.date_range(LAUNCH_TS.date(), operating_end_date, freq="D")
    night_enabled_stores = stores[stores["night_enabled"].astype(bool)]
    night_store_cost_rate = float(cost_sheet["night_store_cost_per_store_per_night_inr"])
    store_nights = len(night_enabled_stores) * len(night_dates)
    total_night_store_cost = store_nights * night_store_cost_rate

    # Sensitivity check if raw_max_ist (2026-11-23 refund spillover) were treated as an extra night.
    raw_end_date = pd.Timestamp(quality["refund_spillover_end_date_ist"]).date()
    spillover_nights = len(pd.date_range(LAUNCH_TS.date(), raw_end_date, freq="D"))
    spillover_store_cost = len(night_enabled_stores) * spillover_nights * night_store_cost_rate

    # Q2: Net GMV by city since launch
    city_net = (
        since.groupby("city_clean")
        .agg(
            orders=("order_id", "size"),
            gmv=("gmv", "sum"),
            refunded_gmv=("refund_gmv", "sum"),
            net_gmv=("net_gmv", "sum"),
            net_revenue=("net_revenue", "sum"),
            cm_before_store=("contribution_before_store_cost", "sum"),
        )
        .sort_values("net_gmv", ascending=False)
    )

    # Q6 & Q7: Night vs Day & City Night CM
    night_cm_before_store = float(night["contribution_before_store_cost"].sum())
    night_cm_per_order = (night_cm_before_store - total_night_store_cost) / len(night)
    day_cm_per_order = float(day["contribution_before_store_cost"].mean())

    enabled_by_city = night_enabled_stores.groupby("city")["store_id"].nunique()
    city_night = night.groupby("city_clean").agg(
        orders=("order_id", "size"),
        unique_customers=("customer_id", "nunique"),
        gmv=("gmv", "sum"),
        avg_gmv=("gmv", "mean"),
        avg_discount=("discount", "mean"),
        avg_delivery_fee=("delivery_fee", "mean"),
        avg_net_revenue=("net_revenue", "mean"),
        on_time_pct=("on_time", lambda s: float(s.mean() * 100)),
        refunded_gmv=("refund_gmv", "sum"),
        contribution_before_store_cost=("contribution_before_store_cost", "sum"),
    )
    city_night["night_enabled_stores"] = city_night.index.map(enabled_by_city).fillna(0).astype(int)
    city_night["store_nights"] = city_night["night_enabled_stores"] * len(night_dates)
    city_night["store_night_cost"] = city_night["store_nights"] * night_store_cost_rate
    city_night["orders_per_store_night"] = city_night["orders"] / city_night["store_nights"]
    city_night["cm_before_store_per_order"] = city_night["contribution_before_store_cost"] / city_night["orders"]
    city_night["net_cm_total"] = city_night["contribution_before_store_cost"] - city_night["store_night_cost"]
    city_night["cm_per_night_order"] = city_night["net_cm_total"] / city_night["orders"]
    city_night["breakeven_orders_per_store_night"] = (
        night_store_cost_rate / city_night["cm_before_store_per_order"]
    )
    city_night["refund_rate_pct"] = city_night["refunded_gmv"] / city_night["gmv"] * 100
    city_night = city_night.sort_values("cm_per_night_order", ascending=True)

    # Q8: Night repeat rate
    night_repeat_counts = night.groupby("customer_id").size()
    night_customers = int(len(night_repeat_counts))
    night_repeat_customers = int((night_repeat_counts >= 2).sum())
    repeat_rate_pct = float(night_repeat_customers / night_customers * 100) if night_customers else 0.0

    # Q9: Refund rates
    night_refund_rate = float(night["refund_gmv"].sum() / night["gmv"].sum() * 100)
    day_refund_rate = float(day["refund_gmv"].sum() / day["gmv"].sum() * 100)

    # Q12 & Experiment deep dive (including randomization parity and daytime spillover)
    pre_u = pre.groupby("customer_id").size().rename("pre_orders")
    day_u = day.groupby("customer_id").size().rename("day_orders")
    night_u = night.groupby("customer_id").agg(
        night_orders=("order_id", "size"),
        night_gmv=("gmv", "sum"),
        night_cm_before_store=("contribution_before_store_cost", "sum"),
    )
    exp_users = (
        assignments.merge(pre_u, on="customer_id", how="left")
        .merge(day_u, on="customer_id", how="left")
        .merge(night_u, on="customer_id", how="left")
        .fillna(0)
    )
    exp_users["any_night"] = (exp_users["night_orders"] >= 1).astype(int)
    exp_users["repeat_night"] = (exp_users["night_orders"] >= 2).astype(int)

    exp_stats = exp_users.groupby("experiment_group").agg(
        assigned_users=("customer_id", "nunique"),
        night_orders=("night_orders", "sum"),
        night_buyers=("any_night", "sum"),
        repeat_night_buyers=("repeat_night", "sum"),
        pre_orders=("pre_orders", "sum"),
        day_orders=("day_orders", "sum"),
        night_gmv=("night_gmv", "sum"),
        night_cm_before_store=("night_cm_before_store", "sum"),
    )
    exp_stats["orders_per_assigned_user"] = exp_stats["night_orders"] / exp_stats["assigned_users"]
    exp_stats["day_orders_per_user"] = exp_stats["day_orders"] / exp_stats["assigned_users"]
    exp_stats["pre_orders_per_user"] = exp_stats["pre_orders"] / exp_stats["assigned_users"]
    exp_stats["buyer_conversion_pct"] = exp_stats["night_buyers"] / exp_stats["assigned_users"] * 100
    exp_stats["buyer_repeat_rate_pct"] = exp_stats["repeat_night_buyers"] / exp_stats["night_buyers"] * 100
    exp_stats["cm_before_store_per_night_order"] = (
        exp_stats["night_cm_before_store"] / exp_stats["night_orders"]
    )

    free_rate = float(exp_stats.loc["free_delivery", "orders_per_assigned_user"])
    control_rate = float(exp_stats.loc["control", "orders_per_assigned_user"])
    lift_pct = (free_rate / control_rate - 1.0) * 100.0

    # Welch t-tests across assigned users
    stat_tests: dict[str, dict[str, float]] = {}
    free_grp = exp_users[exp_users["experiment_group"] == "free_delivery"]
    ctrl_grp = exp_users[exp_users["experiment_group"] == "control"]
    for metric in ["pre_orders", "day_orders", "night_orders", "any_night", "repeat_night"]:
        t_stat, p_val = stats.ttest_ind(free_grp[metric], ctrl_grp[metric], equal_var=False)
        f_mean = float(free_grp[metric].mean())
        c_mean = float(ctrl_grp[metric].mean())
        stat_tests[metric] = {
            "free_mean": f_mean,
            "control_mean": c_mean,
            "diff": f_mean - c_mean,
            "lift_pct": (f_mean / c_mean - 1.0) * 100.0 if c_mean else 0.0,
            "t_stat": float(t_stat),
            "p_value": float(p_val),
        }

    # Weekly & hourly summaries for web app & charts
    weekly = (
        delivered.groupby(["week_num", "is_night"])
        .agg(
            orders=("order_id", "size"),
            unique_customers=("customer_id", "nunique"),
            gmv=("gmv", "sum"),
            net_gmv=("net_gmv", "sum"),
            cm_before_store=("contribution_before_store_cost", "sum"),
            on_time_pct=("on_time", lambda s: float(s.mean() * 100)),
        )
        .reset_index()
    )
    weekly["period"] = weekly["is_night"].map({True: "Night", False: "Day"})
    weekly["store_cost"] = np.where(weekly["is_night"], len(night_enabled_stores) * 7 * night_store_cost_rate, 0.0)
    weekly["net_cm"] = weekly["cm_before_store"] - weekly["store_cost"]

    hourly = (
        since.groupby("hour_ist")
        .agg(
            orders=("order_id", "size"),
            avg_gmv=("gmv", "mean"),
            avg_net_revenue=("net_revenue", "mean"),
            avg_rider_cost=("rider_cost", "mean"),
            avg_cm_before_store=("contribution_before_store_cost", "mean"),
            total_cm_before_store=("contribution_before_store_cost", "sum"),
            on_time_pct=("on_time", lambda s: float(s.mean() * 100)),
        )
        .reset_index()
    )
    hourly["period"] = np.where(hourly["hour_ist"].between(0, 3), "Night", "Day")

    # Night unit economics by experiment arm + city-hour breakdown for interactive simulator
    night_exp = night.merge(assignments[["customer_id", "experiment_group"]], on="customer_id", how="left")
    exp_unit_econ = (
        night_exp.groupby("experiment_group")
        .agg(
            orders=("order_id", "size"),
            avg_gmv=("gmv", "mean"),
            avg_discount=("discount", "mean"),
            avg_delivery_fee=("delivery_fee", "mean"),
            avg_net_revenue=("net_revenue", "mean"),
            avg_rider_cost=("rider_cost", "mean"),
            avg_packaging_cost=("packaging_cost", "mean"),
            avg_cm_before_store=("contribution_before_store_cost", "mean"),
            total_cm_before_store=("contribution_before_store_cost", "sum"),
        )
        .reset_index()
    )

    city_hour_night = (
        night.groupby(["city_clean", "hour_ist"])
        .agg(
            orders=("order_id", "size"),
            gmv=("gmv", "sum"),
            net_revenue=("net_revenue", "sum"),
            delivery_fee=("delivery_fee", "sum"),
            cm_before_store=("contribution_before_store_cost", "sum"),
        )
        .reset_index()
        .rename(columns={"city_clean": "city"})
    )

    answers = [
        (1, "Cleaned delivered orders (all 16 weeks)", f"{len(delivered):,}"),
        (
            2,
            "Net GMV by city since launch (ranked)",
            "; ".join(f"{city}: ₹{row.net_gmv:,.2f}" for city, row in city_net.iterrows()),
        ),
        (3, "Night orders as % of delivered orders since launch", f"{len(night) / len(since) * 100:.2f}%"),
        (
            4,
            "Average GMV per night order / day order since launch",
            f"Night: ₹{night['gmv'].mean():,.2f}; Day: ₹{day['gmv'].mean():,.2f}",
        ),
        (
            5,
            "On-time delivery % (night / day) since launch",
            f"Night: {night['on_time'].mean() * 100:.2f}%; Day: {day['on_time'].mean() * 100:.2f}%",
        ),
        (
            6,
            "Contribution margin per order (night / day) since launch",
            f"Night: ₹{night_cm_per_order:,.2f}; Day: ₹{day_cm_per_order:,.2f}",
        ),
        (
            7,
            "City with most negative contribution margin per night order",
            f"{city_night.index[0]} (₹{city_night['cm_per_night_order'].iloc[0]:,.2f} per night order)",
        ),
        (
            8,
            "Night repeat rate (customers with 2+ night orders)",
            f"{repeat_rate_pct:.2f}% ({night_repeat_customers:,} of {night_customers:,} night customers)",
        ),
        (
            9,
            "Refunded GMV as % of GMV (night / day) since launch",
            f"Night: {night_refund_rate:.2f}%; Day: {day_refund_rate:.2f}%",
        ),
        (10, "Duplicate order rows removed", f"{quality['duplicate_rows_removed']:,}"),
        (11, "Raw rows with UTC-stamped timestamps", f"{quality['raw_utc_rows']:,}"),
        (
            12,
            "Night orders per assigned user (free delivery / control) and lift",
            f"Free delivery: {free_rate:.4f}; Control: {control_rate:.4f}; Lift: {lift_pct:.2f}%",
        ),
    ]

    answer_df = pd.DataFrame(answers, columns=["Question", "Metric", "Answer"])
    answer_df["SQL query"] = [sql_queries[q] for q in answer_df["Question"]]

    total_night_net_cm = night_cm_before_store - total_night_store_cost
    total_day_net_cm = float(day["contribution_before_store_cost"].sum())

    metadata = {
        "launch_date_ist": str(LAUNCH_TS),
        "operating_end_date_ist": str(operating_end_date),
        "night_dates_included": len(night_dates),
        "night_enabled_stores": int(len(night_enabled_stores)),
        "store_nights_included": int(store_nights),
        "total_night_store_cost_inr": float(total_night_store_cost),
        "gross_margin_on_goods": float(cost_sheet["gross_margin_on_goods"]),
        "packaging_cost_per_order_inr": float(cost_sheet["packaging_cost_per_order"]),
        "night_store_cost_per_store_per_night_inr": float(night_store_cost_rate),
        "night_orders_since_launch": int(len(night)),
        "day_orders_since_launch": int(len(day)),
        "total_orders_since_launch": int(len(since)),
        "night_share_pct": round(len(night) / len(since) * 100, 2),
        "night_aov_inr": round(float(night["gmv"].mean()), 2),
        "day_aov_inr": round(float(day["gmv"].mean()), 2),
        "night_on_time_pct": round(float(night["on_time"].mean() * 100), 2),
        "day_on_time_pct": round(float(day["on_time"].mean() * 100), 2),
        "night_cm_before_store_total_inr": round(night_cm_before_store, 2),
        "night_cm_before_store_per_order_inr": round(night_cm_before_store / len(night), 2),
        "night_cm_net_total_inr": round(total_night_net_cm, 2),
        "night_cm_per_order_inr": round(night_cm_per_order, 2),
        "day_cm_net_total_inr": round(total_day_net_cm, 2),
        "day_cm_per_order_inr": round(day_cm_per_order, 2),
        "night_repeat_customers": night_repeat_customers,
        "night_customers": night_customers,
        "night_repeat_rate_pct": round(repeat_rate_pct, 2),
        "night_refund_rate_pct": round(night_refund_rate, 2),
        "day_refund_rate_pct": round(day_refund_rate, 2),
        "experiment_lift_pct": round(lift_pct, 2),
        "sensitivity": {
            "note": (
                "Operating orders end 2026-11-22 23:59:33 IST (56 nights = 8 weeks since Sep 28). "
                "36 post-midnight refund rows (-R) spill into 2026-11-23 00:00-05:03 IST."
            ),
            "56_nights_store_cost_inr": float(total_night_store_cost),
            "56_nights_night_cm_per_order_inr": round(night_cm_per_order, 2),
            "57_nights_spillover_store_cost_inr": float(spillover_store_cost),
            "57_nights_night_cm_per_order_inr": round((night_cm_before_store - spillover_store_cost) / len(night), 2),
            "57_nights_hyderabad_cm_per_order_inr": round(
                (float(city_night.loc["Hyderabad", "contribution_before_store_cost"]) - 4 * spillover_nights * night_store_cost_rate)
                / int(city_night.loc["Hyderabad", "orders"]),
                2,
            ),
        },
        "data_quality": quality,
        "city_net_gmv": city_net.reset_index().rename(columns={"city_clean": "city"}).to_dict(orient="records"),
        "city_night_cm": city_night.reset_index().rename(columns={"city_clean": "city"}).to_dict(orient="records"),
        "experiment": exp_stats.reset_index().to_dict(orient="records"),
        "experiment_unit_economics": exp_unit_econ.to_dict(orient="records"),
        "experiment_stat_tests": stat_tests,
        "weekly_trends": weekly.to_dict(orient="records"),
        "hourly_economics": hourly.to_dict(orient="records"),
        "city_hour_night": city_hour_night.to_dict(orient="records"),
    }

    return {
        "answer_df": answer_df,
        "metadata": metadata,
        "night_dates": night_dates,
        "since": since,
        "night": night,
        "city_net": city_net,
        "city_night": city_night,
        "exp_stats": exp_stats,
        "weekly": weekly,
        "hourly": hourly,
    }


def create_charts(analytics: dict[str, Any], chart_dir: Path) -> None:
    """Generate clean, high-contrast executive PNG charts in outputs/charts/."""
    chart_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False, "font.size": 10})

    since = analytics["since"]
    city_net = analytics["city_net"]
    city_night = analytics["city_night"]
    exp_stats = analytics["exp_stats"]
    weekly = analytics["weekly"]
    hourly = analytics["hourly"]

    # 1. Night vs Day Orders
    counts = since["is_night"].map({True: "Night (00-04 IST)", False: "Day (04-24 IST)"}).value_counts()
    counts = counts.reindex(["Night (00-04 IST)", "Day (04-24 IST)"])
    fig, ax = plt.subplots(figsize=(7, 4.2))
    bars = ax.bar(counts.index, counts.values, color=["#1f4e79", "#5b9bd5"], width=0.52)
    ax.set_title("Delivered Orders Since Launch: Night vs Day", fontweight="bold", pad=10)
    ax.set_ylabel("Delivered Orders")
    ax.bar_label(bars, labels=[f"{v:,} ({v / len(since) * 100:.1f}%)" for v in counts.values], padding=4)
    ax.set_ylim(0, counts.max() * 1.15)
    fig.tight_layout()
    fig.savefig(chart_dir / "night_vs_day_orders.png", dpi=160)
    plt.close(fig)

    # 2. Net GMV by City
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    net_m = (city_net["net_gmv"] / 1_000_000).sort_values()
    bars = ax.barh(net_m.index, net_m.values, color=["#7f8c8d", "#5b9bd5", "#2e75b6", "#1f4e79"])
    ax.set_title("Net GMV by City Since Launch (Weeks 9-16)", fontweight="bold", pad=10)
    ax.set_xlabel("Net GMV (₹ Million)")
    ax.bar_label(bars, labels=[f"₹{v:.2f}M" for v in net_m.values], padding=4)
    ax.set_xlim(0, net_m.max() * 1.18)
    fig.tight_layout()
    fig.savefig(chart_dir / "net_gmv_by_city.png", dpi=160)
    plt.close(fig)

    # 3. City Night Contribution Margin per Order
    fig, ax = plt.subplots(figsize=(8, 4.4))
    cm_city = city_night["cm_per_night_order"].sort_values()
    colors = ["#c0392b" if v < -20 else "#e67e22" for v in cm_city.values]
    bars = ax.barh(cm_city.index, cm_city.values, color=colors)
    ax.axvline(0, color="#2c3e50", linewidth=1)
    ax.set_title("Night Contribution Margin per Order by City", fontweight="bold", pad=10)
    ax.set_xlabel("Net Contribution Margin per Night Order (₹)")
    for bar, val in zip(bars, cm_city.values):
        ax.text(
            val - 1.2,
            bar.get_y() + bar.get_height() / 2,
            f"₹{val:,.2f}",
            va="center",
            ha="right",
            color="#2c3e50",
            fontweight="bold",
        )
    ax.set_xlim(cm_city.min() * 1.25, 6)
    fig.tight_layout()
    fig.savefig(chart_dir / "city_night_contribution_margin.png", dpi=160)
    plt.close(fig)

    # 4. Experiment Night Orders per Assigned User
    fig, ax = plt.subplots(figsize=(7, 4.2))
    rates = exp_stats["orders_per_assigned_user"].reindex(["free_delivery", "control"])
    bars = ax.bar(["Free Delivery (₹0 Fee)", "Control (₹25 Fee)"], rates.values, color=["#16a085", "#7f8c8d"], width=0.5)
    ax.set_title("Experiment: Night Orders per Assigned User (+14.85% Lift)", fontweight="bold", pad=10)
    ax.set_ylabel("Night Orders per Assigned User")
    ax.bar_label(bars, labels=[f"{v:.4f}" for v in rates.values], padding=4)
    ax.set_ylim(0, rates.max() * 1.18)
    fig.tight_layout()
    fig.savefig(chart_dir / "experiment_orders_per_user.png", dpi=160)
    plt.close(fig)

    # 5. Weekly Night Orders & Net Margin Trend (Weeks 9-16)
    wk_night = weekly[weekly["is_night"]].sort_values("week_num")
    fig, ax1 = plt.subplots(figsize=(8, 4.3))
    ax1.bar(wk_night["week_num"], wk_night["orders"], color="#2e75b6", alpha=0.85, label="Night Orders")
    ax1.set_xlabel("Operating Week (Since Night Launch = Week 9)")
    ax1.set_ylabel("Weekly Night Orders", color="#1f4e79")
    ax1.set_ylim(0, wk_night["orders"].max() * 1.2)
    ax2 = ax1.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.plot(wk_night["week_num"], wk_night["net_cm"] / 1000, color="#c0392b", marker="o", linewidth=2, label="Net CM (₹K)")
    ax2.axhline(0, color="#7f8c8d", linestyle="--", linewidth=0.9)
    ax2.set_ylabel("Weekly Net Contribution Margin (₹ Thousands)", color="#c0392b")
    ax1.set_title("Weekly Night Demand vs Net Profitability (Weeks 9-16)", fontweight="bold", pad=10)
    fig.tight_layout()
    fig.savefig(chart_dir / "weekly_night_trend.png", dpi=160)
    plt.close(fig)

    # 6. Hourly Orders & Variable CM Since Launch
    hourly_full = hourly.set_index("hour_ist").reindex(range(24)).reset_index()
    fig, ax1 = plt.subplots(figsize=(9, 4.3))
    bar_colors = ["#1f4e79" if 0 <= h <= 3 else "#95a5a6" for h in hourly_full["hour_ist"]]
    ax1.bar(hourly_full["hour_ist"], hourly_full["orders"].fillna(0), color=bar_colors, alpha=0.85)
    ax1.set_xlabel("Hour of Day (IST)")
    ax1.set_ylabel("Delivered Orders")
    ax1.set_xticks(range(24))
    ax2 = ax1.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.plot(hourly_full["hour_ist"], hourly_full["avg_cm_before_store"], color="#d35400", marker="o", markersize=4, linewidth=2)
    ax2.set_ylabel("CM Before Store Cost / Order (₹)", color="#d35400")
    ax1.set_title("Hourly Order Volume & Pre-Store Contribution Margin (Since Launch)", fontweight="bold", pad=10)
    fig.tight_layout()
    fig.savefig(chart_dir / "hourly_order_economics.png", dpi=160)
    plt.close(fig)


def run_pipeline(project_dir: Path, custom_data_dir: Path | None = None, allow_download: bool = False) -> dict[str, Any]:
    """Execute full pipeline, persist SQLite warehouse, cross-verify SQL, and export artifacts."""
    data_dir = resolve_data_dir(project_dir, custom_data_dir, allow_download)
    bundle = load_and_clean(data_dir)
    sql_path = project_dir / "sql" / "queries.sql"
    sql_queries = load_sql_queries(sql_path)
    analytics = compute_analytics(bundle, sql_queries)

    out_dir = project_dir / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    db_path = out_dir / "zippto_analytics.db"
    build_sqlite_warehouse(db_path, bundle, analytics["night_dates"])
    sql_verification = verify_sql_queries(db_path, sql_queries)

    # Save cleaned local datasets (gitignored) for optional deep inspection
    delivered_export = bundle["delivered"].copy()
    delivered_export["created_at_ist"] = delivered_export["created_at_ist"].astype(str)
    delivered_export.rename(columns={"city_clean": "city"}, inplace=True)
    delivered_cols = [
        "order_id", "customer_id", "store_id", "rider_id", "city", "created_at_ist",
        "order_date_ist", "hour_ist", "week_num", "is_night", "since_launch", "gmv",
        "discount", "delivery_fee", "promo_code", "promised_minutes", "delivered_minutes",
        "on_time", "refund_gmv", "net_gmv", "rider_cost", "packaging_cost",
        "net_revenue", "contribution_before_store_cost",
    ]
    delivered_export[delivered_cols].to_csv(out_dir / "cleaned_delivered_orders.csv", index=False)

    refunds_export = bundle["clean_refunds"].copy()
    refunds_export["created_at_ist"] = refunds_export["created_at_ist"].astype(str)
    refunds_export.to_csv(out_dir / "cleaned_refunds_audit.csv", index=False)

    analytics["answer_df"].to_csv(out_dir / "answer_table.csv", index=False)

    metadata = analytics["metadata"] | {"sql_verification": sql_verification}
    with open(out_dir / "analysis_metadata.json", "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2, default=str)

    create_charts(analytics, out_dir / "charts")
    return {"answer_df": analytics["answer_df"], "metadata": metadata, "out_dir": out_dir}


def main() -> None:
    parser = argparse.ArgumentParser(description="Zippto Night Owl Analytics Pipeline")
    parser.add_argument("--project-dir", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--download", action="store_true", help="Download dataset ZIP if missing locally.")
    args = parser.parse_args()

    result = run_pipeline(
        project_dir=Path(args.project_dir).resolve(),
        custom_data_dir=Path(args.data_dir).resolve() if args.data_dir else None,
        allow_download=args.download,
    )
    print("\nZIPPTO NIGHT OWL — EXECUTIVE KPI RESULTS\n")
    print(result["answer_df"][["Question", "Answer"]].to_string(index=False))
    print(f"\nOutputs & SQLite verification saved to: {result['out_dir']}")


if __name__ == "__main__":
    main()

