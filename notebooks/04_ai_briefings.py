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
# Any pay-per-token chat endpoint works; check Serving for what your workspace offers.
dbutils.widgets.text("model_endpoint", "databricks-meta-llama-3-3-70b-instruct")
catalog, schema, ep = (dbutils.widgets.get(k) for k in ("catalog", "schema", "model_endpoint"))

import os, sys
sys.path.insert(0, os.path.abspath("../src"))
from restaurant_demo.access import require_full_scope
require_full_scope(spark, catalog, schema)   # briefings for every group need full scope

# COMMAND ----------

spark.sql(f"""
CREATE OR REPLACE TABLE {catalog}.{schema}.gold_franchise_ai_briefing
COMMENT 'Weekly briefing per franchise group: AI-written summary plus a SQL-written recommended action, grounded in gold_restaurant_ai_scorecard (synthetic data).' AS
WITH g AS (
  SELECT franchise_group,
         COUNT(*) AS restaurants,
         ROUND(AVG(ai_adoption_rate) * 100, 1) AS adoption_pct,
         ROUND(AVG(cook_forecast_accuracy) * 100, 1) AS cook_accuracy_pct,
         ROUND(AVG(chicken_waste_pct) * 100, 1) AS waste_pct,
         CAST(ROUND(AVG(avg_dt_service_seconds)) AS INT) AS dt_seconds,
         CAST(ROUND(SUM(est_annual_waste_opportunity_usd)) AS BIGINT) AS waste_opportunity_usd,
         SUM(CASE WHEN adoption_tier LIKE 'Low%' THEN 1 ELSE 0 END) AS low_adoption_restaurants
  FROM {catalog}.{schema}.gold_restaurant_ai_scorecard
  WHERE adoption_tier <> 'Not Yet Live'
  GROUP BY franchise_group),
-- The closing action is written in SQL, not by the model, so it is the same every run.
a AS (
  SELECT g.*,
    CASE
      WHEN low_adoption_restaurants > 0 THEN CONCAT(
        'This week, schedule adoption coaching for the ', low_adoption_restaurants,
        CASE WHEN low_adoption_restaurants = 1 THEN ' restaurant' ELSE ' restaurants' END,
        ' below 45% adoption to capture an estimated $', FORMAT_NUMBER(waste_opportunity_usd, 0),
        ' a year in waste savings versus high-adoption restaurants.')
      WHEN franchise_group = 'Company Operated' THEN
        'No restaurants are below 45% adoption, so this week, share the practices of the company-operated restaurants with the lowest-adoption franchise groups.'
      ELSE CONCAT('No restaurants are below 45% adoption, so this week, share the practices of ', franchise_group,
                  ' with the lowest-adoption franchise groups.')
    END AS recommended_action
  FROM g)
SELECT a.*,
  -- Backstop: drop any recommendation the model adds anyway, so the SQL action is the only one.
  CONCAT(TRIM(REGEXP_REPLACE(ai_query('{ep}',
    CONCAT(
      CASE WHEN franchise_group = 'Company Operated'
           THEN 'Write 2 sentences for the leader of the company-operated restaurants. Call them "Company-operated restaurants"; they are not a franchise group, so never use the words franchise group. '
           ELSE 'Write 2 sentences for the business leader of one franchise group. '
      END,
      'Summarize how the AI-live restaurants are performing. ',
      'Rules: use only the numbers below, written exactly as given, and do not invent any. ',
      'All numbers are averages for the last 28 days; you have no earlier figures, so do not describe ',
      'changes, trends, improvements or causes. ',
      'AI adoption means the share of AI recommendations (coaching prompts and suggested orders) that ',
      'restaurant managers acted on; it is not a share of restaurants. ',
      'Describe only; do not recommend, suggest or advise anything. ',
      'Output exactly two sentences and nothing else: no greeting, sign-off, labels or headings.\n\n',
      CASE WHEN franchise_group = 'Company Operated' THEN 'Restaurants: Company-operated' ELSE CONCAT('Franchise group: ', franchise_group) END,
      '\nAI-live restaurants: ', restaurants,
      '\nAI adoption: ', adoption_pct, '%',
      '\nCook forecast accuracy: ', cook_accuracy_pct, '%',
      '\nChicken waste: ', waste_pct, '% of chicken cooked',
      '\nAverage drive-thru time: ', dt_seconds, ' seconds'
    )), '(?is)recommendation.*$', '')), ' ', recommended_action) AS briefing
FROM a
""")
display(spark.sql(f"SELECT franchise_group, adoption_pct, waste_opportunity_usd, briefing FROM {catalog}.{schema}.gold_franchise_ai_briefing ORDER BY waste_opportunity_usd DESC"))
