"""Tournament Overview: title chances, the draw as a bracket, match details, players to watch, season, upcoming."""

import re
from html import escape

import numpy as np
import pandas as pd
import streamlit as st

import data
import ui

BRACKET_ROUNDS = 4  # last 16 to the final
BRACKET_SLOT_PX = 84  # height per first-column match: a two-row box plus spacing, so boxes never get squeezed
OUTSIDER_FAVOURITES = 8     # Beat the odds: the model's top title favourites are not outsiders
OUTSIDER_MAX_CHANCE = 0.25  # ... and a run is a surprise only if it had less than this chance
RISING_MONTHS = 3  # players to watch: PI change over this window
DATE_COLOR = "#8cb8ee"  # soft blue, as the Effective Average in the player profile
NO_DRAW = "no draw"  # a major in the calendar whose draw is not published yet
UNRANKED = 500  # a player outside the Order of Merit, as in the benchmark (analytics/benchmark.py)


def _photos() -> dict[str, str]:
    """name key -> Wikimedia image file, to show photos next to names from the Wikipedia draws."""
    p = data.players()
    if p.empty or "image_file" not in p.columns:
        return {}
    p = p.dropna(subset=["image_file"])
    return {ui.name_key(n): f for n, f in zip(p["player_name"], p["image_file"])}


def _avatar(photos: dict, name, size: int = 34) -> str:
    return ui.avatar(photos.get(ui.name_key(name)), size, name=name)


def _name(x) -> str | None:
    """A player name, or None when the spot is empty (None, "" or NaN all occur)."""
    return x.strip() if isinstance(x, str) and x.strip() else None


def _known(col: pd.Series) -> pd.Series:
    return col.map(lambda x: _name(x) is not None).astype(bool)


def _seed(s) -> str:
    s = "" if s is None or (isinstance(s, float) and pd.isna(s)) else str(s).strip()
    return f"({s})" if s and s.lower() not in ("none", "nan") else ""


def _date(d, fmt: str = "%d %b %Y") -> str:
    return f"{pd.Timestamp(d):{fmt}}" if d is not None and pd.notna(d) else "–"


def _short_title(title: str) -> str:
    return title.replace(" (darts)", "")


# --------------------------------------------------------------------------------------- tournament picker

def _date_range(start, end) -> str:
    """'22–25 Oct 2026', '28 Sep – 4 Oct 2026', '11 Dec 2026 – 3 Jan 2027', 'dates TBC'."""
    if start is None or pd.isna(start) or end is None or pd.isna(end):
        return "dates TBC"
    a, b = pd.Timestamp(start), pd.Timestamp(end)
    if a.year != b.year:
        return f"{a.day} {a:%b %Y} – {b.day} {b:%b %Y}"
    if a.month == b.month:
        return f"{a.day}–{b.day} {b:%b %Y}"
    return f"{a.day} {a:%b} – {b.day} {b:%b %Y}"


def _short_dates(dates: str) -> str:
    """'27–29 Nov 2026' -> '27–29 Nov' (the event name has the year); a range over New Year keeps its years."""
    parts = dates.rsplit(" ", 1)
    return parts[0] if len(parts) == 2 and parts[1].isdigit() and dates.count("20") == 1 else dates


def _events(preds: pd.DataFrame, cal: pd.DataFrame) -> list[dict]:
    """Every major as one timeline, newest first: ✅ finished, 🔴 in progress, 🗓️ upcoming. Majors without a
    published draw are listed too (mode "no draw") and only show a note. Without confirmed dates an event is
    placed by last year's dates."""
    cal = cal.drop_duplicates("wiki_title").set_index("wiki_title") if len(cal) else pd.DataFrame()
    pairs = list(preds[["wiki_title", "mode"]].drop_duplicates().itertuples(index=False, name=None))
    with_draw = {t for t, _ in pairs}
    if len(cal):
        pending = cal[cal["status"].isin(["upcoming", "in progress", "date unknown"]) & ~cal.index.isin(with_draw)]
        pairs += [(t, NO_DRAW) for t in pending.index if isinstance(t, str)]
    out = []
    for title, mode in pairs:
        row = cal.loc[title] if title in cal.index else None
        start, end = (row["start_date"], row["end_date"]) if row is not None else (None, None)
        status = row["status"] if row is not None else None
        name = f"{row['tournament_name']} {int(row['edition'])}" if row is not None else _short_title(title)
        when = pd.Timestamp(start if start is not None and pd.notna(start) else end) \
            if (start is not None and pd.notna(start)) or (end is not None and pd.notna(end)) else None
        if when is None and row is not None:  # dates not confirmed yet: last year's edition + 1 year
            last = cal[(cal["tournament_key"] == row["tournament_key"]) & (cal["edition"] == row["edition"] - 1)]
            last_date = last["start_date"].fillna(last["end_date"]).dropna() if len(last) else pd.Series(dtype="datetime64[ns]")
            when = pd.Timestamp(last_date.iloc[0]) + pd.DateOffset(years=1) if len(last_date) else None
        dates = _date_range(start, end)
        if mode == "backtest":
            winner = row["winner_name"] if row is not None and isinstance(row["winner_name"], str) else None
            surname = winner.split(" ", 1)[-1] if winner else None  # short: the label fits a phone
            label = f"✅ {name}" + (f" · {surname}" if surname else "") + f"  |  {_short_dates(dates)}"
        elif mode == "live" or status == "in progress":
            label = f"🔴 {name}  |  {_short_dates(dates)}"  # the slot after the name is the winner's, none yet
        else:
            label = f"🗓️ {name}  |  {_short_dates(dates)}"
        out.append({"title": title, "mode": mode, "label": label, "name": name, "dates": dates, "start": start,
                    "end": end, "when": when})
    return sorted(out, key=lambda e: e["when"].value if e["when"] is not None else float("inf"), reverse=True)


def _default_event(events: list[dict]) -> int:
    """Live event, else the next upcoming one with a draw, else the latest finished one."""
    for wanted in (("live",), ("pre-tournament",), ("backtest",)):
        hits = [k for k, e in enumerate(events) if e["mode"] in wanted]
        if hits:
            return hits[-1] if wanted == ("pre-tournament",) else hits[0]  # nearest upcoming is the last one
    return 0


STATUS_PILL = {"backtest": ("Finished", "#2a3a2a", "#8fd18f"), "live": ("Live", "#4a2323", "#ff8a8a"),
               "pre-tournament": ("Upcoming", "#22324a", "#8cb8ee")}


def _stage(draw: pd.DataFrame) -> str:
    """Where a running event is: the first round with a match still to play ('Semi-finals · 1 of 2 played')."""
    for order in sorted(draw["round_order"].unique()):
        rnd = draw[draw["round_order"] == order]
        done = int(_known(rnd["winner"]).sum())
        if done < len(rnd):
            name = rnd["round_name"].iloc[0]
            return f"{name} · {done} of {len(rnd)} played" if done else f"{name} next"
    return "Finished"


def _picks(draw: pd.DataFrame) -> tuple[int, float, float | None] | None:
    """Played matches (walkovers out): how many, how many the model's favourite won, and how many the Order of
    Merit's pick (the higher-ranked player before the event) won. An even pick counts half."""
    if draw.empty:
        return None
    walkover = draw["walkover"].fillna(False).astype(bool) if "walkover" in draw.columns else False
    m = draw[_known(draw["winner"]) & ~walkover & draw["p_a"].notna()]
    if m.empty:
        return None
    a_won = (m["winner"] == m["player_a"]).astype(float)
    model = (m["p_a"] > 0.5).astype(float) * a_won + (m["p_a"] < 0.5).astype(float) * (1 - a_won) \
        + (m["p_a"] == 0.5).astype(float) * 0.5
    if "oom_a" not in m.columns or m["oom_a"].isna().all():
        return len(m), float(model.sum()), None
    ra, rb = m["oom_a"].fillna(UNRANKED), m["oom_b"].fillna(UNRANKED)
    oom = (ra < rb).astype(float) * a_won + (ra > rb).astype(float) * (1 - a_won) + (ra == rb).astype(float) * 0.5
    return len(m), float(model.sum()), float(oom.sum())


