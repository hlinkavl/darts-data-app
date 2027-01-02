"""Methodology: how the numbers are made, shown with the live numbers of the active model. Short texts, mostly
charts; the full write-up is docs/METHODOLOGY.md."""

import math

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import data
import ui

DOCS = "https://github.com/hlinkavl/darts-data-app/blob/main/docs/METHODOLOGY.md"
CHART_HEIGHT = 340  # charts that share a row get the same height
BENCH_LABELS = {"walk-forward majors": "Majors, quarter by quarter", "walk-forward all": "All matches, quarter by quarter",
                "test majors": "2026 majors", "test": "2026 all matches"}
CONVERSION = {"avg_major": "1 average point = 1 point", "avg_l30": "1 average point = 1 point",
              "form_major": "1 point of form = {v:.2f} average points", "form": "1 point of form = {v:.2f} average points",
              "form_major_l3": "1 point of recent form = {v:.2f} average points",
              "major_runs_12m": "1 point = {v:.2f} average points",
              "event_form": "1 average point above the player's usual level = {v:.2f} average points",
              "elo": "100 Elo = {v:.2f} average points", "major_elo": "100 Elo = {v:.2f} average points",
              "oom_rank": "halving the rank number (#20 → #10) = {v:.2f} average points",
              "oom_momentum": "halving the rank number within a year = {v:.2f} average points"}


def _format_chart() -> go.Figure:
    """Why the format matters: PI 7.0 against PI 5.0 over longer and longer matches."""
    p = ui.head_to_head(7.0, 5.0)
    legs = list(range(1, 19))
    fig = go.Figure(go.Scatter(
        x=legs, y=[ui.match_probability(p, n, "legs") for n in legs], mode="lines+markers",
        line=dict(color=ui.SERIES[0], width=2), marker=dict(size=8, color=ui.SERIES[0], line=dict(color=ui.SURFACE, width=2)),
        hovertemplate="first to %{x} legs: %{y:.0%}<extra></extra>"))
    fig.add_annotation(x=6, y=ui.match_probability(p, 6, "legs"), text="typical match: 70 %", showarrow=True,
                       arrowcolor=ui.TEXT_2, ax=40, ay=40, font=dict(color=ui.TEXT_2, size=12))
    return ui.layout(fig, height=CHART_HEIGHT, xaxis=dict(title="match length (first to … legs)", dtick=3),
                     yaxis=dict(title="win chance", tickformat=".0%", range=[0.5, 0.9]))


def _benchmark_chart(bench: pd.DataFrame) -> go.Figure:
    """The gain over the Order of Merit with its 95 % interval: right of zero = the PI predicts better."""
    pi = bench[bench["model"] == "PI model"].copy()
    pi["label"] = pi["dataset"].map(BENCH_LABELS).fillna(pi["dataset"])
    pi = pi.iloc[::-1]
    colors = [ui.SERIES[0] if s else ui.TEXT_2 for s in pi["model_significantly_better"]]
    fig = go.Figure(go.Scatter(
        x=pi["log_loss_gain"], y=pi["label"], mode="markers",
        marker=dict(size=11, color=colors, line=dict(color=ui.SURFACE, width=2)),
        error_x=dict(type="data", symmetric=False, array=pi["gain_ci_high"] - pi["log_loss_gain"],
                     arrayminus=pi["log_loss_gain"] - pi["gain_ci_low"], color=ui.TEXT_2, thickness=1.5, width=6),
        customdata=pi[["n"]], hovertemplate="%{y}: gain %{x:+.3f} (%{customdata[0]} matches)<extra></extra>"))
    fig.add_vline(x=0, line_color=ui.TEXT_2, line_dash="dot")
    return ui.layout(fig, height=CHART_HEIGHT, xaxis=dict(title="← Order of Merit better · PI better →", zeroline=False))


def _backtest_chart(bt: pd.DataFrame) -> go.Figure:
    bt = bt.sort_values("favourite_won_pct")
    names = [f"{r.tournament_name} {r.edition}" for r in bt.itertuples()]
    fig = go.Figure(go.Bar(
        x=bt["favourite_won_pct"] / 100, y=names, orientation="h", marker=dict(color=ui.SERIES[0], line=dict(color=ui.SURFACE, width=2)),
        text=[f"{v:.0f} %" for v in bt["favourite_won_pct"]], textposition="outside", textfont=dict(color=ui.TEXT_2),
        cliponaxis=False, customdata=bt["matches"], hovertemplate="%{y}: %{x:.0%} of %{customdata} matches<extra></extra>"))
    fig.add_vline(x=0.5, line_color=ui.TEXT_2, line_dash="dot")
    fig = ui.layout(fig, height=CHART_HEIGHT, xaxis=dict(title="pre-match favourite won", tickformat=".0%", range=[0, 1]))
    return fig.update_layout(margin=dict(l=8, r=36, t=28, b=8))


