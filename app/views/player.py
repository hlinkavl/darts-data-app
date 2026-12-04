"""Player Profile: photo, Order of Merit and PI, the PI breakdown (with how to read it), PI over
time, the last matches, profile, titles."""

import json
import re
from datetime import date
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import data
import ui

COUNTRY = {"ENG": "England", "SCO": "Scotland", "WAL": "Wales", "NIR": "Northern Ireland", "IRL": "Ireland",
           "NED": "Netherlands", "BEL": "Belgium", "GER": "Germany", "AUT": "Austria", "POL": "Poland", "CZE": "Czech Republic",
           "ESP": "Spain", "POR": "Portugal", "LTU": "Lithuania", "LAT": "Latvia", "SWE": "Sweden", "DEN": "Denmark",
           "NOR": "Norway", "FIN": "Finland", "SUI": "Switzerland", "ITA": "Italy", "FRA": "France", "HUN": "Hungary",
           "AUS": "Australia", "NZL": "New Zealand", "CAN": "Canada", "USA": "United States", "JPN": "Japan", "PHI": "Philippines",
           "RSA": "South Africa", "CRO": "Croatia", "GIB": "Gibraltar", "SVK": "Slovakia", "SLO": "Slovenia", "EST": "Estonia"}

# How each PI input is shown in the breakdown: label, value format, one-line explanation.
INPUTS = {
    "avg_major": ("3-Dart Average on majors (L20)", lambda v: f"{v:.2f}", "Points per 3 darts in the last 20 major matches"),
    "form_major": ("Form on majors (L6 vs L20)", lambda v: f"{v:+.2f}",
                   "Average of the last 6 major matches minus the last 20"),
    "form_major_l3": ("Recent form on majors (L3 vs L20)", lambda v: f"{v:+.2f}",
                      "Average of the last 3 major matches minus the last 20: how the player throws right now"),
    "major_elo": ("Big-Stage Elo", lambda v: f"{v:.0f}", "Elo rating from matches on majors only"),
    "avg_l30": ("3-Dart Average (L30)", lambda v: f"{v:.2f}", "Points per 3 darts over the last 30 matches"),
    "form": ("Form (L10 vs L30)", lambda v: f"{v:+.2f}",
             "Average of the last 10 matches minus the last 30; below zero = currently under the usual level"),
    "elo": ("Opponent-Weighted Elo", lambda v: f"{v:.0f}", "Rating from results: wins over strong players count more"),
    "oom_rank": ("PDC Order of Merit", lambda v: ui.oom_rank(v), "The official ranking: two years of prize money"),
    "major_runs_12m": ("Major Run Points (12 months)", lambda v: f"{v:.0f}",
                       "Majors of the last 12 months: quarter-final 1, semi-final 2, final 3, title 4"),
    "oom_momentum": ("Order of Merit momentum (12 months)", lambda v: f"{v:+.2f}",
                     "ln(rank a year ago) − ln(rank now): +0.69 = the rank number halved in a year, 0 = no change"),
}
TOTAL_COLOR = "#8cb8ee"  # soft blue for the Effective Average total
RING = ui.SERIES[0] + "99"  # the photo ring in the header
AVERAGE_INPUTS = ["avg_major", "avg_l30"]  # the model's 3-dart-average input anchors the Effective Average


def _ref_average(row: pd.Series):
    """The average top-32 player's 3-dart average in the model's average input."""
    return next((row.get(f"ref_{p}") for p in AVERAGE_INPUTS if pd.notna(row.get(f"ref_{p}"))), None)
LABEL = f"color:{ui.TEXT_2};font-size:0.78em;text-transform:uppercase;letter-spacing:.04em"


def _history_chart(hist: pd.DataFrame) -> go.Figure:
    hist = hist.sort_values("as_of_date")
    fig = go.Figure(go.Scatter(
        x=pd.to_datetime(hist["as_of_date"]), y=hist["pi"], mode="lines+markers",
        line=dict(color=ui.SERIES[0], width=2), marker=dict(size=8, color=ui.SERIES[0], line=dict(color=ui.SURFACE, width=2)),
        hovertemplate="%{x|%b %Y}: PI %{y:.2f}<extra></extra>"))
    fig.add_hline(y=5, line_dash="dot", line_color=ui.TEXT_2, annotation_text="average top-32 player",
                  annotation_font_color=ui.TEXT_2, annotation_position="bottom right")
    return ui.layout(fig, height=300, yaxis=dict(title="PI", range=[0, 10]), hovermode="x")


