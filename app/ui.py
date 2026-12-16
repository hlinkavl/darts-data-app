"""Shared look and helpers: colours (validated dataviz palette, dark variant), Plotly layout, formatting."""

import math

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from streamlit.components.v2 import component

# Dark surface and text (dataviz reference palette, dark mode)
SURFACE = "#1a1a19"
TEXT = "#f0efec"
TEXT_2 = "#c3c2b7"
GRID = "#383835"
# Categorical slots in fixed order: blue, orange, aqua
SERIES = ["#3987e5", "#d95926", "#199e70"]
# Diverging pair: positive (helps) blue, negative (hurts) red
POSITIVE, NEGATIVE = "#3987e5", "#e66767"
# Status palette, always shown with an icon and a label
STATUS = {"green": ("🟢", "OK", "#0ca30c"), "yellow": ("🟡", "Attention", "#fab219"), "red": ("🔴", "Problem", "#d03b3b")}

# Overall health as a pill: label, background, text colour (Data & Health page and the sidebar)
HEADLINE = {"green": ("All checks passed", "#2a3a2a", "#8fd18f"), "yellow": ("Needs attention", "#3d3420", "#f2c46b"),
            "red": ("Problem", "#4a2323", "#ff8a8a")}

CREDITS = ("Data: Wikipedia & Wikidata (CC BY-SA) · PDC Order of Merit · history: Darts Orakel (until Oct 2026), "
           "Mastercaller / iDarts (until Nov 2026). Non-commercial project.")


def layout(fig: go.Figure, height: int = 320, **kwargs) -> go.Figure:
    """Recessive grid and axes, one y-axis, hover on, no zoom, dark surface."""
    fig.update_layout(
        height=height, margin=dict(l=8, r=8, t=28, b=8), paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font=dict(color=TEXT_2, size=13), hoverlabel=dict(bgcolor="#262624", font_color=TEXT, bordercolor=GRID),
        showlegend=False, dragmode=False, **kwargs)  # no drag-zoom: on a phone a drag must scroll the page
    fig.update_xaxes(fixedrange=True)
    fig.update_yaxes(fixedrange=True)
    fig.update_xaxes(gridcolor=GRID, zerolinecolor=GRID, linecolor=GRID, tickfont_color=TEXT_2)
    fig.update_yaxes(gridcolor=GRID, zerolinecolor=GRID, linecolor=GRID, tickfont_color=TEXT_2)
    return fig