def _split_matches(draw: pd.DataFrame) -> pd.DataFrame:
    """The played matches where the model and the Order of Merit backed different players (even picks out), with
    the winner, the loser, the model's chance for its pick and whether the model was right."""
    if draw.empty or "oom_a" not in draw.columns:
        return pd.DataFrame()
    walkover = draw["walkover"].fillna(False).astype(bool) if "walkover" in draw.columns else False
    m = draw[_known(draw["winner"]) & ~walkover & draw["p_a"].notna()]
    ra, rb = m["oom_a"].fillna(UNRANKED), m["oom_b"].fillna(UNRANKED)
    pi_a = m["p_a"] > 0.5
    m = m[(pi_a != (ra < rb)) & (m["p_a"] != 0.5) & (ra != rb)]
    a_won = m["winner"] == m["player_a"]
    return m.assign(loser=m["player_b"].where(a_won, m["player_a"]), pi_right=(m["p_a"] > 0.5) == a_won,
                    pi_pick=m["p_a"].where(m["p_a"] > 0.5, 1 - m["p_a"]))


def _disagreements(draw: pd.DataFrame) -> tuple[int, int, int] | None:
    """Played matches where the model and the Order of Merit picked different favourites (even picks out): how many,
    and how often each one was right. The gap between the two shares of correct picks comes only from these."""
    if draw.empty or "oom_a" not in draw.columns:
        return None
    walkover = draw["walkover"].fillna(False).astype(bool) if "walkover" in draw.columns else False
    m = draw[_known(draw["winner"]) & ~walkover & draw["p_a"].notna()]
    ra, rb = m["oom_a"].fillna(UNRANKED), m["oom_b"].fillna(UNRANKED)
    a_won, pi_a, oom_a = m["winner"] == m["player_a"], m["p_a"] > 0.5, ra < rb
    split = (pi_a != oom_a) & (m["p_a"] != 0.5) & (ra != rb)
    return int(split.sum()), int((split & (pi_a == a_won)).sum()), int((split & (oom_a == a_won)).sum())


# Each half of the card has one accent: this event teal, all majors violet. Within a half the side that picked more
# winners wears the accent, the other is grey; PI and OoM themselves have no colour here (text says which is which).
EVENT_ACCENT, ALL_ACCENT = "#3bb8b0", "#a395f0"
BEHIND = "#5e5d57"  # the side that picked fewer winners: a grey bar, clearly apart from the empty track (ui.GRID)



ICON = {"PI": "🎯", "OoM": "💰"}  # our model of darts performance; the Order of Merit, a prize-money ranking


def _badge(name: str, dim: bool = False) -> str:
    """PI or OoM with its emoji, so the two read apart without a colour; grey and normal weight for the side behind."""
    return (f"<span style='display:inline-flex;align-items:center;gap:5px;white-space:nowrap;"
            f"color:{ui.TEXT_2 if dim else ui.TEXT};font-weight:{400 if dim else 700}'>"
            f"<span style='font-size:0.95em'>{ICON[name]}</span>{name}</span>")


# The card's footer: what PI and OoM are, each with its emoji (ui.CSS .tc-foot)
OOM_PICK_HELP = (f"<span>{_badge('PI')}Performance Index, our model</span>"
                 f"<span>{_badge('OoM')}Order of Merit ranking</span>")


def _bar_rows(n: int, model: float, oom: float, accent: str) -> str:
    """Per side its name, a bar of the share of its favourites that won, the picks right of all matches (16/20) and the
    share; the side ahead (both on a tie) in the accent with its name and share bold, the other grey."""
    rows = ""
    for name, hits, other in (("PI", model, oom), ("OoM", oom, model)):
        ahead = hits >= other
        share = hits / n
        rows += ("<div style='display:grid;grid-template-columns:4.4em minmax(30px,1fr) auto auto;"
                 "gap:10px;align-items:center;padding:6px 0'>"
                 f"<span>{_badge(name, not ahead)}</span>"
                 f"<div style='height:8px;border-radius:4px;background:{ui.GRID};overflow:hidden'>"
                 f"<div style='width:{100 * share:.1f}%;height:100%;border-radius:4px;"
                 f"background:{accent if ahead else BEHIND}'></div></div>"
                 f"<span style='color:{ui.TEXT_2};font-size:0.85em;font-variant-numeric:tabular-nums;"
                 f"white-space:nowrap'>{hits:g}/{n}</span>"
                 f"<span style='color:{ui.TEXT if ahead else ui.TEXT_2};font-weight:{700 if ahead else 400};"
                 f"font-variant-numeric:tabular-nums;white-space:nowrap'>{100 * share:.1f}&nbsp;%</span></div>")
    return rows


def _section_head(title: str, scope: str, accent: str) -> str:
    """A half's heading: an accent bar and the title, and at the right what it covers as a pill in the same accent, so
    the two halves (this event, all majors) read apart at a glance."""
    return (f"<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;white-space:nowrap'>"
            f"<b style='display:flex;align-items:center;gap:9px;color:{ui.TEXT};font-size:0.98em'>"
            f"<i style='width:4px;height:16px;border-radius:2px;background:{accent}'></i>{title}</b>"
            f"<span style='color:{accent};background:{accent}1c;border:1px solid {accent}55;border-radius:999px;"
            f"padding:1px 10px;font-size:0.76em;font-weight:600'>{scope}</span></div>")


def _pick_card(title: str, n: int, model: float, oom: float) -> str:
    """This event: a heading with the matches played, then the two bars at full size."""
    return (_section_head(title, f"{n} match{'es' if n != 1 else ''} played", EVENT_ACCENT)
            + f"<div style='font-size:0.9em;margin-top:14px'>{_bar_rows(n, model, oom, EVENT_ACCENT)}</div>")


LATEST_SPLITS = 3  # the latest matches where PI and OoM disagreed, under the total


def _event_name(title: str) -> str:
    """'2027 PDC World Darts Championship' -> 'World Darts Championship 2027'."""
    m = re.match(r"(\d{4}) (?:PDC )?(.*?)(?: \(darts\))?$", title)
    return f"{m.group(2)} {m.group(1)}" if m else title


def _disagree_panel(events: int, split: tuple | None, live: bool = False) -> str:
    """The matches where the model and the Order of Merit backed different players: the total over all majors as one
    split bar with each side's count at its outer end (the latest such matches follow under both halves)."""
    where = f"{events} past majors" + (" + live event" if live else "")  # the same on every event's page
    head = _section_head("When they disagreed", where, ALL_ACCENT)
    if not split or not split[0]:
        return head + f"<div style='color:{ui.TEXT_2};font-size:0.82em;margin-top:8px'>No such match yet.</div>"
    k, pi_right, oom_right = split
    pi_ahead, oom_ahead = pi_right >= oom_right, oom_right >= pi_right

    def side(name: str, n: int, ahead: bool, right: bool) -> str:  # the count big at the bar's outer end, the name inside
        count = (f"<b style='color:{ui.TEXT if ahead else ui.TEXT_2};font-size:1.45em;line-height:1;"
                 f"font-variant-numeric:tabular-nums'>{n}</b>")
        label = (f"<span style='display:inline-flex;align-items:center;gap:5px;color:{ui.TEXT_2};font-size:0.9em'>"
                 f"{_badge(name, not ahead)} right</span>")
        return ("<div style='display:flex;align-items:baseline;gap:8px'>"
                + (label + count if right else count + label) + "</div>")
    return (head + "<div style='display:flex;justify-content:space-between;align-items:baseline;margin-top:20px'>"
            + side("PI", pi_right, pi_ahead, False) + side("OoM", oom_right, oom_ahead, True) +
            f"</div><div style='display:flex;gap:2px;height:8px;margin-top:12px'>"
            f"<div style='width:{100 * pi_right / k:.1f}%;background:{ALL_ACCENT if pi_ahead else BEHIND};"
            f"border-radius:4px'></div><div style='flex:1;background:{ALL_ACCENT if oom_ahead else BEHIND};"
            f"border-radius:4px'></div></div>")


