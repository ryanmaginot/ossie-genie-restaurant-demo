"""Monday brief: an email-safe HTML summary of the AI rollout, scoped to the reader.

Every number arrives already computed by SQL on the certified metric view and gold tables (notebook 06); this module
only formats and lays them out. Table-based layout with inline styles, so it renders in Gmail and Outlook.
"""
import html

# Look and feel: a red, white and black palette for the demo, not official brand assets.
INK, RED, PAPER, MUTED, LINE, ZEBRA, GREEN = "#202124", "#E4002B", "#FFFFFF", "#6B6B6B", "#E6E6E6", "#F7F7F7", "#1B7F3B"
FONT = "Arial,Helvetica,sans-serif"

IMPACT_ROWS = [  # (metric_name, label, lower_is_better, shown as points rather than % change)
    ("sales_per_restaurant_day", "Sales per restaurant-day", False, False),
    ("avg_dt_service_seconds", "Drive-thru time", True, False),
    ("chicken_waste_pct", "Chicken waste", True, False),
    ("cook_forecast_accuracy", "Cook forecast accuracy", False, True),
]


def pct(x, digits=1, signed=False):
    if x is None or x != x:
        return "n/a"
    return f"{x * 100:+.{digits}f}%" if signed else f"{x * 100:.{digits}f}%"


def usd(x):
    if x is None or x != x:
        return "$0"
    return f"${x / 1e6:.2f}M" if abs(x) >= 1e6 else f"${x / 1e3:,.0f}K" if abs(x) >= 1e4 else f"${x:,.0f}"


def esc(x):
    return html.escape(str(x))


def section(title, inner):
    return (f"<tr><td style='padding:28px 32px 0 32px'>"
            f"<div style='font:bold 13px {FONT};color:{RED};text-transform:uppercase;letter-spacing:1.5px;"
            f"margin-bottom:12px'>{esc(title)}</div>{inner}</td></tr>")


def stat(value, label):
    return (f"<td width='25%' align='center' style='padding:16px 6px;background:{ZEBRA};border-top:3px solid {RED}'>"
            f"<div style='font:bold 26px {FONT};color:{INK}'>{esc(value)}</div>"
            f"<div style='font:12px {FONT};color:{MUTED};margin-top:4px'>{esc(label)}</div></td>")


def stats_row(tiles):
    gap = "<td width='8' style='font-size:0'>&nbsp;</td>"
    return (f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0'><tr>"
            f"{gap.join(stat(v, l) for v, l in tiles)}</tr></table>")


def table(header, rows, good_cells=()):
    """rows: lists of display strings; good_cells: set of (row, col) to color green."""
    head = "".join(f"<th align='{'left' if j == 0 else 'right'}' style='font:bold 11px {FONT};color:{MUTED};"
                   f"text-transform:uppercase;letter-spacing:.5px;padding:8px 10px;border-bottom:2px solid {INK}'>"
                   f"{esc(h)}</th>" for j, h in enumerate(header))
    body = ""
    for i, row in enumerate(rows):
        cells = ""
        for j, v in enumerate(row):
            color = GREEN if (i, j) in good_cells else INK
            cells += (f"<td align='{'left' if j == 0 else 'right'}' style='font:{'bold' if j == 0 else 'normal'} 14px "
                      f"{FONT};color:{color};padding:9px 10px;border-bottom:1px solid {LINE}'>{esc(v)}</td>")
        body += f"<tr style='background:{ZEBRA if i % 2 else PAPER}'>{cells}</tr>"
    return (f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0' "
            f"style='border-collapse:collapse'><tr>{head}</tr>{body}</table>")


def card(name, finding, action):
    return (f"<tr><td style='padding:14px 16px;border-left:4px solid {RED};background:{ZEBRA}'>"
            f"<div style='font:bold 15px {FONT};color:{INK}'>{esc(name)}</div>"
            f"<div style='font:14px {FONT};color:#333333;margin-top:4px'>{esc(finding)}</div>"
            f"<div style='font:bold 14px {FONT};color:{INK};margin-top:8px'>"
            f"<span style='color:{RED}'>&#8594;</span> {esc(action)}</div></td></tr>"
            f"<tr><td style='height:10px;line-height:10px;font-size:0'>&nbsp;</td></tr>")


def button(url, label):
    # Table-based "bulletproof" button so it renders in Gmail and Outlook
    return (f"<table role='presentation' cellpadding='0' cellspacing='0' align='center'><tr>"
            f"<td bgcolor='{RED}' style='border-radius:4px'>"
            f"<a href='{esc(url)}' target='_blank' style='display:inline-block;padding:14px 32px;"
            f"font:bold 15px {FONT};color:{PAPER};text-decoration:none;letter-spacing:.5px'>"
            f"{esc(label)} &#8594;</a></td></tr></table>")


