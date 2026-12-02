"""Player Profile: photo, Order of Merit and PI, the PI breakdown, recent form, PI over time, the last matches,
profile, titles."""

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
    "avg_major": ("3-Dart Average on majors (L20)", lambda v: f"{v:.2f}", "Points per 3 darts over the last 20 matches on majors"),
    "form_major": ("Form on majors (L6 vs L20)", lambda v: f"{v:+.2f}",
                   "Average of the last 6 major matches minus the last 20"),
    "form_major_l3": ("Recent form on majors (L3 vs L20)", lambda v: f"{v:+.2f}",
                      "Average of the last 3 major matches minus the last 20: how the player throws right now"),
    "major_elo": ("Big-Stage Elo", lambda v: f"{v:.0f}", "Elo rating from matches on majors only"),
    "avg_l30": ("3-Dart Average (L30)", lambda v: f"{v:.2f}", "Points per 3 darts over the last 30 matches"),
    "form": ("Form (L10 vs L30)", lambda v: f"{v:+.2f}",
             "Average of the last 10 matches minus the last 30; below zero = currently under the usual level"),
    "elo": ("Opponent-Weighted Elo", lambda v: f"{v:.0f}", "Rating from results: wins over strong players count more"),
    "oom_rank": ("PDC Order of Merit", lambda v: ui.oom_rank(v), "Official ranking (2-year prize money)"),
    "major_runs_12m": ("Major Run Points (12 months)", lambda v: f"{v:.0f}",
                       "How far the player got at the majors of the last 12 months: quarter-final 1, semi-final 2, "
                       "final 3, title 4"),
    "oom_momentum": ("Order of Merit momentum (12 months)", lambda v: f"{v:+.2f}",
                     "ln(rank a year ago) − ln(rank now): +0.69 = the rank number halved in a year, 0 = no change"),
}
TOTAL_COLOR = "#8cb8ee"  # soft blue for the Effective Average total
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

    def metric(label: str, value: str, note: str) -> str:
        return (f"<div class='ph-metric' style='flex:0 0 auto;min-width:150px;text-align:center;padding:0 22px;"
                f"border-left:1px solid {ui.GRID}'>"
                f"<div style='{LABEL}'>{label}</div>"
                f"<div class='val' style='font-size:2.6em;font-weight:700;color:{ui.TEXT};line-height:1.15'>{value}</div>"
                f"<div style='color:{ui.TEXT_2};font-size:0.85em'>{note}</div></div>")

    def chip(label: str, value: str) -> str:
        """A ranking as a labelled chip, so the two rankings never read as one number."""
        return (f"<span style='display:inline-flex;align-items:baseline;gap:6px;border:1px solid {ui.GRID};"
                f"border-radius:999px;padding:3px 12px;background:#262624'>"
                f"<span style='color:{ui.TEXT_2};font-size:0.78em'>{label}</span>"
                f"<b style='color:{ui.TEXT};font-size:1.05em'>{value}</b></span>")

    # Form (last 3 major matches vs the last 20): the state's arrow in its colour, the number in text colour.
    # What it means is explained in the Recent form section below.
    form = row.get("form_major_l3")
    form_chip = ""
    if form is not None and pd.notna(form):
        arrow, _, colour = ui.form_state(form)
        form_chip = chip(ui.FORM_LABEL, f"<span style='color:{colour}'>{arrow}</span> {form:+.1f}")

    # One HTML card (flexbox), so the photo, the name and both numbers share one vertical centre line. On a phone
    # (ui.CSS) the photo sits next to the name and the two numbers share a row below.
    st.markdown(
        f"<div class='ph-card' style='display:flex;align-items:center;flex-wrap:wrap;gap:16px 0;border:1px solid {ui.GRID};"
        f"border-radius:14px;padding:18px 8px 18px 22px;margin:4px 0 18px'>"
        f"<div class='ph-photo' style='flex:0 0 auto;display:flex;align-items:center;padding-right:18px'>"
        f"{ui.avatar(image, 120, name=name, ring=ui.GRID)}</div>"
        f"<div class='ph-name' style='flex:1 1 260px;min-width:220px;padding-right:18px'>"
        f"<div class='big' style='font-size:2.1em;font-weight:700;line-height:1.2;color:{ui.TEXT}'>{escape(name)}</div>"
        f"<div style='color:{ui.TEXT_2};margin-top:4px'>{' · '.join(s for s in sub if s)}</div>"
        f"<div style='display:flex;flex-wrap:wrap;gap:8px;margin-top:10px'>"
        + chip("PDC Order of Merit", oom_txt) + chip("PI ranking", f"#{int(row['rank'])}") + form_chip + "</div></div>"
        f"<div class='ph-metrics' style='display:flex;flex:0 0 auto'>"
        + metric("Performance Index", ui.num(row["pi"], 2), "5.0 = average top-32 player")
        + metric("Effective Average", ui.num(row["effective_average"]),
                 f"vs {ui.num(base)} top-32 average" if base is not None and pd.notna(base) else "")
        + "</div></div>", unsafe_allow_html=True)


