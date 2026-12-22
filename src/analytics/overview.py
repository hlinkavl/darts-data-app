"""Tournament Overview tables: season calendar, draw predictions / backtests, upcoming match cards.

Pure pandas, shared by the Databricks notebook 06_tournaments and the local app snapshot.
"""

from collections.abc import Callable
from datetime import date

import numpy as np
import pandas as pd

from . import bracket, calendar, tournament
from .formats import match_probability


def season_calendar(pages: pd.DataFrame, events: pd.DataFrame, majors: dict, today: date) -> tuple[pd.DataFrame, dict]:
    """Majors with dates (Wikipedia infobox), status and winners (results data), plus the parsed draws by title.

    pages: title, wikitext (pages that exist). events: tournament_key, event_date, winner_name, winner_avg (majors).
    """
    rows, draws = [], {}
    for page in pages.itertuples():
        found = calendar.match_major(page.title, majors)
        if not found:
            continue
        key, edition = found
        start, end = calendar.infobox_dates(page.wikitext)
        draw = bracket.build_draw(page.title, page.wikitext)
        if draw:
            draws[page.title] = draw
        rows.append({"tournament_key": key, "tournament_name": majors[key]["name"], "edition": edition,
                     "wiki_title": page.title, "start_date": pd.Timestamp(start) if start else pd.NaT,
                     "end_date": pd.Timestamp(end) if end else pd.NaT, "has_draw": draw is not None,
                     "winner_name": draw.rounds[-1].matches[0].winner if draw else None, "winner_avg": np.nan})
    cal = pd.DataFrame(rows, columns=["tournament_key", "tournament_name", "edition", "wiki_title", "start_date",
                                      "end_date", "has_draw", "winner_name", "winner_avg"])

    # Winners from the results data (final date within the event dates); majors without a page come from there alone.
    events = events.assign(event_date=pd.to_datetime(events["event_date"]))
    extra = []
    for ev in events[events["event_date"] >= pd.Timestamp(today.year - 1, 1, 1)].itertuples():
        hit = cal.index[(cal.tournament_key == ev.tournament_key) & (cal.start_date <= ev.event_date)
                        & (cal.end_date >= ev.event_date)]
        if len(hit):
            if ev.winner_name:
                cal.loc[hit, ["winner_name", "winner_avg"]] = [ev.winner_name, ev.winner_avg]
        elif ev.tournament_key in majors:
            extra.append({"tournament_key": ev.tournament_key, "tournament_name": majors[ev.tournament_key]["name"],
                          "edition": ev.event_date.year, "wiki_title": None, "start_date": pd.NaT,
                          "end_date": ev.event_date, "has_draw": False,
                          "winner_name": ev.winner_name or None, "winner_avg": ev.winner_avg})
    cal = pd.concat([cal, pd.DataFrame(extra)], ignore_index=True) if extra else cal

    # Majors of the current season with no data yet (no Wikipedia page, no results) still get a row.
    for key, m in majors.items():
        if not ((cal.tournament_key == key) & (cal.edition == today.year)).any():
            cal.loc[len(cal)] = {"tournament_key": key, "tournament_name": m["name"], "edition": today.year,
                                 "wiki_title": m["wiki"].format(year=today.year), "start_date": pd.NaT,
                                 "end_date": pd.NaT, "has_draw": False, "winner_name": None, "winner_avg": np.nan}

    today_ts = pd.Timestamp(today)
    cal["status"] = np.select([cal.end_date.isna(), cal.end_date < today_ts, cal.start_date <= today_ts],
                              ["date unknown", "completed", "in progress"], default="upcoming")
    cal["season"] = cal["edition"]
    return cal.sort_values("end_date", na_position="last").reset_index(drop=True), draws


# Version of the draw logic (name matching, strengths). Raise it when that changes, so the stored backtests of the
# active model are computed again once (2: names matched on letters only, Białecki and "Michael  Smith", Dec 2026;
# 3: players without a PI estimated from an Elo on PDC events only, 21 Dec 2026).
DRAW_LOGIC = 3
BACKTEST_TABLES = {"tournament_predictions": "predictions", "tournament_draw_matches": "draw_matches",
                   "tournament_backtest_matches": "bt_matches", "tournament_backtest_summary": "bt_summary"}