PART_COLORS = (ui.SERIES[0], ui.SERIES[2])  # 1 the player (blue), 2 the player at this tournament (aqua)
HORIZON = {"oom_rank": "Long-term record", "oom_momentum": "Trend over 12 months", "avg_major": "Current level",
           "major_runs_12m": "Results on the big stage", "form_major_l3": "Form right now"}
INPUT_NOTES = {"oom_rank": "the official PDC ranking: two years of prize money",
               "avg_major": "the last 20 major matches",
               "major_runs_12m": "majors of the last 12 months: quarter-final 1, semi-final 2, final 3, title 4"}
COL_HEAD = "<div class='md-colhd'><span>Input</span><span>Weight in the model</span></div>"
MD_CSS = f"""<style>
.md-part {{border:1px solid {ui.GRID};border-left:4px solid var(--c);border-radius:12px;padding:16px 18px;
          background:#20201f;height:100%;box-sizing:border-box}}
.md-part .tag {{color:var(--c);font-size:0.78em;font-weight:700;letter-spacing:.06em;text-transform:uppercase}}
.md-part h4 {{margin:2px 0 6px;padding:0;font-size:1.12em;color:{ui.TEXT}}}
.md-part .lead {{color:{ui.TEXT_2};font-size:0.9em;line-height:1.5;margin-bottom:10px}}
.md-colhd {{display:flex;justify-content:space-between;color:{ui.TEXT_2};font-size:0.7em;font-weight:700;
            letter-spacing:.06em;text-transform:uppercase;padding:4px 0 5px}}
.md-in {{padding:9px 0;border-top:1px solid {ui.GRID}}}
.md-in .top {{display:flex;justify-content:space-between;gap:10px;align-items:baseline}}
.md-in .nm {{font-weight:600;color:{ui.TEXT}}}
.md-in .w {{font-weight:700;color:var(--c);font-variant-numeric:tabular-nums}}
.md-in .bar {{height:5px;border-radius:3px;background:{ui.GRID};margin:5px 0 4px;overflow:hidden}}
.md-in .bar i {{display:block;height:100%;border-radius:3px;background:var(--c)}}
.md-in .sub {{color:{ui.TEXT_2};font-size:0.8em;line-height:1.45}}
.md-ex {{margin-top:12px;border-radius:10px;background:#272725;padding:12px 14px}}
.md-ex .hd {{font-weight:600;font-size:0.9em;margin-bottom:6px;color:{ui.TEXT}}}
.md-step {{display:flex;gap:10px;align-items:center;padding:7px 0;border-top:1px solid {ui.GRID}}}
.md-step .txt {{flex:1;min-width:0;font-size:0.86em;line-height:1.4}}
.md-step .txt span {{color:{ui.TEXT_2};display:block;font-size:0.92em}}
.md-step .chip {{flex:none;border-radius:999px;padding:3px 10px;font-size:0.82em;font-weight:700;
                 font-variant-numeric:tabular-nums;background:#363633;color:{ui.TEXT}}}
.md-step .chip.up {{background:{ui.SERIES[2]}33;color:#6fd3ab}}
.md-step .chip.pi {{background:{ui.SERIES[0]}33;color:#8fbaf0}}
.md-step .chip.down {{background:{ui.NEGATIVE}33;color:#f19a9a}}
.md-facts {{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:4px 0 8px}}
.md-fact {{border:1px solid {ui.GRID};border-radius:12px;padding:13px 15px;background:#20201f}}
.md-fact .ic {{margin-right:8px}}
.md-fact b {{display:block;margin:0 0 5px;color:{ui.TEXT}}}
.md-fact div {{color:{ui.TEXT_2};font-size:0.86em;line-height:1.5}}
.md-ex .hd {{display:flex;justify-content:space-between;gap:8px}}
.md-ex .pl-hd {{display:none;color:{ui.TEXT_2};font-weight:400;font-size:0.9em}}
@media (max-width: 640px) {{
  .md-facts {{grid-template-columns:1fr}}
  .md-part {{padding:14px 14px}}
  .md-step .pl {{display:none}}
  .md-ex .pl-hd {{display:inline}}
}}
</style>"""


