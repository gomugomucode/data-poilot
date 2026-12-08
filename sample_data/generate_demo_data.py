"""
Synthetic restaurant-sales dataset with PLANTED patterns, for testing DataPilot.

Usage:
    python generate_demo_data.py            # writes restaurant_sales.csv + ground_truth.json
    python generate_demo_data.py --rows 8000 --seed 7

Every planted pattern is listed in ground_truth.json so that score_discovery.py
can check which ones DataPilot found, and whether it reported decoy patterns.
"""
import argparse
import json

import numpy as np
import pandas as pd

CATEGORIES = {  # base unit price in NPR
    "Momo": 220, "Thali": 450, "Fast food": 320, "Drinks": 120, "Dessert": 180,
}


def build(rows: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    start = pd.Timestamp("2026-09-01")
    days = 90

    # --- timestamps: weekends and evenings are busier ---------------------------
    day_idx = np.arange(days)
    is_we_day = ((start + pd.to_timedelta(day_idx, "D")).dayofweek >= 5)
    day_w = np.where(is_we_day, 1.3, 1.0)
    day = rng.choice(day_idx, size=rows, p=day_w / day_w.sum())
    hours = np.arange(10, 23)
    hour_w = np.array([1, 2, 4, 5, 3, 2, 2, 3, 5, 6, 5, 3, 1], dtype=float)
    hour = rng.choice(hours, size=rows, p=hour_w / hour_w.sum())
    minute = rng.integers(0, 60, size=rows)
    ts = start + pd.to_timedelta(day, "D") + pd.to_timedelta(hour, "h") + pd.to_timedelta(minute, "m")

    df = pd.DataFrame({"order_id": np.arange(1, rows + 1), "timestamp": ts})
    df = df.sort_values("timestamp").reset_index(drop=True)
    df["order_id"] = np.arange(1, rows + 1)
    hour = df["timestamp"].dt.hour.to_numpy()
    weekend = (df["timestamp"].dt.dayofweek >= 5).to_numpy()

    # --- categorical drivers -----------------------------------------------------
    df["channel"] = rng.choice(["dine_in", "takeaway", "delivery"], size=rows, p=[0.55, 0.20, 0.25])
    df["category"] = rng.choice(list(CATEGORIES), size=rows, p=[0.30, 0.20, 0.25, 0.15, 0.10])
    df["unit_price"] = (df["category"].map(CATEGORIES) * rng.normal(1.0, 0.06, rows)).round(0)
    df["discount_pct"] = rng.choice([0, 5, 10, 15], size=rows, p=[0.5, 0.2, 0.2, 0.1])

    # --- quantity: discount only lifts quantity for DELIVERY (planted interaction)
    qty = 1 + rng.poisson(1.0, rows)
    boost = (df["channel"].eq("delivery") & df["discount_pct"].ge(10)).to_numpy()
    qty = qty + np.where(boost, rng.poisson(2.5, rows), 0)
    df["quantity"] = qty

    # --- order total: channel, evening and weekend effects (planted) -------------
    channel_mult = df["channel"].map({"dine_in": 0.95, "takeaway": 0.80, "delivery": 1.35}).to_numpy()
    evening_mult = np.where((hour >= 19) & (hour <= 21), 1.45, 1.0)
    weekend_mult = np.where(weekend, 1.25, 1.0)
    noise = rng.normal(1.0, 0.08, rows)
    total = (df["quantity"] * df["unit_price"] * (1 - df["discount_pct"] / 100)
             * channel_mult * evening_mult * weekend_mult * noise)
    df["order_total_npr"] = total.round(0)

    # --- service: staff -> wait -> rating (planted correlations) -----------------
    df["staff_on_shift"] = rng.integers(3, 9, size=rows)
    wait = rng.normal(26, 5, rows) - 1.6 * (df["staff_on_shift"].to_numpy() - 5)
    df["wait_minutes"] = np.clip(wait, 3, 60).round(1)
    rating = 4.2 - 0.10 * (df["wait_minutes"].to_numpy() - 20) + rng.normal(0, 0.45, rows)
    df["rating"] = np.clip(np.round(rating), 1, 5).astype(int)

    # --- decoys: pure noise, should NOT produce findings -------------------------
    df["customer_age"] = rng.integers(16, 65, size=rows)
    df["random_noise"] = rng.uniform(0, 100, size=rows).round(2)
    df["random_code"] = rng.choice(["A", "B", "C", "D"], size=rows)

    # --- planted data-quality problems -------------------------------------------
    df["branch"] = "Butwal"                                   # constant column
    df["unit_price_copy"] = df["unit_price"]                  # 100% duplicate column
    notes = rng.choice(["good", "slow", "tasty", "cold", "ok"], size=rows).astype(object)
    notes[rng.random(rows) < 0.38] = np.nan                   # ~38% missing
    df["feedback_notes"] = notes
    bad = rng.choice(rows, size=12, replace=False)            # extreme outliers
    df.loc[bad, "order_total_npr"] = df.loc[bad, "order_total_npr"] * 9
    return df


def build_new_sweeps(rows: int = 1200, seed: int = 42) -> pd.DataFrame:
    """Builds a synthetic benchmark dataset with planted trend_change, outlier_drivers,

    predictive_signal, and pure-noise decoy columns for CI verification.
    """
    rng = np.random.default_rng(seed)
    start = pd.Timestamp("2026-01-01")
    day_offsets = rng.integers(0, 120, size=rows)
    hours = rng.integers(9, 21, size=rows)
    ts = (start + pd.to_timedelta(day_offsets, "D") + pd.to_timedelta(hours, "h")).sort_values()

    df = pd.DataFrame({"timestamp": ts})
    day_num = (df["timestamp"] - start).dt.days.to_numpy()

    # 1. Planted trend_change: service_volume rises with a day-70 regime shift
    df["service_volume"] = (
        80.0 + 0.45 * day_num + np.where(day_num >= 70, 55.0, 0.0) + rng.normal(0, 8.0, rows)
    ).round(1)

    # 2. Planted outlier_drivers: >3x IQR outliers in ticket_total concentrated in Priority tier
    df["tier"] = rng.choice(["Standard", "Plus", "Priority"], size=rows, p=[0.55, 0.25, 0.20])
    ticket = rng.normal(120.0, 12.0, size=rows)
    priority_idx = df.index[df["tier"] == "Priority"].to_numpy()
    extreme_idx = rng.choice(priority_idx, size=min(24, len(priority_idx)), replace=False)
    ticket[extreme_idx] = rng.uniform(520.0, 740.0, size=len(extreme_idx))
    df["ticket_total"] = np.round(ticket, 2)

    # 3. Planted predictive_signal: utilization_score strongly explains resolution_hours
    utilization = rng.uniform(10.0, 95.0, size=rows)
    resolution = 12.0 + 0.65 * utilization + rng.normal(0, 5.5, size=rows)
    df["utilization_score"] = np.round(utilization, 2)
    df["resolution_hours"] = np.round(resolution, 2)

    # Pure-noise decoy columns (should produce 0 non-data_quality false positives)
    df["customer_age"] = rng.integers(18, 68, size=rows)
    df["random_noise"] = np.round(rng.uniform(0.0, 100.0, size=rows), 2)
    df["random_code"] = rng.choice(["A", "B", "C", "D"], size=rows)
    return df


NEW_SWEEPS_GROUND_TRUTH = {
    "planted": [
        {
            "id": "S1",
            "name": "service_volume rises with day-70 regime shift",
            "type": "trend_change",
            "required_columns": ["timestamp", "service_volume"],
        },
        {
            "id": "S2",
            "name": "Priority tier concentrates extreme ticket_total outliers",
            "type": "outlier_drivers",
            "required_columns": ["ticket_total", "tier"],
        },
        {
            "id": "S3",
            "name": "utilization_score predicts resolution_hours linearly",
            "type": "predictive_signal",
            "required_columns": ["resolution_hours", "utilization_score"],
        },
    ],
    "decoy_columns": ["random_noise", "random_code", "customer_age"],
}


GROUND_TRUTH = {
    "planted": [
        {"id": "P1", "name": "Evening (19-21h) orders are ~45% larger", "type": "time_pattern",
         "required_columns": ["timestamp"]},
        {"id": "P2", "name": "Delivery orders ~35% larger, takeaway ~20% smaller", "type": "group_difference",
         "required_columns": ["channel", "order_total_npr"]},
        {"id": "P3", "name": "Category drives unit price", "type": "category_numeric",
         "required_columns": ["category", "unit_price"]},
        {"id": "P4", "name": "Longer waits -> lower rating (strong negative correlation)", "type": "correlation",
         "required_columns": ["wait_minutes", "rating"]},
        {"id": "P5", "name": "More staff -> shorter waits (moderate negative correlation)", "type": "correlation",
         "required_columns": ["staff_on_shift", "wait_minutes"]},
        {"id": "P6", "name": "Discount lifts quantity only on delivery (interaction)", "type": "interaction",
         "required_columns": ["channel", "discount_pct", "quantity"], "min_match": 2},
        {"id": "Q1", "name": "feedback_notes ~38% missing", "type": "data_quality",
         "required_columns": ["feedback_notes"]},
        {"id": "Q2", "name": "branch is constant", "type": "data_quality",
         "required_columns": ["branch"]},
        {"id": "Q3", "name": "unit_price_copy duplicates unit_price", "type": "data_quality",
         "required_columns": ["unit_price_copy"]},
        {"id": "Q4", "name": "order_total_npr has 12 extreme outliers", "type": "data_quality",
         "required_columns": ["order_total_npr"]},
    ],
    "decoy_columns": ["random_noise", "random_code", "customer_age"],
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=6000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="restaurant_sales.csv")
    a = ap.parse_args()
    df = build(a.rows, a.seed)
    df.to_csv(a.out, index=False)
    with open("ground_truth.json", "w", encoding="utf-8") as f:
        json.dump(GROUND_TRUTH, f, indent=2)

    df_new = build_new_sweeps(rows=1200, seed=a.seed)
    df_new.to_csv("new_sweeps_benchmark.csv", index=False)
    with open("ground_truth_new_sweeps.json", "w", encoding="utf-8") as f:
        json.dump(NEW_SWEEPS_GROUND_TRUTH, f, indent=2)

    print(f"Wrote {a.out} ({len(df)} rows, {df.shape[1]} cols), ground_truth.json, new_sweeps_benchmark.csv, and ground_truth_new_sweeps.json")


if __name__ == "__main__":
    main()
