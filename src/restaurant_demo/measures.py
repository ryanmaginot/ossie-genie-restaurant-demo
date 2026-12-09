"""
Read certified measures from the metric view compiled from the Ossie model.

Gold tables never define a metric formula themselves: they ask for measures by name and
get back the values the metric view computes. Two backends share one query builder:

* spark_measure_query: queries the Unity Catalog metric view with MEASURE() (Databricks).
* compiled_measure_query: runs the same compiled measure expressions on another SQL engine
  (SQLite in the local tests), so the gold logic is testable without a workspace.

A measure query is called as
    query(measures, group_by=(), date_range=None, restaurant_ids=None) -> pandas.DataFrame
and returns one column per group_by dimension and one float column per measure.
"""
from __future__ import annotations

from typing import Callable, Iterable, Optional, Sequence, Tuple

import pandas as pd

MeasureQuery = Callable[..., pd.DataFrame]


def _date(d) -> str:
    return str(pd.Timestamp(d).date())


def _builder(measure_sql: Callable[[str], str], dim_sql: Callable[[str], str], from_sql: str,
             date_literal: Callable[[str], str], run_sql: Callable[[str], pd.DataFrame]) -> MeasureQuery:
    def query(measures: Sequence[str], group_by: Sequence[str] = (),
              date_range: Optional[Tuple] = None, restaurant_ids: Optional[Iterable[str]] = None) -> pd.DataFrame:
        select = [f"{dim_sql(d)} AS {d}" for d in group_by] + [f"{measure_sql(m)} AS {m}" for m in measures]
        where = []
        if date_range is not None:
            d0, d1 = (date_literal(_date(d)) for d in date_range)
            where.append(f"{dim_sql('business_date')} BETWEEN {d0} AND {d1}")
        if restaurant_ids is not None:
            ids = sorted(set(restaurant_ids))
            if not ids:
                raise ValueError("restaurant_ids is empty")
            where.append(f"{dim_sql('restaurant_id')} IN ({', '.join(repr(str(i)) for i in ids)})")
        sql = f"SELECT {', '.join(select)} FROM {from_sql}"
        if where:
            sql += " WHERE " + " AND ".join(where)
        if group_by:
            sql += " GROUP BY " + ", ".join(dim_sql(d) for d in group_by)
        df = run_sql(sql)
        for m in measures:
            df[m] = pd.to_numeric(df[m], errors="coerce").astype(float)
        return df
    return query


def spark_measure_query(spark, metric_view_fqn: str) -> MeasureQuery:
    """MEASURE() queries against the Unity Catalog metric view."""
    return _builder(
        measure_sql=lambda m: f"CAST(MEASURE(`{m}`) AS DOUBLE)",
        dim_sql=lambda d: f"`{d}`",
        from_sql=metric_view_fqn,
        date_literal=lambda s: f"DATE'{s}'",
        run_sql=lambda sql: spark.sql(sql).toPandas(),
    )


def compiled_measure_query(metric_view: dict, run_sql: Callable[[str], pd.DataFrame],
                           source_table: str, join_tables: dict) -> MeasureQuery:
    """Run the compiled metric view's own expressions on another SQL engine.

    metric_view: the compiled metric view YAML as a dict.
    source_table / join_tables: table names to use in place of the UC source and joins,
    e.g. source_table="fact", join_tables={"dim_restaurant": "dim"}.
    """
    measures = {m["name"]: m["expr"] for m in metric_view["measures"]}
    dims = {d["name"]: d["expr"] for d in metric_view["dimensions"]}
    from_sql = f"{source_table} AS source" + "".join(
        f" JOIN {join_tables[j['name']]} AS {j['name']} ON {j['on']}" for j in metric_view.get("joins", []))
    return _builder(
        measure_sql=lambda m: f"({measures[m]})",
        dim_sql=lambda d: dims[d],
        from_sql=from_sql,
        date_literal=lambda s: f"'{s}'",
        run_sql=run_sql,
    )