def _input_row(r, color: str) -> str:
    factor = r.avg_points_per_unit * (100 if r.predictor in ("elo", "major_elo")
                                      else 0.693 if r.predictor in ("oom_rank", "oom_momentum") else 1)
    sub = INPUT_NOTES.get(r.predictor, "")
    conv = CONVERSION.get(r.predictor, "{v:.2f}").format(v=factor)
    return (f"<div class='md-in' style='--c:{color}'><div class='top'><span class='nm'>{ui.predictor_name(r.predictor)}"
            f"</span><span class='w'>{r.weight_pct:.0f} %</span></div>"
            f"<div class='bar'><i style='width:{min(r.weight_pct, 100):.0f}%'></i></div>"
            f"<div class='sub'>{sub}{'<br>' if sub else ''}{conv}</div></div>")


def _signed(x: float, digits: int = 1) -> str:
    return f"{x:+.{digits}f}".replace("-", "−")


def _top_player() -> pd.Series | None:
    pi = data.current_pi()
    pi = pi.dropna(subset=["avg_major", "pi"]) if len(pi) else pi
    return pi.iloc[0] if len(pi) else None


def _step(title: str, how: str, chip: str, kind: str = "") -> str:
    return (f"<div class='md-step'><div class='txt'><b>{title}</b><span>{how}</span></div>"
            f"<div class='chip {kind}'>{chip}</div></div>")


def _pi_example(coef: pd.DataFrame) -> str:
    """Today's number one: the PI inputs and what the PI means."""
    top = _top_player()
    if top is None:
        return ""
    preds = set(coef["predictor"])
    rows = []
    if "oom_rank" in preds and pd.notna(top.get("oom_rank")):
        rows.append(_step("Order of Merit", "the official PDC ranking", f"#{math.exp(-float(top['oom_rank'])):.0f}"))
    rows.append(_step("3-dart average", "the last 20 major matches", f"{float(top['avg_major']):.1f}"))
    if "major_runs_12m" in preds and pd.notna(top.get("major_runs_12m")):
        rows.append(_step("Major Run Points", "the majors of the last 12 months",
                          f"{float(top['major_runs_12m']):.0f}"))
    p = float(top["pi"]) / 10
    rows.append(_step("Together",
                      f"wins {p:.0%} of typical matches against an average top-32 player".replace("%", " %"),
                      f"PI {float(top['pi']):.2f}", "pi"))
    return f"<div class='md-ex'><div class='hd'>Example: {top['player_name']} today</div>{''.join(rows)}</div>"


def _form_example(coef: pd.DataFrame) -> str:
    """A worked example on today's number one: the form after rounds 1 and 2 and what it does to the chances.
    Assumes a played match replaces one at the usual level among the last 20 major matches."""
    beta = dict(zip(coef["predictor"], coef["beta_per_unit"]))
    top = _top_player()
    if top is None or "event_form" not in beta or "avg_major" not in beta:
        return ""
    name, level, base = top["player_name"], float(top["avg_major"]), ui.strength(float(top["pi"]))

    def plays_like(level_change: float, form: float, kind: str) -> tuple[str, str]:
        pi = 10 / (1 + math.exp(-(base + beta["avg_major"] * level_change + beta["event_form"] * form)))
        return f"<span class='pl'>plays like </span>PI {pi:.2f}", kind

    good, bad = level + 6, level - 6
    f_good, f_bad = (good - (level + 0.3)) / 3, (bad - (level - 0.3)) / 3
    f_two = (level + 5 - (level + 0.5)) * 2 / 4
    return ("<div class='md-ex'><div class='hd'>Example: " + name + " at the next major"
            "<span class='pl-hd'>plays like</span></div>"
            + _step("Round 1", f"Usual level {level:.1f} (the last 20 major matches). No match played yet: form 0, "
                    "only the PI counts.", *plays_like(0, 0, ""))
            + _step(f"Round 2, after winning round 1 with {good:.1f}",
                    f"Usual level ≈ {level + 0.3:.1f} (round 1 is now one of the 20). "
                    f"Form ({good:.1f} − {level + 0.3:.1f}) × 1/3 = {_signed(f_good)}", *plays_like(0.3, f_good, "up"))
            + _step(f"Round 2, after winning round 1 with {bad:.1f}",
                    f"Form ({bad:.1f} − {level - 0.3:.1f}) × 1/3 = {_signed(f_bad)}", *plays_like(-0.3, f_bad, "down"))
            + _step(f"Round 3, after {good:.1f} and {level + 4:.1f}",
                    f"Form ({level + 5:.1f} − {level + 0.5:.1f}) × 2/4 = {_signed(f_two, 2)}",
                    *plays_like(0.5, f_two, "up"))
            + "</div>")


