"""
Gold analysis tables for the AI rollout, built on the certified metric view.

Every metric value comes from the metric view compiled from the Ossie model
(semantic/restaurant_ops.ossie.yaml), requested by measure name through a measure query
(see measures.py). This module adds only analysis logic: rollout windows, treated and
control groups, the difference-in-differences arithmetic, adoption tiers and actions.
It defines no metric formulas, so a change to a definition in the Ossie file flows
through to these tables. tests/test_demo.py fails if a formula creeps back in.

gold_ai_impact_did
    Difference-in-differences for every rollout wave and AI adoption tier:
    (treated post - treated pre) - (control post - control pre).
    Pre  = the 8 weeks before the wave's first go-live.
    Post = weeks 5-12 after the wave's last go-live (skips the 4-week ramp).
    Control = restaurants not live on AI at any point before the post window ends.
    Adoption tier = the restaurant's AI adoption rate (certified measure) in the post window.

gold_restaurant_ai_scorecard
    One row per restaurant for the last 28 days: adoption, key KPIs, and a
    recommended next action for the field / franchise business leader.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .measures import MeasureQuery

# Certified measure (metric view name) -> which direction is better.
METRICS = {
    "avg_dt_service_seconds": "lower",
    "cook_forecast_accuracy": "higher",
    "chicken_waste_pct": "lower",
    "refund_rate": "lower",
    "labor_pct_of_sales": "lower",
    "osat_top_box_pct": "higher",
    "transactions_per_restaurant_day": "higher",
    "sales_per_restaurant_day": "higher",
    "chicken_waste_cost_per_restaurant_day": "lower",
    "stockout_minutes_per_restaurant_day": "lower",
}
# Per-restaurant-day measures whose DiD converts directly into annual dollars (sign: + is value gained).
ANNUAL_USD = {"sales_per_restaurant_day": 1, "chicken_waste_cost_per_restaurant_day": -1}

# Scorecard column -> certified measure.
SCORECARD_MEASURES = {
    "net_sales_28d": "total_net_sales",
    "comp_sales_growth_28d": "comp_sales_growth",
    "avg_dt_service_seconds": "avg_dt_service_seconds",
    "cook_forecast_accuracy": "cook_forecast_accuracy",
    "chicken_waste_pct": "chicken_waste_pct",
    "chicken_waste_cost_28d": "total_chicken_waste_cost",
    "labor_pct_of_sales": "labor_pct_of_sales",
    "osat_top_box_pct": "osat_top_box_pct",
    "ai_adoption_rate": "ai_adoption_rate",
    "days_in_window": "restaurant_days",
}


def _tier(rate: float) -> str:
    if pd.isna(rate):
        return "Unknown"
    return "High adoption (70%+)" if rate >= 0.70 else ("Medium adoption (45-70%)" if rate >= 0.45 else "Low adoption (<45%)")


def ai_impact_did(query: MeasureQuery, dim: pd.DataFrame, data_end) -> pd.DataFrame:
    d = dim.copy()
    d["ai_go_live_date"] = pd.to_datetime(d["ai_go_live_date"])
    data_end = pd.Timestamp(data_end)
    metrics = list(METRICS)

    def values(ids, window) -> pd.Series:
        return query(metrics, date_range=window, restaurant_ids=ids).iloc[0][metrics]

    rows = []
    for wave, g in d[d["ai_rollout_wave"] != "Not Yet Live"].groupby("ai_rollout_wave"):
        first, last = g["ai_go_live_date"].min(), g["ai_go_live_date"].max()
        pre = (first - pd.Timedelta(days=56), first - pd.Timedelta(days=1))
        post = (last + pd.Timedelta(days=28), min(last + pd.Timedelta(days=83), data_end))
        if post[0] > data_end:
            continue
        treated = set(g["restaurant_id"])
        control = set(d.loc[d["ai_go_live_date"].isna() | (d["ai_go_live_date"] > post[1]), "restaurant_id"])

        # adoption tier from each treated restaurant's adoption rate in the post window
        rate = query(["ai_adoption_rate"], group_by=["restaurant_id"], date_range=post,
                     restaurant_ids=treated).set_index("restaurant_id")["ai_adoption_rate"]
        rate = rate.reindex(sorted(treated))
        tier = rate.map(_tier)

        c_pre, c_post = values(control, pre), values(control, post)
        groups = {"All treated restaurants": treated}
        for t in sorted(tier.unique()):
            groups[t] = set(tier.index[tier == t])
        for label, ids in groups.items():
            t_pre, t_post = values(ids, pre), values(ids, post)
            adopt = rate[rate.index.isin(ids)]
            for m, better in METRICS.items():
                did = (t_post[m] - t_pre[m]) - (c_post[m] - c_pre[m])
                improved = did < 0 if better == "lower" else did > 0
                rows.append({
                    "ai_rollout_wave": wave, "adoption_tier": label, "metric_name": m,
                    "better_direction": better,
                    "treated_pre": t_pre[m], "treated_post": t_post[m],
                    "control_pre": c_pre[m], "control_post": c_post[m],
                    "did_effect": did,
                    "did_effect_pct_of_baseline": did / t_pre[m] if t_pre[m] else np.nan,
                    "is_improvement": bool(improved),
                    "est_annual_value_usd_per_restaurant": (ANNUAL_USD[m] * did * 365) if m in ANNUAL_USD else np.nan,
                    "treated_restaurants": len(ids),
                    "control_restaurants": len(control),
                    "avg_treated_adoption_rate": float(adopt.mean()) if len(adopt) else np.nan,
                    "pre_start": pre[0].date(), "pre_end": pre[1].date(),
                    "post_start": post[0].date(), "post_end": post[1].date(),
                    "post_window_days": (post[1] - post[0]).days + 1,
                })
    return pd.DataFrame(rows)


def restaurant_scorecard(query: MeasureQuery, dim: pd.DataFrame, data_end, days: int = 28) -> pd.DataFrame:
    end = pd.Timestamp(data_end)
    window = (end - pd.Timedelta(days=days - 1), end)
    m = query(list(SCORECARD_MEASURES.values()), group_by=["restaurant_id"], date_range=window)
    sc = m.rename(columns={v: k for k, v in SCORECARD_MEASURES.items()})[["restaurant_id", *SCORECARD_MEASURES]]
    sc["days_in_window"] = sc["days_in_window"].astype("Int64")
    sc = dim.merge(sc, on="restaurant_id", how="left")

    live = sc["ai_rollout_wave"] != "Not Yet Live"
    # waste opportunity: gap to the median waste % of high-adoption live restaurants
    bench = sc.loc[live & (sc["ai_adoption_rate"] >= 0.70), "chicken_waste_pct"].median()
    gap = (sc["chicken_waste_pct"] - bench).clip(lower=0)
    sc["waste_gap_to_high_adopters_pct_pts"] = gap
    sc["est_annual_waste_opportunity_usd"] = (sc["chicken_waste_cost_28d"] * (gap / sc["chicken_waste_pct"]) * 365 / days).round(0)
    sc["adoption_tier"] = np.where(live, sc["ai_adoption_rate"].map(_tier), "Not Yet Live")

    def action(r):
        if r["ai_rollout_wave"] == "Not Yet Live":
            return "Schedule for next rollout wave; baseline KPIs captured."
        if pd.isna(r["ai_adoption_rate"]):
            return "AI go-live in progress; monitor ramp."
        if r["ai_adoption_rate"] < 0.45:
            return "Adoption coaching: GM and above-restaurant leader walkthrough of AI Coach and suggested orders."
        if r["cook_forecast_accuracy"] < 0.88:
            return "Review cook-plan overrides during promo weeks."
        if r["avg_dt_service_seconds"] > 250:
            return "Drive-thru deep dive: staffing at peak and KDS routing."
        return "On track: share practices with franchise group peers."
    sc["recommended_action"] = sc.apply(action, axis=1)
    sc["scorecard_end_date"] = end.date()
    return sc