def _header(name: str, row: pd.Series, info: pd.Series) -> None:
    """One card: round photo | '#<Order of Merit> Name' with nickname, country and age | PI | Effective Average."""
    nickname = info.get("nickname")
    sub = [f"“{escape(nickname)}”" if isinstance(nickname, str) and nickname else None,
           COUNTRY.get(info.get("country"), info.get("country")) if isinstance(info.get("country"), str) else None]
    dob = pd.to_datetime(info.get("date_of_birth"), errors="coerce")
    if pd.notna(dob):
        sub.append(f"{int((pd.Timestamp(date.today()) - dob).days // 365.25)} years")
    oom = info.get("prize_money_rank")
    oom_txt = f"#{int(oom)}" if pd.notna(oom) else ui.oom_rank(row.get("oom_rank"))
    image = info.get("image_file")

    base = _ref_average(row)

    def metric(label: str, value: str, note: str, extra: str = "") -> str:
        return (f"<div class='ph-metric' style='flex:0 0 auto;min-width:160px;text-align:center;padding:0 22px;"
                f"border-left:1px solid {ui.GRID}'>"
                f"<div style='{LABEL}'>{label}</div>"
                f"<div class='val' style='font-size:2.6em;font-weight:700;color:{ui.TEXT};line-height:1.15'>{value}</div>"
                f"{extra}<div style='color:{ui.TEXT_2};font-size:0.8em;margin-top:5px'>{note}</div></div>")

    # PI on its 0-10 scale: a thin bar with a tick at 5.0 (the average top-32 player)
    pi_scale = (f"<div style='position:relative;height:6px;max-width:140px;margin:6px auto 0;border-radius:3px;"
                f"background:{ui.GRID}'><div style='width:{10 * min(max(row['pi'], 0), 10):.1f}%;height:100%;"
                f"border-radius:3px;background:{ui.SERIES[0]}'></div><div style='position:absolute;left:50%;top:-3px;"
                f"width:2px;height:12px;border-radius:1px;background:{ui.TEXT_2}'></div></div>")
    # Effective Average against the top-32 average as a small coloured pill
    # from the rounded numbers, so it matches the waterfall total
    delta = (round(round(row["effective_average"], 1) - round(base, 1), 1)
             if base is not None and pd.notna(base) else None)
    pill = ("" if delta is None else
            f"<div style='margin-top:6px'><span style='display:inline-block;border-radius:999px;padding:1px 9px;"
            f"font-size:0.8em;font-weight:700;color:{ui.WIN if delta >= 0 else ui.LOSS};"
            f"background:{ui.WIN if delta >= 0 else ui.LOSS}22'>{delta:+.1f} vs top-32</span></div>")

    def chip(label: str, value: str) -> str:
        """A ranking as a labelled chip, so the two rankings never read as one number."""
        return (f"<span style='display:inline-flex;align-items:baseline;gap:6px;border:1px solid {ui.GRID};"
                f"border-radius:999px;padding:3px 12px;background:#262624'>"
                f"<span style='color:{ui.TEXT_2};font-size:0.78em'>{label}</span>"
                f"<b style='color:{ui.TEXT};font-size:1.05em'>{value}</b></span>")

    # One HTML card (flexbox), so the photo, the name and both numbers share one vertical centre line. On a phone
    # (ui.CSS) the photo sits next to the name and the two numbers share a row below.
    st.markdown(
        f"<div class='ph-card' style='display:flex;align-items:center;flex-wrap:wrap;gap:16px 0;border:1px solid {ui.GRID};"
        f"border-radius:14px;padding:20px 8px 20px 22px;margin:4px 0 18px;"
        f"background:linear-gradient(120deg,{ui.SERIES[0]}1f 0%,{ui.SERIES[0]}08 45%,transparent 75%)'>"
        f"<div class='ph-photo' style='flex:0 0 auto;display:flex;align-items:center;padding-right:18px'>"
        f"{ui.avatar(image, 120, name=name, ring=RING)}</div>"
        f"<div class='ph-name' style='flex:1 1 260px;min-width:220px;padding-right:18px'>"
        f"<div class='big' style='font-size:2.1em;font-weight:700;line-height:1.2;color:{ui.TEXT}'>{escape(name)}</div>"
        f"<div style='color:{ui.TEXT_2};margin-top:4px'>{' · '.join(s for s in sub if s)}</div>"
        f"<div style='display:flex;flex-wrap:wrap;gap:8px;margin-top:10px'>"
        + chip("PDC Order of Merit", oom_txt) + chip("PI ranking", f"#{int(row['rank'])}") + "</div></div>"
        f"<div class='ph-metrics' style='display:flex;flex:0 0 auto'>"
        + metric("Performance Index", ui.num(row["pi"], 2), "5.0 = average top-32 player", pi_scale)
        + metric("Effective Average", ui.num(row["effective_average"]),
                 f"top-32 average {ui.num(base)}" if base is not None and pd.notna(base) else "", pill)
        + "</div></div>", unsafe_allow_html=True)


