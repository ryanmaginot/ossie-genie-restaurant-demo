"""Local checks: compiled metric-view measures run as SQL (sqlite) and match pandas; Genie payload rules hold."""
import json, re, sqlite3, sys, py_compile, glob
from pathlib import Path
import numpy as np, pandas as pd, yaml
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from restaurant_demo.datagen import generate
from restaurant_demo.ossie_to_metric_view import compile_model
from restaurant_demo.genie_space import build

fq, mv_yaml, ddl, ctx = compile_model(ROOT / "semantic/restaurant_ops.ossie.yaml", "c", "s")
mv = yaml.safe_load(mv_yaml)
assert "on" in mv["joins"][0], "join 'on' key must survive YAML round trip"
for m in mv["measures"] + mv["dimensions"]:
    assert len(m.get("synonyms", [])) <= 10
    if "format" in m: assert "type" in m["format"]
names = [x["name"] for x in mv["measures"] + mv["dimensions"]]
assert len(names) == len(set(names)), "duplicate metric view names"

dim, fact, _ = generate()
con = sqlite3.connect(":memory:")
f = fact.copy(); f["business_date"] = f["business_date"].astype(str)
for c in f.columns:  # sqlite: avoid integer division, mimic Spark's decimal '/'
    if f[c].dtype.kind in "iu": f[c] = f[c].astype(float)
f.to_sql("fact", con); dim.astype(str).to_sql("dim", con)

dims_sql = {"ai_status": "source.ai_status", "region": "dim_restaurant.region"}
win = "source.business_date >= '2026-09-01'"
for dname, dexpr in dims_sql.items():
    sel = ", ".join(f"{m['expr']} AS {m['name']}" for m in mv["measures"])
    q = f"SELECT {dexpr} AS k, {sel} FROM fact AS source JOIN dim AS dim_restaurant ON source.restaurant_id = dim_restaurant.restaurant_id WHERE {win} GROUP BY 1"
    res = pd.read_sql(q, con).set_index("k")
assert res.notna().all().all(), res.isna().sum()

# independent pandas check of a few measures by AI status
q = f"SELECT source.ai_status AS k, " + ", ".join(f"{m['expr']} AS {m['name']}" for m in mv["measures"]) + \
    f" FROM fact AS source JOIN dim AS dim_restaurant ON source.restaurant_id = dim_restaurant.restaurant_id WHERE {win} GROUP BY 1"
sq = pd.read_sql(q, con).set_index("k")
p = fact[pd.to_datetime(fact.business_date) >= "2026-09-01"].groupby("ai_status").sum(numeric_only=True)
checks = {
    "average_check": p.net_sales / p.transactions,
    "avg_dt_service_seconds": p.dt_service_seconds_total / p.dt_cars,
    "cook_forecast_accuracy": 1 - p.cook_plan_abs_error_pieces / p.chicken_demand_pieces,
    "comp_sales_growth": None,
    "ai_adoption_rate": (p.coach_recs_actioned + p.rec_order_lines_accepted) / (p.coach_recs_shown + p.rec_order_lines_suggested),
}
fx = fact[pd.to_datetime(fact.business_date) >= "2026-09-01"]
cs = fx[fx.is_comp_day].groupby("ai_status")
checks["comp_sales_growth"] = cs.net_sales.sum() / cs.ly_net_sales.sum() - 1
for k, v in checks.items():
    for st in ["AI Live", "Pre-AI"]:
        a, b = sq.loc[st, k], v.loc[st]
        if not (np.isnan(a) and np.isnan(b)):
            assert abs(a - b) < 1e-9, (k, st, a, b)
print(sq[["total_net_sales", "comp_sales_growth", "avg_dt_service_seconds", "cook_forecast_accuracy", "chicken_waste_pct", "ai_adoption_rate", "restaurant_count"]].round(4).T)