def impact_table(impact):
    """impact: {(wave, metric_name): (did_effect, did_effect_pct_of_baseline)}"""
    waves = sorted({w for w, _ in impact})
    rows, good = [], set()
    for i, (m, label, lower_better, points) in enumerate(IMPACT_ROWS):
        row = [label]
        for j, w in enumerate(waves, start=1):
            eff, rel = impact.get((w, m), (None, None))
            if eff is None:
                row.append("n/a")
                continue
            row.append(f"{eff * 100:+.1f} pts" if points else pct(rel, signed=True))
            if (eff < 0) == lower_better and eff != 0:
                good.add((i, j))
        rows.append(row)
    return table(["Metric"] + waves, rows, good)


def subject(scope, week_label):
    who = "All restaurants" if scope == "ALL" else scope
    return f"Monday brief: AI rollout, {who}, week ending {week_label}"


def render(scope, week_label, kpis, impact, groups, restaurants, genie_url, dashboard_url):
    """scope: 'ALL' or a franchise group. kpis: dict. impact: see impact_table. groups: dicts with franchise_group,
    restaurants, adoption_pct, waste_opportunity_usd, low_adoption_restaurants, recommended_action.
    restaurants: dicts with restaurant_name, franchise_group, ai_adoption_rate, est_annual_waste_opportunity_usd."""
    corporate = scope == "ALL"
    who = "All restaurants" if corporate else scope

    header = (f"<tr><td style='background:{RED};padding:26px 32px'>"
              f"<div style='font:bold 12px {FONT};color:{PAPER};letter-spacing:2px;text-transform:uppercase;"
              f"opacity:.9'>Monday brief &middot; {esc(who)}</div>"
              f"<div style='font:bold 26px {FONT};color:{PAPER};margin-top:6px'>Is the AI rollout working?</div>"
              f"<div style='font:14px {FONT};color:{PAPER};margin-top:6px'>Week ending {esc(week_label)} "
              f"&middot; last 28 days</div></td></tr>"
              f"<tr><td style='background:{INK};height:6px;line-height:6px;font-size:0'>&nbsp;</td></tr>")

    tiles = stats_row([
        (pct(kpis["comp_sales_growth_28d"], signed=True), "Same-store sales vs LY"),
        (pct(kpis["ai_adoption_rate_28d"], digits=0), "AI adoption (AI-live)"),
        (f"{int(kpis['low_adoption_restaurants'])}", "Restaurants below 45% adoption"),
        (usd(kpis["low_adoption_waste_opportunity_usd"]), "Waste savings left on the table / yr"),
    ])

    impact_html = (impact_table(impact) +
                   f"<div style='font:12px {FONT};color:{MUTED};margin-top:8px'>Change versus not-yet-live control "
                   f"restaurants over the same weeks (difference-in-differences), all AI-live restaurants. "
                   f"Green is better.</div>")

    moves_title = "This week's moves" if corporate else "Your move this week"
    cards = "".join(card(
        g["franchise_group"],
        f"{g['adoption_pct']:.1f}% AI adoption across {int(g['restaurants'])} AI-live restaurants; "
        f"{int(g['low_adoption_restaurants'])} of them below 45%.",
        g["recommended_action"]) for g in groups)
    moves = f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0'>{cards}</table>"

    cols = ["Restaurant"] + (["Franchise group"] if corporate else []) + ["AI adoption", "Waste savings / yr"]
    rrows = [[r["restaurant_name"]] + ([r["franchise_group"]] if corporate else [])
             + [pct(r["ai_adoption_rate"], digits=0), usd(r["est_annual_waste_opportunity_usd"])] for r in restaurants]
    where = table(cols, rrows)

    cta = (f"<tr><td align='center' style='padding:32px 32px 8px 32px'>"
           f"<div style='font:15px {FONT};color:{INK};margin-bottom:14px'>Have a follow-up? Genie answers from the "
           f"same certified definitions, scoped to your restaurants.</div>{button(genie_url, 'Ask Genie')}"
           f"<div style='font:13px {FONT};margin-top:14px'><a href='{esc(dashboard_url)}' target='_blank' "
           f"style='color:{RED}'>Open the executive dashboard</a></div></td></tr>")

    footer = (f"<tr><td style='padding:24px 32px;border-top:1px solid {LINE}'>"
              f"<div style='font:11px {FONT};color:{MUTED};line-height:1.5'>Concept demo on synthetic data. Not "
              f"affiliated with or endorsed by any restaurant brand. Every number comes from the certified metric "
              f"view and gold tables; nothing in this email was written by a model. "
              f"You see {esc(who.lower() if corporate else who)} because of your access in Unity Catalog.</div></td></tr>")

    body = (header + section("Last 28 days", tiles) + section("What AI is worth, by rollout wave", impact_html)
            + section(moves_title, moves) + section("Where to act first", where) + cta + footer)
    return (f"<!DOCTYPE html><html><body style='margin:0;padding:0;background:#EDEDED'>"
            f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0' style='background:#EDEDED'>"
            f"<tr><td align='center' style='padding:24px 12px'>"
            f"<table role='presentation' width='640' cellpadding='0' cellspacing='0' "
            f"style='max-width:640px;width:100%;background:{PAPER}'>{body}</table>"
            f"</td></tr></table></body></html>")