def _breakdown(row: pd.Series) -> None:
    """A waterfall from an average top-32 player to the player's Effective Average: each PI input adds or takes away
    3-dart-average points (the player's value vs the top-32 average under its name). How gaps are converted is on the
    Methodology page."""
    coef = data.versioned("pi_coefficients").set_index("predictor")
    average = next((p for p in AVERAGE_INPUTS if p in coef.index), None)
    per_point = coef["beta_per_unit"].get(average) if average else None
    rows = []
    for p in [p for p in INPUTS if p in coef.index]:
        label, fmt, _ = INPUTS[p]
        fmt = (lambda v: f"{v:.1f}") if p in AVERAGE_INPUTS else fmt  # as the top-32 average (one decimal)
        value, ref, contrib = row.get(p), row.get(f"ref_{p}"), row.get(f"contrib_{p}")
        if value is None or pd.isna(value) or not per_point or pd.isna(contrib):
            continue
        ref_txt = (ui.oom_rank(ref) if p == "oom_rank" else fmt(ref)) if ref is not None and pd.notna(ref) else "–"
        rows.append((p, fmt(value), ref_txt, contrib / per_point, False))
    base = _ref_average(row)
    if rows and base is not None and pd.notna(base):
        # Shown to one decimal, the gaps must add up to the total as displayed: round the total from the displayed
        # numbers and give the rounding remainder to the largest gap.
        total = round(round(row["effective_average"], 1) - round(base, 1), 1)
        gaps = [round(r[3], 1) for r in rows]
        big = max(range(len(gaps)), key=lambda i: abs(gaps[i]))
        gaps[big] = round(gaps[big] + total - sum(gaps), 1)
        rows = [r[:3] + (g, r[4]) for r, g in zip(rows, gaps)]
        rows.append(("Effective Average", ui.num(row["effective_average"]), ui.num(base), total, True))

    st.subheader("PI breakdown")
    if rows and base is not None and pd.notna(base):
        st.markdown(_waterfall(rows, round(base, 1), str(row.get("player_name") or "the player")), unsafe_allow_html=True)
    if base is not None and pd.notna(base):
        with st.container(key="howto"):  # as wide as the table (ui.CSS)
            with st.expander("How to read the breakdown", expanded=False):
                st.markdown(_how_to_read(row, coef, base), unsafe_allow_html=True)


# Short names for the waterfall rows (the long names wrap on a phone): name, and what it counts in small text.
WATERFALL_LABELS = {"avg_major": ("3-dart average", "last 20 major matches"),
                    "oom_rank": ("Order of Merit", "PDC ranking"),
                    "major_runs_12m": ("Major Run Points", "last 12 months")}