def strength(pi: float) -> float:
    """PI (0-10) back to strength (log-odds against the average top-32 player)."""
    p = min(max(pi / 10, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def head_to_head(pi_a: float, pi_b: float) -> float:
    """P(A beats B) in a typical match (first to 6 legs) from two PIs."""
    return 1 / (1 + math.exp(-(strength(pi_a) - strength(pi_b))))


# Same conversion as src/analytics/formats.py (kept in sync by tests/test_app_formats.py).
def _race(p: float, n: int) -> float:
    return sum(math.comb(n - 1 + k, k) * p ** n * (1 - p) ** k for k in range(n))


def match_probability(p_typical: float, first_to: int, unit: str = "legs") -> float:
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _race(mid, 6) < p_typical else (lo, mid)
    p_leg = (lo + hi) / 2
    return _race(p_leg, first_to) if unit == "legs" else _race(_race(p_leg, 3), first_to)


def pct(x, digits: int = 0) -> str:
    return "–" if x is None or pd.isna(x) else f"{100 * x:.{digits}f} %"


def num(x, digits: int = 1) -> str:
    return "–" if x is None or pd.isna(x) else f"{x:.{digits}f}"


# Form (L3 major matches): the 3-dart average in the last 3 major matches minus the last 20. Context only, not in the PI.


def signed(x, digits: int = 2) -> str:
    return "–" if x is None or pd.isna(x) else f"{x:+.{digits}f}"


def oom_rank(log_rank_value) -> str:
    """The model stores the Order of Merit as -ln(rank)."""
    if log_rank_value is None or pd.isna(log_rank_value):
        return "–"
    rank = int(round(math.exp(-log_rank_value)))
    return "unranked" if rank >= 500 else f"#{rank}"


def status_label(status: str) -> str:
    icon, label, _ = STATUS.get(status, ("⚪", status, TEXT_2))
    return f"{icon} {label}"


def form_chips(results: list[str]) -> str:
    return " ".join("🟩" if r == "W" else "🟥" for r in results)


DISPLAY_NAMES = {
    "avg_l30": "3-Dart Average (L30)", "form": "Form (L10 vs L30)", "elo": "Opponent-Weighted Elo",
    "oom_rank": "Order of Merit", "experience": "Experience", "big_stage_delta": "Big-Stage Delta",
    "stage_delta": "Stage Delta", "avg_major": "3-dart average", "form_major": "Form on Majors (L6)",
    "form_major_l3": "Recent Form on Majors (L3)",
    "major_elo": "Big-Stage Elo", "major_experience": "Big-Stage Experience",
    "oom_momentum": "Order of Merit Momentum", "major_qf_12m": "Major Quarter-finals (12 months)",
    "major_points_12m": "Major Results Points", "major_titles_24m": "Major Titles (24 months)",
    "top32_share_5y": "Time in the Top 32", "oom_best_3y": "Best Order of Merit Rank (3 years)",
    "major_runs_12m": "Major Run Points", "event_form": "Form at this event",
}


def predictor_name(code: str) -> str:
    return DISPLAY_NAMES.get(code, code.replace("_", " ").title())


# ----------------------------------------------------------------------------------------------- photos

def photo_url(image_file, width: int = 240) -> str | None:
    """Wikimedia Commons thumbnail of the player's photo (free licence), or None."""
    from urllib.parse import quote

    if not isinstance(image_file, str) or not image_file:
        return None
    return f"https://commons.wikimedia.org/wiki/Special:FilePath/{quote(image_file.replace(' ', '_'))}?width={width}"


def photo_credit(image_file) -> str:
    from urllib.parse import quote

    return f"[Photo: Wikimedia Commons](https://commons.wikimedia.org/wiki/File:{quote(image_file.replace(' ', '_'))})"


def initials(name) -> str:
    parts = [p for p in str(name or "").replace("-", " ").split() if p[:1].isalpha()]
    return ((parts[0][0] + parts[-1][0]) if len(parts) > 1 else (parts[0][:2] if parts else "?")).upper()


def avatar(image_file, size: int = 34, name=None, ring: str | None = None) -> str:
    """Round photo as inline HTML; players without a free photo get their initials (empty without a name)."""
    url = photo_url(image_file, 2 * size)
    border = f"border:2px solid {ring};" if ring else ""
    base = (f"width:{size}px;height:{size}px;border-radius:50%;vertical-align:middle;margin:0 6px;flex:none;{border}")
    if url:
        return f"<img src='{url}' alt='' style='{base}object-fit:cover;object-position:top'>"
    if not name:
        return ""
    return (f"<span style='{base}display:inline-flex;align-items:center;justify-content:center;background:{GRID};"
            f"color:{TEXT_2};font-weight:600;font-size:{max(10, int(size * 0.38))}px'>{initials(name)}</span>")


def name_key(name) -> str:
    """Accent-, case- and punctuation-insensitive key, to match names between Wikipedia and the results data."""
    import re
    import unicodedata

    if not isinstance(name, str):
        return ""
    special = str.maketrans({"ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "đ": "d", "Đ": "D", "ß": "ss"})
    key = unicodedata.normalize("NFKD", name.translate(special)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"([aou])e", r"\1", " ".join(re.sub(r"[^a-z ]", "", key).split()))


def surnames(names) -> dict[str, str]:
    """Short names for a bracket: everything after the first name ('van Gerwen'); initial added when two players
    share a surname ('R. Smith', 'M. Smith')."""
    names = [n for n in dict.fromkeys(names) if isinstance(n, str) and n]
    short = {n: (n.split(" ", 1)[1] if " " in n else n) for n in names}
    counts = pd.Series(list(short.values())).value_counts()
    return {n: (f"{n[0]}. {s}" if counts[s] > 1 else s) for n, s in short.items()}


# ------------------------------------------------------------------------------------------ blocks

WIN, LOSS = STATUS["green"][2], STATUS["red"][2]


# ------------------------------------------------------------------------------------------- page styles

# Shared CSS: the sidebar card, the cards built from HTML, and the phone layout (most visitors open the public link
# on a phone). Classes are used where a phone needs a different layout than inline styles allow.
CSS = f"""
<style>
.side-card {{border:1px solid {GRID};border-radius:12px;padding:14px 16px;background:#20201f}}
.side-card .brand {{font-weight:700;color:{TEXT};font-size:1.02em;margin-bottom:10px}}
.side-card .pill {{display:inline-block;border-radius:999px;padding:3px 12px;font-size:0.8em;font-weight:600}}
.side-card .kv {{display:flex;justify-content:space-between;gap:10px;font-size:0.85em;padding:7px 0;
                 border-top:1px solid {GRID}}}
.side-card .kv span {{color:{TEXT_2}}}
.side-card .kv b {{color:{TEXT};font-weight:600;text-align:right}}
.side-card .note {{color:{TEXT_2};font-size:0.78em;margin-top:8px;line-height:1.45}}
.side-credits {{color:{TEXT_2};font-size:0.72em;line-height:1.5;margin-top:14px;opacity:0.85}}
.st-key-mobile_nav_row {{display:none}}
.st-key-js_helpers {{display:none}}
/* Player pickers: Streamlit opens the full list on the first touch (before the input is focused); show suggestions
   only after the first letter: the list is hidden while this picker is open with an empty input. */
body:has(.st-key-player input[aria-expanded="true"][value=""]) [data-testid="stSelectboxVirtualDropdown"],
body:has(.st-key-lb_find input[aria-expanded="true"][value=""]) [data-testid="stSelectboxVirtualDropdown"],
body:has([class*="st-key-draw_player"] input[aria-expanded="true"][value=""]) [data-testid="stSelectboxVirtualDropdown"]
{{display:none !important}}

/* The tournament picker: a clear control, set apart from the first section below it */
.st-key-event label p {{font-size:0.74rem;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:{TEXT_2}}}
.st-key-event .react-aria-ComboBox > div {{border:1px solid {SERIES[0]}99;background:#262624;border-radius:10px;
                                              min-height:44px}}
.st-key-event .react-aria-ComboBox > div:hover {{border-color:{SERIES[0]}}}
@media (min-width: 641px) {{ .st-key-event {{max-width:640px;margin-bottom:1.6rem}} .st-key-event input {{font-weight:600}} }}
.st-key-howto {{max-width:760px}}
.sec-div {{border:none;border-top:1px solid {GRID};margin:1.1rem 0 0.2rem}}
@media (min-width: 641px) {{ .sec-div {{margin:2rem 0 0.6rem}} }}
.pc-grid {{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-bottom:8px}}
.pc-card {{padding:10px 12px}}
/* The tournament card: this event and the disagreements side by side (stacked on a phone), one dot per match */
.tc-split {{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr)}}
.tc-split > div, .tc-one > div {{padding:20px 0 24px}}
.tc-split > div:first-child {{padding-right:30px;border-right:1px solid {GRID}}}
.tc-split > div:last-child {{padding-left:30px}}
/* The latest disagreements: tiles across the card (tag and arrow on top, who beat whom under them), rows on a phone */
.tc-latest {{border-top:1px solid {GRID};padding:20px 0 24px}}
.tc-latest-grid {{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin-top:12px}}
.tc-split-row {{display:grid;grid-template-columns:1fr auto;grid-template-areas:"tag go" "txt txt";gap:8px 8px;
               padding:14px 16px;border:1px solid {GRID};border-radius:8px;background:#1f1f1e;font-size:0.86em;
               line-height:1.35}}
.tc-split-row .tag {{grid-area:tag;font-size:0.92em;font-weight:700;color:{TEXT};white-space:nowrap}}
.tc-split-row .txt {{grid-area:txt;min-width:0}}
.tc-split-row .sub {{color:{TEXT_2};font-size:0.9em;margin-top:2px}}
.tc-split-row[data-open] {{cursor:pointer}}
.tc-split-row[data-open]:hover {{background:#262624;border-color:#4a4a46}}
.tc-split-row .go {{grid-area:go;align-self:center;color:{TEXT_2};font-size:1.2em;line-height:1}}
.mc-grid {{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:8px;margin-bottom:8px}}
.mc-grid-2 {{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-bottom:8px}}
.mc-row {{display:flex;align-items:center;gap:6px;padding:3px 0;font-size:0.92em}}
.mc-row img, .mc-row > span:first-child {{margin:0 !important}}
.mc-name {{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.mc-est {{color:{TEXT_2};font-weight:400;font-size:0.78em;border:1px dashed {GRID};border-radius:4px;padding:0 4px;margin-left:2px}}
.vs-side {{flex:1;min-width:0;display:flex;flex-direction:column;align-items:center;text-align:center;gap:4px}}
.vs-side .nm {{line-height:1.25}}
.vs-centre {{min-width:84px;text-align:center}}
/* Switches (st.segmented_control: Rank by, Still to play / Played): one grey track, the options muted, the chosen
   one a blue tile in bold; no red outline. */
[role="radiogroup"]:has(> button[data-variant="segmented_control"]) {{display:inline-flex;gap:2px;padding:3px;
  background:#232322;border:1px solid {GRID};border-radius:10px}}
button[data-variant="segmented_control"] {{border:none !important;border-radius:7px !important;margin:0 !important;
  background:transparent !important;color:{TEXT_2} !important;box-shadow:none !important;min-height:30px;
  padding:0 14px !important}}
button[data-variant="segmented_control"] p {{color:inherit !important;font-weight:600;font-size:0.9rem}}
button[data-variant="segmented_control"]:hover {{background:#2c2c2a !important;color:{TEXT} !important}}
button[data-variant="segmented_control"][data-selected="true"] {{background:{SERIES[0]}40 !important;color:{TEXT} !important;
  box-shadow:inset 0 0 0 1px {SERIES[0]}99 !important}}
button[data-variant="segmented_control"][data-selected="true"] p {{font-weight:700}}
/* The legend under the tournament card's comparison: a footer strip across the card's bottom. */
.tc-foot {{margin:0 -16px -14px;padding:10px 16px;border-top:1px solid {GRID};background:#20201f;
          border-radius:0 0 11px 11px;color:{TEXT_2};font-size:0.8em;display:flex;flex-wrap:wrap;gap:6px 22px}}
.tc-foot span {{display:inline-flex;align-items:center;gap:7px}}
/* Tabs (Tournament Overview, Rankings): bigger, bolder labels, a clear red underline on the open tab, a visible
   baseline and room before the tab's content. */
[data-testid="stTabs"] [role="tablist"] {{gap:28px}}
[data-testid="stTabs"] [role="tablist"]::after {{background:{GRID} !important;height:1px !important}}
[data-testid="stTab"] {{height:46px !important;padding:0 2px !important}}
[data-testid="stTab"] p {{font-size:1.05rem !important;font-weight:600 !important;color:{TEXT_2}}}
[data-testid="stTab"][data-selected="true"] p, [data-testid="stTab"]:hover p {{color:{TEXT}}}
[data-testid="stTabs"] .react-aria-SelectionIndicator {{height:3px !important;border-radius:3px 3px 0 0;z-index:1}}
[data-testid="stTabs"] [role="tabpanel"] {{padding-top:1.5rem !important}}
@media (max-width: 640px) {{
  .st-key-mobile_nav_row {{display:block;margin-bottom:-0.4rem}}
  [data-testid="stSidebarNav"] {{display:none !important}}
  .st-key-mobile_nav_row [data-testid="stButtonGroup"] > div {{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;
                                                              padding-bottom:2px}}
  .st-key-mobile_nav_row [data-testid="stButtonGroup"] button {{flex:0 0 auto;max-width:none}}
  .st-key-mobile_nav_row [data-testid="stButtonGroup"] button * {{white-space:nowrap;overflow:visible;
                                                                 text-overflow:clip}}
  [data-testid="stMainBlockContainer"] {{padding-left:0.9rem;padding-right:0.9rem;padding-top:3.2rem}}
  [data-testid="stMainBlockContainer"] h1 {{font-size:1.7rem}}
  [data-testid="stMainBlockContainer"] h2 {{font-size:1.3rem}}
  [data-testid="stMainBlockContainer"] h3 {{font-size:1.15rem}}
  .vs-centre {{min-width:58px}}
  .br-col {{flex:0 0 calc(50% - 7px) !important;min-width:0 !important}}
  .st-key-event .react-aria-ComboBox * {{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
  .mc-grid, .mc-grid-2 {{grid-template-columns:1fr}}
  .ph-card {{padding:14px !important}}
  .tc-card {{font-size:0.86rem;padding:12px 13px !important}}
  .pc-grid {{grid-template-columns:1fr;gap:8px}}
  .tc-split {{grid-template-columns:1fr}}
  .tc-split > div:first-child {{padding-right:0;border-right:none;border-bottom:1px solid {GRID}}}
  .tc-split > div:last-child {{padding-left:0}}
  .tc-split > div, .tc-one > div {{padding:14px 0}}
  .tc-latest {{padding:12px 0 14px}}
  .tc-latest-grid {{margin-top:8px}}
  .tc-latest-grid {{grid-template-columns:1fr;gap:6px}}
  .tc-split-row {{grid-template-columns:4.6em minmax(0,1fr) auto;grid-template-areas:"tag txt go";align-items:baseline;
                 gap:5px 8px;padding:10px 12px}}
  .tc-foot {{margin:0 -13px -12px;padding:9px 13px;gap:4px 16px}}
  .mc-facts {{justify-content:flex-start !important;gap:4px 16px !important;margin:-4px 0 8px}}
  .ph-photo img, .ph-photo > span {{width:76px !important;height:76px !important}}
  .ph-name {{flex:1 1 0 !important;min-width:0 !important;padding-right:0 !important}}
  .ph-name .big {{font-size:1.5em !important}}
  .ph-metrics {{flex:1 1 100% !important;border-top:1px solid {GRID};padding-top:12px}}
  .ph-metric {{flex:1 1 0 !important;min-width:0 !important;padding:0 6px !important}}
  .ph-metric:first-child {{border-left:none !important}}
  .ph-metric .val {{font-size:2em !important}}
  .bd-table {{font-size:0.9em}}
  .h2h-side img, .h2h-side > span:first-child {{width:60px !important;height:60px !important}}
  .h2h-side .chance {{font-size:2em !important}}
}}
</style>
"""


def status_line(status: dict) -> str:
    """The phone's status line under the page pills: the time of the last refresh on a price-tag shape, whose hole
    is the health dot (green, yellow, red)."""
    _, _, fg = HEADLINE.get(status["status"], HEADLINE["green"])
    when = status["checked_at"]
    text = f"{pd.Timestamp(when):%b %-d, %H:%M} UTC" if when is not None and pd.notna(when) else "Not refreshed yet"
    return (f"<div style='display:inline-flex;align-items:center;gap:7px;color:{TEXT};font-size:0.8em;"
            f"font-weight:600;background:#363633;padding:3px 12px 3px 15px;margin-top:4px;border-radius:0 5px 5px 0;"
            f"clip-path:polygon(9px 0,100% 0,100% 100%,9px 100%,0 50%)'>"
            f"<span style='width:7px;height:7px;border-radius:50%;background:{fg};display:inline-block'></span>"
            f"{text}</div>")


def sidebar_status(status: dict) -> str:
    """The sidebar card: health as a pill, then when the data ends and when it was refreshed."""
    label, bg, fg = HEADLINE.get(status["status"], HEADLINE["green"])

    def when(ts, fmt):
        return f"{pd.Timestamp(ts):{fmt}}" if ts is not None and pd.notna(ts) else "–"

    rows = [("Results until", when(status["data_until"], "%d %b %Y")),
            ("Updated", when(status["checked_at"], "%d %b, %H:%M") + (" UTC" if status["checked_at"] is not None else "")),
            ("Model", status["model_version"] or "–")]
    note = {"public": "Public copy, refreshed every night during majors.",
            "local": "🧪 Local snapshot (development)."}.get(status["mode"], "")
    return (f"<div class='side-card'><div class='brand'>🎯 Darts Performance Analyzer</div>"
            + "".join(f"<div class='kv'><span>{k}</span><b>{v}</b></div>" for k, v in rows)
            + (f"<div class='note'>{note}</div>" if note else "")
            + f"<div style='text-align:center;margin-top:12px'>"
            f"<span class='pill' style='background:{bg};color:{fg}'>● {label}</span></div>"
            f"</div><div class='side-credits'>{CREDITS}</div>")


# ------------------------------------------------------------------------------------------- ranked lists
# Rankings (PI leaderboard, title chances) as rows that flow with the page, like the standings on sports sites:
# no inner scroll box (a dataframe on a phone scrolls both ways and flicks ten rows at once), the columns that fit a
# phone, more on a desktop (cells with class "w"), and a tap on a row reports the player to Python.
# The row HTML comes from our own data with every name escaped (html.escape).
LIST_CSS = f"""
.rl {{font-size:14px;color:{TEXT}}}
.row {{display:grid;grid-template-columns:var(--cols);align-items:center;gap:var(--gap,10px);padding:6px 8px;
       border-bottom:1px solid {GRID};min-height:var(--rh,34px);box-sizing:border-box}}
.row[data-open] {{cursor:pointer}}
.row[data-open]:hover {{background:#242423}}
.row.hl {{background:rgba(57,135,229,0.22)}}
.head {{color:{TEXT_2};font-size:12px;min-height:0;height:26px;padding-top:2px;padding-bottom:6px}}
.rk {{color:{TEXT_2};text-align:right;font-variant-numeric:tabular-nums}}
.pl {{display:flex;align-items:center;gap:8px;min-width:0}}
.pl > img, .pl > span {{margin:0 !important}}
.nm {{flex:1;min-width:0}}
.n {{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:600}}
.seed {{color:{TEXT_2};font-weight:400;font-size:12px;margin-left:4px}}
.sub {{display:none;color:{TEXT_2};font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.num {{text-align:right;font-variant-numeric:tabular-nums}}
.up {{color:{POSITIVE}}} .down {{color:{NEGATIVE}}} .dim {{color:{TEXT_2}}}
.bar {{height:6px;border-radius:3px;background:{GRID};overflow:hidden}}
.bar i {{display:block;height:100%;border-radius:3px;background:{SERIES[0]}}}
.hc {{text-align:center;border-radius:4px;padding:4px 0;font-size:12.5px;line-height:1.4;font-variant-numeric:tabular-nums}}
.ph {{display:none}}
@media (max-width: 640px) {{ .ph {{display:inline}} }}
.pi .v {{text-align:right;font-weight:700;font-variant-numeric:tabular-nums;margin-bottom:3px}}
@media (max-width: 640px) {{
  .rl {{font-size:13.5px}}
  .row {{grid-template-columns:var(--cols-phone, var(--cols));gap:var(--gap-phone,8px);padding:7px 2px}}
  .nw {{display:none}}
  .w {{display:none}}
  .sub {{display:block}}
}}
"""
LIST_JS = """
export default function(component) {
  const { data, setTriggerValue, parentElement } = component;
  let root = parentElement.querySelector('.rl-root');
  if (!root) { root = document.createElement('div'); root.className = 'rl-root'; parentElement.appendChild(root); }
  root.innerHTML = data.html;
  root.querySelectorAll('[data-open]').forEach((row) => {
    row.onclick = () => setTriggerValue('open', row.dataset.open);
  });
  if (data.top) {  // the list was just collapsed: back to its first row instead of far below it
    // The clicked button keeps the focus, and Streamlit scrolls back to it when the run ends: drop the focus.
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
    root.style.scrollMarginTop = '130px';  // room for the top bar and the list's heading
    root.scrollIntoView({ block: 'start' });
  }
  if (data.scroll) {
    const hl = root.querySelector('.hl');
    if (hl) hl.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }
}
"""
_ranked_list = None


def ranked_list(html: str, key: str, scroll: bool = False) -> str | None:
    """Mount a ranked list (rows built by the page); returns the player whose row was tapped in this run, if any.
    scroll: bring the highlighted row (class "hl") into view."""
    global _ranked_list
    if _ranked_list is None:
        _ranked_list = component("ranked_list", css=LIST_CSS, js=LIST_JS)
    top = st.session_state.pop(f"{key}_top", False)  # set by show_all_button when the list is collapsed
    return _ranked_list(data={"html": html, "scroll": scroll, "top": top}, key=key, on_open_change=lambda: None).open


def show_all_button(state: str, list_key: str, total: int, top_n: int) -> None:
    """'Show all n players' / 'Show top n' under a ranked list; collapsing scrolls back to the list's first row
    (otherwise the page stays at the same height and ends up far below the shortened list)."""
    if total <= top_n:
        return
    show_all = st.session_state.get(state, False)

    def toggle() -> None:
        st.session_state[state] = not show_all
        if show_all:
            st.session_state[f"{list_key}_top"] = True

    st.button(f"Show top {top_n}" if show_all else f"Show all {total} players", key=f"{state}_button", on_click=toggle)


def section_divider() -> None:
    """A thin line between the main sections of a page, with more room around it on a desktop (ui.CSS .sec-div)."""
    st.markdown("<hr class='sec-div'>", unsafe_allow_html=True)


def bar(share: float) -> str:
    return f"<div class='bar'><i style='width:{100 * max(0.0, min(1.0, share)):.1f}%'></i></div>"


# A block of the page's own HTML (global CSS applies) that opens a horizontal strip (.h-scroll) at its .scroll-here
# element: the bracket on a phone starts at the current round and swipes to the others.
HTML_BLOCK_JS = """
export default function(component) {
  const { data, parentElement } = component;
  let root = parentElement.querySelector('.hb-root');
  if (!root) { root = document.createElement('div'); root.className = 'hb-root'; parentElement.appendChild(root); }
  root.innerHTML = data.html;
  const target = root.querySelector('.scroll-here');
  const strip = target && target.closest('.h-scroll');
  if (strip) strip.scrollLeft = target.offsetLeft - strip.offsetLeft;
  // A bracket (.h-scroll[data-slot]): every column as high as the first visible round needs, so later rounds are
  // not spread over the height of the first one when it is swiped out of view (a phone shows two rounds).
  root.querySelectorAll('.h-scroll[data-slot]').forEach((br) => {
    const cols = [...br.querySelectorAll('.br-col')];
    const slot = Number(br.dataset.slot);
    br.style.scrollMarginTop = '70px';
    let shown = -1;
    const fit = (swiped) => {
      const step = cols.length > 1 ? cols[1].offsetLeft - cols[0].offsetLeft : 1;
      const first = Math.min(Math.round(br.scrollLeft / step), cols.length - 1);
      if (first === shown) return;
      shown = first;
      const h = Math.max(1, 2 ** (cols.length - 1 - first)) * slot;
      cols.forEach((c) => { c.querySelector('.br-body').style.height = h + 'px'; });
      // After a swipe the bracket may get shorter: keep the round names in view (the page does not follow by itself).
      if (swiped && br.getBoundingClientRect().top < 60) br.scrollIntoView({ block: 'start', behavior: 'smooth' });
    };
    let t;
    br.addEventListener('scroll', () => { clearTimeout(t); t = setTimeout(() => fit(true), 80); });
    fit(false);
  });
}
"""
# Dropdowns (st.selectbox): a second click in an open field closes it again (Streamlit only closes it on the arrow).
# Installed once per browser tab; mounted from app.py in a hidden container.
SELECT_TOGGLE_JS = """
export default function() {
  if (window.__dartsSelectToggle) return;
  window.__dartsSelectToggle = true;
  document.addEventListener('pointerdown', (e) => {
    const group = e.target.closest('[data-testid="stSelectbox"] [role="group"]');
    if (!group || e.target.closest('button')) return;  // the arrow already toggles
    const input = group.querySelector('input[role="combobox"]');
    if (input && input.getAttribute('aria-expanded') === 'true') {
      e.preventDefault();
      e.stopPropagation();
      input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', bubbles: true }));
      input.blur();
    }
  }, true);
}
"""
_select_toggle = None


def select_toggle() -> None:
    global _select_toggle
    if _select_toggle is None:
        _select_toggle = component("select_toggle", js=SELECT_TOGGLE_JS)
    _select_toggle(key="select_toggle")


# A block of the page's own HTML (global CSS applies) whose [data-open] elements are clickable: the click comes back
# to Python as the element's value (as a ranked list's rows). scroll: bring the block into view (a deep link's target).
CLICK_HTML_JS = """
export default function(component) {
  const { data, setTriggerValue, parentElement } = component;
  let root = parentElement.querySelector('.ch-root');
  if (!root) { root = document.createElement('div'); root.className = 'ch-root'; parentElement.appendChild(root); }
  root.innerHTML = data.html;
  root.querySelectorAll('[data-open]').forEach((el) => {
    el.onclick = () => setTriggerValue('open', el.dataset.open);
  });
  if (data.scroll) {
    root.style.scrollMarginTop = '120px';
    setTimeout(() => root.scrollIntoView({ block: 'start', behavior: 'smooth' }), 150);
  }
}
"""
_click_html = None


def clickable_html(html: str, key: str, scroll: bool = False) -> str | None:
    """Mount HTML whose [data-open] elements report a click: returns the clicked element's value in this run."""
    global _click_html
    if _click_html is None:
        _click_html = component("click_html", js=CLICK_HTML_JS, isolate_styles=False)
    return _click_html(data={"html": html, "scroll": scroll}, key=key, on_open_change=lambda: None).open


_html_block = None


def html_block(html: str, key: str) -> None:
    global _html_block
    if _html_block is None:
        _html_block = component("html_block", js=HTML_BLOCK_JS, isolate_styles=False)
    _html_block(data={"html": html}, key=key)
