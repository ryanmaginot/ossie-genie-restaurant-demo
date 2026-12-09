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
         CAST(ROUND(AVG(avg_dt_service_seconds)) AS INT) AS dt_seconds,
         CAST(ROUND(SUM(est_annual_waste_opportunity_usd)) AS BIGINT) AS waste_opportunity_usd,
         SUM(CASE WHEN adoption_tier LIKE 'Low%' THEN 1 ELSE 0 END) AS low_adoption_restaurants
  FROM {catalog}.{schema}.gold_restaurant_ai_scorecard
  WHERE adoption_tier <> 'Not Yet Live'
  GROUP BY franchise_group)
SELECT g.*,
  ai_query('{ep}',
    CONCAT(
      CASE WHEN franchise_group = 'Company Operated'
           THEN 'Write a 3-sentence weekly briefing addressed to the leader of the company-operated restaurants. Call them "Company-operated restaurants"; they are not a franchise group, so never use the words franchise group. '
           ELSE 'Write a 3-sentence weekly briefing addressed to the business leader of one franchise group. '
      END,
      'Rules: use only the numbers below, written exactly as given, and do not invent any. ',
      'All numbers are averages for the last 28 days; you have no earlier figures, so do not describe ',
      'changes, trends, improvements or causes. ',
      'AI adoption means the share of AI recommendations (coaching prompts and suggested orders) that ',
      'restaurant managers acted on; it is not a share of restaurants. ',
      'End with one specific action: ',
      CASE WHEN low_adoption_restaurants > 0
           THEN 'adoption coaching for the restaurants with low adoption, to capture the waste opportunity.'
           ELSE 'no restaurants have low adoption, so recommend sharing the practices of this group with lower-adoption groups; do not mention a waste opportunity.'
      END,
      ' No greeting, sign-off or headings.\n\n',
      CASE WHEN franchise_group = 'Company Operated' THEN 'Restaurants: Company-operated' ELSE CONCAT('Franchise group: ', franchise_group) END,
      '\nAI-live restaurants: ', restaurants,
      '\nAI adoption: ', adoption_pct, '%',
      '\nCook forecast accuracy: ', cook_accuracy_pct, '%',
      '\nChicken waste: ', waste_pct, '% of chicken cooked',
      '\nAverage drive-thru time: ', dt_seconds, ' seconds',
      '\nRestaurants with low adoption (below 45%): ', low_adoption_restaurants,
      '\nAnnual waste opportunity vs high-adoption restaurants: $', FORMAT_NUMBER(waste_opportunity_usd, 0)
    )) AS briefing
FROM g
""")
display(spark.sql(f"SELECT franchise_group, adoption_pct, waste_opportunity_usd, briefing FROM {catalog}.{schema}.gold_franchise_ai_briefing ORDER BY waste_opportunity_usd DESC"))