def _round_to_100(shares: pd.Series) -> pd.Series:
    """Whole percents that add up to 100: round down, then give the missing points to the largest remainders."""
    floor = shares.astype(float).apply(math.floor)
    missing = int(round(100 - floor.sum()))
    order = (shares - floor).sort_values(ascending=False).index[:max(missing, 0)]
    return floor.add(pd.Series(1, index=order), fill_value=0)


def _parts(coef: pd.DataFrame) -> None:
    coef = coef.assign(weight_pct=_round_to_100(coef["weight_pct"]))  # the shown weights add up to 100 %
    order = {p: i for i, p in enumerate(HORIZON)}
    player = sorted((r for r in coef.itertuples() if r.predictor != "event_form"),
                    key=lambda r: order.get(r.predictor, len(order)))
    event = [r for r in coef.itertuples() if r.predictor == "event_form"]
    c1, c2 = PART_COLORS
    one = (f"<div class='md-part' style='--c:{c1}'><div class='tag'>Part 1 · the player</div>"
           "<h4>Performance Index (PI)</h4>"
           "<div class='lead'>0 to 10: ten times the chance to beat an average top-32 player in a typical match "
           "(first to 6 legs). 5 = average top-32, 7 wins 70 % against one.</div>"
           + COL_HEAD + "".join(_input_row(r, c1) for r in player) + _pi_example(coef) + "</div>")
    two = ""
    if event:
        two = (f"<div class='md-part' style='--c:{c2}'><div class='tag'>Part 2 · the player at this tournament</div>"
               "<h4>Form at this event</h4>"
               "<div class='lead'>Only while a tournament runs: the average at this tournament so far minus the "
               "player's usual level. It counts a third after one match, half after two, two thirds after four "
               "(tested on the data). It moves the chances, never the PI.</div>"
               + COL_HEAD + _input_row(event[0], c2) + _form_example(coef) + "</div>")
    st.markdown(MD_CSS + f"<div class='mc-grid-2' style='align-items:stretch'>{one}{two}</div>",
                unsafe_allow_html=True)
    st.caption(f"Weight in the model = how much each input moves the predictions (all inputs together 100 %). "
               f"Under it: what one unit is worth in 3-dart-average points. Model {data.active_version()}.")


def _facts(items: list[tuple[str, str, str]]) -> None:
    st.markdown("<div class='md-facts'>" + "".join(
        f"<div class='md-fact'><b><span class='ic'>{ic}</span>{title}</b><div>{text}</div></div>"
        for ic, title, text in items) + "</div>", unsafe_allow_html=True)