def _latest_splits(latest: pd.DataFrame) -> str:
    """The latest matches where the two disagreed, across the card's full width: one tile each (a row on a phone) with
    who beat whom, the event and round, and a tag for the one of the two that had picked the winner; a tap opens it."""
    if not len(latest):
        return ""
    tiles = ""
    for r in latest.itertuples():
        who = "PI" if r.pi_right else "OoM"
        winner, loser = _name(r.winner) or "", _name(r.loser) or ""
        link = escape(f"{r.wiki_title}|{r.mode}|{int(r.round_order)}|{winner}", quote=True)
        tiles += (f"<div class='tc-split-row' data-open='{link}'><span class='tag'>{_badge(who)} <span style='color:{ALL_ACCENT}'>✓</span></span>"
                  f"<div class='txt'><b>{escape(winner)}</b> beat {escape(loser)}<div class='sub'>"
                  f"{escape(_event_name(r.wiki_title))} · {escape(str(r.round_name))}</div></div>"
                  "<span class='go'>›</span></div>")
    return (f"<div class='tc-latest'><div style='display:flex;align-items:center;gap:9px;color:{ui.TEXT_2};"
            f"font-size:0.74em;font-weight:700;letter-spacing:.06em;text-transform:uppercase'><i style='width:4px;"
            f"height:12px;border-radius:2px;background:{ALL_ACCENT}'></i>Latest disagreements · who was right</div>"
            f"<div class='tc-latest-grid'>{tiles}</div></div>")


def _comparison(picks: tuple | None, split: tuple | None, events: int, live: bool = False,
                latest: pd.DataFrame | None = None) -> str:
    """Whose pre-match favourites won: this event with bars (once matches are played) next to the matches where the
    two disagreed as a total (plus a running event), then the latest such matches across the full width; one footer line
    says what PI and OoM are. On a phone the halves and the tiles stack (ui.CSS .tc-split, .tc-latest)."""
    has_event = bool(picks and picks[2] is not None)
    halves = ([_pick_card("This event", *picks)] if has_event else []) + [_disagree_panel(events, split, live)]
    cls = "tc-split" if len(halves) == 2 else "tc-one"
    return (f"<div class='{cls}'>" + "".join(f"<div>{h}</div>" for h in halves) + "</div>"
            + _latest_splits(latest if latest is not None else pd.DataFrame()) +
            f"<div class='tc-foot'>{OOM_PICK_HELP}</div>")  # a footer strip of the card (ui.CSS)


def _header(ev: dict, preds: pd.DataFrame, draw: pd.DataFrame, cal: pd.DataFrame) -> None:
    """The event as a section title over the whole width, then a card as wide: dates, status, the champion (or stage,
    or start), and the model against the Order of Merit."""
    mode = ev["mode"]
    if mode == "backtest":
        champion = _name(draw.loc[draw["round_order"] == draw["round_order"].max(), "winner"].iloc[0]) if len(draw) else None
        avg = cal.loc[cal["wiki_title"] == ev["title"], "winner_avg"]
        side = ("", f"🏆 {champion}" if champion else "–",
                f"final avg {avg.iloc[0]:.1f}" if len(avg) and pd.notna(avg.iloc[0]) else "")
    elif mode == "live":
        side = ("Stage", _stage(draw), "")
    else:
        winners = preds[preds["round_name"] == "Winner"].nlargest(1, "p_reach")
        # one short line like the finished events' champion line (the dates are already on the first line)
        side = (("Favourite", f"{winners['player_name'].iloc[0]} {ui.pct(winners['p_reach'].iloc[0])}", _starts(ev))
                if len(winners) else ("", _starts(ev), ""))
    all_bt = data.table("tournament_draw_matches")
    bt = all_bt[all_bt["mode"] == "backtest"] if len(all_bt) else all_bt
    # Where PI and OoM disagreed: the same whichever event is shown, every past major plus the running one (if any).
    running = all_bt[all_bt["mode"] == "live"] if len(all_bt) else all_bt
    split = _disagreements(bt) if len(bt) else None
    live = bool(len(running) and _picks(running))  # the running event has played matches
    if live:
        now_split = _disagreements(running)
        if now_split and split:
            split = tuple(x + y for x, y in zip(split, now_split))
    # The latest matches where the two disagreed: by the event's start, then the round (the running event's last).
    splits = _split_matches(pd.concat([bt, running]) if live else bt)
    if len(splits):
        starts = dict(zip(cal["wiki_title"], pd.to_datetime(cal["start_date"]))) if len(cal) else {}
        splits = splits.assign(_start=splits["wiki_title"].map(starts))
        splits = splits.sort_values(["_start", "round_order", "slot"]).tail(LATEST_SPLITS).iloc[::-1]
    compare = _comparison(_picks(draw), split, bt["wiki_title"].nunique() if len(bt) else 0, live, splits)
    k, v, sub = side
    label, bg, fg = STATUS_PILL.get(mode, STATUS_PILL["pre-tournament"])
    st.subheader(ev["name"])
    opened = ui.clickable_html(
        f"<div class='tc-card' style='border:1px solid {ui.GRID};border-radius:12px;padding:14px 16px;margin-bottom:30px'>"
        f"<div style='display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap'>"
        f"<span style='color:{DATE_COLOR};font-size:0.9em'>{escape(ev['dates'])}</span>"
        f"<span style='background:{bg};color:{fg};border-radius:999px;padding:2px 12px;font-size:0.8em;"
        f"font-weight:600;white-space:nowrap'>{label}</span></div>"
        f"<div style='margin-top:6px;font-size:0.92em'>"
        + (f"<span style='color:{ui.TEXT_2}'>{escape(k)}:</span> " if k else "") +
        f"<b style='color:{ui.TEXT}'>{escape(v)}</b>"
        + (f"<span style='color:{ui.TEXT_2}'> · {escape(sub)}</span>" if sub else "") + "</div>"
        + (f"<div style='border-top:1px solid {ui.GRID};margin-top:12px'>{compare}</div>" if compare else "")
        + "</div>", key=f"tc_{ev['title']}_{ev['mode']}")
    if opened:  # a latest disagreement: its event, round and winner in Match predictions (applied on the rerun)
        st.session_state["deeplink"] = opened
        st.rerun()


def _starts(ev: dict) -> str:
    """When the event starts, relative to today ("starts in 7 days")."""
    if ev["start"] is None or pd.isna(ev["start"]):
        return ""
    days = (pd.Timestamp(ev["start"]).normalize() - pd.Timestamp.now().normalize()).days
    return "starts today" if days <= 0 else ("starts tomorrow" if days == 1 else f"starts in {days} days")


# ------------------------------------------------------------------------------------------- predictions

TITLE_TOP = 16  # title chances shown before "Show all"


ROW_PX = 40  # both lists use the same row height, so their rows line up side by side on a desktop
ROUND_LABELS = {"First round": "R1", "Second round": "R2", "Third round": "R3", "Fourth round": "R4",
                "Fifth round": "R5", "Quarter-finals": "QF", "Semi-finals": "SF", "Final": "F", "Winner": "Win"}
PHONE_ROUNDS = 5  # round columns that fit a phone (the last ones)


