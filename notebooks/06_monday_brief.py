# Databricks notebook source
# MAGIC %md
# MAGIC # 06 · Monday brief: the numbers come to the leader
# MAGIC
# MAGIC Emails each person in `access_user_scope` a branded HTML brief: same-store sales and AI adoption, what AI is
# MAGIC worth by rollout wave, this week's moves and where to act first, with an **Ask Genie** button to keep the
# MAGIC conversation going. Corporate gets every franchise group; a franchise partner gets only their own restaurants,
# MAGIC following the same scope as the row filters in notebook 05.
# MAGIC
# MAGIC Every number comes from SQL on the certified metric view and gold tables; no model writes anything in the email.
# MAGIC Scheduled for Monday 07:00 Central by the `monday_brief` job in `databricks.yml`.
# MAGIC
# MAGIC **One-time setup:** sending uses a Gmail account and an app password kept in a Databricks secret scope:
# MAGIC ```
# MAGIC databricks secrets create-scope restaurant_brief
# MAGIC databricks secrets put-secret restaurant_brief gmail_user           # the sending address
# MAGIC databricks secrets put-secret restaurant_brief gmail_app_password   # Google account > Security > App passwords
# MAGIC ```

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "restaurant_ai_demo")
dbutils.widgets.text("dashboard_id", "")
dbutils.widgets.text("genie_title", "Restaurant AI Rollout Intelligence (concept demo)")
# Demo: send only yourself the brief as one scope (e.g. "Franchise Group 05"). Empty = everyone, each at their scope.
dbutils.widgets.text("preview_scope", "")
dbutils.widgets.text("secret_scope", "restaurant_brief")
catalog, schema, dashboard_id, genie_title, preview_scope, secret_scope = (dbutils.widgets.get(k) for k in (
    "catalog", "schema", "dashboard_id", "genie_title", "preview_scope", "secret_scope"))
s = f"{catalog}.{schema}"

import os, sys
sys.path.insert(0, os.path.abspath("../src"))
from restaurant_demo import brief
from restaurant_demo.access import SCOPE_TABLE, require_full_scope

# The brief applies each reader's scope itself, so the runner must see everything.
require_full_scope(spark, catalog, schema)

# COMMAND ----------

from databricks.sdk import WorkspaceClient

w = WorkspaceClient()
host = w.config.host.rstrip("/")
space_id = next((x["space_id"] for x in w.api_client.do("GET", "/api/2.0/genie/spaces").get("spaces", [])
                 if x.get("title") == genie_title), None)
genie_url = f"{host}/genie/rooms/{space_id}" if space_id else f"{host}/genie"
dashboard_url = f"{host}/dashboardsv3/{dashboard_id}/published" if dashboard_id else f"{host}/dashboardsv3"

data_end = spark.sql(f"SELECT MAX(business_date) FROM {s}.fact_restaurant_day").first()[0]
week_label = data_end.strftime("%b %-d, %Y")

# What AI is worth: system-wide by design (no restaurant detail), the same for every reader
impact = {(r.ai_rollout_wave, r.metric_name): (r.did_effect, r.did_effect_pct_of_baseline) for r in spark.sql(
    f"SELECT ai_rollout_wave, metric_name, did_effect, did_effect_pct_of_baseline FROM {s}.gold_ai_impact_did "
    "WHERE adoption_tier = 'All treated restaurants'").collect()}


def scoped(scope):
    """Everything a reader with this scope sees. Mirrors the row-filter rule: ALL, or one franchise group."""
    f = "" if scope == "ALL" else f" AND franchise_group = '{scope.replace(chr(39), '')}'"
    win = f"business_date > date_sub(DATE'{data_end}', 28) AND business_date <= DATE'{data_end}'"
    comp = spark.sql(f"SELECT MEASURE(comp_sales_growth) FROM {s}.mv_restaurant_ops WHERE {win}{f}").first()[0]
    adopt = spark.sql(f"SELECT MEASURE(ai_adoption_rate) FROM {s}.mv_restaurant_ops "
                      f"WHERE ai_status = 'AI Live' AND {win}{f}").first()[0]
    sc = spark.sql(f"""SELECT SUM(CASE WHEN adoption_tier LIKE 'Low%' THEN 1 ELSE 0 END) AS low,
                              SUM(CASE WHEN adoption_tier LIKE 'Low%' THEN est_annual_waste_opportunity_usd ELSE 0 END) AS opp
                       FROM {s}.gold_restaurant_ai_scorecard WHERE 1 = 1{f}""").first()
    kpis = {"comp_sales_growth_28d": comp, "ai_adoption_rate_28d": adopt,
            "low_adoption_restaurants": sc.low or 0, "low_adoption_waste_opportunity_usd": sc.opp or 0}
    groups = [r.asDict() for r in spark.sql(
        f"SELECT franchise_group, restaurants, adoption_pct, waste_opportunity_usd, low_adoption_restaurants, "
        f"recommended_action FROM {s}.gold_franchise_ai_briefing WHERE 1 = 1{f} "
        f"ORDER BY waste_opportunity_usd DESC LIMIT 3").collect()]
    restaurants = [r.asDict() for r in spark.sql(
        f"SELECT restaurant_name, franchise_group, ai_adoption_rate, est_annual_waste_opportunity_usd "
        f"FROM {s}.gold_restaurant_ai_scorecard WHERE adoption_tier LIKE 'Low%'{f} "
        f"ORDER BY est_annual_waste_opportunity_usd DESC LIMIT 5").collect()]
    return kpis, groups, restaurants

# COMMAND ----------

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

sender = dbutils.secrets.get(secret_scope, "gmail_user")
password = dbutils.secrets.get(secret_scope, "gmail_app_password")

if preview_scope:
    recipients = [(w.current_user.me().user_name, preview_scope)]
else:
    recipients = [(r.user_email, r.franchise_scope) for r in spark.table(f"{s}.{SCOPE_TABLE}").collect()]

spark.sql(f"CREATE TABLE IF NOT EXISTS {s}.brief_log (sent_at TIMESTAMP, recipient STRING, scope STRING, subject STRING) "
          "COMMENT 'Monday brief sends'")
sent = []
with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
    smtp.login(sender, password)
    for to, scope in recipients:
        kpis, groups, restaurants = scoped(scope)
        msg = MIMEMultipart("alternative")
        msg["Subject"], msg["From"], msg["To"] = brief.subject(scope, week_label), f"Restaurant AI Brief <{sender}>", to
        msg.attach(MIMEText(f"Monday brief ({scope}). Open in an HTML mail client. Ask Genie: {genie_url}", "plain"))
        msg.attach(MIMEText(brief.render(scope, week_label, kpis, impact, groups, restaurants, genie_url, dashboard_url), "html"))
        smtp.sendmail(sender, [to], msg.as_string())
        sent.append((to, scope, msg["Subject"]))

if sent:
    spark.createDataFrame(sent, "recipient STRING, scope STRING, subject STRING") \
        .selectExpr("current_timestamp() AS sent_at", "*").write.mode("append").saveAsTable(f"{s}.brief_log")
print(f"sent {len(sent)} brief(s):", [sc for _, sc, _ in sent])