def event_form_now(player_matches: pd.DataFrame, level: pd.DataFrame, tournament_key, start) -> pd.Series:
    """The form at a running event (features.EVENT_FORM_SHRINK, as in the model): each player's 3-dart average in
    the event's matches played so far minus the usual level (level: player_key, avg_major), shrunk by n / (n + 2).
    Indexed by player_key."""
    from .features import EVENT_FORM_SHRINK
    pm = player_matches[(player_matches["tournament_key"] == tournament_key)
                        & (pd.to_datetime(player_matches["match_date"]) >= pd.Timestamp(start))
                        & player_matches["darts"].notna()]
    if pm.empty:
        return pd.Series(dtype=float)
    g = pm.groupby("player_key").agg(p=("points", "sum"), d=("darts", "sum"), n=("darts", "size"))
    lv = level.set_index("player_key")["avg_major"].reindex(g.index)
    form = (3 * g["p"] / g["d"] - lv) * g["n"] / (g["n"] + EVENT_FORM_SHRINK)
    return form.dropna()


def draw_outputs(cal: pd.DataFrame, draws: dict, players: pd.DataFrame, current: pd.DataFrame,
                 elo_latest: pd.DataFrame, strength_history: Callable[[], object], today: date,
                 previous: dict[str, pd.DataFrame] | None = None,
                 event_adjust: Callable[[object], pd.Series] | None = None,
                 beta_event: float | None = None) -> dict[str, pd.DataFrame]:
    """Simulations for every parsed draw: backtests for finished events (strengths as of the start date, from
    strength_history() built lazily), predictions for the others (current strengths; live if matches were played).

    current: player_key, strength (current PI model, major strength). elo_latest: player_key, elo.
    previous: the earlier output of the same model version; a finished event found there is reused as it is (a
    backtest only changes with the model), so a daily refresh does not simulate the past again.
    event_adjust: for a running event (a calendar row), each player's strength change from the form at this event
    (player_key -> log-odds); the rest of the draw is simulated with it. beta_event: its weight per average point;
    with it a running event's matches also get form_a / form_b (the form in average points, shrunk as in the model)
    and p_a_pi (the chance from the PIs alone).
    """
    history = None
    collected = {"predictions": [], "draw_matches": [], "bt_matches": [], "bt_summary": []}
    predictions, draw_matches, bt_matches, bt_summary = (collected[k] for k in collected)
    done = set()
    if previous is not None and len(previous.get("tournament_predictions", [])):
        prev = previous["tournament_predictions"]
        done = set(prev.loc[prev["mode"] == "backtest", "wiki_title"])
    for c in cal[cal.has_draw].itertuples():
        draw = draws[c.wiki_title]
        finished = draw.rounds[-1].matches[0].winner is not None
        meta = {"tournament_key": c.tournament_key, "tournament_name": c.tournament_name, "edition": c.edition,
                "wiki_title": c.wiki_title}
        if finished and c.wiki_title in done:
            for table, key in BACKTEST_TABLES.items():
                df = previous.get(table)
                if df is not None and len(df):
                    rows = df[df["wiki_title"] == c.wiki_title]
                    if "mode" in rows.columns:
                        rows = rows[rows["mode"] == "backtest"]
                    if key == "draw_matches":
                        collected[key].extend(rows.to_dict("records"))
                    else:
                        collected[key].append(rows)
            continue
        if finished:
            if pd.isna(c.start_date):
                continue
            history = history or strength_history()
            strengths, elo_now = history.at(c.start_date)
            mode, as_of = "backtest", c.start_date
        else:
            strengths, elo_now = current[["player_key", "strength"]], elo_latest
            played = any(m.winner for r in draw.rounds for m in r.matches)
            mode, as_of = ("live" if played else "pre-tournament"), pd.Timestamp(today)

        slots = tournament.draw_strengths(draw, players, strengths, elo_now)
        slots["base_strength"] = slots["strength"]
        if mode == "live" and event_adjust is not None:
            adjust = event_adjust(c)
            if adjust is not None and len(adjust):
                slots["strength"] = slots["strength"] + slots["player_key"].map(adjust).fillna(0.0).to_numpy()
        sim = tournament.simulate(draw, slots, fix_played=(mode == "live"))
        seeds = [s for m in draw.rounds[0].matches for s in (m.seed_a, m.seed_b)]
        sim = sim.merge(slots[["slot", "player_key", "strength", "source"]
                              + (["base_strength"] if mode != "backtest" else [])], on="slot")
        if mode != "backtest" and "avg_major" in current.columns:
            # the level the form at this event is measured against (see prematch_chances)
            level = current.drop_duplicates("player_key").set_index("player_key")["avg_major"]
            sim["form_level"] = sim["player_key"].map(level)
        sim["seed"] = sim["slot"].map(dict(enumerate(seeds)))
        predictions.append(sim.assign(mode=mode, as_of=as_of, **meta))

        s = dict(zip(slots.player_name, slots.strength))
        base = dict(zip(slots.player_name, slots.base_strength))
        with_form = mode == "live" and bool(beta_event)
        for r, rnd in enumerate(draw.rounds):
            for m in rnd.matches:
                p_a = p_pi = f_a = f_b = None
                if m.player_a in s and m.player_b in s:
                    p_a = match_probability(1 / (1 + np.exp(-(s[m.player_a] - s[m.player_b]))),
                                            rnd.first_to or 6, rnd.unit or "legs")
                    if with_form:
                        p_pi = match_probability(1 / (1 + np.exp(-(base[m.player_a] - base[m.player_b]))),
                                                 rnd.first_to or 6, rnd.unit or "legs")
                        f_a = (s[m.player_a] - base[m.player_a]) / beta_event
                        f_b = (s[m.player_b] - base[m.player_b]) / beta_event
                draw_matches.append({**meta, "mode": mode, "round_order": r + 1, "round_name": rnd.name,
                                     "first_to": rnd.first_to, "unit": rnd.unit, "slot": m.slot,
                                     "player_a": m.player_a, "player_b": m.player_b, "seed_a": m.seed_a,
                                     "seed_b": m.seed_b, "score_a": m.score_a, "score_b": m.score_b,
                                     "avg_a": m.avg_a, "avg_b": m.avg_b, "winner": m.winner,
                                     "walkover": m.walkover, "p_a": p_a, "p_a_pi": p_pi, "form_a": f_a,
                                     "form_b": f_b})
        if finished:
            bt = tournament.backtest_matches(draw, slots)
            bt_matches.append(bt.assign(**meta))
            bt_summary.append(tournament.backtest_summary(bt, sim, draw).assign(**meta))

    out = {}
    if predictions:
        out["tournament_predictions"] = pd.concat(predictions, ignore_index=True)
        out["tournament_draw_matches"] = pd.DataFrame(draw_matches)
    if bt_matches:
        out["tournament_backtest_matches"] = pd.concat(bt_matches, ignore_index=True)
        out["tournament_backtest_summary"] = pd.concat(bt_summary, ignore_index=True)
    return out


