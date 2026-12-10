"""Row-level access: franchise partners see only their own restaurants; corporate sees everything.

One rule, applied to the tables (Unity Catalog row filters), so every surface inherits it: the metric view,
Genie, the dashboard, notebooks and ad hoc SQL. Who sees what lives in one table, ``access_user_scope``:
``franchise_scope`` is ``ALL`` or a single franchise group. A user with no row sees no restaurant rows.

The AI impact table (``gold_ai_impact_did``) is system-wide by rollout wave and adoption tier, with no
restaurant or franchise detail, so it is shared with everyone by design.
"""

SCOPE_TABLE = "access_user_scope"
MAP_TABLE = "access_restaurant_franchise"   # unfiltered restaurant -> franchise map the filters look up

# table -> (filter function, column it is bound to)
POLICY_TABLES = {
    "dim_restaurant": ("can_see_franchise", "franchise_group"),
    "fact_restaurant_day": ("can_see_restaurant", "restaurant_id"),
    "gold_restaurant_ai_scorecard": ("can_see_franchise", "franchise_group"),
    "gold_franchise_ai_briefing": ("can_see_franchise", "franchise_group"),
}

# Tables that are shared with everyone on purpose (no restaurant or franchise detail)
SHARED_TABLES = {"gold_ai_impact_did", "dim_promotion", "semantic_model_registry"}


def setup_sql(catalog, schema):
    """Statements that create the scope table, the map and the filter functions (idempotent)."""
    s = f"{catalog}.{schema}"
    return [
        f"CREATE TABLE IF NOT EXISTS {s}.{SCOPE_TABLE} (user_email STRING, franchise_scope STRING) "
        "COMMENT 'Who sees which restaurants: ALL, or one franchise group. No row means no restaurant rows.'",
        # The person running the build keeps full scope; nobody else is added automatically.
        f"MERGE INTO {s}.{SCOPE_TABLE} t USING (SELECT current_user() AS user_email, 'ALL' AS franchise_scope) src "
        "ON t.user_email = src.user_email WHEN NOT MATCHED THEN INSERT *",
        # Built from the dimension before its filter is (re)attached, so the restaurant filter never reads a
        # filtered table. The build runs with full scope (see require_full_scope).
        f"CREATE OR REPLACE TABLE {s}.{MAP_TABLE} COMMENT 'Restaurant to franchise group, read by row filters' AS "
        f"SELECT restaurant_id, franchise_group FROM {s}.dim_restaurant",
        f"CREATE OR REPLACE FUNCTION {s}.can_see_franchise(fg STRING) RETURNS BOOLEAN "
        "COMMENT 'Row filter: ALL scope sees every franchise group; others see only their own' RETURN EXISTS ("
        f"SELECT 1 FROM {s}.{SCOPE_TABLE} a WHERE a.user_email = current_user() "
        "AND (a.franchise_scope = 'ALL' OR a.franchise_scope = fg))",
        f"CREATE OR REPLACE FUNCTION {s}.can_see_restaurant(rid STRING) RETURNS BOOLEAN "
        "COMMENT 'Row filter for restaurant-keyed tables, via the restaurant to franchise map' RETURN EXISTS ("
        f"SELECT 1 FROM {s}.{MAP_TABLE} m JOIN {s}.{SCOPE_TABLE} a ON a.user_email = current_user() "
        "WHERE m.restaurant_id = rid AND (a.franchise_scope = 'ALL' OR a.franchise_scope = m.franchise_group))",
    ]


def attach_sql(catalog, schema):
    """Statements that attach a row filter to every franchise- or restaurant-level table."""
    s = f"{catalog}.{schema}"
    return [f"ALTER TABLE {s}.{t} SET ROW FILTER {s}.{fn} ON ({col})" for t, (fn, col) in POLICY_TABLES.items()]


def require_full_scope(spark, catalog, schema):
    """Stop a rebuild while the runner is switched into a franchise persona: shared gold tables would
    otherwise be built from one franchise group's rows."""
    s = f"{catalog}.{schema}"
    if not spark.catalog.tableExists(f"{s}.{SCOPE_TABLE}"):
        return
    rows = spark.sql(f"SELECT franchise_scope FROM {s}.{SCOPE_TABLE} WHERE user_email = current_user()").collect()
    if rows and rows[0][0] != "ALL":
        raise RuntimeError(
            f"You are viewing as '{rows[0][0]}'. Switch back before rebuilding: UPDATE {s}.{SCOPE_TABLE} "
            "SET franchise_scope = 'ALL' WHERE user_email = current_user()")
