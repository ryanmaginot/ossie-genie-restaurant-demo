# Databricks notebook source
# MAGIC %md
# MAGIC # 02 · Gold: AI impact (difference-in-differences) and restaurant AI scorecard
# MAGIC
# MAGIC Rollout waves are not random, so comparing AI-live stores with pre-AI stores overstates or hides impact.
# MAGIC `gold_ai_impact_did` compares each wave's change with the change in **not-yet-live control restaurants**
# MAGIC over the same calendar window (8 weeks pre vs weeks 5–12 post, skipping the ramp), overall and by **adoption tier**.
# MAGIC
# MAGIC `gold_restaurant_ai_scorecard` turns that into action: one row per restaurant, last 28 days, with a recommended next step.
# MAGIC Impact is a non-additive, fixed-definition analysis, so it is materialized as a governed table rather than a metric view.
# MAGIC
# MAGIC **Every metric value comes from the certified metric view** (`MEASURE()` on `mv_restaurant_ops`, compiled from the
# MAGIC Ossie file in notebook 01). The gold code adds only windows, groups, the DiD arithmetic and actions; it defines no
# MAGIC metric formulas, so a definition change in the Ossie file flows through to these tables.

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "restaurant_ai_demo")
dbutils.widgets.text("metric_view", "mv_restaurant_ops")
catalog, schema = dbutils.widgets.get("catalog"), dbutils.widgets.get("schema")
mv_fqn = f"{catalog}.{schema}.{dbutils.widgets.get('metric_view')}"

import os, sys
sys.path.insert(0, os.path.abspath("../src"))
from restaurant_demo.gold import ai_impact_did, restaurant_scorecard
from restaurant_demo.measures import spark_measure_query
from restaurant_demo.access import require_full_scope

require_full_scope(spark, catalog, schema)   # never build shared gold from one franchise group's rows

query = spark_measure_query(spark, mv_fqn)
dim = spark.table(f"{catalog}.{schema}.dim_restaurant").toPandas()
data_end = spark.sql(f"SELECT MAX(business_date) FROM {catalog}.{schema}.fact_restaurant_day").first()[0]

# COMMAND ----------

from pyspark.sql import functions as F
from pyspark.sql.types import DoubleType


def save(pdf, name, comment):
    sdf = spark.createDataFrame(pdf)
    for fld in sdf.schema.fields:  # pandas NaN -> SQL NULL
        if isinstance(fld.dataType, DoubleType):
            sdf = sdf.withColumn(fld.name, F.when(F.isnan(fld.name), None).otherwise(F.col(fld.name)))
    sdf.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{catalog}.{schema}.{name}")
    spark.sql(f"COMMENT ON TABLE {catalog}.{schema}.{name} IS '{comment}'")

did = ai_impact_did(query, dim, data_end)
save(did, "gold_ai_impact_did",
     "AI rollout impact by wave and adoption tier: difference-in-differences vs not-yet-live control restaurants. "
     "Metric values come from the certified metric view.")
sc = restaurant_scorecard(query, dim, data_end)
save(sc, "gold_restaurant_ai_scorecard",
     "Restaurant AI scorecard, last 28 days: adoption tier, KPIs, waste opportunity and recommended action. "
     "Metric values come from the certified metric view.")

# COMMAND ----------

display(spark.sql(f"""
SELECT ai_rollout_wave, adoption_tier, metric_name,
       ROUND(did_effect_pct_of_baseline * 100, 1) AS ai_effect_pct,
       ROUND(est_annual_value_usd_per_restaurant, 0) AS annual_usd_per_restaurant,
       treated_restaurants
FROM {catalog}.{schema}.gold_ai_impact_did
WHERE metric_name IN ('avg_dt_service_seconds','chicken_waste_pct','cook_forecast_accuracy','sales_per_restaurant_day')
ORDER BY metric_name, ai_rollout_wave, adoption_tier"""))

# COMMAND ----------

display(spark.sql(f"""
SELECT franchise_group, COUNT(*) AS restaurants,
       ROUND(AVG(ai_adoption_rate) * 100, 1) AS avg_adoption_pct,
       ROUND(SUM(est_annual_waste_opportunity_usd), 0) AS annual_waste_opportunity_usd
FROM {catalog}.{schema}.gold_restaurant_ai_scorecard
WHERE adoption_tier <> 'Not Yet Live'
GROUP BY franchise_group
ORDER BY annual_waste_opportunity_usd DESC
LIMIT 10"""))