def add_oom_ranks(draw_matches: pd.DataFrame, cal: pd.DataFrame, rankings: pd.DataFrame,
                  players: pd.DataFrame) -> pd.DataFrame:
    """oom_a / oom_b: both players' PDC Order of Merit rank before the event's first match (the latest ranking
    before its start date; an event that has not started: the latest one), NaN = not in the ranking. The app compares
    the model's picks with the ranking's (the higher-ranked player) on the same matches. Cheap, so it is recomputed
    for every event on every run, reused backtests included."""
    out = draw_matches.copy()
    out["oom_a"], out["oom_b"] = np.nan, np.nan
    if out.empty or rankings.empty:
        return out
    by_name = bracket.name_index(players, set(rankings["player_key"]))
    r = rankings.dropna(subset=["rank"]).assign(snapshot_date=lambda d: pd.to_datetime(d["snapshot_date"]))
    starts = dict(zip(cal["wiki_title"], pd.to_datetime(cal["start_date"])))
    for title, idx in out.groupby("wiki_title").groups.items():
        start = starts.get(title)
        before = r[r["snapshot_date"] < start] if start is not None and pd.notna(start) else r
        snap = before if len(before) else r
        latest = snap[snap["snapshot_date"] == snap["snapshot_date"].max()]
        rank = dict(zip(latest["player_key"], latest["rank"]))
        for side in ("a", "b"):
            out.loc[idx, f"oom_{side}"] = out.loc[idx, f"player_{side}"].map(
                lambda n: rank.get(by_name.get(bracket.normalize_name(n))) if isinstance(n, str) and n else np.nan)
    out[["oom_a", "oom_b"]] = out[["oom_a", "oom_b"]].astype(float)
    return out


UPCOMING_COLUMNS = ["start_time", "event_title", "round_name", "is_major", "player_a_key", "player_a_name",
                    "player_b_key", "player_b_name", "pi_a", "pi_b", "pi_major_a", "pi_major_b",
                    "effective_average_a", "effective_average_b", "avg_major_a", "avg_major_b", "form_major_a", "form_major_b",
                    "p_a", "h2h_wins_a", "h2h_wins_b"]


