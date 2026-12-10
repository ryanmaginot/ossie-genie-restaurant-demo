# Databricks notebook source
# MAGIC %md
# MAGIC # 05 · Access: franchise partners see only their own restaurants
# MAGIC
# MAGIC One rule, attached to the tables as Unity Catalog **row filters**, so every surface inherits it: the metric
# MAGIC view, the Genie Agent, the dashboard, notebooks and ad hoc SQL. Nobody rebuilds security per tool.
# MAGIC
# MAGIC Who sees what lives in one table, `access_user_scope`: `ALL` (corporate) or a single franchise group.
# MAGIC The system-wide AI impact table has no restaurant or franchise detail, so everyone sees it by design.
# MAGIC
# MAGIC Runs last in the job, because earlier steps replace tables and a replaced table loses its filter.
# MAGIC In production the scope would come from identity-provider groups (`is_account_group_member`) rather
# MAGIC than a table; the table makes the demo switchable from one login.

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "restaurant_ai_demo")
catalog, schema = dbutils.widgets.get("catalog"), dbutils.widgets.get("schema")

import os, sys
sys.path.insert(0, os.path.abspath("../src"))
from restaurant_demo.access import SCOPE_TABLE, attach_sql, require_full_scope, setup_sql

require_full_scope(spark, catalog, schema)
for stmt in setup_sql(catalog, schema) + attach_sql(catalog, schema):
    spark.sql(stmt)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Proof: the same queries under two scopes

# COMMAND ----------

s = f"{catalog}.{schema}"
probe = f"""
SELECT (SELECT COUNT(*) FROM {s}.dim_restaurant)                       AS restaurants,
       (SELECT COUNT(DISTINCT restaurant_id) FROM {s}.fact_restaurant_day) AS restaurants_with_sales,
       (SELECT COUNT(*) FROM {s}.gold_franchise_ai_briefing)           AS franchise_briefings
"""
def set_scope(scope):
    spark.sql(f"UPDATE {s}.{SCOPE_TABLE} SET franchise_scope = '{scope}' WHERE user_email = current_user()")

full = spark.sql(probe).first()
demo_group = spark.sql(f"SELECT MIN(franchise_group) FROM {s}.dim_restaurant WHERE franchise_group <> 'Company Operated'").first()[0]
try:
    set_scope(demo_group)
    scoped = spark.sql(probe).first()
finally:
    set_scope("ALL")   # always leave the runner with full scope

print(f"ALL:          {full.asDict()}")
print(f"{demo_group}: {scoped.asDict()}")
assert scoped.franchise_briefings == 1 and scoped.restaurants < full.restaurants, "row filters did not apply"

# COMMAND ----------

# MAGIC %md
# MAGIC ## Switch persona for a demo
# MAGIC ```sql
# MAGIC -- View as one franchise partner (Genie, the dashboard and SQL all follow):
# MAGIC UPDATE workspace.restaurant_ai_demo.access_user_scope
# MAGIC SET franchise_scope = 'Franchise Group 05' WHERE user_email = current_user();
# MAGIC -- Back to corporate (required before re-running the job):
# MAGIC UPDATE workspace.restaurant_ai_demo.access_user_scope
# MAGIC SET franchise_scope = 'ALL' WHERE user_email = current_user();
# MAGIC ```