WATERFALL_CSS = f"""<style>
.wf {{max-width:760px;padding-bottom:18px}}
.wf-cap {{color:{ui.TEXT_2};font-size:0.86em;margin:-4px 0 12px}}
.wf-row {{display:grid;grid-template-columns:minmax(0,1.3fr) 5.5em minmax(0,2fr);gap:14px;align-items:center;
         padding:9px 0}}
.wf-row .lab {{color:{ui.TEXT};font-weight:600;line-height:1.25;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.wf-row .lab small {{display:block;color:{ui.TEXT_2};font-weight:400;font-size:0.78em;margin-top:2px;
                    white-space:normal}}
.wf-row .val {{text-align:right;line-height:1.2;font-variant-numeric:tabular-nums}}
.wf-row .val b {{display:block;color:{ui.TEXT};font-size:1.25em}}
.wf-row .val small {{color:{ui.TEXT_2};font-size:0.74em;white-space:nowrap}}
.wf-track {{position:relative;height:20px}}
.wf-bar {{position:absolute;top:3px;height:14px;border-radius:3px}}
.wf-gap {{position:absolute;top:0;line-height:20px;font-size:0.86em;font-weight:700;color:{ui.TEXT};white-space:nowrap;
         font-variant-numeric:tabular-nums}}
.wf-ref {{position:absolute;top:-12px;bottom:-12px;border-left:1px dashed {ui.TEXT_2}66}}
.wf-total {{border-top:1px solid {ui.GRID};margin-top:4px;padding-top:13px}}
@media (max-width: 640px) {{ .wf-row {{grid-template-columns:minmax(0,1.2fr) 4.6em minmax(0,1.2fr);gap:9px}}
  .wf-row .lab {{font-size:0.92em}} }}
</style>"""


def _waterfall(rows: list, base: float, name: str) -> str:
    """Start at the top-32 average, one step per input (green adds, red takes away, the gap written next to the
    step) and the Effective Average as the last bar. Each row shows the player's value in bold with the top-32
    average under it. The axis is cut a little below the smallest value, so the steps stay visible; the base and the
    total fade in at the left edge to show the cut. A dashed line marks the top-32 average through all rows."""
    steps, level = [], base
    for key, value, ref_txt, gap, total in rows:
        if not total:
            steps.append((key, value, ref_txt, gap, level, level + gap))
            level = round(level + gap, 1)
    points = [base, level] + [s[5] for s in steps]
    span = max(max(points) - min(points), 4.0)
    lo, hi = min(points) - 0.45 * span, max(points) + 0.3 * span  # room for the gap labels on both sides

    def x(v: float) -> float:
        return 100 * (v - lo) / (hi - lo)
    ref = f"<div class='wf-ref' style='left:{x(base):.2f}%'></div>"

    def from_edge(v: float, colour: str) -> str:
        return (f"<div class='wf-bar' style='left:0;width:{x(v):.2f}%;"
                f"background:linear-gradient(90deg,{colour}00,{colour} 28px)'></div>")

    def row(lab: str, sub: str, val: str, ref_val: str, bar: str, cls: str = "") -> str:
        under = f"<small>{ref_val}</small>" if ref_val else ""
        return (f"<div class='wf-row {cls}'><div class='lab'>{lab}<small>{sub}</small></div>"
                f"<div class='val'>{val}{under}</div><div class='wf-track'>{bar}{ref}</div></div>")
    html = row("Top-32 average", "where every player starts", f"<b>{ui.num(base)}</b>", "", from_edge(base, "#6b6a64"))
    for key, value, ref_txt, gap, start, end in steps:
        lab, sub = WATERFALL_LABELS.get(key, (INPUTS[key][0], ""))
        left, width = x(min(start, end)), max(abs(x(end) - x(start)), 0.6)
        colour = ui.WIN if gap >= 0 else ui.LOSS
        side = (f"left:calc({x(end):.2f}% + 6px)" if gap >= 0 else f"right:calc({100 - x(end):.2f}% + 6px)")
        bar = (f"<div class='wf-bar' style='left:{left:.2f}%;width:{width:.2f}%;background:{colour};opacity:0.85'></div>"
               f"<div class='wf-gap' style='{side}'>{gap:+.1f}</div>")
        html += row(escape(lab), escape(sub), f"<b>{escape(value)}</b>", f"top-32: {escape(ref_txt)}", bar)
    total = rows[-1]
    html += row("Effective Average", f"top-32 average {total[3]:+.1f}",
                f"<b style='color:{TOTAL_COLOR}'>{total[1]}</b>", "", from_edge(level, TOTAL_COLOR), "wf-total")
    cap = (f"<div class='wf-cap'>How {escape(name)} gets from an average top-32 player to the Effective Average, "
           "in 3-dart-average points.</div>")
    return WATERFALL_CSS + f"<div class='wf'>{cap}{html}</div>"