def upcoming_cards(upcoming: pd.DataFrame, current: pd.DataFrame, elo_latest: pd.DataFrame,
                   results: pd.DataFrame) -> pd.DataFrame:
    """Cards for scheduled matches: PI of both players, P(A wins) in a typical match, head-to-head.

    current: player_key, strength, pi, pi_major, effective_average, avg_major, form_major. results: winner_key, loser_key.
    Untracked players get a strength estimated from their Elo; players without any data the 5th percentile.
    """
    if upcoming.empty:
        return pd.DataFrame(columns=UPCOMING_COLUMNS)
    tracked = current.set_index("player_key")
    slope, intercept = np.polyfit(*current.merge(elo_latest, on="player_key")[["elo", "strength"]].to_numpy().T, 1)
    elo_map = dict(zip(elo_latest.player_key, elo_latest.elo))

    def strength_of(key):
        if key in tracked.index:
            return tracked.at[key, "strength"]
        if key in elo_map:
            return intercept + slope * elo_map[key]
        return current["strength"].quantile(tournament.FALLBACK_QUANTILE)

    wins = results.groupby(["winner_key", "loser_key"]).size().to_dict()
    cards = []
    for u in upcoming.itertuples(index=False):
        sa, sb = strength_of(u.player_a_key), strength_of(u.player_b_key)
        card = {c: getattr(u, c, None) for c in ("start_time", "event_title", "round_name", "is_major",
                                                  "player_a_key", "player_a_name", "player_b_key", "player_b_name")}
        card |= {"p_a": 1 / (1 + np.exp(-(sa - sb))),
                 "h2h_wins_a": wins.get((u.player_a_key, u.player_b_key), 0),
                 "h2h_wins_b": wins.get((u.player_b_key, u.player_a_key), 0)}
        for side, key in (("a", u.player_a_key), ("b", u.player_b_key)):
            for col in ("pi", "pi_major", "effective_average", "avg_major", "form_major"):
                card[f"{col}_{side}"] = tracked.at[key, col] if key in tracked.index and col in tracked.columns else None
        cards.append(card)
    return pd.DataFrame(cards)[UPCOMING_COLUMNS]


def form_before(player_matches: pd.DataFrame, player_key, opponent_key, tournament_key, start,
                level: float) -> float | None:
    """The form at this event before the player's match against this opponent: the 3-dart average in all the
    player's earlier matches of the event (earlier rounds of the same day included) minus the level, shrunk by
    n / (n + EVENT_FORM_SHRINK), as in the model. None if the match is not in the data (yet)."""
    from .features import EVENT_FORM_SHRINK
    from .rounds import order_key
    pm = player_matches[(player_matches["player_key"] == player_key)
                        & (player_matches["tournament_key"] == tournament_key)
                        & (pd.to_datetime(player_matches["match_date"]) >= pd.Timestamp(start))]
    pm = (pm.assign(_d=pd.to_datetime(pm["match_date"]), _ro=order_key(pm))
          .sort_values(["_d", "_ro", "match_key"]).reset_index(drop=True))
    hits = pm.index[pm["opponent_key"] == opponent_key]
    if not len(hits):
        return None
    earlier = pm.iloc[:hits[-1]]
    earlier = earlier[earlier["darts"].notna()]
    if earlier.empty or level is None or pd.isna(level):
        return 0.0
    n = len(earlier)
    avg = 3 * earlier["points"].astype(float).sum() / earlier["darts"].astype(float).sum()
    return float((avg - level) * n / (n + EVENT_FORM_SHRINK))


def replay_strengths(cal: pd.DataFrame, draws: dict, players: pd.DataFrame, history, titles) -> dict[str, pd.DataFrame]:
    """For each event in `titles`: every player's strength at the event's start (history: pipeline.StrengthHistory,
    no look-ahead) and their usual level then (form_level). prematch_chances replays played matches from these."""
    out = {}
    for c in cal[cal["wiki_title"].isin(set(titles))].itertuples():
        if pd.isna(c.start_date) or c.wiki_title not in draws:
            continue
        strengths, elo_now = history.at(c.start_date)
        slots = tournament.draw_strengths(draws[c.wiki_title], players, strengths, elo_now)
        level = history.levels.get(pd.Timestamp(c.start_date), pd.Series(dtype=float))
        out[c.wiki_title] = slots.assign(form_level=slots["player_key"].map(level), base_strength=slots["strength"])
    return out


