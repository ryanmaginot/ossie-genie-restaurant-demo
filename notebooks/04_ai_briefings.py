# Databricks notebook source
# MAGIC %md
# MAGIC # 04 · (Optional) AI narratives: weekly franchise-group briefings with `ai_query`
# MAGIC
# MAGIC "The terminal comes to them": instead of asking leaders to open a dashboard, generate a short,
# MAGIC grounded briefing for each franchise business leader from the certified scorecard. Numbers come from
# MAGIC SQL; the model only writes the prose. Needs a Foundation Model endpoint (pay-per-token) in the workspace.

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "restaurant_ai_demo")
dbutils.widgets.text("model_endpoint", "databricks-claude-sonnet-4-5")
catalog, schema, ep = (dbutils.widgets.get(k) for k in ("catalog", "schema", "model_endpoint"))

# COMMAND ----------

spark.sql(f"""
CREATE OR REPLACE TABLE {catalog}.{schema}.gold_franchise_ai_briefing
COMMENT 'AI-written weekly briefing per franchise group, grounded in gold_restaurant_ai_scorecard (synthetic data).' AS
WITH g AS (
  SELECT franchise_group,
         COUNT(*) AS restaurants,
         ROUND(AVG(ai_adoption_rate) * 100, 1) AS adoption_pct,
         ROUND(AVG(cook_forecast_accuracy) * 100, 1) AS cook_accuracy_pct,
         ROUND(AVG(chicken_waste_pct) * 100, 1) AS waste_pct,
         ROUND(AVG(avg_dt_service_seconds), 0) AS dt_seconds,
         ROUND(SUM(est_annual_waste_opportunity_usd), 0) AS waste_opportunity_usd,
         SUM(CASE WHEN adoption_tier LIKE 'Low%' THEN 1 ELSE 0 END) AS low_adoption_restaurants
  FROM {catalog}.{schema}.gold_restaurant_ai_scorecard
  WHERE adoption_tier <> 'Not Yet Live'
  GROUP BY franchise_group)
SELECT g.*,
  ai_query('{ep}',
    CONCAT('You write a 3-sentence weekly briefing for a franchise business leader. Use only these numbers, ',
           'do not invent any. Be direct and end with one specific action. ',
           'Franchise group: ', franchise_group, '; AI-live restaurants: ', restaurants,
           '; AI adoption: ', adoption_pct, '%; cook forecast accuracy: ', cook_accuracy_pct,
           '%; chicken waste: ', waste_pct, '%; drive-thru time: ', dt_seconds, ' seconds; ',
           'restaurants with low adoption: ', low_adoption_restaurants,
           '; annual waste opportunity vs high adopters: $', waste_opportunity_usd, '.')) AS briefing
FROM g
""")
display(spark.sql(f"SELECT franchise_group, adoption_pct, waste_opportunity_usd, briefing FROM {catalog}.{schema}.gold_franchise_ai_briefing ORDER BY waste_opportunity_usd DESC"))
