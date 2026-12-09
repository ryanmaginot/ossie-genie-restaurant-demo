"""
Synthetic data generator for the restaurant AI rollout concept demo.

ALL DATA IS SYNTHETIC. Effect sizes are
demo assumptions chosen to be plausible, not reported results.

Story encoded in the data
-------------------------
* ~400 US restaurants (mostly franchised) across 4 regions.
* The "AI suite" (AI cook projections, recommended ordering, AI Coach
  manager recommendations, AI kitchen display, voice AI in the drive-thru)
  rolls out in three waves in 2026; ~25% of restaurants are not live yet and
  act as the control group.
* Impact scales with ADOPTION, not with install. Some franchise groups have the
  tools live but rarely act on them, so they get little of the benefit.
* LTO / promo weeks spike demand. Manager-planned cook plans miss badly during
  promos; AI cook projections hold up much better.

Pure numpy/pandas so it runs locally for testing and inside Databricks.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

START = "2025-01-01"
END = "2026-11-30"

WAVES = {  # wave -> (go-live anchor date, number of restaurants)
    "Wave 1": ("2026-03-02", 60),
    "Wave 2": ("2026-06-01", 120),
    "Wave 3": ("2026-09-08", 120),
}
N_CONTROL = 100

PROMOS = [  # (name, start, end, transaction lift)
    ("Spicy Tenders LTO", "2025-02-03", "2025-03-16", 0.09),
    ("Family Meal Value Promo", "2025-07-07", "2025-08-17", 0.07),
    ("Holiday Meal Promo", "2025-11-24", "2025-12-28", 0.06),
    ("Sauce Flight LTO", "2026-02-02", "2026-03-15", 0.10),
    ("Family Meal Value Promo", "2026-07-06", "2026-08-16", 0.08),
    ("Spicy Tenders LTO", "2026-10-05", "2026-11-15", 0.11),
]

STATES = {  # state -> (region, weight, cities)
    "KY": ("Central", 6, ["Louisville", "Lexington", "Bowling Green"]),
    "TX": ("South", 12, ["Dallas", "Houston", "San Antonio", "Fort Worth", "Waxahachie"]),
    "FL": ("South", 9, ["Orlando", "Tampa", "Jacksonville"]),
    "GA": ("South", 7, ["Atlanta", "Savannah"]),
    "TN": ("South", 6, ["Nashville", "Memphis"]),
    "OH": ("Central", 8, ["Columbus", "Cincinnati", "Cleveland"]),
    "IN": ("Central", 5, ["Indianapolis", "Fort Wayne"]),
    "IL": ("Central", 7, ["Chicago", "Springfield"]),
    "MI": ("Central", 5, ["Detroit", "Grand Rapids"]),
    "NY": ("East", 6, ["Buffalo", "Rochester", "Albany"]),
    "PA": ("East", 6, ["Philadelphia", "Pittsburgh"]),
    "NC": ("East", 6, ["Charlotte", "Raleigh"]),
    "VA": ("East", 4, ["Richmond", "Norfolk"]),
    "CA": ("West", 9, ["Los Angeles", "Sacramento", "San Diego"]),
    "AZ": ("West", 4, ["Phoenix", "Tucson"]),
    "CO": ("West", 3, ["Denver"]),
    "WA": ("West", 3, ["Seattle", "Spokane"]),
}

CHICKEN_PIECE_COST = 0.85  # USD per cooked piece (demo assumption)
LABOR_RATE = 15.50         # USD per hour (demo assumption)


def _restaurants(rng: np.random.Generator) -> pd.DataFrame:
    n = sum(c for _, c in WAVES.values()) + N_CONTROL
    states = list(STATES)
    w = np.array([STATES[s][1] for s in states], float)
    st = rng.choice(states, size=n, p=w / w.sum())

    # 30 franchise groups with very different appetite for new tools
    n_groups = 30
    group_adoption = np.clip(rng.beta(4, 2, n_groups), 0.2, 0.95)
    laggards = rng.choice(n_groups, 5, replace=False)  # a few groups barely use the tools
    group_adoption[laggards] = rng.uniform(0.18, 0.35, 5)

    ownership = np.where(rng.random(n) < 0.10, "Company", "Franchise")
    group_idx = rng.integers(0, n_groups, n)
    franchisee = np.where(
        ownership == "Company", "Company Operated",
        np.char.add("Franchise Group ", np.char.zfill((group_idx + 1).astype(str), 2)),
    )
    store_adoption = np.where(
        ownership == "Company",
        rng.uniform(0.75, 0.95, n),
        np.clip(group_adoption[group_idx] + rng.normal(0, 0.07, n), 0.10, 0.98),
    )

    fmt = rng.choice(["Drive-Thru", "Dual-Lane Drive-Thru", "Inline (No Drive-Thru)"], n, p=[0.62, 0.23, 0.15])

    # wave assignment, shuffled
    wave = np.array(sum([[k] * c for k, (_, c) in WAVES.items()], []) + ["Not Yet Live"] * N_CONTROL)
    rng.shuffle(wave)
    go_live = np.full(n, np.datetime64("NaT"), dtype="datetime64[D]")
    for k, (d, _) in WAVES.items():
        m = wave == k
        go_live[m] = np.datetime64(d) + rng.integers(0, 14, m.sum()).astype("timedelta64[D]")
    has_dt = fmt != "Inline (No Drive-Thru)"
    voice_live = np.where(has_dt & np.isin(wave, ["Wave 1", "Wave 2"]),
                          go_live + np.timedelta64(14, "D"), np.datetime64("NaT"))

    open_date = np.datetime64("2010-01-01") + rng.integers(0, 4800, n).astype("timedelta64[D]")
    new = rng.choice(n, 22, replace=False)  # some new builds -> not comp
    open_date[new] = np.datetime64("2025-03-01") + rng.integers(0, 200, 22).astype("timedelta64[D]")

    city = [rng.choice(STATES[s][2]) for s in st]
    rid = [f"R-{i:04d}" for i in range(1, n + 1)]
    return pd.DataFrame({
        "restaurant_id": rid,
        "restaurant_name": [f"{c}, {s} #{i:04d}" for i, (c, s) in enumerate(zip(city, st), 1)],
        "city": city,
        "state": st,
        "region": [STATES[s][0] for s in st],
        "ownership_type": ownership,
        "franchise_group": franchisee,
        "restaurant_format": fmt,
        "open_date": pd.to_datetime(open_date),
        "ai_rollout_wave": wave,
        "ai_go_live_date": pd.to_datetime(go_live),
        "voice_ai_go_live_date": pd.to_datetime(voice_live),
        # hidden driver, NOT published to the gold layer
        "_adoption_propensity": store_adoption,
        "_base_daily_sales": rng.lognormal(np.log(3900), 0.25, n),
        "_dt_base_seconds": rng.normal(262, 22, n),
    })


def generate(seed: int = 42, start: str = START, end: str = END):
    """Return (dim_restaurant, fact_restaurant_day, dim_promotion) pandas frames."""
    rng = np.random.default_rng(seed)
    r = _restaurants(rng)
    dates = pd.date_range(start, end, freq="D")
    nR, nD = len(r), len(dates)

    R = np.repeat(np.arange(nR), nD)
    D = np.tile(np.arange(nD), nR)
    d = dates[D]
    n = len(R)

    # ---------- calendar effects ----------
    dow = np.array([0.92, 0.90, 0.94, 0.98, 1.10, 1.15, 1.04])[d.dayofweek]
    month = np.array([0.93, 0.95, 1.00, 1.00, 1.03, 1.04, 1.05, 1.04, 0.99, 0.98, 0.98, 1.02])[d.month - 1]
    years = (d - pd.Timestamp("2025-01-01")).days.values / 365.0
    trend = 1 + 0.012 * years

    promo_name = np.full(n, None, dtype=object)
    promo_lift = np.zeros(n)
    promo_day = np.full(n, 999)
    for name, s, e, lift in PROMOS:
        m = (d >= s) & (d <= e)
        promo_name[m] = name
        promo_lift[m] = lift
        promo_day[m] = (d[m] - pd.Timestamp(s)).days
    in_promo = promo_lift > 0
    launch_window = in_promo & (promo_day < 14)  # first two weeks of a promo are hardest to plan

    # ---------- AI status ----------
    go = r["ai_go_live_date"].values[R]
    live = ~pd.isna(go) & (d.values >= go)
    days_live = np.where(live, (d.values - go).astype("timedelta64[D]").astype(float), 0)
    ramp = np.clip(days_live / 28.0, 0, 1)
    adopt = r["_adoption_propensity"].values[R]
    eff = np.where(live, adopt * ramp, 0.0)  # realised AI effect intensity 0..1
    vgo = r["voice_ai_go_live_date"].values[R]
    voice_live = ~pd.isna(vgo) & (d.values >= vgo)

    # ---------- demand ----------
    base = r["_base_daily_sales"].values[R]
    avg_check = 14.20 * (1 + 0.022 * years) * rng.normal(1, 0.02, n)
    demand_txn = (base / 14.20) * dow * month * trend * (1 + promo_lift) * rng.normal(1, 0.06, n)
    demand_txn *= 1 + 0.015 * eff  # faster service, better availability
    opened = d.values >= r["open_date"].values[R]
    demand_txn = np.where(opened, demand_txn, 0)

    # cook projections: managers over-cook and miss promos; AI is tighter
    demand_pieces = demand_txn * 3.1
    mgr_sd = 0.15 + 0.12 * launch_window + 0.04 * in_promo
    ai_sd = 0.06 + 0.03 * launch_window
    mgr_bias = 0.05 - 0.10 * launch_window  # managers under-cook the promo launch, over-cook otherwise
    err = (1 - eff) * rng.normal(mgr_bias, mgr_sd) + eff * rng.normal(0.01, ai_sd)
    plan = np.maximum(demand_pieces * (1 + err), 0)
    sold = np.minimum(plan, demand_pieces)
    short_share = np.where(demand_pieces > 0, (demand_pieces - sold) / np.maximum(demand_pieces, 1), 0)
    waste = np.maximum(plan - demand_pieces, 0) * 0.85 + 0.02 * plan  # some over-cook is held/used
    stockout_min = np.round(short_share * 420 * rng.uniform(0.7, 1.3, n))

    txn = np.round(demand_txn * (1 - 0.45 * short_share))  # stock-outs lose some sales
    net_sales = np.round(txn * avg_check, 2)

    # ---------- drive-thru ----------
    fmt = r["restaurant_format"].values[R]
    dt_share = np.select([fmt == "Drive-Thru", fmt == "Dual-Lane Drive-Thru"], [0.68, 0.74], 0.0)
    dt_cars = np.round(txn * dt_share)
    sec = (r["_dt_base_seconds"].values[R] + 7 * in_promo + 4 * (dow > 1.05)
           - (fmt == "Dual-Lane Drive-Thru") * 18) * (1 - 0.08 * eff - 0.02 * voice_live) * rng.normal(1, 0.04, n)
    dt_seconds_total = np.round(np.where(dt_cars > 0, sec * dt_cars, 0))
    dt_cars_under_target = np.round(dt_cars * np.clip(1 / (1 + np.exp((sec - 240) / 18)), 0, 1))

    voice_orders = np.where(voice_live, rng.binomial(dt_cars.astype(int), 0.85), 0)
    voice_no_handoff = rng.binomial(voice_orders, np.clip(0.74 + 0.14 * adopt, 0, 0.97))

    # ---------- quality, labor, guest ----------
    refund_orders = rng.binomial(txn.astype(int), 0.016 * (1 - 0.12 * eff) * (1 + 0.15 * in_promo))
    refund_amount = np.round(refund_orders * avg_check * rng.uniform(0.6, 1.0, n), 2)
    labor_hours = np.where(opened, (38 + 0.125 * txn) * (1 - 0.03 * eff) * rng.normal(1, 0.03, n), 0)
    labor_cost = np.round(labor_hours * LABOR_RATE * (1 + 0.035 * years), 2)
    digital_sales = np.round(net_sales * np.clip(0.17 + 0.03 * years + rng.normal(0, 0.02, n), 0, 1), 2)
    surveys = rng.poisson(np.maximum(txn, 0) * 0.012)
    p_top = np.clip(0.60 + 0.04 * eff - 0.0008 * (sec - 250) * (dt_share > 0) - 0.15 * short_share, 0.2, 0.95)
    osat_top = rng.binomial(surveys, p_top)

    # AI Coach + recommended ordering adoption signals
    coach_shown = np.where(live, rng.poisson(6, n), 0)
    coach_actioned = rng.binomial(coach_shown, adopt)
    order_day = np.isin(d.dayofweek, [0, 2, 4])
    rec_lines = np.where(live & order_day, rng.poisson(38, n), 0)
    rec_accepted = rng.binomial(rec_lines, np.clip(adopt * 0.97, 0, 1))

    f = pd.DataFrame({
        "restaurant_id": r["restaurant_id"].values[R],
        "business_date": d.date,
        "promo_name": promo_name,
        "is_promo_day": in_promo,
        "ai_status": np.where(live, "AI Live", "Pre-AI"),
        "days_since_ai_go_live": np.where(live, days_live, np.nan),
        "is_voice_ai_live": voice_live,
        "net_sales": net_sales,
        "transactions": txn.astype(int),
        "digital_sales": digital_sales,
        "dt_cars": dt_cars.astype(int),
        "dt_service_seconds_total": dt_seconds_total.astype(int),
        "dt_cars_under_target": dt_cars_under_target.astype(int),
        "voice_ai_orders": voice_orders.astype(int),
        "voice_ai_orders_no_handoff": voice_no_handoff.astype(int),
        "refund_orders": refund_orders.astype(int),
        "refund_amount": refund_amount,
        "chicken_demand_pieces": np.round(demand_pieces).astype(int),
        "cook_plan_pieces": np.round(plan).astype(int),
        "cook_plan_abs_error_pieces": np.round(np.abs(plan - demand_pieces)).astype(int),
        "chicken_waste_pieces": np.round(waste).astype(int),
        "chicken_waste_cost": np.round(waste * CHICKEN_PIECE_COST, 2),
        "stockout_minutes": stockout_min.astype(int),
        "labor_hours": np.round(labor_hours, 1),
        "labor_cost": labor_cost,
        "osat_surveys": surveys.astype(int),
        "osat_top_box": osat_top.astype(int),
        "coach_recs_shown": coach_shown.astype(int),
        "coach_recs_actioned": coach_actioned.astype(int),
        "rec_order_lines_suggested": rec_lines.astype(int),
        "rec_order_lines_accepted": rec_accepted.astype(int),
    })
    f = f[opened].reset_index(drop=True)

    # comp sales: same store, same weekday, 364 days earlier; comp = open 13+ months with a LY day
    ly = f[["restaurant_id", "business_date", "net_sales", "transactions"]].copy()
    ly["business_date"] = (pd.to_datetime(ly["business_date"]) + pd.Timedelta(days=364)).dt.date
    ly = ly.rename(columns={"net_sales": "ly_net_sales", "transactions": "ly_transactions"})
    f = f.merge(ly, on=["restaurant_id", "business_date"], how="left")
    od = r.set_index("restaurant_id")["open_date"]
    months_open = (pd.to_datetime(f["business_date"]) - f["restaurant_id"].map(od)).dt.days / 30.44
    f["is_comp_day"] = (months_open >= 13) & f["ly_net_sales"].notna()
    f.loc[~f["is_comp_day"], ["ly_net_sales", "ly_transactions"]] = np.nan

    dim = r[[c for c in r.columns if not c.startswith("_")]].copy()
    for c in ["open_date", "ai_go_live_date", "voice_ai_go_live_date"]:
        dim[c] = dim[c].dt.date
    promos = pd.DataFrame(PROMOS, columns=["promo_name", "start_date", "end_date", "planned_txn_lift"])
    return dim, f, promos


if __name__ == "__main__":
    dim, fact, promos = generate()
    print(dim.shape, fact.shape)
    print(dim["ai_rollout_wave"].value_counts())
    print(fact.head())