# Gold tables are built only from certified measures (no formulas of their own)
from restaurant_demo import gold
from restaurant_demo.measures import compiled_measure_query
gold_src = (ROOT / "src/restaurant_demo/gold.py").read_text()
raw_cols = set(fact.columns) - {"restaurant_id", "business_date"}
leaks = sorted(c for c in raw_cols if re.search(rf"[\"']{re.escape(c)}[\"']", gold_src))
assert not leaks, f"gold.py references raw fact columns (define metrics in the Ossie file instead): {leaks}"
mv_measures = {m["name"] for m in mv["measures"]}
missing = (set(gold.METRICS) | set(gold.SCORECARD_MEASURES.values()) | {"ai_adoption_rate"}) - mv_measures
assert not missing, f"gold.py asks for measures the metric view does not define: {sorted(missing)}"

query = compiled_measure_query(mv, lambda q: pd.read_sql(q, con), "fact", {"dim_restaurant": "dim"})
data_end = pd.to_datetime(fact.business_date).max()
did = gold.ai_impact_did(query, dim, data_end)
sc = gold.restaurant_scorecard(query, dim, data_end)

def did_row(wave, metric, tier="All treated restaurants"):
    r = did[(did.ai_rollout_wave == wave) & (did.metric_name == metric) & (did.adoption_tier == tier)]
    assert len(r) == 1, (wave, metric, tier)
    return r.iloc[0]
# headline numbers (seed 42) must not move when the source of truth moves to the metric view
assert abs(did_row("Wave 1", "avg_dt_service_seconds").did_effect - (-18.7006)) < 1e-3
assert round(did_row("Wave 2", "chicken_waste_pct").did_effect_pct_of_baseline * 100, 1) == -45.6
assert abs(did_row("Wave 1", "cook_forecast_accuracy").did_effect - 0.06446) < 1e-4
assert [round(did_row(w, "sales_per_restaurant_day").did_effect_pct_of_baseline * 100, 1)
        for w in ("Wave 1", "Wave 2", "Wave 3")] == [1.8, 3.2, 2.5]
waste_by_tier = did[did.metric_name == "chicken_waste_pct"].groupby("adoption_tier").did_effect_pct_of_baseline.mean()
assert [round(waste_by_tier[t] * 100, 1) for t in ("Low adoption (<45%)", "Medium adoption (45-70%)", "High adoption (70%+)")] \
    == [-19.2, -40.0, -50.2]
low = sc[sc.adoption_tier == "Low adoption (<45%)"]
assert len(low) == 75 and abs(low.est_annual_waste_opportunity_usd.sum() - 712406) <= 5, (len(low), low.est_annual_waste_opportunity_usd.sum())
# scorecard KPIs equal the metric view queried directly for one restaurant
r0 = sc.dropna(subset=["ai_adoption_rate"]).iloc[0]
w0 = (data_end - pd.Timedelta(days=27), data_end)
direct = query(["ai_adoption_rate", "chicken_waste_pct"], date_range=w0, restaurant_ids=[r0.restaurant_id]).iloc[0]
assert abs(direct.ai_adoption_rate - r0.ai_adoption_rate) < 1e-12 and abs(direct.chicken_waste_pct - r0.chicken_waste_pct) < 1e-12
print(f"gold on metric view: {len(did)} DiD rows, {len(sc)} scorecard rows, {len(low)} low-adoption restaurants")

# Genie payload rules
sp = build(ctx, "c", "s")
hexid = re.compile(r"^[0-9a-f]{32}$")
def ids(xs): return [x["id"] for x in xs]
for arr in [sp["config"]["sample_questions"], sp["instructions"]["example_question_sqls"], sp["benchmarks"]["questions"]]:
    assert ids(arr) == sorted(ids(arr)) and all(hexid.match(i) for i in ids(arr))
qids = ids(sp["config"]["sample_questions"]) + ids(sp["benchmarks"]["questions"])
assert len(qids) == len(set(qids))
iids = ids(sp["instructions"]["text_instructions"]) + ids(sp["instructions"]["example_question_sqls"])
assert len(iids) == len(set(iids)) and len(sp["instructions"]["text_instructions"]) == 1
for x in sp["instructions"]["example_question_sqls"]:
    assert isinstance(x["question"], list) and isinstance(x["sql"], list)
    for mname in re.findall(r"MEASURE\((\w+)\)", x["sql"][0]):
        assert mname in names, f"unknown measure {mname} in example SQL"
    for col in re.findall(r"GROUP BY ([\w, ]+)", x["sql"][0]):
        for c in [c.strip() for c in col.split(",")]:
            if "mv_" in x["sql"][0]: assert c in names, f"unknown dimension {c}"