HOW_CSS = f"""<style>
.hr-steps {{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:2px 0 14px}}
.hr-step {{border:1px solid {ui.GRID};border-radius:10px;padding:11px 13px;background:#20201f}}
.hr-step .n {{display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;border-radius:50%;
             background:{ui.SERIES[0]}33;color:#8fbaf0;font-weight:700;font-size:0.8em;margin-right:8px}}
.hr-step b {{color:{ui.TEXT}}}
.hr-step div {{color:{ui.TEXT_2};font-size:0.86em;line-height:1.5;margin-top:6px}}
.hr-head {{color:{ui.TEXT_2};font-size:0.74em;font-weight:700;letter-spacing:.07em;text-transform:uppercase;
          margin:4px 0 4px}}
.hr-in {{display:grid;grid-template-columns:minmax(150px,1fr) 2fr;gap:12px;padding:8px 0;border-top:1px solid {ui.GRID};
        font-size:0.88em;line-height:1.45}}
.hr-in b {{color:{ui.TEXT}}}
.hr-in span {{color:{ui.TEXT_2}}}
.hr-note {{margin-top:10px;border-radius:8px;padding:9px 12px;font-size:0.84em;line-height:1.5;color:{ui.TEXT_2};
          background:#262624}}
.hr-note.event {{background:{ui.SERIES[2]}1f}}
@media (max-width: 640px) {{ .hr-steps {{grid-template-columns:1fr}} .hr-in {{grid-template-columns:1fr;gap:2px}} }}
</style>"""


def _how_to_read(row: pd.Series, coef: pd.DataFrame, base: float) -> str:
    """The breakdown explained: three steps (start, rows, result), the inputs with a line each, then short notes."""
    eff, pi = ui.num(row["effective_average"]), ui.num(row["pi"], 2)
    steps = [("Start", f"An average top-32 player: <b>{ui.num(base)}</b>."),
             ("Each step", "The gap in that input, in average points (green adds, red takes away)."),
             ("Result", f"{ui.num(base)} + the rows = Effective Average <b>{eff}</b> → PI <b>{pi}</b>.")]
    html = HOW_CSS + "<div class='hr-steps'>" + "".join(
        f"<div class='hr-step'><span class='n'>{i}</span><b>{t}</b><div>{d}</div></div>"
        for i, (t, d) in enumerate(steps, 1)) + "</div>"
    used = [p for p in coef.index if p in INPUTS]
    html += "<div class='hr-head'>The inputs of the PI</div>" + "".join(
        f"<div class='hr-in'><b>{INPUTS[p][0]}</b><span>{INPUTS[p][2]}</span></div>" for p in used)
    if "event_form" in coef.index:
        html += ("<div class='hr-note event'>At a running tournament the model also adds the <b>form at this "
                 "event</b> to the chances. It is not part of the PI.</div>")
    log = data.versioned("pi_selection_log")
    tested = [p for p in dict.fromkeys(log["predictor"]) if p not in coef.index] if len(log) else []
    if tested:
        html += ("<div class='hr-note'>Tested, left out (see Methodology): "
                 + ", ".join(escape(ui.predictor_name(p)) for p in tested) + ".</div>")
    html += (f"<div class='hr-note'><b style='color:{ui.TEXT}'>PI</b> = 10 × the chance to beat an average top-32 "
             "player in a typical match (first to 6 legs).</div>")
    return f"<div style='padding-bottom:12px'>{html}</div>"  # the last note clear of the expander's bottom edge


