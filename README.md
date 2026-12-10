# Restaurant AI Rollout Intelligence: Ossie + Genie concept demo

> **Concept demo on synthetic data.** The restaurants, franchise groups and results are generated; effect sizes are demo assumptions.

**The question it answers:** *Is the AI rollout moving restaurant KPIs, store by store, and where is value being left on the table?*

```
 Apache Ossie YAML (Git)          Unity Catalog                         Insight experiences
 ─────────────────────────        ─────────────────────────────         ───────────────────────────────
 restaurant_ops.ossie.yaml ─────► mv_restaurant_ops (metric view) ─────► Genie Agent (NL, Teams-ready)
 27 certified metrics,  compile   17 dims · 27 measures · synonyms   ─► AI/BI dashboards, Power BI, Excel
 synonyms, AI instructions        ▲                                  ─► ai_query franchise briefings
                                  │ fact_restaurant_day · dim_restaurant
                                  └ gold_ai_impact_did · gold_restaurant_ai_scorecard (impact + action)
          ▲ export_to_ossie round trip: the same definitions port to Snowflake, dbt, Tableau, Power BI
```

## What it demonstrates

| Capability | Where it shows up |
|---|---|
| One measurement backbone, consistent definitions; certified metrics and semantic models | One Ossie file compiles to one governed UC metric view; versions logged in `semantic_model_registry` |
| Governed self-service and natural-language insights with Databricks AI/BI and Genie; Teams access | Genie Agent generated from the same definitions, with trusted SQL, benchmarks and a Conversation API smoke test |
| Cook projections, recommended ordering, demand signals, promotion analysis | Cook-forecast accuracy, waste and stock-outs during LTO weeks; recommended-order acceptance |
| Experimentation | Staggered-rollout **difference-in-differences** against not-yet-live control restaurants, by adoption tier |
| Insight experiences: dashboards, narratives, agents | Executive AI/BI dashboard (deployed as code, with Ask Genie), Genie, gold scorecard with recommended actions, `ai_query` franchise briefings |
| AI-ready pipelines, responsible-AI controls | Numbers always come from SQL; the LLM only writes prose; benchmarks grade Genie; UC lineage and permissions |
| Insights that come to the leader | Monday 7am branded HTML email per reader: KPIs, impact by wave, this week's moves and where to act, with an Ask Genie button; franchise partners get only their restaurants |
| Governed access across every surface | Unity Catalog row filters: franchise partners see only their own restaurants in Genie, the dashboard, the metric view and SQL; corporate sees all |

## Run it (about 10 minutes)

Requires a Databricks workspace with Unity Catalog, serverless compute and a SQL warehouse (Free Edition works).

```bash
databricks bundle deploy -t dev   # uses "Serverless Starter Warehouse"; or --var warehouse_id=<id>
databricks bundle run ai_rollout_intelligence -t dev
```

Or import the folder into a Git folder and run `notebooks/00` → `06` in order (widgets: `catalog`, `schema`).
`04_ai_briefings.py` calls a pay-per-token Foundation Model endpoint, `databricks-meta-llama-3-3-70b-instruct` by default.
If your workspace serves a different one, pass `--var model_endpoint=<name>` at deploy time.

Local checks (no Databricks needed): `python tests/test_demo.py`. This runs every compiled measure as SQL against the
synthetic data, cross-checks the math in pandas, builds the gold tables from the compiled measures and checks the
headline numbers, fails if `gold.py` defines a metric formula of its own, and validates the Genie payload rules.