def stale_events(new: pd.DataFrame, old: pd.DataFrame | None) -> set[str]:
    """Running events with played matches whose stored chances come from an older draw logic (or none at all)."""
    played = new[(new["mode"] == "live") & new["winner"].map(lambda w: isinstance(w, str) and bool(w.strip()))]
    if old is None or old.empty or "draw_logic" not in old.columns:
        return set(played["wiki_title"])
    fresh = set(old.loc[old["draw_logic"] == DRAW_LOGIC, "wiki_title"])
    return set(played["wiki_title"]) - fresh


def prematch_chances(new: pd.DataFrame, old: pd.DataFrame | None, old_predictions: pd.DataFrame | None = None,
                     player_matches: pd.DataFrame | None = None, cal: pd.DataFrame | None = None,
                     beta_event: float | None = None, replay: dict[str, pd.DataFrame] | None = None,
                     current: pd.DataFrame | None = None) -> pd.DataFrame:
    """Every played match of a running event shows its chance from before it was played; recomputed from today's
    PI it would already include its own result.

    - Seen open by an earlier refresh: it keeps that chance (`old`: the previous darts_gold.tournament_draw_matches,
      matched by event, round, slot and both players).
    - Decided between two refreshes (several rounds in one day): the strengths before the form of the previous refresh
      (`old_predictions`: the previous darts_gold.tournament_predictions, base_strength and form_level) plus
      beta_event x the form at this event from all the player's earlier matches of the event, earlier rounds of the
      same day included. Without those, the previous refresh's strengths as they were.
    - Stored by an older draw logic (a fixed error): neither is kept; the match is replayed round by round from the
      strengths at the event's start (`replay`, see replay_strengths) plus the form from the earlier matches.

    With the chance go form_a / form_b (each player's form before the match, in average points, shrunk) and p_a_pi
    (the chance from the strengths without the form). A kept chance keeps them; one stored without them gets them
    once: the form from the player's earlier matches against today's level (`current`: this refresh's
    predictions, player_name and form_level), p_a_pi worked back from the kept chance.
    """
    if "draw_logic" in getattr(old, "columns", []):
        old = old[old["draw_logic"] == DRAW_LOGIC]
    if old_predictions is not None and "draw_logic" in old_predictions.columns:
        old_predictions = old_predictions[old_predictions["draw_logic"] == DRAW_LOGIC]
    if new.empty or ((old is None or old.empty or "p_a" not in old.columns) and not replay):
        return new
    out = new.copy()
    for col in FORM_COLUMNS:
        out[col] = out[col].astype(float) if col in out.columns else np.nan
    played = (out["mode"] == "live") & out["winner"].map(lambda w: isinstance(w, str) and bool(w.strip()))
    keep = pd.Series(False, index=out.index)
    if old is not None and not old.empty and "p_a" in old.columns:
        keys = ["wiki_title", "round_order", "slot", "player_a", "player_b"]
        stored = ["p_a"] + [c for c in FORM_COLUMNS if c in old.columns]
        prev = (old[old["mode"].isin(["live", "pre-tournament"]) & old["p_a"].notna()]
                .sort_values("mode")  # 'live' before 'pre-tournament': the later value wins
                .drop_duplicates(keys)[keys + stored])
        before = out[keys].merge(prev, on=keys, how="left").set_axis(out.index)
        keep = played & before["p_a"].notna()
        for col in FORM_COLUMNS:  # stored without them (before 22 Dec 2026): filled in below
            out.loc[keep, col] = before.loc[keep, col].astype(float) if col in before.columns else np.nan
        out.loc[keep, "p_a"] = before.loc[keep, "p_a"]

    missing = played & ~keep
    has_old = old_predictions is not None and not old_predictions.empty
    if not missing.any() or not (has_old or replay):
        return _fill_form(out, played, player_matches, cal, beta_event, current)
    op = (old_predictions[old_predictions["mode"].isin(["live", "pre-tournament"])] if has_old
          else pd.DataFrame(columns=["wiki_title", "player_name"]))
    starts = dict(zip(cal["wiki_title"], pd.to_datetime(cal["start_date"]))) if cal is not None else {}
    for i in out.index[missing]:
        m = out.loc[i]
        ev = op[op["wiki_title"] == m["wiki_title"]]
        if ev.empty and replay and m["wiki_title"] in replay:
            ev = replay[m["wiki_title"]].dropna(subset=["player_name"])
        ev = ev.drop_duplicates("player_name").set_index("player_name")
        if m["player_a"] not in ev.index or m["player_b"] not in ev.index:
            continue
        a, b = ev.loc[m["player_a"]], ev.loc[m["player_b"]]
        s_a, s_b = a["strength"], b["strength"]  # fallback: the previous refresh, its form included
        if (beta_event is not None and player_matches is not None and "base_strength" in ev.columns
                and pd.notna(a["base_strength"]) and pd.notna(b["base_strength"])
                and pd.notna(a["player_key"]) and pd.notna(b["player_key"]) and m["wiki_title"] in starts):
            start = starts[m["wiki_title"]]
            level = ev["form_level"] if "form_level" in ev.columns else pd.Series(np.nan, index=ev.index)
            f_a = form_before(player_matches, a["player_key"], b["player_key"], m["tournament_key"], start,
                              level[m["player_a"]])
            f_b = form_before(player_matches, b["player_key"], a["player_key"], m["tournament_key"], start,
                              level[m["player_b"]])
            if f_a is not None and f_b is not None:
                s_a, s_b = a["base_strength"] + beta_event * f_a, b["base_strength"] + beta_event * f_b
                fmt = (int(m["first_to"]) if pd.notna(m["first_to"]) else 6,
                       m["unit"] if isinstance(m["unit"], str) else "legs")
                out.loc[i, ["form_a", "form_b"]] = [f_a, f_b]
                out.loc[i, "p_a_pi"] = match_probability(
                    1 / (1 + np.exp(-(a["base_strength"] - b["base_strength"]))), *fmt)
        out.loc[i, "p_a"] = match_probability(1 / (1 + np.exp(-(s_a - s_b))),
                                              int(m["first_to"]) if pd.notna(m["first_to"]) else 6,
                                              m["unit"] if isinstance(m["unit"], str) else "legs")
    return _fill_form(out, played, player_matches, cal, beta_event, current)