def _last_matches(row: pd.Series, info_all: pd.DataFrame) -> None:
    st.subheader("Last 5 matches")
    recent = data.table("player_recent_matches")
    recent = recent[recent["player_key"] == row["player_key"]].sort_values("recency").head(5)
    if recent.empty:
        st.caption("No recent matches.")
        return
    photos = dict(zip(info_all["player_key"], info_all["image_file"])) if "image_file" in info_all.columns else {}
    cards = []
    for m in recent.itertuples():
        won = m.result == "W"
        score = str(m.score).replace("-", " – ") if isinstance(m.score, str) else ""
        me = (f"<div class='vs-side'>{ui.avatar(photos.get(m.player_key), 36, name=m.player_name)}"
              f"<div class='nm' style='color:{ui.WIN if won else ui.TEXT_2};font-weight:{700 if won else 400}'>"
              f"{escape(m.player_name)}</div></div>")
        opp = (f"<div class='vs-side'>{ui.avatar(photos.get(m.opponent_key), 36, name=m.opponent_name)}"
               f"<div class='nm' style='color:{ui.TEXT_2 if won else ui.WIN};font-weight:{400 if won else 700}'>"
               f"{escape(str(m.opponent_name))}</div></div>")
        stats = " · ".join(s for s in (f"average {ui.num(m.average, 2)}" if pd.notna(m.average) else "",
                                       f"checkout {ui.num(m.checkout_pct)} %" if pd.notna(m.checkout_pct) else "") if s)
        cards.append(
            f"<div style='border:2px solid {ui.WIN if won else ui.LOSS};border-radius:10px;padding:10px 14px;margin:8px 0'>"
            f"<div style='color:{ui.TEXT_2};font-size:0.8em;margin-bottom:6px'>{'✓ Won' if won else '✗ Lost'} · "
            f"{pd.Timestamp(m.match_date):%d %b %Y} · {escape(str(m.tournament_name))} · {escape(str(m.round))}</div>"
            f"<div style='display:flex;align-items:center;gap:8px'>{me}"
            f"<div class='vs-centre' style='font-size:1.3em;font-weight:700;color:{ui.TEXT}'>{score}</div>{opp}</div>"
            f"<div style='text-align:center;color:{ui.TEXT_2};font-size:0.8em;margin-top:6px'>{stats}</div></div>")
    joined = "".join(cards)
    st.markdown(f"<div style='max-width:760px'>{joined}</div>", unsafe_allow_html=True)


def _sentences(text: str, n: int) -> str:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z])", " ".join(text.split()))
    return " ".join(p for p in parts[:n] if p)


def _profile(info: pd.Series) -> None:
    """One paragraph: the Wikipedia intro plus the facts it does not mention."""
    st.subheader("Profile")
    intro = info.get("intro") if isinstance(info.get("intro"), str) else ""
    text = _sentences(intro, 4) if intro else ""
    extra = []
    nickname = info.get("nickname")
    if isinstance(nickname, str) and nickname and nickname not in text:
        extra.append(f"Nickname: “{nickname}”.")
    dob = pd.to_datetime(info.get("date_of_birth"), errors="coerce")
    if pd.notna(dob) and str(dob.year) not in text:
        extra.append(f"Born {dob:%d %B %Y}.")
    if not text and isinstance(info.get("country"), str):
        extra.append(f"Plays for {COUNTRY.get(info['country'], info['country'])}.")
    money = info.get("prize_money_2y")
    if pd.notna(money):
        extra.append(f"Prize money over the last two years: £{int(money):,}.")
    paragraph = " ".join([text] + extra).strip()
    st.markdown(paragraph or "No background yet.")
    sources = []
    title = info.get("enwiki_title")
    if isinstance(title, str) and intro:
        sources.append(f"Text: [Wikipedia – {title}](https://en.wikipedia.org/wiki/{title.replace(' ', '_')}) (CC BY-SA)")
    if isinstance(info.get("image_file"), str):
        sources.append(ui.photo_credit(info["image_file"]))
    st.caption(" · ".join(sources))


def _form_and_news(player_key: int) -> None:
    """AI summary of form and news (when there is one) and the latest PDC articles about the player."""
    summaries = data.table("player_narratives")
    summary = summaries[(summaries["player_key"] == player_key) & summaries["narrative"].notna()] if len(summaries) else summaries
    articles = data.table("player_news")
    if len(articles):
        articles = articles[(articles["player_key"] == player_key) & articles["relevant"].astype(bool)] \
            .sort_values("published", ascending=False).head(3)
    if summary.empty and articles.empty:
        return
    st.subheader("Form & news")
    if len(summary):
        s = summary.iloc[0]
        st.markdown(s["narrative"])
        st.caption(f"AI summary ({s['model']}, {pd.Timestamp(s['generated_at']):%d %b %Y}) written only from the numbers "
                   "on this page and PDC news; it can still contain mistakes.")
    for a in articles.itertuples():
        st.markdown(f"- [{a.title}]({a.link}) · {pd.Timestamp(a.published):%d %b %Y}")
    if len(articles):
        st.caption("Source: pdc.tv news")


# The two most prestigious majors come first, with a coloured frame; every major has its own icon.
MAJOR_STYLE = {"World Championship": ("🎄", "#d9b44a"),   # played over Christmas at Alexandra Palace
               "Premier League": ("⭐", "#b9b9b4")}
