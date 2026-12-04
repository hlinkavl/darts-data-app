"""PI Leaderboard and head-to-head calculator."""

import math
from html import escape

import pandas as pd
import streamlit as st

import data
import ui

TOP_ROWS = 25  # rows before "Show all"
# Grid columns: rank, player (the other ranking under the name), PI with its bar, the 3-month change, the average.
# On a phone: rank, player (the other ranking and the average under the name), PI (the change under it).
COLS = "34px minmax(170px,1.6fr) minmax(120px,1fr) 76px 76px"
COLS_PHONE = "24px minmax(0,1fr) 92px"
CHANGE_MONTHS = 3  # the change column compares with the latest snapshot at least this old (as On the rise)
# Ranking choice -> (first column = sort key, second column shown next to the name)
ORDERS = {"PDC Order of Merit": ("oom", "rank"), "Performance Index": ("rank", "oom")}
FORMATS = {"Typical match (first to 6 legs)": (6, "legs")} | {f"First to {n} legs": (n, "legs") for n in (3, 4, 5, 7, 8, 10, 11, 16, 18)} \
    | {f"First to {n} sets": (n, "sets") for n in (2, 3, 4, 5, 6, 7)}


def _open_profile(name: str) -> None:
    st.session_state["open_player"] = name
    st.switch_page(st.session_state["pages"]["player"])


def _rank(v) -> str:
    return "–" if v is None or pd.isna(v) else f"{int(v)}"


def _board_html(board: pd.DataFrame, first: str, second: str, mark, photos: dict) -> str:
    """The leaderboard as ranked-list rows (ui.ranked_list): rank, player, PI with its bar, the change in the last
    3 months and the average over the last 20 major matches. On a phone the change goes under the PI and the average
    under the name."""
    other = "PI #" if second == "rank" else "OoM #"
    muted = f"color:{ui.TEXT_2};font-size:12px;font-weight:400"

    def change(v, phone: bool = False) -> str:
        if v is None or pd.isna(v) or abs(v) < 0.005:
            return f"<span class='dim'>{'' if phone else '–'}</span>"
        return f"<span class='{'up' if v > 0 else 'down'}'>{'▲' if v > 0 else '▼'}&nbsp;{abs(v):.2f}</span>"

    head = ("<div class='row head'><div class='rk'>#</div><div>Player</div><div class='num'>PI</div>"
            "<div class='num w'>±&nbsp;3&nbsp;months</div><div class='num w'>Avg&nbsp;L20</div></div>")
    rows = []
    for r in board.itertuples():
        name = escape(r.player_name, quote=True)
        sub = (f"{other}{_rank(getattr(r, second))}"
               f"<span class='ph'> · avg {ui.num(r.avg_major, 1)}</span>")
        rows.append(
            f"<div class='row{' hl' if r.player_name == mark else ''}' data-open='{name}'>"
            f"<div class='rk'>{_rank(getattr(r, first))}</div>"
            f"<div class='pl'>{ui.avatar(photos.get(r.player_key), 32, name=r.player_name)}"
            f"<div class='nm'><div class='n'>{name}</div><div style='{muted}'>{sub}</div></div></div>"
            f"<div class='pi'><div class='v'>{ui.num(r.pi, 2)}"
            f"<span class='ph' style='{muted};margin-left:6px'>{change(r.change, phone=True)}</span></div>"
            f"{ui.bar(r.pi / 10)}</div>"
            f"<div class='num w'>{change(r.change)}</div>"
            f"<div class='num w'>{ui.num(r.avg_major, 1)}</div></div>")
    return (f"<div class='rl' style='--cols:{COLS};--cols-phone:{COLS_PHONE};--rh:46px'>{head}{''.join(rows)}</div>")


LEGEND_CSS = f"""<style>
.lb-legend {{border:1px solid {ui.SERIES[0]}55;border-left:3px solid {ui.SERIES[0]};border-radius:10px;
            background:{ui.SERIES[0]}12;padding:11px 14px 12px;margin:8px 0 6px;font-size:0.84em;line-height:1.45}}
.lb-legend .hd {{color:#8fbaf0;font-size:0.82em;font-weight:700;letter-spacing:.06em;text-transform:uppercase;
                margin-bottom:8px}}
.lb-legend .items {{display:grid;gap:10px 20px}}
.lb-legend .desk {{grid-template-columns:repeat(3,minmax(0,1fr))}}
.lb-legend .phone {{display:none;grid-template-columns:1fr}}
.lb-legend .smp {{display:inline-block;margin-bottom:3px;color:{ui.TEXT};font-weight:700;font-variant-numeric:tabular-nums}}
.lb-legend .txt {{color:{ui.TEXT_2}}}
@media (max-width: 640px) {{ .lb-legend .desk {{display:none}} .lb-legend .phone {{display:grid}} }}
</style>"""


