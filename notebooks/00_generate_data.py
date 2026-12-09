# Databricks notebook source
# MAGIC %md
# MAGIC # 00 · Generate synthetic US restaurant data
# MAGIC **Concept demo on synthetic data.** Effect sizes are demo assumptions.
# MAGIC
# MAGIC Creates three Unity Catalog Delta tables:
# MAGIC | Table | Grain | Purpose |
# MAGIC |---|---|---|
# MAGIC | `dim_restaurant` | restaurant | location, ownership, franchise group, AI rollout wave and go-live dates |
# MAGIC | `fact_restaurant_day` | restaurant x business date | sales, comps, drive-thru, voice AI, cook projections, waste, labor, OSAT, AI adoption |
# MAGIC | `dim_promotion` | national promo / LTO | promo windows that stress demand planning |

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "restaurant_ai_demo")
catalog, schema = dbutils.widgets.get("catalog"), dbutils.widgets.get("schema")

import os, sys
sys.path.insert(0, os.path.abspath("../src"))
from restaurant_demo.datagen import generate

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {catalog}.{schema} COMMENT 'Restaurant AI rollout concept demo (synthetic data)'")

# COMMAND ----------

from pyspark.sql import functions as F
from pyspark.sql.types import DoubleType, FloatType

try:  # serverless already uses Arrow and rejects setting this config
    spark.conf.set("spark.sql.execution.arrow.pyspark.enabled", "true")
except Exception:
    pass
dim, fact, promos = generate(seed=42)


def to_delta(pdf, name, comment):
    sdf = spark.createDataFrame(pdf)
    for fld in sdf.schema.fields:  # pandas NaN -> SQL NULL so SUM/AVG behave
        if isinstance(fld.dataType, (DoubleType, FloatType)):
            sdf = sdf.withColumn(fld.name, F.when(F.isnan(fld.name), None).otherwise(F.col(fld.name)))
    sdf.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{catalog}.{schema}.{name}")
    spark.sql(f"COMMENT ON TABLE {catalog}.{schema}.{name} IS '{comment}'")
    print(f"{name}: {sdf.count():,} rows")


to_delta(dim, "dim_restaurant", "Synthetic US restaurants with franchise group and AI rollout wave.")
to_delta(fact, "fact_restaurant_day", "Synthetic daily restaurant operating results incl. AI usage. Grain: restaurant_id x business_date.")
to_delta(promos, "dim_promotion", "Synthetic national promotions / LTO windows.")

# COMMAND ----------

spark.sql(f"ALTER TABLE {catalog}.{schema}.dim_restaurant ALTER COLUMN restaurant_id SET NOT NULL")
spark.sql(f"ALTER TABLE {catalog}.{schema}.fact_restaurant_day ALTER COLUMN restaurant_id SET NOT NULL")
spark.sql(f"ALTER TABLE {catalog}.{schema}.fact_restaurant_day ALTER COLUMN business_date SET NOT NULL")
for stmt in [
    f"ALTER TABLE {catalog}.{schema}.dim_restaurant ADD CONSTRAINT pk_restaurant PRIMARY KEY (restaurant_id)",
    f"ALTER TABLE {catalog}.{schema}.fact_restaurant_day ADD CONSTRAINT pk_restaurant_day PRIMARY KEY (restaurant_id, business_date)",
    f"ALTER TABLE {catalog}.{schema}.fact_restaurant_day ADD CONSTRAINT fk_restaurant FOREIGN KEY (restaurant_id) REFERENCES {catalog}.{schema}.dim_restaurant",
]:
    try:
        spark.sql(stmt)
    except Exception as e:  # constraint already exists on re-run
        print("skip:", str(e).splitlines()[0])

display(spark.sql(f"""
  SELECT d.ai_rollout_wave, COUNT(DISTINCT d.restaurant_id) AS restaurants, MIN(d.ai_go_live_date) AS first_go_live
  FROM {catalog}.{schema}.dim_restaurant d GROUP BY 1 ORDER BY 1"""))
