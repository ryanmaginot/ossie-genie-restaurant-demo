"""
Build the Genie Agent (space) definition for the restaurant AI rollout demo.

The text instructions and vocabulary come from the Ossie model (via genie_context.json),
so Genie speaks the same certified language as the metric view. Curated example SQL and
benchmarks are added on top. Output is the `serialized_space` JSON (version 2).
"""
from __future__ import annotations

import hashlib
import json


def _id(text: str) -> str:  # stable 32-hex ids -> clean Git diffs
    return hashlib.md5(text.encode()).hexdigest()


def build(genie_ctx: dict, catalog: str, schema: str) -> dict:
    mv = genie_ctx["metric_view"]
    did = f"{catalog}.{schema}.gold_ai_impact_did"
    sc = f"{catalog}.{schema}.gold_restaurant_ai_scorecard"

    rules = [
        "CONCEPT DEMO ON SYNTHETIC DATA. Say so if asked where the data comes from.",
        genie_ctx["instructions"],
        f"Data runs from 2025-01-01 through 2026-11-30. Treat 'this month' as November 2026, 'last 28 days' as 2026-11-03 to 2026-11-30, and 'YTD' as 2026-01-01 to 2026-11-30.",
        f"Use {mv} for every KPI question (sales, comps, traffic, drive-thru, waste, cook forecast accuracy, labor, OSAT, AI adoption). Always query measures with MEASURE(<measure_name>) and GROUP BY the dimensions you select.",
        f"Use {did} for any question about AI impact, ROI, value, lift or whether the AI rollout is working. Lead with adoption_tier = 'All treated restaurants', then show how High vs Low adoption tiers differ. did_effect is the change attributable to AI after removing the trend seen in control restaurants; is_improvement already accounts for whether lower or higher is better.",
        f"Use {sc} for restaurant-level follow-up: who needs adoption coaching, where the waste opportunity is, and the recommended_action for field leaders.",
        "Format rates as percentages with one decimal place, dollars with no cents above $1,000, and drive-thru time in seconds.",
        "When a result supports an action, end with one sentence on what an above-restaurant leader or franchise business leader should do next.",
    ]

    examples = [
        ("What were comp sales and comp traffic by region in November 2026?",
         f"SELECT region, MEASURE(comp_sales_growth) AS comp_sales_growth, MEASURE(comp_transaction_growth) AS comp_traffic_growth\n"
         f"FROM {mv}\nWHERE business_date BETWEEN DATE'2026-11-01' AND DATE'2026-11-30'\nGROUP BY region\nORDER BY comp_sales_growth DESC"),
        ("Is the AI rollout working?",
         f"SELECT ai_rollout_wave, metric_name, treated_pre, treated_post, control_pre, control_post, did_effect, did_effect_pct_of_baseline, is_improvement, treated_restaurants, control_restaurants\n"
         f"FROM {did}\nWHERE adoption_tier = 'All treated restaurants'\nORDER BY ai_rollout_wave, metric_name"),
        ("How much more value do high-adoption restaurants get from AI than low-adoption restaurants?",
         f"SELECT ai_rollout_wave, adoption_tier, metric_name, did_effect_pct_of_baseline, est_annual_value_usd_per_restaurant, treated_restaurants, avg_treated_adoption_rate\n"
         f"FROM {did}\nWHERE adoption_tier IN ('High adoption (70%+)', 'Low adoption (<45%)')\n"
         f"  AND metric_name IN ('chicken_waste_pct', 'avg_dt_service_seconds', 'cook_forecast_accuracy', 'net_sales_per_restaurant_day', 'chicken_waste_cost_per_restaurant_day')\n"
         f"ORDER BY metric_name, ai_rollout_wave, adoption_tier"),
        ("Which franchise groups have the lowest AI adoption in the last 28 days?",
         f"SELECT franchise_group, MEASURE(ai_adoption_rate) AS ai_adoption_rate, MEASURE(restaurant_count) AS restaurants, MEASURE(chicken_waste_pct) AS chicken_waste_pct, MEASURE(cook_forecast_accuracy) AS cook_forecast_accuracy\n"
         f"FROM {mv}\nWHERE ai_status = 'AI Live' AND business_date BETWEEN DATE'2026-11-03' AND DATE'2026-11-30'\n"
         f"GROUP BY franchise_group\nORDER BY ai_adoption_rate ASC\nLIMIT 10"),
        ("How did cook forecast accuracy hold up during promos for AI-live versus pre-AI restaurants?",
         f"SELECT promo_name, ai_status, MEASURE(cook_forecast_accuracy) AS cook_forecast_accuracy, MEASURE(chicken_waste_pct) AS chicken_waste_pct, MEASURE(stockout_minutes_per_restaurant_day) AS stockout_minutes\n"
         f"FROM {mv}\nWHERE business_date >= DATE'2026-01-01'\nGROUP BY promo_name, ai_status\nORDER BY promo_name, ai_status"),
        ("Show the drive-thru time ramp by weeks since AI go-live",
         f"SELECT weeks_since_ai_go_live, MEASURE(avg_dt_service_seconds) AS avg_dt_seconds, MEASURE(ai_adoption_rate) AS ai_adoption_rate, MEASURE(restaurant_count) AS restaurants\n"
         f"FROM {mv}\nWHERE ai_status = 'AI Live' AND weeks_since_ai_go_live <= 26\nGROUP BY weeks_since_ai_go_live\nORDER BY weeks_since_ai_go_live"),
        ("Which restaurants have the biggest chicken waste opportunity and what should we do?",
         f"SELECT restaurant_id, restaurant_name, franchise_group, ai_rollout_wave, adoption_tier, ai_adoption_rate, chicken_waste_pct, est_annual_waste_opportunity_usd, recommended_action\n"
         f"FROM {sc}\nORDER BY est_annual_waste_opportunity_usd DESC\nLIMIT 15"),
        ("What is voice AI containment by region?",
         f"SELECT region, MEASURE(total_voice_ai_orders) AS voice_ai_orders, MEASURE(voice_ai_containment_rate) AS containment_rate\n"
         f"FROM {mv}\nWHERE is_voice_ai_live = true\nGROUP BY region\nORDER BY containment_rate DESC"),
    ]

    sample_questions = [
        "Is the AI rollout working?",
        "Which franchise groups have the lowest AI adoption in the last 28 days?",
        "How did cook forecast accuracy hold up during promos for AI-live versus pre-AI restaurants?",
        "Which restaurants have the biggest chicken waste opportunity and what should we do?",
        "What were comp sales and comp traffic by region in November 2026?",
    ]

    def cc(name, desc=None, match=True):
        c = {"column_name": name, "enable_format_assistance": True}
        if match:
            c["enable_entity_matching"] = True
        if desc:
            c["description"] = [desc]
        return c

    mv_cols = [cc(c) for c in ["franchise_group", "region", "state", "ai_rollout_wave", "promo_name", "ai_status", "restaurant_format", "ownership_type"]]
    did_cols = [cc("ai_rollout_wave"), cc("adoption_tier"),
                cc("metric_name", "KPI being evaluated; see better_direction for whether lower or higher is better."),
                {"column_name": "did_effect", "description": ["Difference-in-differences effect of AI vs control restaurants, in the metric's own units."],
                 "synonyms": ["AI impact", "lift", "AI effect", "incremental change"]},
                {"column_name": "est_annual_value_usd_per_restaurant", "description": ["Annualized dollars per restaurant; only for sales and waste-cost metrics."],
                 "synonyms": ["annual value", "ROI per store", "dollar impact"]}]
    sc_cols = [cc("franchise_group"), cc("region"), cc("adoption_tier"), cc("recommended_action", match=False),
               {"column_name": "est_annual_waste_opportunity_usd", "synonyms": ["waste opportunity", "savings opportunity", "money left on the table"]}]

    benchmarks = [(q, s) for q, s in examples[:4]] + [
        ("Why are some AI-live restaurants not seeing the waste reduction?", None)]

    space = {
        "version": 2,
        "config": {"sample_questions": sorted([{"id": _id("sq" + q), "question": [q]} for q in sample_questions], key=lambda x: x["id"])},
        "data_sources": {
            "metric_views": [{"identifier": mv, "column_configs": sorted(mv_cols, key=lambda c: c["column_name"])}],
            "tables": sorted([
                {"identifier": did, "column_configs": sorted(did_cols, key=lambda c: c["column_name"])},
                {"identifier": sc, "column_configs": sorted(sc_cols, key=lambda c: c["column_name"])},
            ], key=lambda t: t["identifier"]),
        },
        "instructions": {
            "text_instructions": [{"id": _id("rules"), "content": [r + "\n" for r in rules]}],
            "example_question_sqls": sorted(
                [{"id": _id("ex" + q), "question": [q], "sql": [s]} for q, s in examples], key=lambda x: x["id"]),
        },
        "benchmarks": {"questions": sorted([
            {"id": _id("bm" + q), "question": [q],
             "answer": [{"format": "SQL", "content": [s] if s else []}],
             **({} if s else {"evaluation_note": [
                 "Must use gold_ai_impact_did or the metric view's ai_adoption_rate to show that impact scales with adoption tier; "
                 "should name low-adoption franchise groups from the scorecard and recommend adoption coaching. Reject answers that only compare AI-live vs pre-AI averages."]})}
            for q, s in benchmarks], key=lambda x: x["id"])},
    }
    return space


if __name__ == "__main__":
    import sys
    ctx = json.load(open(sys.argv[1]))
    print(json.dumps(build(ctx, sys.argv[2], sys.argv[3]), indent=2))
