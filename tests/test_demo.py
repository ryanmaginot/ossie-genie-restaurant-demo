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
for nb in glob.glob(str(ROOT / "notebooks/*.py")) + glob.glob(str(ROOT / "src/restaurant_demo/*.py")):
    src = "\n".join(l for l in open(nb).read().splitlines() if not l.startswith("# MAGIC %pip"))
    compile(src, nb, "exec")
print("ALL CHECKS PASSED")