def render() -> None:
    st.title("📖 Methodology")
    coef = data.versioned("pi_coefficients")
    if coef.empty:
        st.warning("No model yet.")
        return
    st.markdown(f"<p style='color:{ui.TEXT_2};font-size:1.05em;margin-top:-6px'>The model has two parts: how strong "
                "a player is, and how the player is doing at this tournament.</p>", unsafe_allow_html=True)
    _parts(coef)
    with st.expander("Why is the average top-32 Order of Merit rank #13, not #16?"):
        st.markdown("The model reads the rank on a log scale: #1 → #2 counts as much as #10 → #20, because at the top "
                    "one place means a lot. On that scale ranks 1 to 32 average to about #13 (their geometric mean).")

    st.divider()
    st.subheader("Players without a PI")
    st.markdown(f"<p style='color:{ui.TEXT_2};margin-top:-6px'>Every player in a draw needs a strength, so the model "
                "can give each match a chance. Qualifiers, newcomers and players outside the top 150 have no PI.</p>",
                unsafe_allow_html=True)
    _facts([("🎯", "PI", "In the top 150 of the Order of Merit with 5 or more major matches: the player's own PI, "
             "as in the rankings."),
            ("📈", "est. PI from Elo",
             "Everyone else with results at PDC events (qualifiers, newcomers, players who dropped out of the top "
             "150): a strength estimated from their Elo rating, shown as est. PI in the match cards."),
            ("❔", "No data", "No match at a PDC event in our data: a low default, as weak as the bottom 5 % of "
             "tracked players.")])
    with st.expander("More about the Elo estimate"):
        st.markdown(
            "**Elo** is a rating built from results only. Everyone starts at 1,500; a win moves points from the loser "
            "to the winner, and beating a stronger player earns more than beating a weaker one.\n\n"
            "**Only PDC events count:** the Pro Tour, the qualifiers and Q-School, the majors, and the Challenge and "
            "Development Tours. Other circuits (the Women's Series, WDF events, MODUS, the Seniors, regional tours) "
            "are left out, because their players mostly play each other, so a rating earned there is on another "
            "scale. Counting them made Lisa Ashton, with 470 Women's Series wins, look like a top-50 player and the "
            "favourite against Dave Chisnall at the World Championship 2027 (fixed on 21 Dec 2026).\n\n"
            "The model knows both the strength and the Elo of the tracked players, so it learns how Elo turns into "
            "strength (a straight-line fit) and applies that to everyone else. On the PI scale this is the "
            "*est. PI* in the match cards.\n\n"
            "Since November 2026 new results come only from the majors, so a qualifier's Elo rests on PDC matches up "
            "to the end of October 2026 plus any majors since. An estimate rests on fewer matches than a real PI, so "
            "it is less certain, especially for a player with only a few PDC matches.")

    st.divider()
    st.subheader("How the model was built")
    _facts([("🧱", "From the Order of Merit up",
             "Built on 1 Dec 2026: it starts from the official ranking and adds an input only if it clearly improves "
             "the predictions on majors, every match predicted from earlier matches only."),
            ("⚖️", "Weights from about 16,000 matches",
             "How much each input matters is learned from all matches between the top 150 players since 2021."),
            ("🎯", "Numbers from the majors",
             "A player's numbers come from major matches and the official ranking, so they stay up to date now "
             "that new results come only from the majors.")])
    st.caption("Left out because they added nothing: the Order of Merit momentum, the recent form over 3 matches (the "
               "form at this event covers it), prize money, checkout percentages and others.")

    st.subheader("What the app computes from it")
    _facts([("🆚", "Head to head",
             "The chance of any match from the two players' PIs (and their form at a running event), adjusted to its "
             "length: longer matches favour the stronger player."),
            ("🏆", "Tournament chances",
             "Each player's chance to reach every round and win the title, from 10,000 simulations of the draw; "
             "during an event the played matches are fixed."),
            ("📊", "Effective Average",
             "The whole strength as one 3-dart average, shown in each player's PI breakdown.")])

    st.divider()
    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Better than the official ranking?")
        bench = data.versioned("pi_benchmark")
        if len(bench):
            st.plotly_chart(_benchmark_chart(bench), width="stretch", config={"displayModeBar": False})
            st.caption("Gain in log loss over the PDC Order of Merit with its 95 % interval. Blue = significantly better.")
    with right:
        st.subheader("Tested on past majors")
        bts = data.table("tournament_backtest_summary")
        bt = bts[bts["metric_set"] == "model, round format"] if len(bts) else bts
        if len(bt):
            won = (bt["favourite_won_pct"] * bt["matches"]).sum() / bt["matches"].sum()
            st.plotly_chart(_backtest_chart(bt), width="stretch", config={"displayModeBar": False})
            st.caption(f"Predicted before the first dart: the favourite won {won:.1f} % of {int(bt['matches'].sum())} "
                       f"matches; the title favourite won {int((bt['champion_rank_by_p_title'] == 1).sum())} of "
                       f"{len(bt)} events.")

    st.divider()
    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Match length matters")
        st.plotly_chart(_format_chart(), width="stretch", config={"displayModeBar": False})
    with right:
        st.markdown("<div style='height:3.2rem'></div>", unsafe_allow_html=True)
        st.markdown(
            "The PI gives the chance in a typical match, first to 6 legs. Majors are longer, and the longer the "
            "match, the more luck evens out, so the better player wins more often.\n\n"
            "A player with **PI 7.0** against one with **5.0**:\n\n"
            "| Format | Chance |\n|---|---|\n"
            + "".join(f"| {label} | {ui.pct(ui.match_probability(ui.head_to_head(7.0, 5.0), n, unit))} |\n"
                      for label, n, unit in [("First to 6 legs (typical)", 6, "legs"), ("First to 11 legs", 11, "legs"),
                                             ("First to 18 legs", 18, "legs"), ("First to 4 sets", 4, "sets"),
                                             ("First to 7 sets", 7, "sets")]))

    with st.expander("Every tested input and why it is in or out"):
        log = data.versioned("pi_selection_log")
        st.dataframe(log[["predictor", "step", "decision", "reason"]].assign(predictor=log["predictor"].map(ui.predictor_name)),
                     hide_index=True, width="stretch")
    st.markdown(f"The full method, data and limitations: [METHODOLOGY.md]({DOCS})")