def _legend(since) -> str:
    """What the columns mean, in plain text (no hover help): a tinted card with a blue accent; each item starts with a
    sample as it looks in the table. A phone shows other columns than a desktop, so it gets its own items."""
    up = f"<span style='color:{ui.POSITIVE}'>▲&nbsp;0.27</span>"
    down = f"<span style='color:{ui.NEGATIVE}'>▼&nbsp;0.56</span>"
    bar = (f"<span style='display:inline-block;vertical-align:middle;width:46px;height:5px;border-radius:3px;"
           f"background:{ui.GRID};margin-left:6px'><span style='display:block;width:70%;height:100%;border-radius:3px;"
           f"background:{ui.SERIES[0]}'></span></span>")
    moved = (f"How much the PI moved in the last 3 months (since {since:%-d %b}), as in On the rise; not the form "
             "at a tournament.")
    pi = "Performance Index, our model: 10 × the chance to beat an average top-32 player. 5.0 = average top-32."
    desk = [(f"PI 7.04{bar}", pi + " The bar is the 0–10 scale."),
            (f"± 3 months&nbsp;&nbsp;{up} {down}", moved),
            ("Avg L20&nbsp;&nbsp;98.8", "The 3-dart average in the player's last 20 major matches.")]
    phone = [(f"7.04{bar}", pi),
             (f"{up}&nbsp;&nbsp;{down}", "Next to the PI: " + moved[0].lower() + moved[1:]),
             ("PI #2 · avg 98.8", "Under the name: the other ranking and the 3-dart average in the last 20 major "
                                  "matches.")]

    def items(rows: list, cls: str) -> str:
        return f"<div class='items {cls}'>" + "".join(
            f"<div><span class='smp'>{t}</span><div class='txt'>{d}</div></div>" for t, d in rows) + "</div>"
    return (LEGEND_CSS + "<div class='lb-legend'><div class='hd'>How to read the table</div>"
            + items(desk, "desk") + items(phone, "phone") + "</div>")


def _h2h_card(ra: pd.Series, rb: pd.Series, p: float, fmt: str, photos: dict, oom) -> str:
    """Both players with photos and their win chances in big type, a split bar between them."""
    def side(r, chance, color, align):
        return (f"<div style='flex:1;text-align:{align};min-width:0'>"
                f"{ui.avatar(photos.get(r['player_key']), 84, name=r['player_name'], ring=color)}"
                f"<div style='font-weight:700;color:{ui.TEXT};margin-top:6px'>{escape(r['player_name'])}</div>"
                f"<div style='color:{ui.TEXT_2};font-size:0.8em'>{oom(r)} Order of Merit · PI {ui.num(r['pi'], 2)}</div>"
                f"<div style='font-size:2.8em;font-weight:800;color:{ui.TEXT};line-height:1.1;margin-top:6px'>{ui.pct(chance, 1)}</div>"
                f"</div>")
    return (f"<div style='border:1px solid {ui.GRID};border-radius:12px;padding:18px 20px;margin:6px 0 12px'>"
            f"<div style='display:flex;align-items:flex-end;gap:16px'>{side(ra, p, ui.SERIES[0], 'left')}"
            f"<div style='color:{ui.TEXT_2};padding-bottom:18px'>vs</div>{side(rb, 1 - p, ui.SERIES[1], 'right')}</div>"
            f"<div style='display:flex;height:12px;border-radius:6px;overflow:hidden;gap:2px;margin-top:12px'>"
            f"<div style='width:{100 * p:.1f}%;background:{ui.SERIES[0]}'></div><div style='flex:1;background:{ui.SERIES[1]}'></div></div>"
            f"<div style='text-align:center;color:{ui.TEXT_2};font-size:0.85em;margin-top:8px'>Chance to win · {escape(fmt.lower())}</div>"
            f"</div>")