**One access rule, every surface:** notebook 05 attaches Unity Catalog row filters to the restaurant, daily-sales,
scorecard and briefing tables. Who sees what lives in `access_user_scope` (`ALL`, or one franchise group), so the
metric view, Genie, the dashboard (published without embedded credentials, so each viewer's own access applies) and ad
hoc SQL all inherit it. The system-wide AI impact table has no restaurant detail and is shared by design. To view as
a franchise partner from one login:

```sql
UPDATE workspace.restaurant_ai_demo.access_user_scope
SET franchise_scope = 'Franchise Group 05' WHERE user_email = current_user();   -- back to 'ALL' before re-running the job
```

Asked as Franchise Group 05, Genie returns only that group's 16 restaurants; asked for another group's sales, it says
there is no data for it. The gold and briefing steps refuse to rebuild while you are in a franchise persona, so shared
tables are never built from one group's rows. In production the scope would come from identity-provider groups.

**Monday brief:** the `monday_brief` job (notebook 06) runs at 07:00 Central every Monday and emails each person in
`access_user_scope` an HTML brief at their own scope, with an **Ask Genie** button and a link to the dashboard. Every
number comes from SQL; no model writes in the email. Dashboard subscriptions and SQL alerts can email, but only as a
snapshot or with styling stripped, so the brief is sent over SMTP from a Gmail app password in a secret scope:

```bash
databricks secrets create-scope restaurant_brief
databricks secrets put-secret restaurant_brief gmail_user
databricks secrets put-secret restaurant_brief gmail_app_password
databricks bundle run monday_brief -t dev --params preview_scope="Franchise Group 05"   # preview one scope to yourself
```

**One source of truth all the way down:** the gold impact and scorecard tables read every metric value from the
metric view with `MEASURE()`; `gold.py` adds only rollout windows, control groups, the DiD arithmetic and actions.
Change a definition in the Ossie file and the metric view, Genie, the gold tables and the dashboard all move together.
Before sharing publicly, also run the official validator from `github.com/apache/ossie` against the Ossie file.

## What the synthetic data says (seed 42)

| Effect vs control restaurants (DiD) | Wave 1 | Wave 2 | Wave 3 |
|---|---|---|---|
| Drive-thru time | −7.2% | −7.2% | −4.9% |
| Chicken waste % | −36% | −46% | −36% |
| Cook forecast accuracy | +6.4 pts | +8.6 pts | +7.2 pts |
| Sales per restaurant-day | +1.8% | +3.2% | +2.5% |

* **Adoption drives value:** high-adoption restaurants (70%+) get about 2x the waste and speed benefit of low-adoption ones (<45%).
* **75 AI-live restaurants are low-adoption**, concentrated in Franchise Groups 05, 20, 08 and 11, with about $0.7M a year in waste opportunity against high adopters.
* **The naive comparison misleads:** from Jan 1 to Nov 30, 2026, AI-live restaurant-days comp at +8.3% versus +4.1% for pre-AI days, a 4.2-point gap (Sep 1 to Nov 30, the window `tests/test_demo.py` checks: +10.2% versus +6.6%). Controlling for wave timing, the sales lift is about 2–3%.

## 5-minute demo script

1. **Problem (30s):** "AI is installed in thousands of restaurants. The question leadership asks is whether it's working, and the answer changes depending on whose dashboard you open. I start with one measurement backbone."
2. **Ossie file (60s):** Open `semantic/restaurant_ops.ossie.yaml`. Show `comp_sales_growth` (comp days only, same weekday LY) and the `ai_context` instructions. "This is vendor-neutral and lives in Git. Databricks, Snowflake, dbt, Tableau and Power BI can all read it."
3. **Metric view (45s):** Notebook 01 compiles it to a UC metric view, queried with `MEASURE()` at any grain. Show the registry row and the `export_to_ossie` round trip.
4. **Genie (90s):** Ask *"Is the AI rollout working?"*, then *"Which franchise groups have the lowest AI adoption in the last 28 days?"*, then *"How did cook forecast accuracy hold up during promos for AI-live versus pre-AI restaurants?"* Point out that "SSS", "comps" and "speed of service" all resolve to the certified definitions.
5. **So what (45s):** Open the executive dashboard: what AI is worth by wave, adoption driving value, and the 75 low-adoption restaurants with recommended actions and the waste opportunity. Every number on it comes from the same metric view Genie uses. "Installs are an IT metric; adoption is an operations metric; impact is the business metric. I'd run the AI program on all three."
6. **Governance (30s):** Switch to `Franchise Group 05` and ask Genie *"How many restaurants are there by franchise group?"*: one row, 16 restaurants. Ask for Franchise Group 02's sales: no data. "One rule in Unity Catalog, and Genie, the dashboard and SQL all follow it. Franchise partners get the same tools as corporate, scoped to their own restaurants."
7. **Monday brief (30s):** Show the corporate email, then the Franchise Group 05 version. "Leaders don't have to remember to open a dashboard: it arrives Monday at 7, scoped to their restaurants, and the button goes straight to Genie."
8. **Close (30s):** "Next would be Teams access through the Genie connector, scope from identity-provider groups, and Genie benchmarks in CI so answers don't drift."

## Repo layout

```
semantic/restaurant_ops.ossie.yaml   certified definitions (source of truth)
src/restaurant_demo/datagen.py                  synthetic restaurants, rollout waves, daily facts
src/restaurant_demo/ossie_to_metric_view.py     Ossie → UC metric view compiler + Genie context
src/restaurant_demo/measures.py                 reads certified measures from the metric view (MEASURE())
src/restaurant_demo/gold.py                     DiD impact + restaurant scorecard, built only on certified measures
src/restaurant_demo/genie_space.py              Genie Agent definition (instructions, trusted SQL, benchmarks)
src/restaurant_demo/access.py                   franchise row filters: which tables, which rule, rebuild guard
src/restaurant_demo/brief.py                    Monday brief email (HTML rendering, numbers formatted only)
notebooks/00-06                          Databricks notebooks
dashboards/ai_rollout_exec.lvdash.json   executive AI/BI dashboard (bundle resource, links the Genie Agent)
databricks.yml                           bundle: 6-task build job, Monday brief job, dashboard
tests/test_demo.py                       local checks
```

## Known limits

* `import_from_ossie` / `export_to_ossie` are new and may be off or unavailable in a given workspace. The compiler keeps the mapping explicit, so the demo works either way.
* The Ossie spec is pre-1.0 (`0.2.0.dev0` flat format here) and may change.
* Genie's `serialized_space` schema is strict and evolves. If create fails, update the JSON per the Genie API docs, or create the space in the UI and add the three data sources plus the instructions printed by `genie_space.py`.
