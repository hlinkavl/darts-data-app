"""PI Leaderboard and head-to-head calculator."""

import math
from html import escape

import pandas as pd
import streamlit as st

import data
import ui

TOP_ROWS = 25  # rows before "Show all"
# Grid columns: rank, player, second rank, PI, change, Effective Average, average, form (the last three and the
# second rank only on a desktop; on a phone the second rank and the form go under the name).
COLS = "32px minmax(150px,1.6fr) 52px minmax(90px,1fr) 64px 64px 64px 60px"
COLS_PHONE = "26px minmax(0,1fr) 72px 50px"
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
    """The leaderboard as ranked-list rows (ui.ranked_list)."""
    other = "PI #" if second == "rank" else "OoM #"

    def change(v) -> str:
        if v is None or pd.isna(v) or abs(v) < 0.005:
            return "<div class='num dim'>–</div>"
        return f"<div class='num {'up' if v > 0 else 'down'}'>{'▲' if v > 0 else '▼'}{abs(v):.2f}</div>"

    head = (f"<div class='row head'><div class='rk'>#</div><div>Player</div><div class='num w'>{other}</div>"
            f"<div class='num'>PI</div><div class='num' title='PI change since last month'>±</div>"
            f"<div class='num w' title='{escape(ui.EFFECTIVE_AVERAGE_HELP, quote=True)}'>Eff. avg</div>"
            f"<div class='num w' title='3-dart average over the last 20 matches on majors'>Avg L20</div>"
            f"<div class='num w' title='Average of the last 3 major matches minus the last 20'>Form</div></div>")
    rows = []
    for r in board.itertuples():
        name = escape(r.player_name, quote=True)
        sub = f"{other}{_rank(getattr(r, second))} · form {ui.signed(r.recent_form)}"
        rows.append(
            f"<div class='row{' hl' if r.player_name == mark else ''}' data-open='{name}'>"
            f"<div class='rk'>{_rank(getattr(r, first))}</div>"
            f"<div class='pl'>{ui.avatar(photos.get(r.player_key), 28, name=r.player_name)}"
            f"<div class='nm'><div class='n'>{name}</div><div class='sub'>{sub}</div></div></div>"
            f"<div class='num w dim'>{_rank(getattr(r, second))}</div>"
            f"<div class='pi'><div class='v'>{ui.num(r.pi, 2)}</div>{ui.bar(r.pi / 10)}</div>"
            f"{change(r.change)}"
            f"<div class='num w'>{ui.num(r.effective_average)}</div>"
            f"<div class='num w'>{ui.num(r.avg_major, 2)}</div>"
            f"<div class='num w'>{ui.signed(r.recent_form)}</div></div>")
    return f"<div class='rl' style='--cols:{COLS};--cols-phone:{COLS_PHONE}'>{head}{''.join(rows)}</div>"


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
    snapshots = sorted(pd.to_datetime(hist["as_of_date"]).unique())
    prev = hist[pd.to_datetime(hist["as_of_date"]) == snapshots[-2]] if len(snapshots) > 1 else pd.DataFrame(columns=["player_key", "pi"])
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
    if len(board) > TOP_ROWS and not pick:
        label = f"Show top {TOP_ROWS}" if show_all else f"Show all {len(board)} players"
        st.button(label, key="lb_more", on_click=lambda: st.session_state.update(lb_all=not show_all))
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
            ("Recent form", ui.signed(ra.get(form)), ui.signed(rb.get(form))),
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