t = sp["data_sources"]["tables"]; assert [x["identifier"] for x in t] == sorted(x["identifier"] for x in t)
for ds in t + sp["data_sources"]["metric_views"]:
    cc = [c["column_name"] for c in ds["column_configs"]]; assert cc == sorted(cc)
assert len(json.dumps(sp)) < 3_500_000
# Row-level access: every table with restaurant or franchise detail has a filter, or is shared on purpose
from restaurant_demo import access
_, _, promo = generate()
brief_src = (ROOT / "notebooks/04_ai_briefings.py").read_text()
tables = {"dim_restaurant": set(dim.columns), "fact_restaurant_day": set(fact.columns),
          "dim_promotion": set(promo.columns), "gold_ai_impact_did": set(did.columns),
          "gold_restaurant_ai_scorecard": set(sc.columns),
          "gold_franchise_ai_briefing": {"franchise_group"} if "SELECT franchise_group" in brief_src else set()}
for tname, cols in tables.items():
    if cols & {"restaurant_id", "franchise_group"}:
        assert tname in access.POLICY_TABLES, f"{tname} has restaurant/franchise rows but no row filter"
    else:
        assert tname in access.SHARED_TABLES, f"{tname} is not classified as filtered or shared"
for tname, (fn, col) in access.POLICY_TABLES.items():
    assert col in tables[tname], f"row filter on {tname} binds missing column {col}"
    assert any(f"FUNCTION c.s.{fn}(" in st for st in access.setup_sql("c", "s")), f"{fn} is never created"
assert len(access.attach_sql("c", "s")) == len(access.POLICY_TABLES)
print(f"access: {len(access.POLICY_TABLES)} filtered tables, {len(access.SHARED_TABLES)} shared")

# Monday brief renders for both scopes from the locally built gold tables, and escapes text
from restaurant_demo import brief
imp = {(r.ai_rollout_wave, r.metric_name): (r.did_effect, r.did_effect_pct_of_baseline)
       for r in did[did.adoption_tier == "All treated restaurants"].itertuples()}
low_sc = sc[sc.adoption_tier.str.startswith("Low")].sort_values("est_annual_waste_opportunity_usd", ascending=False)
kp = {"comp_sales_growth_28d": 0.05, "ai_adoption_rate_28d": 0.6, "low_adoption_restaurants": len(low_sc),
      "low_adoption_waste_opportunity_usd": low_sc.est_annual_waste_opportunity_usd.sum()}
grp = [{"franchise_group": "Franchise Group <01>", "restaurants": 10, "adoption_pct": 30.0, "waste_opportunity_usd": 1e5,
        "low_adoption_restaurants": 4, "recommended_action": "Coach & follow up"}]
for scope in ["ALL", "Franchise Group 01"]:
    h = brief.render(scope, "Nov 30, 2026", kp, imp, grp, low_sc.head(5).to_dict("records"), "https://g/x?a=1&b=2", "https://d")
    assert "Ask Genie" in h and "Franchise Group &lt;01&gt;" in h and "Coach &amp; follow up" in h and "{{" not in h
    assert ("Franchise group" in h) == (scope == "ALL"), "franchise column only for corporate"
    assert all(f"{w}</th>" in h for w in ["Wave 1", "Wave 2", "Wave 3"])
print("brief: renders for corporate and franchise scopes")

for nb in glob.glob(str(ROOT / "notebooks/*.py")) + glob.glob(str(ROOT / "src/restaurant_demo/*.py")):
    src = "\n".join(l for l in open(nb).read().splitlines() if not l.startswith("# MAGIC %pip"))
    compile(src, nb, "exec")
print("ALL CHECKS PASSED")
