# Databricks notebook source
# MAGIC %md
# MAGIC # 03 · Genie Agent: natural-language AI rollout insights
# MAGIC
# MAGIC Creates (or updates) a Genie Agent over the certified metric view and the two gold tables.
# MAGIC Its instructions and vocabulary are generated from the same Ossie model, so a question about
# MAGIC "SSS", "comps" or "speed of service" resolves to the one certified definition.
# MAGIC The same agent can be surfaced in Microsoft Teams (Azure Databricks Genie connector / Copilot Studio).

# COMMAND ----------

# MAGIC %pip install -q pyyaml

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "restaurant_ai_demo")
dbutils.widgets.text("warehouse_id", "")
dbutils.widgets.text("title", "Restaurant AI Rollout Intelligence (concept demo)")
catalog, schema = dbutils.widgets.get("catalog"), dbutils.widgets.get("schema")
warehouse_id, title = dbutils.widgets.get("warehouse_id"), dbutils.widgets.get("title")

import os, sys, json
sys.path.insert(0, os.path.abspath("../src"))
from restaurant_demo.ossie_to_metric_view import compile_model
from restaurant_demo.genie_space import build
from databricks.sdk import WorkspaceClient

w = WorkspaceClient()
_, _, _, genie_ctx = compile_model(os.path.abspath("../semantic/restaurant_ops.ossie.yaml"), catalog, schema)
space = build(genie_ctx, catalog, schema)

if not warehouse_id:  # prefer a serverless SQL warehouse
    whs = sorted(w.warehouses.list(), key=lambda x: (not bool(x.enable_serverless_compute), x.name))
    warehouse_id = whs[0].id
    print("using warehouse", whs[0].name)

me = w.current_user.me().user_name
parent = f"/Workspace/Users/{me}/genie"
w.workspace.mkdirs(parent)

# COMMAND ----------

payload = {
    "warehouse_id": warehouse_id,
    "title": title,
    "description": "Concept demo on synthetic data: is the AI rollout moving restaurant KPIs, and where is value left on the table? "
                   "Built on an Apache Ossie semantic model compiled to a Unity Catalog metric view.",
    "parent_path": parent,
    "serialized_space": json.dumps(space),
}

existing = None
try:
    for s in w.api_client.do("GET", "/api/2.0/genie/spaces").get("spaces", []):
        if s.get("title") == title:
            existing = s["space_id"]
except Exception as e:
    print("list spaces failed:", e)

if existing:
    w.api_client.do("PATCH", f"/api/2.0/genie/spaces/{existing}", body=payload)
    space_id = existing
    print("updated Genie Agent", space_id)
else:
    space_id = w.api_client.do("POST", "/api/2.0/genie/spaces", body=payload)["space_id"]
    print("created Genie Agent", space_id)

host = w.config.host.rstrip("/")
displayHTML(f'<a href="{host}/genie/rooms/{space_id}" target="_blank">Open the Genie Agent →</a>')

# COMMAND ----------

# MAGIC %md ### Smoke test through the Conversation API

# COMMAND ----------

import time
q = "Is the AI rollout working?"
conv = w.api_client.do("POST", f"/api/2.0/genie/spaces/{space_id}/start-conversation", body={"content": q})
cid, mid = conv["conversation_id"], conv["message_id"]
for _ in range(60):
    msg = w.api_client.do("GET", f"/api/2.0/genie/spaces/{space_id}/conversations/{cid}/messages/{mid}")
    if msg.get("status") in ("COMPLETED", "FAILED", "CANCELLED"):
        break
    time.sleep(3)
print(msg.get("status"))
for a in msg.get("attachments", []):
    if a.get("query"):
        print(a["query"].get("description", ""), "\n", a["query"].get("query", ""))
    if a.get("text"):
        print(a["text"].get("content", ""))
