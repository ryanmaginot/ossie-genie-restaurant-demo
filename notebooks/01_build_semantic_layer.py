# Databricks notebook source
# MAGIC %md
# MAGIC # 01 · Semantic layer: Apache Ossie → Unity Catalog metric view
# MAGIC
# MAGIC **One measurement backbone, consistent definitions.** The certified KPI definitions live in one
# MAGIC vendor-neutral [Apache Ossie](https://ossie.apache.org/) file (`semantic/restaurant_ops.ossie.yaml`) in Git.
# MAGIC This notebook:
# MAGIC 1. validates the Ossie model and compiles it to a Unity Catalog **metric view** (governed, with synonyms and formats),
# MAGIC 2. creates the metric view, which Genie, AI/BI dashboards, notebooks, Power BI and Excel all query,
# MAGIC 3. records the deployed version in a registry table, and
# MAGIC 4. proves the round trip back to Ossie with Databricks' `export_to_ossie` (when enabled in the workspace).

# COMMAND ----------

# MAGIC %pip install -q pyyaml

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "restaurant_ai_demo")
catalog, schema = dbutils.widgets.get("catalog"), dbutils.widgets.get("schema")

import os, sys, json
sys.path.insert(0, os.path.abspath("../src"))
from restaurant_demo.ossie_to_metric_view import compile_model

OSSIE_PATH = os.path.abspath("../semantic/restaurant_ops.ossie.yaml")
mv_fqn, mv_yaml, ddl, genie_ctx = compile_model(OSSIE_PATH, catalog, schema)
print(ddl[:1500], "\n...")

# COMMAND ----------

spark.sql(ddl)
print("created", mv_fqn)

# COMMAND ----------

# MAGIC %md ### Same definitions, any grain: query certified measures with `MEASURE()`

# COMMAND ----------

display(spark.sql(f"""
SELECT ai_rollout_wave,
       ai_status,
       MEASURE(restaurant_count)          AS restaurants,
       MEASURE(sales_per_restaurant_day)  AS daily_auv,
       MEASURE(avg_dt_service_seconds)    AS dt_seconds,
       MEASURE(cook_forecast_accuracy)    AS cook_forecast_accuracy,
       MEASURE(chicken_waste_pct)         AS chicken_waste_pct,
       MEASURE(ai_adoption_rate)          AS ai_adoption_rate
FROM {mv_fqn}
WHERE business_date BETWEEN DATE'2026-11-03' AND DATE'2026-11-30'
GROUP BY ALL
ORDER BY ALL"""))

# COMMAND ----------

# MAGIC %md ### Version the semantic model alongside the data

# COMMAND ----------

import hashlib, datetime
ossie_text = open(OSSIE_PATH).read()
spark.sql(f"""CREATE TABLE IF NOT EXISTS {catalog}.{schema}.semantic_model_registry (
  model_name STRING, metric_view STRING, ossie_sha256 STRING, ossie_yaml STRING,
  metric_view_yaml STRING, measures INT, dimensions INT, deployed_at TIMESTAMP, deployed_by STRING)
  COMMENT 'Deployed versions of the Ossie semantic model and the metric view compiled from it.'""")
import yaml as _y
body = _y.safe_load(mv_yaml)
spark.createDataFrame([(
    genie_ctx["model"], mv_fqn, hashlib.sha256(ossie_text.encode()).hexdigest(), ossie_text, mv_yaml,
    len(body["measures"]), len(body["dimensions"]), datetime.datetime.utcnow(),
    spark.sql("SELECT current_user()").first()[0])],
    "model_name string, metric_view string, ossie_sha256 string, ossie_yaml string, metric_view_yaml string, "
    "measures int, dimensions int, deployed_at timestamp, deployed_by string",
).write.mode("append").saveAsTable(f"{catalog}.{schema}.semantic_model_registry")

# COMMAND ----------

# MAGIC %md ### Round trip: read the live metric view back out as Ossie (portable to Snowflake, dbt, Tableau, Power BI...)

# COMMAND ----------

try:
    spark.conf.set("spark.databricks.sql.metricView.exportToOssie.enabled", "true")
except Exception:
    pass
roundtrip, last_err = None, ""
for q in (f"SELECT export_to_ossie(TABLE({mv_fqn})) AS ossie_yaml",
          f"SELECT * FROM export_to_ossie(TABLE({mv_fqn}))"):
    try:
        roundtrip = spark.sql(q).first()[0]
        break
    except Exception as e:
        last_err = str(e).splitlines()[0]
if roundtrip:
    print(roundtrip[:3000])
else:
    print("export_to_ossie is not available in this workspace yet:", last_err)