def _breakdown(row: pd.Series) -> None:
    """The player next to an average top-32 player in each PI input; the gap in 3-dart-average points. The last
    row adds them up: Effective Average vs the top-32 average. How gaps are converted is on the Methodology page."""
    coef = data.versioned("pi_coefficients").set_index("predictor")
    average = next((p for p in AVERAGE_INPUTS if p in coef.index), None)
    per_point = coef["beta_per_unit"].get(average) if average else None
    rows = []
    for p in [p for p in INPUTS if p in coef.index]:
        label, fmt, _ = INPUTS[p]
        value, ref, contrib = row.get(p), row.get(f"ref_{p}"), row.get(f"contrib_{p}")
        if value is None or pd.isna(value) or not per_point or pd.isna(contrib):
            continue
        ref_txt = (ui.oom_rank(ref) if p == "oom_rank" else fmt(ref)) if ref is not None and pd.notna(ref) else "–"
        rows.append((label, fmt(value), ref_txt, contrib / per_point, False))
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
    grid = "display:grid;grid-template-columns:2.2fr 1fr 1fr 1fr;gap:8px;align-items:center;padding:9px 4px"
    head = "".join(f"<div style='text-align:{a}'>{t}</div>" for t, a in
                   (("", "left"), ("Player", "right"), ("Top-32 average", "right"), ("Gap", "right")))
    html = f"<div style='{grid};color:{ui.TEXT_2};font-size:0.8em;border-bottom:1px solid {ui.GRID}'>{head}</div>"
    for label, value, ref_txt, pts, total in rows:
        # The total row is the result of all the rows above: set apart as a highlighted band.
        line = (f"background:#262624;border:1px solid {ui.GRID};border-radius:8px;margin-top:8px;padding:12px 4px"
                if total else f"border-bottom:1px solid {ui.GRID}")
        gap = f"{'▲' if pts >= 0 else '▼'} {pts:+.1f}"
        html += (f"<div style='{grid};{line}'>"
                 f"<div style='color:{ui.TEXT};font-weight:{700 if total else 400};"
                 f"padding-left:{8 if total else 0}px'>{'= ' if total else ''}{label}</div>"
                 f"<div style='text-align:right;color:{TOTAL_COLOR if total else ui.TEXT};font-weight:700;font-size:1.1em'>"
                 f"{value}</div>"
                 f"<div style='text-align:right;color:{ui.TEXT};font-weight:700'>{ref_txt}</div>"
                 f"<div style='text-align:right;color:{ui.WIN if pts >= 0 else ui.LOSS};font-weight:700'>{gap}</div></div>")
    st.markdown(f"<div style='max-width:760px;padding-bottom:20px'>{html}</div>", unsafe_allow_html=True)
    if base is not None and pd.notna(base):
        with st.container(key="howto"), st.expander("How to read the breakdown"):  # as wide as the table (ui.CSS)
            st.markdown(_how_to_read(row, coef, base), unsafe_allow_html=True)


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
    steps = [("Start", f"An average top-32 player throws <b>{ui.num(base)}</b>."),
             ("Each row", "What the player's difference in that input is worth, in 3-dart-average points: "
                          "▲ adds, ▼ takes away."),
             ("Result", f"{ui.num(base)} + all rows = Effective Average <b>{eff}</b>, which gives the PI <b>{pi}</b>.")]
    html = HOW_CSS + "<div class='hr-steps'>" + "".join(
        f"<div class='hr-step'><span class='n'>{i}</span><b>{t}</b><div>{d}</div></div>"
        for i, (t, d) in enumerate(steps, 1)) + "</div>"
    used = [p for p in coef.index if p in INPUTS]
    html += "<div class='hr-head'>The inputs of the PI</div>" + "".join(
        f"<div class='hr-in'><b>{INPUTS[p][0]}</b><span>{INPUTS[p][2]}</span></div>" for p in used)
    if "event_form" in coef.index:
        html += ("<div class='hr-note event'>At a running tournament the model also uses the <b>form at this "
                 "event</b> (the average in its matches so far against the usual level) for the chances of the next "
                 "matches. It is not part of the PI.</div>")
    log = data.versioned("pi_selection_log")
    tested = [p for p in dict.fromkeys(log["predictor"]) if p not in coef.index] if len(log) else []
    if tested:
        html += ("<div class='hr-note'>Tested but left out (reasons on the Methodology page): "
                 + ", ".join(escape(ui.predictor_name(p)) for p in tested) + ".</div>")
    html += (f"<div class='hr-note'><b style='color:{ui.TEXT}'>Performance Index:</b> "
             f"{escape(ui.PI_HELP.split(': ', 1)[1])}</div>")
    return html