def _chances(preds: pd.DataFrame, mode: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Every player's chance to reach each round (one row per player, one column per round_order), best title
    chance first (ties: the deeper run), and the rounds. During an event only the players still in the draw."""
    rounds = preds[["round_order", "round_name"]].drop_duplicates().sort_values("round_order")
    rounds = rounds[rounds["round_order"] > rounds["round_order"].min()]  # everybody reaches the first round
    preds = preds.assign(seed=preds["seed"].map(lambda v: _seed(v).strip("()")))  # no NaN in the pivot index
    wide = preds.pivot_table(index=["player_name", "seed", "source"], columns="round_order", values="p_reach").reset_index()
    orders = rounds["round_order"].tolist()
    wide = wide.sort_values(orders[::-1], ascending=False).reset_index(drop=True)
    if mode == "live" and (wide[orders[-1]] > 0).any():
        wide = wide[wide[orders[-1]] > 0].reset_index(drop=True)
    return wide, rounds


def _open_from(opened) -> None:
    if opened:
        st.session_state["open_player"] = opened
        st.switch_page(st.session_state["pages"]["player"])


def _title_list(shown: pd.DataFrame, title: int, top: float, photos: dict, event_key: str) -> None:
    """The chance to win the title as a ranked list (ui.ranked_list); a tap on a player with a PI opens the profile."""
    profiles = set(data.current_pi()["player_name"])
    rows = []
    for i, (_, r) in enumerate(shown.iterrows(), start=1):
        name = escape(r["player_name"], quote=True)
        seed = f"<span class='seed'>({escape(r['seed'])})</span>" if r["seed"] else ""
        tap = f" data-open='{name}'" if r["player_name"] in profiles else ""
        rows.append(f"<div class='row'{tap}><div class='rk'>{i}</div>"
                    f"<div class='pl'>{_avatar(photos, r['player_name'], 26)}<div class='nm'><div class='n'>{name}{seed}</div>"
                    f"<div class='sub' style='margin-top:4px'>{ui.bar(r[title] / top)}</div></div></div>"
                    f"<div class='w'>{ui.bar(r[title] / top)}</div><div class='num'>{ui.pct(r[title], 1)}</div></div>")
    # On a phone the bar goes under the name, so the name keeps the width.
    html = (f"<div class='rl' style='--rh:{ROW_PX}px;--cols:24px minmax(0,1fr) minmax(60px,34%) 56px;"
            f"--cols-phone:22px minmax(0,1fr) 56px'>"
            f"<div class='row head'><div class='rk'>#</div><div>Player</div><div class='w'></div>"
            f"<div class='num'>Title</div></div>{''.join(rows)}</div>")
    _open_from(ui.ranked_list(html, key=f"title_list_{event_key}"))


def _heat(p) -> str:
    """A cell of the round-by-round heatmap: the chance in %, the bluer the likelier."""
    if p is None or pd.isna(p) or p <= 0:
        return "<div class='hc dim'>–</div>"
    text = "<1" if p < 0.005 else f"{100 * p:.0f}"
    return f"<div class='hc' style='background:rgba(57,135,229,{0.12 + 0.7 * p:.2f})'>{text}</div>"


def _round_table(shown: pd.DataFrame, rounds: pd.DataFrame, short: dict, event_key: str) -> None:
    """The chance to reach each round before the title (the title list next to it has that) as a heatmap, in the
    same order and row height as the title list, so a row reads across both. A phone shows the last PHONE_ROUNDS."""
    rounds = rounds.iloc[:-1]
    orders = rounds["round_order"].tolist()
    phone_first = max(0, len(orders) - PHONE_ROUNDS)
    hide = lambda i: "nw" if i < phone_first else ""  # noqa: E731
    profiles = set(data.current_pi()["player_name"])
    head = "".join(f"<div class='num {hide(i)}' style='text-align:center'>"
                   f"{ROUND_LABELS.get(r.round_name, r.round_name[:3])}</div>" for i, r in enumerate(rounds.itertuples()))
    rows = []
    for i, (_, r) in enumerate(shown.iterrows(), start=1):
        name = r["player_name"]
        star = "<span class='dim'> *</span>" if r["source"] != "pi_model" else ""
        tap = f" data-open='{escape(name, quote=True)}'" if name in profiles else ""
        cells = "".join(f"<div class='{hide(j)}'>{_heat(r[o])}</div>" for j, o in enumerate(orders))
        rows.append(f"<div class='row'{tap}><div class='rk'>{i}</div>"
                    f"<div class='nm'><div class='n' style='font-weight:500'>{escape(short.get(name, name))}{star}</div></div>"
                    f"{cells}</div>")
    n, k = len(orders), min(len(orders), PHONE_ROUNDS)
    html = (f"<div class='rl' style='--rh:{ROW_PX}px;--cols:24px minmax(80px,1fr) repeat({n},minmax(34px,44px));"
            f"--gap:6px;--cols-phone:20px minmax(0,1fr) repeat({k},40px);--gap-phone:4px'>"
            f"<div class='row head'><div class='rk'>#</div><div>Player</div>{head}</div>{''.join(rows)}</div>")
    _open_from(ui.ranked_list(html, key=f"rounds_list_{event_key}"))


def _chance_lists(preds: pd.DataFrame, mode: str, photos: dict, event_key: str) -> None:
    """Title chances and round by round side by side on a desktop (stacked on a phone), the same players in the same
    order; one button shows all players in both."""
    wide, rounds = _chances(preds, mode)
    if wide.empty:
        return
    state = f"chances_all_{event_key}"
    shown = wide if st.session_state.get(state, False) else wide.head(TITLE_TOP)
    title = rounds["round_order"].iloc[-1]
    top = float(wide[title].max()) or 1.0
    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Chance to win the title")
        _title_list(shown, title, top, photos, event_key)
    with right:
        st.subheader("Round by round")
        _round_table(shown, rounds, ui.surnames(wide["player_name"]), event_key)
    ui.show_all_button(state, f"title_list_{event_key}", len(wide), TITLE_TOP)
    notes = "Round by round: the chance to reach each round, in % (R2 = second round, QF, SF, F = final)."
    out = preds.loc[preds["round_name"] == "Winner", "player_name"].nunique() - len(wide)
    if mode == "live" and out > 0:
        notes += f" Players still in the draw; {out} are already out."
    if (wide["source"] != "pi_model").any():
        notes += " * Not in the top 150: strength estimated from Elo, or a default without data."
    st.caption(notes)


def _momentum(as_of) -> pd.DataFrame:
    """PI change over the 3 months before `as_of`, from the monthly PI snapshots (each computed only from earlier
    matches, so backtests do not look ahead)."""
    hist = data.table("performance_index")
    if hist.empty:
        return pd.DataFrame(columns=["player_key", "pi_change"])
    when = pd.to_datetime(hist["as_of_date"])
    now_d = when[when <= pd.Timestamp(as_of)].max()
    then_d = when[when <= now_d - pd.DateOffset(months=RISING_MONTHS)].max() if pd.notna(now_d) else pd.NaT
    if pd.isna(now_d) or pd.isna(then_d):
        return pd.DataFrame(columns=["player_key", "pi_change"])
    now = hist[when == now_d][["player_key", "pi"]]
    then = hist[when == then_d][["player_key", "pi"]].rename(columns={"pi": "pi_then"})
    m = now.merge(then, on="player_key")
    return m.assign(pi_change=m["pi"] - m["pi_then"])[["player_key", "pi_change"]]


def _short_round(name: str) -> str:
    """'Quarter-finals' -> 'QF', 'First round' -> '1st round'."""
    ordinals = {"First": "1st", "Second": "2nd", "Third": "3rd", "Fourth": "4th", "Fifth": "5th"}
    first, _, rest = name.partition(" ")
    return {"Quarter-finals": "QF", "Semi-finals": "SF"}.get(name, f"{ordinals[first]} {rest}" if first in ordinals else name)


def _result(name: str, draw: pd.DataFrame, mode: str, seed) -> str:
    """How far the player got: Champion, Runner-up, Out in QF; Still in during a live event; the seed before it."""
    if mode == "pre-tournament" or draw.empty:
        return f"seed {_seed(seed).strip('()')}" if _seed(seed) else "unseeded"
    played = draw[(draw["player_a"] == name) | (draw["player_b"] == name)].sort_values("round_order")
    if played.empty:
        return ""
    last, final = played.iloc[-1], draw["round_order"].max()
    if _name(last.winner) == name:
        return "🏆 Champion" if last.round_order == final else f"Still in · next {_short_round(_next_round(draw, last))}"
    if _name(last.winner):
        return "Runner-up" if last.round_order == final else f"Out in {_short_round(last.round_name)}"
    return f"Still in · {_short_round(last.round_name)}"


def _next_round(draw: pd.DataFrame, match) -> str:
    later = draw[draw["round_order"] > match.round_order].sort_values("round_order")
    return later["round_name"].iloc[0] if len(later) else match.round_name


def _player_card(photos: dict, name: str, tag: str, main: str, main_color: str, detail: str) -> str:
    """A card: photo, name with a tag, then the key number and a detail on one line (it wraps on a phone); three in a
    row on a desktop (ui.CSS .pc-grid)."""
    return (f"<div class='pc-card' style='display:flex;align-items:center;gap:10px;border:1px solid {ui.GRID};"
            f"border-radius:10px'>{_avatar(photos, name, 36)}<div style='min-width:0;line-height:1.35'>"
            f"<div><b>{escape(name)}</b> <span style='color:{ui.TEXT_2};font-size:0.82em'>{escape(tag)}</span></div>"
            f"<div style='font-size:0.85em;display:flex;flex-wrap:wrap;gap:0 10px'>"
            f"<b style='color:{main_color};white-space:nowrap'>{main}</b>"
            f"<span style='color:{ui.TEXT_2};white-space:nowrap'>{detail}</span></div></div></div>")


def _on_the_rise(preds: pd.DataFrame, draw: pd.DataFrame, mode: str, photos: dict) -> None:
    """Upcoming and live events: the biggest PI gains over the 3 months before the event."""
    st.subheader("On the rise")
    winners = preds[preds["round_name"] == "Winner"].dropna(subset=["player_key"])
    cand = winners.merge(_momentum(preds["as_of"].iloc[0]), on="player_key")
    rising = cand.nlargest(3, "pi_change")
    if rising.empty:
        st.caption("Not enough PI history for the players in this draw.")
        return
    cards = "".join(_player_card(photos, r.player_name, _result(r.player_name, draw, mode, r.seed),
                                 f"{'▲' if r.pi_change >= 0 else '▼'} {r.pi_change:+.2f} PI in {RISING_MONTHS} months",
                                 ui.WIN if r.pi_change >= 0 else ui.LOSS,
                                 f"title chance {ui.pct(r.p_reach, 1)}") for r in rising.itertuples())
    st.markdown(f"<div class='pc-grid'>{cards}</div>", unsafe_allow_html=True)


def _beat_the_odds(preds: pd.DataFrame, draw: pd.DataFrame, photos: dict) -> None:
    """Finished events: outsiders (not among the model's favourites) who reached at least the quarter-finals,
    the least likely runs first."""
    st.subheader("Beat the odds")
    first, last = preds["round_order"].min(), preds["round_order"].max()
    title = preds[preds["round_order"] == last]
    favourites = set(title.nlargest(max(OUTSIDER_FAVOURITES, title["player_name"].nunique() // 8), "p_reach")["player_name"])
    last_eight = last - 3  # Winner, Final, Semi-finals, Quarter-finals
    reached = {}
    for m in draw.itertuples():
        for name in (_name(m.player_a), _name(m.player_b)):
            if name:
                reached[name] = max(reached.get(name, first), m.round_order + (1 if _name(m.winner) == name else 0))
    rows = []
    for name, r in reached.items():
        p_here = preds.loc[(preds["player_name"] == name) & (preds["round_order"] == r), "p_reach"]
        if name not in favourites and r >= last_eight and len(p_here) and p_here.iloc[0] < OUTSIDER_MAX_CHANCE:
            rank = int((title["p_reach"] > title.loc[title["player_name"] == name, "p_reach"].max()).sum()) + 1
            rows.append({"player_name": name, "p_here": float(p_here.iloc[0]), "rank": rank})
    best = pd.DataFrame(rows).nsmallest(3, "p_here") if rows else pd.DataFrame()
    if best.empty:
        st.caption("No outsider reached the quarter-finals: the favourites dominated.")
        return
    cards = "".join(_player_card(photos, " ".join(r.player_name.split()),
                                 _result(r.player_name, draw, "backtest", None),
                                 f"{ui.pct(r.p_here, 0 if r.p_here >= 0.1 else 1)} chance to get this far", ui.WIN,
                                 f"model's #{r.rank} favourite")
                    for r in best.itertuples())
    st.markdown(f"<div class='pc-grid'>{cards}</div>", unsafe_allow_html=True)
    st.caption(f"Outsiders (not in the model's top {OUTSIDER_FAVOURITES}) who reached the quarter-finals or further.")


# ----------------------------------------------------------------------------------------------- bracket

def _format(m) -> str:
    return f"first to {int(m.first_to)} {m.unit}" if pd.notna(m.first_to) else ""


def _bracket_box(m, short: dict, final: bool = False, projected: tuple = (None, None)) -> str:
    """One match: surname, the model's pre-match chance (small) and the score; the winner's row in green (with a
    trophy in the final). A spot not decided yet shows the most likely player in grey italics, without a number:
    their chance to get there is not a match chance, and two of them next to each other would not add up to 100 %
    (`projected` = (name, chance) per side)."""
    empty = pd.Series({"player_a": None, "player_b": None, "winner": None, "walkover": False, "score_a": None,
                       "score_b": None, "p_a": float("nan"), "seed_a": None, "seed_b": None, "avg_a": None,
                       "avg_b": None, "first_to": float("nan"), "unit": None})
    m = empty if m is None else m
    winner = _name(m.winner)
    played = winner is not None
    rows = []
    for name, score, p, proj in ((_name(m.player_a), m.score_a, m.p_a, projected[0]),
                                 (_name(m.player_b), m.score_b, 1 - m.p_a, projected[1])):
        if not name and proj:
            rows.append((short.get(proj[0], proj[0]), "", "", False, False, True))  # no %: see the docstring
            continue
        won = played and name == winner
        score_txt = ("w/o" if won else "") if m.walkover is True else (ui.num(score, 0) if played else "")
        p_txt = ui.pct(p) if name and pd.notna(p) else ""
        label = (short.get(name, name) + (" 🏆" if final and won else "")) if name else "TBD"
        rows.append((label, p_txt, score_txt, won, played, False))
    # Three looks: played (solid, winner in green), upcoming (both players known: blue frame and a label),
    # projected (a spot still open: dashed frame, the model's most likely player in grey italics).
    upcoming = not played and all(not r[5] and r[0] != "TBD" for r in rows)
    projected_box = any(r[5] for r in rows)
    html = (f"<div style='font-size:0.68em;font-weight:700;letter-spacing:.06em;color:{ui.SERIES[0]};"
            f"padding:3px 8px 0'>UPCOMING</div>") if upcoming else ""
    for i, (name, p, score, won, played_row, proj) in enumerate(rows):
        if won:
            style = f"background:rgba(12,163,12,.16);border-left:3px solid {ui.WIN};color:{ui.TEXT};font-weight:700"
        elif proj:
            style = f"border-left:3px solid transparent;color:{ui.TEXT_2};font-style:italic"
        else:
            style = (f"border-left:3px solid transparent;"
                     f"color:{ui.TEXT_2 if played_row or name == 'TBD' else ui.TEXT}")
        sep = f"border-top:1px solid {ui.GRID};" if i else ""
        html += (f"<div style='display:flex;align-items:center;gap:6px;padding:4px 8px;{sep}{style}'>"
                 f"<span style='flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis'>{escape(name)}</span>"
                 f"<span style='font-size:0.75em;color:{ui.TEXT_2};font-weight:400;font-style:normal'>{p}</span>"
                 f"<span style='min-width:22px;text-align:right'>{score}</span></div>")
    if upcoming:
        frame = f"border:1.5px solid {ui.SERIES[0]};background:#1f2733"
    elif projected_box or not played:
        frame = f"border:1.5px dashed {ui.GRID};background:transparent"
    else:
        frame = f"border:1px solid {ui.GRID};background:#222220"
    return (f"<div style='{frame};border-radius:6px;font-size:0.88em;margin:5px 0;overflow:hidden;"
            f"flex-shrink:0'>{html}</div>")


def _projector(preds: pd.DataFrame):
    """For a spot not decided yet: the player most likely to reach it and that chance. Player draw position s plays
    match s // 2^k in the k-th round after the first; side A holds the first half of that section."""
    first = preds["round_order"].min()
    slots = preds[preds["round_order"] == first][["slot", "player_name"]]
    reach = preds.pivot_table(index="player_name", columns="round_order", values="p_reach")

    def best(order: int, match: int, side: int):
        width = 2 ** (order - first)
        lo = (2 * match + side) * width
        names = slots[(slots["slot"] >= lo) & (slots["slot"] < lo + width)]["player_name"]
        if names.empty or order not in reach.columns:
            return None
        r = reach.reindex(names)[order].dropna()
        return (r.idxmax(), float(r.max())) if len(r) else None
    return best


def _bracket(matches: pd.DataFrame, preds: pd.DataFrame) -> None:
    """The last rounds as a bracket: a match in slot i feeds slot i // 2 of the next round."""
    orders = sorted(matches["round_order"].unique())[-BRACKET_ROUNDS:]
    short = ui.surnames(pd.concat([matches["player_a"], matches["player_b"], preds["player_name"]]))
    best = _projector(preds)
    height = 2 ** (len(orders) - 1) * BRACKET_SLOT_PX
    # On a phone two rounds fit the screen: the strip swipes through all of them (snapping to a round) and opens at
    # the first round that is not finished (a finished event: the last two).
    open_k = [k for k, o in enumerate(orders)
              if not matches.loc[matches["round_order"] == o, "winner"].map(_name).notna().all()]
    first_shown = open_k[0] if open_k else max(0, len(orders) - 2)
    cols, any_projected = [], False
    for k, order in enumerate(orders):
        rnd = matches[matches["round_order"] == order].drop_duplicates("slot").set_index("slot")
        boxes = ""
        for i in range(2 ** (len(orders) - 1 - k)):
            m = rnd.loc[i] if i in rnd.index else None
            projected = tuple(best(order, i, side) if m is None or not _name(m[f"player_{ab}"]) else None
                              for side, ab in ((0, "a"), (1, "b")))
            any_projected |= any(projected)
            boxes += _bracket_box(m, short, k == len(orders) - 1, projected)
        cols.append(f"<div class='br-col{' scroll-here' if k == first_shown and k else ''}' "
                    f"style='flex:1 0 165px;display:flex;flex-direction:column;scroll-snap-align:start;"
                    f"scroll-snap-stop:always'>"
                    f"<div style='text-align:center;color:{ui.TEXT_2};font-size:0.8em;margin-bottom:4px'>"
                    f"{escape(matches.loc[matches['round_order'] == order, 'round_name'].iloc[0])}</div>"
                    f"<div class='br-body' style='height:{height}px;display:flex;flex-direction:column;"
                    f"justify-content:space-around;transition:height .2s'>{boxes}</div></div>")
    sw = "display:inline-block;width:14px;height:10px;border-radius:3px;vertical-align:middle;margin-right:5px"
    legend = [f"<span><span style='{sw};background:rgba(12,163,12,.35);border-left:3px solid {ui.WIN}'></span>Played (winner)</span>",
              f"<span><span style='{sw};border:1.5px solid {ui.SERIES[0]};background:#1f2733'></span>Upcoming</span>"]
    if any_projected:
        legend.append(f"<span><span style='{sw};border:1.5px dashed {ui.TEXT_2}'></span><i>Not decided yet: the model's "
                      f"most likely player</i></span>")
    ui.html_block(f"<div style='display:flex;flex-wrap:wrap;gap:6px 18px;color:{ui.TEXT_2};font-size:0.8em;"
                  f"margin:0 0 8px'>{''.join(legend)}</div>"
                  f"<div class='h-scroll' data-slot='{BRACKET_SLOT_PX}' style='position:relative;display:flex;gap:14px;overflow-x:auto;overflow-y:hidden;"
                  f"scroll-snap-type:x mandatory;overscroll-behavior-x:contain;padding-bottom:6px'>{''.join(cols)}</div>",
                  key=f"bracket_{matches['wiki_title'].iloc[0]}_{matches['mode'].iloc[0]}")
    st.caption("The small % is the model's chance to win the match, before it is played. Every match with full "
               "names, day and averages: Match predictions below. On a phone, swipe sideways for the other rounds.")


def _estimates(preds: pd.DataFrame) -> dict[str, str]:
    """Players of this draw without a PI of their own (strength estimated from their Elo, or the low default) ->
    "est. PI 3.5": their strength on the PI scale. The scale's zero point (an average top-32 player) is read off
    the current PI table, where PI = 10 / (1 + e^-(strength - reference))."""
    if preds.empty or "source" not in preds.columns:
        return {}
    pi = data.current_pi()
    pi = pi[(pi["pi"] > 0) & (pi["pi"] < 10)] if len(pi) and "strength" in pi.columns else pd.DataFrame()
    if pi.empty:
        return {}
    reference = float((pi["strength"] - np.log(pi["pi"] / (10 - pi["pi"]))).median())
    est = preds[preds["source"].isin(["elo_estimate", "fallback"])].drop_duplicates("player_name")
    strength = est["base_strength"].fillna(est["strength"]) if "base_strength" in est.columns else est["strength"]
    return {name: f"est. PI {10 / (1 + np.exp(-(st_ - reference))):.1f}"
            for name, st_ in zip(est["player_name"], strength) if pd.notna(st_)}


def _match_card(m, photos: dict, est: dict | None = None, pi_alone: bool = False) -> str:
    """A compact card: one row per player (photo, name, and at the right the chance, or the score once played), then
    the pre-match chance as a thin bar; a played match shows its pre-match numbers over the bar. The photo's ring
    has the player's colour in the bar (blue on top, orange below). est: a player without a PI shows the estimate
    from their Elo next to the name ("est. PI 3.5"). pi_alone: the chances from the PIs alone, without the form at
    this event (the card's form line stays)."""
    est = est or {}
    winner = _name(m.winner)
    played = winner is not None

    def row(name, seed, score, chance, ring):
        name = _name(name)
        if not name:
            return f"<div class='mc-row' style='color:{ui.TEXT_2}'>TBD</div>"
        won = played and name == winner
        right = (("w/o" if won else "") if m.walkover is True else ui.num(score, 0)) if played else ui.pct(chance)
        return (f"<div class='mc-row' style='color:{ui.TEXT if won or not played else ui.TEXT_2};"
                f"font-weight:{700 if won else 400}'>"
                f"{ui.avatar(photos.get(ui.name_key(name)), 26, name=name, ring=ring)}<span class='mc-name'>{escape(name)} "
                f"<span style='color:{ui.TEXT_2};font-weight:400;font-size:0.82em'>{_seed(seed)}</span>"
                + (f" <span class='mc-est'>{est[name]}</span>" if name in est else "") + "</span>"
                f"<span style='color:{ui.WIN if won else (ui.TEXT_2 if played else ui.TEXT)};font-weight:700'>"
                f"{right}</span></div>")

    p = m.p_a if pd.notna(m.p_a) else None
    if pi_alone and _has_form(m):
        p = float(m.p_a_pi)
    chance = ""
    if p is not None:  # an open match has its chances next to the names; a played one keeps them over the bar
        chance = ((f"<div style='display:flex;justify-content:space-between;align-items:baseline;margin-top:6px;"
                   f"font-size:0.85em'><b style='color:{ui.TEXT_2}'>{ui.pct(p)}</b>"
                   f"<span style='color:{ui.TEXT_2};font-size:0.85em'>before the match</span>"
                   f"<b style='color:{ui.TEXT_2}'>{ui.pct(1 - p)}</b></div>") if played else "") + (
                  f"<div style='display:flex;height:6px;border-radius:3px;overflow:hidden;gap:2px;"
                  f"margin-top:{2 if played else 6}px'>"
                  f"<div style='width:{round(100 * p)}%;background:{ui.SERIES[0]}'></div>"
                  f"<div style='flex:1;background:{ui.SERIES[1]}'></div></div>")
    return (f"<div style='border:1px solid {ui.GRID};border-radius:10px;padding:8px 10px;background:#20201f'>"
            + row(m.player_a, m.seed_a, m.score_a, p, ui.SERIES[0])
            + row(m.player_b, m.seed_b, m.score_b, 1 - p if p is not None else None, ui.SERIES[1]) + chance
            + _form_line(m) + "</div>")


FORM_SHOWN = 0.05  # average points: below this the form changed nothing worth a line


def _has_form(m) -> bool:
    """A running event's match where the form at this event moved the chance (the card shows how much)."""
    f_a, f_b, p_pi = (getattr(m, c, None) for c in ("form_a", "form_b", "p_a_pi"))
    return (pd.notna(p_pi) and pd.notna(f_a) and pd.notna(f_b) and pd.notna(m.p_a)
            and max(abs(float(f_a)), abs(float(f_b))) >= FORM_SHOWN)


def _form_line(m) -> str:
    """Under the bar: each player's form at this event (average points above or below the usual level, shrunk as in
    the model)."""
    if not _has_form(m):
        return ""
    def one(name, f):
        f = float(f)
        color = ui.WIN if f >= FORM_SHOWN else (ui.LOSS if f <= -FORM_SHOWN else ui.TEXT_2)
        shown = f"{f:+.1f}" if abs(f) >= FORM_SHOWN else "0.0"  # no "-0.0"
        return f"{escape(_name(name).split(' ', 1)[-1])} <b style='color:{color}'>{shown}</b>"
    return (f"<div style='margin-top:6px;font-size:0.78em;color:{ui.TEXT_2}'>"
            f"Form here: {one(m.player_a, m.form_a)} · {one(m.player_b, m.form_b)}</div>")


def _upcoming_info() -> dict:
    """Upcoming matches (date, both PIs, head-to-head record) by the pair of names, for the match cards."""
    up = data.table("upcoming_matches")
    return {frozenset((r.player_a_name, r.player_b_name)): r for r in up.itertuples()} if len(up) else {}


def _round_status(rnd: pd.DataFrame) -> str:
    played = int(_known(rnd["winner"]).sum())
    if played == len(rnd):
        return "played"
    if played:
        return f"{played} of {len(rnd)} played"
    return "next" if (_known(rnd["player_a"]) & _known(rnd["player_b"])).any() else "not decided yet"


def _match_details(matches: pd.DataFrame, photos: dict, event_key: str, info: dict,
                   est: dict | None = None) -> None:
    """One round at a time, the final first; opens on the round being played (finished events: the final).
    info: upcoming matches by pair of names; their day goes into the round's chips."""
    # The final at the top, the first round at the bottom (like the tournament list: the latest first).
    rounds = (matches[["round_order", "round_name", "first_to", "unit"]].drop_duplicates("round_order")
              .sort_values("round_order", ascending=False))
    status = [_round_status(matches[matches["round_order"] == o]) for o in rounds["round_order"]]
    icon = {"played": "✅"}
    labels = [f"{icon.get(x, '🔴' if ' of ' in x else '🗓️')} {r.round_name} · {x}"
              for r, x in zip(rounds.itertuples(), status)]
    # Open on the earliest round still to finish (the lowest one in the list); a finished event on the final.
    current = max((i for i, x in enumerate(status) if x == "next" or " of " in x), default=0)
    link = st.session_state.get("deeplink", "").split("|")
    scroll = len(link) == 4 and f"{link[0]}_{link[1]}" == event_key
    if scroll:  # a click on a latest disagreement in the card: that round, its winner, the played matches
        del st.session_state["deeplink"]
        order = int(link[2])
        if order in list(rounds["round_order"]):
            st.session_state[f"draw_round_{event_key}"] = list(rounds["round_order"]).index(order)
            st.session_state[f"draw_player_{event_key}_{order}"] = link[3]
            st.session_state[f"draw_view_{event_key}_{order}"] = "played"
        ui.clickable_html("", key="mp_scroll", scroll=True)
    c_round, c_player = st.columns([3, 2])
    choice = c_round.selectbox("Round", range(len(labels)), index=current, format_func=lambda i: labels[i],
                               filter_mode=None, key=f"draw_round_{event_key}")  # own default per event
    rnd = matches[matches["round_order"] == rounds["round_order"].iloc[choice]].sort_values("slot")
    r = rounds.iloc[choice]
    shown = [m for m in rnd.itertuples() if _name(m.player_a) and _name(m.player_b)]
    names = sorted({_name(x) for m in shown for x in (m.player_a, m.player_b)})
    # as the Player Profile picker: suggestions only after the first letter (ui.CSS), a pick on the first click
    pick = c_player.selectbox("Player", names, index=None, placeholder="Type a name…",
                              key=f"draw_player_{event_key}_{r.round_order}")
    if pick:
        shown = [m for m in shown if pick in (_name(m.player_a), _name(m.player_b))]
    days = sorted({pd.Timestamp(u.start_time).normalize() for m in shown
                   if (u := info.get(frozenset((_name(m.player_a), _name(m.player_b))))) is not None})
    # The round's key facts with an icon each (when, the format): how far it is, is in the round picker already.
    facts = ([f"🗓️ {', '.join(f'{d:%a %d %b}' for d in days)}"] if days else []) \
        + ([f"🎯 First to {int(r.first_to)} {r.unit}"] if pd.notna(r.first_to) else [])
    facts_html = ("<div class='mc-facts' style='display:flex;flex-wrap:wrap;justify-content:flex-end;gap:4px 18px'>"
                  + "".join(f"<span style='color:{ui.TEXT};font-size:0.9em;font-weight:600;white-space:nowrap'>"
                            f"{escape(f)}</span>" for f in facts) + "</div>") if facts else ""
    if shown:  # early rounds: narrow cards, three or more per row; the last rounds: two per row; phones: one
        grid = "mc-grid-2" if len(rnd) <= 4 else "mc-grid"
        # Two groups behind a switch (as Rank by on Rankings): the matches still to play, the next one first, and the
        # played ones; it opens on the matches still to play while there are any.
        played = [m for m in shown if _known(pd.Series([m.winner])).iloc[0]]
        start = {id(m): getattr(info.get(frozenset((_name(m.player_a), _name(m.player_b)))), "start_time", None)
                 for m in shown}
        open_ = sorted((m for m in shown if m not in played),
                       key=lambda m: (pd.Timestamp(start[id(m)]) if start[id(m)] is not None and pd.notna(start[id(m)])
                                      else pd.Timestamp.max, m.slot))
        group = open_ or played
        # One row under the pickers: the switches on the left, the round's facts on the right (stacked on a phone).
        has_form = any(_has_form(m) for m in shown)
        if has_form:
            c_view, c_chance, c_facts = st.columns([3, 2, 2], vertical_alignment="center")
        else:
            (c_view, c_facts), c_chance = st.columns([3, 2], vertical_alignment="center"), None
        if open_ and played:
            counts = {"open": len(open_), "played": len(played)}
            names = {"open": "Still to play", "played": "Played"}
            view = c_view.segmented_control("Matches", list(counts), default="open", label_visibility="collapsed",
                                            format_func=lambda k: f"{names[k]} · {counts[k]}",
                                            key=f"draw_view_{event_key}_{r.round_order}") or "open"
            group = open_ if view == "open" else played
        pi_alone = False
        if has_form:  # the chances with the form at this event (as the model plays them) or from the PIs alone
            pi_alone = c_chance.segmented_control(
                "Chances", ["form", "pi"], default="form", label_visibility="collapsed",
                format_func={"form": "With form", "pi": "PI alone"}.get, key=f"draw_chance_{event_key}") == "pi"
        if facts_html:
            c_facts.markdown(facts_html, unsafe_allow_html=True)
        st.markdown(f"<div class='{grid}'>{''.join(_match_card(m, photos, est, pi_alone) for m in group)}</div>",
                    unsafe_allow_html=True)
        shown_est = any(_name(x) in (est or {}) for m in group for x in (m.player_a, m.player_b))
        shown_form = any(_has_form(m) for m in group)
        st.caption("Chances in this round's format. The ring around each photo shows the player's colour in the bar."
                   + (" est. PI: a player without a PI of their own (outside the top 150 or too few major matches), "
                      "estimated from their Elo rating at PDC events; see Methodology." if shown_est else "")
                   + (" Form here: the player's 3-dart average in their earlier matches of this event against their "
                      "usual level, in average points; one match counts a third, two a half (see Methodology)."
                      if shown_form else "")
                   + (" PI alone: the chances without the form, from the two PIs only." if pi_alone else ""))
    else:
        if facts_html:
            st.markdown(facts_html.replace("flex-end", "flex-start"), unsafe_allow_html=True)
        st.caption("The players of this round are not known yet; the road to the final below shows who is most likely.")


# ------------------------------------------------------------------------------------- upcoming, season

def _season(cal: pd.DataFrame) -> None:
    if cal.empty:
        st.info("No calendar yet.")
        return
    seasons = sorted(cal["season"].dropna().unique(), reverse=True)
    season = st.selectbox("Season", seasons, index=0, key="season", filter_mode=None)
    rows = cal[cal["season"] == season].copy()
    # Upcoming first, then newest to oldest; events without dates yet go to the top.
    rows["_when"] = pd.to_datetime(rows["start_date"]).fillna(pd.to_datetime(rows["end_date"]))
    rows = rows.sort_values("_when", ascending=False, na_position="first")
    icon = {"completed": "✅ completed", "in progress": "🔴 in progress", "upcoming": "🗓️ upcoming", "date unknown": "❔ date unknown"}
    rows["Status"] = rows["status"].map(icon)
    rows["Dates"] = [f"{pd.Timestamp(s):%d %b} – {pd.Timestamp(e):%d %b %Y}" if pd.notna(s) and pd.notna(e)
                     else (f"{pd.Timestamp(e):%d %b %Y}" if pd.notna(e) else "–") for s, e in zip(rows.start_date, rows.end_date)]
    rows["Winner"] = [f"{w} ({ui.num(a, 2)})" if w and pd.notna(a) else (w or "–") for w, a in zip(rows.winner_name, rows.winner_avg)]
    rows["Predictions"] = rows["has_draw"].map({True: "✓ draw", False: ""})
    st.dataframe(rows[["tournament_name", "Dates", "Status", "Winner", "Predictions"]].rename(columns={"tournament_name": "Major"}),
                 hide_index=True, width="stretch",
                 column_config={"Major": st.column_config.TextColumn("Major", width=270),
                                "Dates": st.column_config.TextColumn("Dates", width=150),
                                "Status": st.column_config.TextColumn("Status", width=125),
                                "Winner": st.column_config.TextColumn("Winner", width=270),
                                "Predictions": st.column_config.TextColumn("Predictions", width=95)})
    st.caption("✓ draw = title chances and the bracket are available.")


def render() -> None:
    st.title("🏆 Tournament Overview")
    cal, preds = data.table("majors_calendar"), data.table("tournament_predictions")
    if len(cal):
        nxt = cal[cal["status"].isin(["in progress", "upcoming"])].sort_values("start_date").head(1)
        if len(nxt):
            n = nxt.iloc[0]
            when = _date_range(n.start_date, n.end_date)
            st.caption(f"{'🔴 Now' if n.status == 'in progress' else '🗓️ Next major'}: **{n.tournament_name}** · {when}"
                       + ("" if n.has_draw else " · predictions appear once the draw is published"))

    tab_pred, tab_season = st.tabs(["Predictions", "Season calendar"])
    with tab_pred:
        events = _events(preds if len(preds) else pd.DataFrame(columns=["wiki_title", "mode"]), cal)
        ev = None
        if not events:
            st.info("No majors in the calendar yet.")
        else:
            # filter_mode=None: pick from the list only, no typing (on a phone no keyboard, so the list opens downwards)
            if st.session_state.get("deeplink"):  # a click on a latest disagreement: open its event
                title, mode = st.session_state["deeplink"].split("|")[:2]
                k = next((k for k, e in enumerate(events) if e["title"] == title and e["mode"] == mode), None)
                if k is None:
                    del st.session_state["deeplink"]
                else:
                    st.session_state["event"] = k
            i = st.selectbox("Tournament", range(len(events)), index=_default_event(events), key="event", filter_mode=None,
                             format_func=lambda k: events[k]["label"])
            ev = events[i]
            if ev["mode"] == NO_DRAW:
                when = (f"It starts on {_date(ev['start'])}. " if ev["start"] is not None and pd.notna(ev["start"])
                        else "The dates are not confirmed yet. ")
                st.info(f"**{ev['name']}**: the draw is not published yet. {when}Title chances, the "
                        "bracket and match predictions appear here automatically once it is, usually a few days "
                        "before the first match.")
                ev = None
        if ev is not None:
            pr = preds[(preds["wiki_title"] == ev["title"]) & (preds["mode"] == ev["mode"])]
            dm = data.table("tournament_draw_matches")
            draw = dm[(dm["wiki_title"] == ev["title"]) & (dm["mode"] == ev["mode"])]
            photos = _photos()
            # The model's card over the whole width, then the surprises, the chances, the draw and match by match.
            _header(ev, pr, draw, cal)  # its frame sets it apart: no divider before the next section
            if ev["mode"] == "backtest":
                _beat_the_odds(pr, draw, photos)
            else:
                _on_the_rise(pr, draw, ev["mode"], photos)
            ui.section_divider()
            _chance_lists(pr, ev["mode"], photos, f"{ev['title']}_{ev['mode']}")
            ui.section_divider()
            if draw.empty:
                st.info("The draw is not published yet.")
            else:
                late = draw["round_order"].nunique() > BRACKET_ROUNDS
                st.subheader("Road to the final" if late else "The draw")
                _bracket(draw, pr)
                ui.section_divider()
                st.subheader("Match predictions")
                _match_details(draw, photos, f"{ev['title']}_{ev['mode']}", _upcoming_info(), _estimates(pr))
    with tab_season:
        _season(cal)
