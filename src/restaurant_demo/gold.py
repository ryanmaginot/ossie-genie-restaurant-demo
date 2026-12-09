"""
Gold analysis tables for the AI rollout. Runs on pandas so the same code is unit-testable
locally and runs in a Databricks notebook (fact table is ~280K rows).

gold_ai_impact_did
    Difference-in-differences for every rollout wave and AI adoption tier:
    (treated post - treated pre) - (control post - control pre).
    Pre  = the 8 weeks before the wave's first go-live.
    Post = weeks 5-12 after the wave's last go-live (skips the 4-week ramp).
    Control = restaurants not live on AI at any point before the post window ends.
    Adoption tier = the restaurant's blended AI adoption rate in the post window.

gold_restaurant_ai_scorecard
    One row per restaurant for the last 28 days: adoption, key KPIs, and a
    recommended next action for the field / franchise business leader.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# metric -> (numerator column, denominator column or None for per-restaurant-day, better direction)
METRICS = {
    "avg_dt_service_seconds": ("dt_service_seconds_total", "dt_cars", "lower"),
    "cook_forecast_accuracy": ("_fcst_hit", "chicken_demand_pieces", "higher"),
    "chicken_waste_pct": ("chicken_waste_pieces", "cook_plan_pieces", "lower"),
    "refund_rate": ("refund_orders", "transactions", "lower"),
    "labor_pct_of_sales": ("labor_cost", "net_sales", "lower"),
    "osat_top_box_pct": ("osat_top_box", "osat_surveys", "higher"),
    "transactions_per_restaurant_day": ("transactions", None, "higher"),
    "net_sales_per_restaurant_day": ("net_sales", None, "higher"),
    "chicken_waste_cost_per_restaurant_day": ("chicken_waste_cost", None, "lower"),
    "stockout_minutes_per_restaurant_day": ("stockout_minutes", None, "lower"),
}
# metrics where a per-restaurant-day DiD converts directly into annual dollars
ANNUAL_USD = {"net_sales_per_restaurant_day": 1, "chicken_waste_cost_per_restaurant_day": -1}

SUM_COLS = sorted({c for n, d, _ in METRICS.values() for c in (n, d) if c} | {"_rd"})


def _tier(rate: float) -> str:
    if pd.isna(rate):
        return "Unknown"
    return "High adoption (70%+)" if rate >= 0.70 else ("Medium adoption (45-70%)" if rate >= 0.45 else "Low adoption (<45%)")


def _metric_values(sums: pd.DataFrame) -> pd.DataFrame:
    out = {}
    for m, (num, den, _) in METRICS.items():
        out[m] = sums[num] / (sums[den] if den else sums["_rd"])
    return pd.DataFrame(out)


def ai_impact_did(fact: pd.DataFrame, dim: pd.DataFrame) -> pd.DataFrame:
    f = fact.copy()
    f["business_date"] = pd.to_datetime(f["business_date"])
    f["_fcst_hit"] = f["chicken_demand_pieces"] - f["cook_plan_abs_error_pieces"]
    f["_rd"] = 1
    d = dim.copy()
    d["ai_go_live_date"] = pd.to_datetime(d["ai_go_live_date"])
    data_end = f["business_date"].max()
    rows = []
    for wave, g in d[d["ai_rollout_wave"] != "Not Yet Live"].groupby("ai_rollout_wave"):
        first, last = g["ai_go_live_date"].min(), g["ai_go_live_date"].max()
        pre = (first - pd.Timedelta(days=56), first - pd.Timedelta(days=1))
        post = (last + pd.Timedelta(days=28), min(last + pd.Timedelta(days=83), data_end))
        if post[0] > data_end:
            continue
        treated = set(g["restaurant_id"])
        control = set(d.loc[d["ai_go_live_date"].isna() | (d["ai_go_live_date"] > post[1]), "restaurant_id"])
        in_pre = f["business_date"].between(*pre)
        in_post = f["business_date"].between(*post)
        sub = f[(in_pre | in_post) & f["restaurant_id"].isin(treated | control)].copy()
        sub["period"] = np.where(sub["business_date"] <= pre[1], "pre", "post")

        # adoption tier from the post window
        tp = sub[(sub["period"] == "post") & sub["restaurant_id"].isin(treated)].groupby("restaurant_id")[
            ["coach_recs_actioned", "rec_order_lines_accepted", "coach_recs_shown", "rec_order_lines_suggested"]].sum()
        rate = (tp["coach_recs_actioned"] + tp["rec_order_lines_accepted"]) / (tp["coach_recs_shown"] + tp["rec_order_lines_suggested"])
        tier = rate.map(_tier)
        sub["tier"] = sub["restaurant_id"].map(tier).fillna("Control")
        sub.loc[sub["restaurant_id"].isin(control), "tier"] = "Control"

        ctrl = sub[sub["tier"] == "Control"].groupby("period")[SUM_COLS].sum()
        cv = _metric_values(ctrl)
        groups = {"All treated restaurants": sub[sub["tier"] != "Control"]}
        for t in sorted(tier.unique()):
            groups[t] = sub[sub["tier"] == t]
        for label, s in groups.items():
            tv = _metric_values(s.groupby("period")[SUM_COLS].sum())
            n_t = s["restaurant_id"].nunique()
            adopt = rate[rate.index.isin(s["restaurant_id"])]
            for m, (_, _, better) in METRICS.items():
                t_pre, t_post = tv.loc["pre", m], tv.loc["post", m]
                c_pre, c_post = cv.loc["pre", m], cv.loc["post", m]
                did = (t_post - t_pre) - (c_post - c_pre)
                improved = did < 0 if better == "lower" else did > 0
                rows.append({
                    "ai_rollout_wave": wave, "adoption_tier": label, "metric_name": m,
                    "better_direction": better,
                    "treated_pre": t_pre, "treated_post": t_post,
                    "control_pre": c_pre, "control_post": c_post,
                    "did_effect": did,
                    "did_effect_pct_of_baseline": did / t_pre if t_pre else np.nan,
                    "is_improvement": bool(improved),
                    "est_annual_value_usd_per_restaurant": (ANNUAL_USD[m] * did * 365) if m in ANNUAL_USD else np.nan,
                    "treated_restaurants": n_t,
                    "control_restaurants": len(control),
                    "avg_treated_adoption_rate": float(adopt.mean()) if len(adopt) else np.nan,
                    "pre_start": pre[0].date(), "pre_end": pre[1].date(),
                    "post_start": post[0].date(), "post_end": post[1].date(),
                    "post_window_days": (post[1] - post[0]).days + 1,
                })
    return pd.DataFrame(rows)


def restaurant_scorecard(fact: pd.DataFrame, dim: pd.DataFrame, days: int = 28) -> pd.DataFrame:
    f = fact.copy()
    f["business_date"] = pd.to_datetime(f["business_date"])
    end = f["business_date"].max()
    w = f[f["business_date"] > end - pd.Timedelta(days=days)]
    s = w.groupby("restaurant_id").sum(numeric_only=True)
    n = w.groupby("restaurant_id").size()
    sc = pd.DataFrame({
        "net_sales_28d": s["net_sales"],
        "comp_sales_growth_28d": s["net_sales"].where(s["ly_net_sales"] > 0) / s["ly_net_sales"].replace(0, np.nan) - 1,
        "avg_dt_service_seconds": s["dt_service_seconds_total"] / s["dt_cars"].replace(0, np.nan),
        "cook_forecast_accuracy": 1 - s["cook_plan_abs_error_pieces"] / s["chicken_demand_pieces"],
        "chicken_waste_pct": s["chicken_waste_pieces"] / s["cook_plan_pieces"],
        "chicken_waste_cost_28d": s["chicken_waste_cost"],
        "labor_pct_of_sales": s["labor_cost"] / s["net_sales"],
        "osat_top_box_pct": s["osat_top_box"] / s["osat_surveys"].replace(0, np.nan),
        "ai_adoption_rate": (s["coach_recs_actioned"] + s["rec_order_lines_accepted"])
        / (s["coach_recs_shown"] + s["rec_order_lines_suggested"]).replace(0, np.nan),
        "days_in_window": n,
    }).reset_index()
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