MAJOR_ICON = {"UK Open": "🇬🇧", "World Matchplay": "🏖️",          # summer by the sea in Blackpool
              "World Grand Prix": "🏁", "European Championship": "🇪🇺",
              "Grand Slam": "🐺",                                     # Wolverhampton
              "Players Championship Finals": "🏅", "World Series of Darts Finals": "🌐", "Masters": "🎖️"}
OTHER_MAJOR_ICON = "🎯"


def _titles(player_key: int, info: pd.Series) -> None:
    """Majors won over the whole career (Wikipedia infobox) merged with the major titles in our results (since
    2021, so the newest ones count even before Wikipedia is updated)."""
    st.subheader("🏆 Majors won")
    t = data.table("player_titles")
    t = t[t["player_key"] == player_key] if len(t) else t
    wins: dict[str, set[int]] = {}
    raw = info.get("major_wins") if len(info) else None
    if isinstance(raw, str) and raw.strip():
        for major, years in json.loads(raw).items():
            wins.setdefault(major, set()).update(years)
    for r in (t[t["is_major"]].itertuples() if len(t) else []):
        wins.setdefault(r.tournament_name, set()).add(pd.Timestamp(r.event_date).year)

    if wins:
        order = list(MAJOR_STYLE) + sorted((m for m in wins if m not in MAJOR_STYLE), key=lambda m: (-len(wins[m]), m))
        rows = ""
        for major in [m for m in order if m in wins]:
            years = sorted(wins[major])
            icon, accent = MAJOR_STYLE.get(major, (MAJOR_ICON.get(major, OTHER_MAJOR_ICON), ui.GRID))
            top = major in MAJOR_STYLE
            rows += (f"<div style='display:flex;align-items:center;gap:12px;padding:9px 12px;border:1px solid "
                     f"{accent if top else ui.GRID};border-radius:10px;background:{'#262624' if top else 'transparent'}'>"
                     f"<span style='font-size:{1.4 if top else 1.1}em'>{icon}</span>"
                     f"<span style='flex:1;min-width:0'><b style='color:{ui.TEXT}'>{escape(major)}</b>"
                     f"<span style='color:{ui.TEXT_2};font-size:0.85em'> · {', '.join(map(str, years))}</span></span>"
                     f"<b style='color:{accent if top else ui.TEXT};font-size:{1.3 if top else 1.05}em'>"
                     f"{len(years)}×</b></div>")
        total = sum(len(y) for y in wins.values())
        st.markdown(f"<div style='display:flex;flex-direction:column;gap:6px;max-width:640px'>{rows}</div>",
                    unsafe_allow_html=True)
        st.caption(f"{total} major title{'s' if total != 1 else ''} in the career. Source: Wikipedia and our results "
                   "data.")
    else:
        st.caption("No major title yet.")



def render() -> None:
    st.title("👤 Player Profile")
    pi = data.current_pi()
    if pi.empty:
        st.warning("No Performance Index yet.")
        return
    names = pi.sort_values("rank")["player_name"].tolist()
    wanted = st.session_state.pop("open_player", None)  # set by the leaderboard before switching here
    if wanted in names:
        st.session_state["player_shown"] = wanted
    if st.session_state.get("player_shown") not in names:
        st.session_state["player_shown"] = names[0]

    def _pick() -> None:
        # The search box stays empty: a pick becomes the shown player and the box is cleared again, so the next click
        # starts from an empty field (suggestions appear after the first letter, ui.CSS).
        if st.session_state.get("player"):
            st.session_state["player_shown"] = st.session_state["player"]
        st.session_state["player"] = None

    st.selectbox("Player", names, index=None, key="player", placeholder="Type a name…", on_change=_pick)
    name = st.session_state["player_shown"]
    row = pi[pi["player_name"] == name].iloc[0]
    info_all = data.players()
    info = info_all[info_all["player_key"] == row["player_key"]]
    info = info.iloc[0] if len(info) else pd.Series(dtype=object)

    _header(name, row, info)
    _breakdown(row)

    st.subheader("PI over time")
    hist = data.table("performance_index")
    st.plotly_chart(_history_chart(hist[hist["player_key"] == row["player_key"]]), width="stretch",
                    config={"displayModeBar": False})
    st.caption("Monthly snapshots, each computed only from matches before that date (with the current model's weights).")

    _last_matches(row, info_all)
    _form_and_news(int(row["player_key"]))
    _profile(info)
    _titles(int(row["player_key"]), info)