def render() -> None:
    st.title("📊 PI Leaderboard")
    pi = data.current_pi()
    if pi.empty:
        st.warning("No Performance Index yet.")
        return
    hist = data.table("performance_index")
    # The change column: against the latest snapshot at least CHANGE_MONTHS older than the current one, as the PI
    # change in On the rise (tournaments._momentum).
    snapshots = sorted(pd.to_datetime(hist["as_of_date"]).unique())
    older = [d for d in snapshots if d <= snapshots[-1] - pd.DateOffset(months=CHANGE_MONTHS)] if snapshots else []
    since = older[-1] if older else (snapshots[0] if snapshots else pd.Timestamp.now())
    prev = hist[pd.to_datetime(hist["as_of_date"]) == since] if older else pd.DataFrame(columns=["player_key", "pi"])
    board = pi.merge(prev[["player_key", "pi"]].rename(columns={"pi": "pi_prev"}), on="player_key", how="left")
    board["change"] = board["pi"] - board["pi_prev"]
    official = data.players()[["player_key", "prize_money_rank"]].drop_duplicates("player_key")
    board = board.merge(official, on="player_key", how="left")
    # Current official rank; the model's own Order of Merit input only where the official one is missing.
    model_oom = board["oom_rank"].map(lambda v: round(math.exp(-v)) if pd.notna(v) and math.exp(-v) < 500 else None)
    board["oom"] = board["prize_money_rank"].fillna(model_oom)

    names = pi["player_name"].tolist()
    order = st.segmented_control("Rank by", list(ORDERS), default=next(iter(ORDERS)), key="lb_order") or next(iter(ORDERS))
    pick = st.selectbox("Find a player", sorted(names), index=None, placeholder="Start typing a name…", key="lb_find")
    first, second = ORDERS[order]
    board = board.sort_values([first, second], na_position="last").reset_index(drop=True)
    form = "form_major_l3" if "form_major_l3" in board.columns else "form_major"  # recent form since 22 Nov 2026
    board = board.rename(columns={form: "recent_form"})

    # The top TOP_ROWS first, the rest one tap away; a searched player shows the whole list, scrolled to them.
    show_all = st.session_state.get("lb_all", False) or bool(pick)
    shown = board if show_all else board.head(TOP_ROWS)
    scroll = bool(pick) and pick != st.session_state.get("lb_scrolled")
    st.session_state["lb_scrolled"] = pick
    photos = dict(zip(data.players()["player_key"], data.players()["image_file"]))
    opened = ui.ranked_list(_board_html(shown, first, second, pick, photos), key="lb_list", scroll=scroll)
    if opened:
        _open_profile(opened)
    if not pick:
        ui.show_all_button("lb_all", "lb_list", len(board), TOP_ROWS)
    st.markdown(_legend(since), unsafe_allow_html=True)
    st.caption("Tap a player to open the profile." + (" Clear the search to see the top again." if pick else ""))
    top = pi.sort_values("rank")["pi"].tolist()
    if len(top) >= 20:
        st.caption(f"A gap in PI is a head-to-head chance: #1 vs #2 ({top[0]:.2f} vs {top[1]:.2f}) is "
                   f"{ui.pct(ui.head_to_head(top[0], top[1]))} in a typical match, #1 vs #20 ({top[19]:.2f}) "
                   f"{ui.pct(ui.head_to_head(top[0], top[19]))}. The scale stretches towards 0 and 10, so the same gap "
                   "means more at the top than around 5. Try any pair below.")

    st.subheader("Head to head")
    c1, c2, c3 = st.columns([3, 3, 3])
    a = c1.selectbox("Player A", names, index=0, key="h2h_a")
    b = c2.selectbox("Player B", names, index=min(1, len(names) - 1), key="h2h_b")
    fmt = c3.selectbox("Format", list(FORMATS), key="h2h_format", filter_mode=None)
    ra, rb = pi[pi["player_name"] == a].iloc[0], pi[pi["player_name"] == b].iloc[0]
    first_to, unit = FORMATS[fmt]
    official_rank = dict(zip(official["player_key"], official["prize_money_rank"]))

    def _oom(r) -> str:
        rank = official_rank.get(r["player_key"])
        return f"#{int(rank)}" if rank is not None and pd.notna(rank) else ui.oom_rank(r["oom_rank"])

    p = ui.match_probability(ui.head_to_head(ra["pi"], rb["pi"]), first_to, unit)
    photos = dict(zip(data.players()["player_key"], data.players()["image_file"]))
    st.markdown(_h2h_card(ra, rb, p, fmt, photos, _oom), unsafe_allow_html=True)
    # A plain HTML table: three narrow columns fit a phone, where a dataframe would cut off the second player.
    rows = [("PI", ui.num(ra["pi"], 2), ui.num(rb["pi"], 2)),
            ("Effective Average", ui.num(ra["effective_average"]), ui.num(rb["effective_average"])),
            ("3-Dart Average on majors (L20)", ui.num(ra["avg_major"], 2), ui.num(rb["avg_major"], 2)),
            (ui.FORM_LABEL, ui.signed(ra.get(form), 1), ui.signed(rb.get(form), 1)),
            ("Order of Merit", _oom(ra), _oom(rb))]
    short = ui.surnames([a, b])
    grid = "display:grid;grid-template-columns:1.6fr 1fr 1fr;gap:8px;padding:8px 4px;align-items:center"
    head = (f"<div style='{grid};color:{ui.TEXT_2};font-size:0.82em;border-bottom:1px solid {ui.GRID}'><div></div>"
            f"<div style='text-align:right'><span style='color:{ui.SERIES[0]}'>●</span> {escape(short.get(a, a))}</div>"
            f"<div style='text-align:right'><span style='color:{ui.SERIES[1]}'>●</span> {escape(short.get(b, b))}</div></div>")
    body = "".join(f"<div style='{grid};border-bottom:1px solid {ui.GRID}'><div style='color:{ui.TEXT_2}'>{k}</div>"
                   f"<div style='text-align:right;color:{ui.TEXT};font-weight:600'>{va}</div>"
                   f"<div style='text-align:right;color:{ui.TEXT};font-weight:600'>{vb}</div></div>" for k, va, vb in rows)
    st.markdown(f"<div style='max-width:640px;font-size:0.92em;margin-bottom:12px'>{head}{body}</div>", unsafe_allow_html=True)
    st.caption("Longer formats favour the stronger player: luck evens out over more legs.")