def _form_card(row: pd.Series) -> str:
    """How the player throws right now against the usual level: a state (in form / on par / out of form), the two
    averages and what the number is. Context only: it is not part of the PI."""
    form, usual = row.get("form_major_l3"), row.get("avg_major")
    if form is None or pd.isna(form) or usual is None or pd.isna(usual):
        return ""
    arrow, word, colour = ui.form_state(form)

    def number(label: str, value: str, strong: bool = False) -> str:
        return (f"<div style='flex:1 1 0;min-width:0;text-align:center;padding:0 10px;border-left:1px solid {ui.GRID}'>"
                f"<div style='{LABEL}'>{label}</div>"
                f"<div style='font-size:1.6em;font-weight:700;color:{colour if strong else ui.TEXT};line-height:1.3'>"
                f"{value}</div></div>")
    return (f"<div style='border:1px solid {ui.GRID};border-left:4px solid {colour};border-radius:12px;"
            f"padding:14px 16px;margin:4px 0 6px;max-width:760px'>"
            f"<div style='display:flex;align-items:center;flex-wrap:wrap;gap:12px 0'>"
            f"<div style='flex:1 1 160px;min-width:150px'><div style='{LABEL}'>{ui.FORM_LABEL}</div>"
            f"<div style='font-size:1.35em;font-weight:700;color:{colour}'>{arrow} {word}</div></div>"
            f"<div class='fc-nums' style='display:flex;flex:2 1 300px'>"
            + number("L3 major matches", f"{usual + form:.1f}")
            + number("L20 major matches", f"{usual:.1f}")
            + number("Difference", f"{form:+.1f}", strong=True)
            + "</div></div>"
            f"<div style='color:{ui.TEXT_2};font-size:0.74em;line-height:1.45;margin-top:10px'>"
            f"Average in the last 3 major matches minus the last 20 · in form from {ui.FORM_BAND:+.0f}, out of form "
            f"from −{ui.FORM_BAND:.0f} · context only, not part of the PI (it added nothing to the predictions).</div>"
            "</div>")


def _recent_form(row: pd.Series) -> None:
    card = _form_card(row)
    if card:
        st.subheader("Recent form")
        st.markdown(card, unsafe_allow_html=True)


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
    st.markdown("".join(cards), unsafe_allow_html=True)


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
    _recent_form(row)

    st.subheader("PI over time")
    hist = data.table("performance_index")
    st.plotly_chart(_history_chart(hist[hist["player_key"] == row["player_key"]]), width="stretch",
                    config={"displayModeBar": False})
    st.caption("Monthly snapshots, each computed only from matches before that date (with the current model's weights).")

    _last_matches(row, info_all)
    _form_and_news(int(row["player_key"]))
    _profile(info)
    _titles(int(row["player_key"]), info)