FORM_COLUMNS = ["p_a_pi", "form_a", "form_b"]


def _fill_form(out: pd.DataFrame, played: pd.Series, player_matches: pd.DataFrame | None, cal: pd.DataFrame | None,
               beta_event: float | None, current: pd.DataFrame | None) -> pd.DataFrame:
    """Played matches of a running event whose chance was stored without the form: the form from each player's earlier
    matches of the event against today's level, and the chance without it worked back from the stored chance (so the
    two always add up to the chance shown)."""
    todo = played & out["p_a_pi"].isna() & out["p_a"].notna()
    if not todo.any() or not beta_event or player_matches is None or cal is None or current is None or current.empty:
        return out
    cur = current[current["mode"] == "live"].drop_duplicates(["wiki_title", "player_name"]).set_index(
        ["wiki_title", "player_name"])
    starts = dict(zip(cal["wiki_title"], pd.to_datetime(cal["start_date"])))
    for i in out.index[todo]:
        m = out.loc[i]
        ka, kb = (m["wiki_title"], m["player_a"]), (m["wiki_title"], m["player_b"])
        if ka not in cur.index or kb not in cur.index or m["wiki_title"] not in starts:
            continue
        a, b = cur.loc[ka], cur.loc[kb]
        if pd.isna(a["player_key"]) or pd.isna(b["player_key"]):
            continue
        f_a = form_before(player_matches, a["player_key"], b["player_key"], m["tournament_key"],
                          starts[m["wiki_title"]], a.get("form_level"))
        f_b = form_before(player_matches, b["player_key"], a["player_key"], m["tournament_key"],
                          starts[m["wiki_title"]], b.get("form_level"))
        # a player without a usual level (outside the top 150) has no form in the model: 0
        f_a = 0.0 if f_a is None and pd.isna(a.get("form_level")) else f_a
        f_b = 0.0 if f_b is None and pd.isna(b.get("form_level")) else f_b
        if f_a is None or f_b is None:  # e.g. a walkover: not in the data
            continue
        first_to = int(m["first_to"]) if pd.notna(m["first_to"]) else 6
        unit = m["unit"] if isinstance(m["unit"], str) else "legs"
        table = tournament._format_table(first_to, unit)
        typical = float(np.interp(m["p_a"], table, tournament._GRID))  # the format's chance back to a typical match
        diff = np.log(typical / (1 - typical)) - beta_event * (f_a - f_b)
        out.loc[i, ["form_a", "form_b"]] = [f_a, f_b]
        out.loc[i, "p_a_pi"] = match_probability(1 / (1 + np.exp(-diff)), first_to, unit)
    return out
