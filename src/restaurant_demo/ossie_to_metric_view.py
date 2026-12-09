"""
Compile an Apache Ossie (incubating) semantic model into a Databricks Unity Catalog
metric view (YAML spec 1.1) plus the Genie context derived from the same definitions.

    python -m restaurant_demo.ossie_to_metric_view semantic/restaurant_ops.ossie.yaml \
        --catalog workspace --schema restaurant_ai_demo --out build/

Writes:
  build/<metric_view>.metric_view.yaml   the metric view body
  build/<metric_view>.sql                CREATE OR REPLACE VIEW ... WITH METRICS DDL
  build/genie_context.json               model instructions + synonyms for the Genie Agent

Scope: star-schema models (one fact dataset with ManyToOne relationships to dimension
datasets), which is the shape a metric view supports. Anything else fails loudly rather
than silently producing wrong numbers.

Databricks also ships native import_from_ossie / export_to_ossie functions for metric
views; this compiler keeps the mapping explicit and reviewable in Git, and the deploy
notebook uses export_to_ossie to prove the round trip when the workspace has it enabled.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

SUPPORTED_VERSIONS = ("0.1", "0.2", "0.3")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class OssieError(ValueError):
    pass


# ----------------------------------------------------------------------------- helpers
def _qualify(sql: str, columns: set[str], prefix: str, dataset_map: dict[str, str] | None = None) -> str:
    """Prefix bare column identifiers with `prefix.` and rewrite `dataset.col` -> `alias.col`.

    String literals, already-qualified names and function names (identifier followed by '(')
    are left alone.
    """
    out, i, n = [], 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch in ("'", '"', "`"):  # copy quoted literal / quoted identifier verbatim
            j = i + 1
            while j < n and sql[j] != ch:
                j += 1
            out.append(sql[i:j + 1])
            i = j + 1
            continue
        m = _IDENT.match(sql, i)
        if m and (i == 0 or not (sql[i - 1].isalnum() or sql[i - 1] in "_.")):
            word = m.group(0)
            end = m.end()
            # dataset-qualified reference: restaurant_day.col
            if dataset_map and word in dataset_map and end < n and sql[end] == ".":
                out.append(dataset_map[word] + ".")
                i = end + 1
                nxt = _IDENT.match(sql, i)
                if nxt:
                    out.append(nxt.group(0))
                    i = nxt.end()
                continue
            rest = sql[end:].lstrip()
            if word in columns and not rest.startswith("(") and not rest.startswith("."):
                out.append(f"{prefix}.{word}")
            else:
                out.append(word)
            i = end
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _synonyms(obj: dict) -> list[str]:
    ctx = obj.get("ai_context")
    if isinstance(ctx, dict):
        return list(dict.fromkeys(ctx.get("synonyms") or []))[:10]
    return []


def _label(name: str) -> str:
    small = {"ai": "AI", "dt": "DT", "osat": "OSAT", "pct": "%", "rec": "Rec", "ly": "LY"}
    return " ".join(small.get(w, w.capitalize()) for w in name.split("_"))


def _format(kind: str | None) -> dict | None:
    return {
        "currency": {"type": "currency", "currency_code": "USD", "decimal_places": {"type": "max", "places": 2}},
        "percentage": {"type": "percentage", "decimal_places": {"type": "max", "places": 1}},
        "number": {"type": "number", "decimal_places": {"type": "max", "places": 0}},
    }.get(kind)


# ----------------------------------------------------------------------------- validation
def load_model(path: str | Path, catalog: str, schema: str) -> dict:
    text = Path(path).read_text().replace("{catalog}", catalog).replace("{schema}", schema)
    doc = yaml.safe_load(text)
    if "semantic_model" in doc:  # legacy wrapper -> flat format
        sm = doc["semantic_model"]
        doc = {**(sm[0] if isinstance(sm, list) else sm), "version": doc.get("version", "0.1.1")}
    validate(doc)
    return doc


def validate(m: dict) -> None:
    errs = []
    if not str(m.get("version", "")).startswith(SUPPORTED_VERSIONS):
        errs.append(f"unsupported or missing version: {m.get('version')!r}")
    if not m.get("name"):
        errs.append("model name is required")
    ds = m.get("datasets") or []
    if not ds:
        errs.append("datasets must be non-empty")
    names = {}
    metric_names = set()
    for d in ds:
        for k in ("name", "source"):
            if not d.get(k):
                errs.append(f"dataset missing {k}: {d}")
        fields = [f["name"] for f in d.get("fields", [])]
        dup = {x for x in fields if fields.count(x) > 1}
        if dup:
            errs.append(f"{d.get('name')}: duplicate fields {sorted(dup)}")
        for f in d.get("fields", []) + d.get("metrics", []):
            sql = str((f.get("expression") or {}).get("sql") or "")
            if not sql:
                errs.append(f"{d['name']}.{f['name']}: expression.sql required")
            elif sql.count("(") != sql.count(")"):
                errs.append(f"{d['name']}.{f['name']}: unbalanced parentheses in {sql!r} (quote YAML flow values containing commas)")
        for pk in d.get("primary_key", []):
            if pk not in fields:
                errs.append(f"{d['name']}: primary key {pk} is not a field")
        names[d["name"]] = set(fields)
        for mt in d.get("metrics", []):
            if mt["name"] in metric_names:
                errs.append(f"duplicate metric {mt['name']}")
            if mt["name"] in fields:
                errs.append(f"{d['name']}: metric {mt['name']} collides with a field name")
            metric_names.add(mt["name"])
    for mt in m.get("metrics", []):
        if mt["name"] in metric_names:
            errs.append(f"duplicate metric {mt['name']}")
        metric_names.add(mt["name"])
    for r in m.get("relationships", []):
        for side, cols in (("from", "from_columns"), ("to", "to_columns")):
            if r.get(side) not in names:
                errs.append(f"relationship {r.get('name')}: unknown dataset {r.get(side)}")
            else:
                miss = [c for c in r.get(cols, []) if c not in names[r[side]]]
                if miss:
                    errs.append(f"relationship {r.get('name')}: {cols} {miss} not fields of {r[side]}")
        if len(r.get("from_columns", [])) != len(r.get("to_columns", [])):
            errs.append(f"relationship {r.get('name')}: column lists differ in length")
        if r.get("cardinality", "ManyToOne") not in ("ManyToOne", "OneToOne"):
            errs.append(f"relationship {r.get('name')}: metric views need many-to-one joins")
    if errs:
        raise OssieError("Invalid Ossie model:\n  - " + "\n  - ".join(errs))


# ----------------------------------------------------------------------------- compile
def to_metric_view(m: dict) -> tuple[str, dict, dict]:
    ext = next((e["data"] for e in m.get("nonportable_extensions", []) if e.get("vendor_name") == "DATABRICKS"), {})
    by_name = {d["name"]: d for d in m["datasets"]}
    rels = m.get("relationships", [])
    facts = {r["from"] for r in rels} - {r["to"] for r in rels}
    if len(facts) > 1:
        raise OssieError(f"more than one fact dataset: {facts}")
    fact = by_name[facts.pop()] if facts else m["datasets"][0]

    aliases = {fact["name"]: "source"}
    for r in rels:
        aliases[r["to"]] = ext.get("join_aliases", {}).get(r["to"], f"dim_{r['to']}")
    fmt_of = {n: k for k, ns in ext.get("formats", {}).items() for n in ns}

    def cols(d):  # field names usable as bare columns of dataset d
        return {f["name"] for f in d.get("fields", [])}

    body: dict = {"version": 1.1, "source": fact["source"], "comment": " ".join(str(m.get("description", "")).split())}
    joins = []
    for r in rels:
        if r["from"] != fact["name"]:
            raise OssieError("snowflake (dimension-to-dimension) relationships are not supported by this compiler")
        a = aliases[r["to"]]
        on = " AND ".join(f"source.{fc} = {a}.{tc}" for fc, tc in zip(r["from_columns"], r["to_columns"]))
        joins.append({"name": a, "source": by_name[r["to"]]["source"], "on": on})
    if joins:
        body["joins"] = joins

    dims = []
    for d in m["datasets"]:
        if d is not fact and d["name"] not in aliases:
            continue
        for f in d.get("fields", []):
            if "dimension" not in f:
                continue
            item = {"name": f["name"],
                    "expr": _qualify(f["expression"]["sql"], cols(d), aliases[d["name"]]),
                    "display_name": f.get("label") or _label(f["name"])}
            if f.get("description"):
                item["comment"] = f["description"]
            if _synonyms(f):
                item["synonyms"] = _synonyms(f)
            dims.append(item)
    body["dimensions"] = dims

    meas = []
    ds_map = {k: v for k, v in aliases.items()}
    for mt in fact.get("metrics", []) + m.get("metrics", []):
        expr = " ".join(mt["expression"]["sql"].split())
        expr = _qualify(expr, cols(fact), "source", ds_map)
        item = {"name": mt["name"], "expr": expr, "display_name": _label(mt["name"])}
        if mt.get("description"):
            item["comment"] = mt["description"]
        if _synonyms(mt):
            item["synonyms"] = _synonyms(mt)
        if _format(fmt_of.get(mt["name"])):
            item["format"] = _format(fmt_of.get(mt["name"]))
        meas.append(item)
    for d in m["datasets"]:
        if d is not fact and d.get("metrics"):
            raise OssieError(f"metrics on dimension dataset {d['name']} are not supported; move them to the model level")
    body["measures"] = meas

    genie = {
        "model": m["name"],
        "instructions": " ".join(str((m.get("ai_context") or {}).get("instructions", "")).split()),
        "measures": {x["name"]: {"comment": x.get("comment", ""), "synonyms": x.get("synonyms", [])} for x in meas},
        "dimensions": {x["name"]: {"comment": x.get("comment", ""), "synonyms": x.get("synonyms", [])} for x in dims},
    }
    return ext.get("metric_view_name", f"mv_{m['name']}"), body, genie


def dump_yaml(body: dict) -> str:
    class _D(yaml.SafeDumper):
        pass

    def _str(dumper, s):  # quote anything YAML could misread (on/yes/colons/backticks)
        style = '"' if (s.lower() in {"on", "off", "yes", "no", "true", "false"} or ":" in s
                        or s[:1] in "`'*&!%@{[" or "#" in s) else None
        return dumper.represent_scalar("tag:yaml.org,2002:str", s, style=style)
    _D.add_representer(str, _str)
    return yaml.dump(body, Dumper=_D, sort_keys=False, width=200, allow_unicode=True)


def compile_model(path, catalog, schema):
    m = load_model(path, catalog, schema)
    mv_name, body, genie = to_metric_view(m)
    y = dump_yaml(body)
    fq = f"{catalog}.{schema}.{mv_name}"
    ddl = f"CREATE OR REPLACE VIEW {fq}\nWITH METRICS\nLANGUAGE YAML\nAS $$\n{y}$$"
    genie["metric_view"] = fq
    return fq, y, ddl, genie


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--catalog", default="workspace")
    ap.add_argument("--schema", default="restaurant_ai_demo")
    ap.add_argument("--out", default="build")
    a = ap.parse_args(argv)
    fq, y, ddl, genie = compile_model(a.model, a.catalog, a.schema)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    short = fq.split(".")[-1]
    (out / f"{short}.metric_view.yaml").write_text(y)
    (out / f"{short}.sql").write_text(ddl + "\n")
    (out / "genie_context.json").write_text(json.dumps(genie, indent=2))
    print(f"compiled {a.model} -> {fq}: {len(yaml.safe_load(y)['dimensions'])} dimensions, "
          f"{len(yaml.safe_load(y)['measures'])} measures")


if __name__ == "__main__":
    sys.exit(main())
