import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from analytics import bracket, formats, tournament  # noqa: E402

WIKITEXT = """
==Draw==
{{#invoke:bracket|4TeamBracket
| RD1='''Semi-finals''' ''(best of 11 legs)''
| RD2='''Final''' ''(best of 3 sets)''
| RD1-seed1 = 1
| RD1-team1 = {{PDCFlag|Player A|avg=101.20}}
| RD1-score1 = 6
| RD1-seed2 = &nbsp;
| RD1-team2 = {{PDCFlag|Player B|avg=95.00}}
| RD1-score2 = 2
| RD1-team3 = {{#invoke:DartsRankings|PDCFlag|Player C|avg=|b=1}}
| RD1-score3 = {{nowrap|'''[[Walkover|w/o]]'''}}
| RD1-team4 = {{PDCFlag|Player D|avg=}}
| RD1-score4 =
| RD2-team1 = {{PDCFlag|Player A|avg=}}
| RD2-team2 = {{PDCFlag|Player C|avg=}}
}}
"""


def _draw():
    blocks = bracket.parse_blocks(WIKITEXT)
    return bracket.Draw("test", blocks[0]["rounds"])


def test_parse_formats_scores_and_walkover():
    draw = _draw()
    sf, final = draw.rounds
    assert (sf.first_to, sf.unit, final.first_to, final.unit) == (6, "legs", 2, "sets")
    assert sf.matches[0].winner == "Player A" and sf.matches[0].avg_a == 101.2
    assert sf.matches[0].seed_a == "1" and sf.matches[0].seed_b is None  # &nbsp; is an empty seed
    assert sf.matches[1].walkover and sf.matches[1].winner == "Player C"
    assert final.matches[0].winner is None


def test_team_cell_named_parameters_are_never_the_name():
    assert bracket.parse_team("{{PDCFlag|flag=NED}}") == (None, None)
    assert bracket.parse_team("{{PDCFlag|flag=ENG|avg=}}") == (None, None)
    assert bracket.parse_team("{{PDCFlag||avg=}}") == (None, None)
    assert bracket.parse_team("{{PDCFlag|Gerwyn Price|txt=(4)|avg=101.5}}") == ("Gerwyn Price", 101.5)
    assert bracket.parse_team("{{#invoke:DartsRankings|PDCFlag|Player C|avg=|b=1}}") == ("Player C", None)
    # a player without a flag entry of his own: the name in txt= (World Championship 2027, Dawid Herberg)
    assert bracket.parse_team("{{PDCFlag|txt=Dawid Herberg|flag=POL|avg=}}") == ("Dawid Herberg", None)
    assert bracket.parse_team("{{PDCFlag|txt=[[Dawid Herberg]]|flag=POL|avg=88.5}}") == ("Dawid Herberg", 88.5)
    assert bracket.parse_team("{{PDCFlag|flag=ENG|txt=(4)}}") == (None, None)
    assert bracket.parse_team("{{PDCFlag|[[Archie Self]]|avg=}}") == ("Archie Self", None)
    assert bracket.parse_team("{{PDCFlag|[[Archie Self (darts player)|Archie Self]]|avg=90.1}}") == ("Archie Self", 90.1)


def _section(n: int) -> str:
    """An 8-player section whose last round (the semi-final) repeats the first round of the finals."""
    lines = [f"===Section {n}===", "{{8TeamBracket", "| RD1='''First round''' ''(best of 11 legs)''<br>27 November",
             "| RD2='''Second round''' ''(best of 11 legs)''<br>28 November",
             "| RD3='''Semi-finals''' ''(best of 21 legs)''<br>29 November"]
    players = [f"S{n}P{i}" for i in range(1, 9)]
    for i, p in enumerate(players, 1):
        lines += [f"| RD1-team{i} = {{{{PDCFlag|{p}|avg=90.00}}}}", f"| RD1-score{i} = {6 if i % 2 else 2}"]
    for i, p in enumerate(players[::2], 1):
        lines += [f"| RD2-team{i} = {{{{PDCFlag|{p}|avg=}}}}"]
    lines += [f"| RD3-team1 = {{{{PDCFlag|{players[0]}|avg=}}}}"]
    return "\n".join(lines + ["}}"])


def test_sections_repeating_the_finals_first_round_are_merged():
    finals = "\n".join(["===Finals===", "{{4TeamBracket", "| RD1='''Semi-finals''' ''(best of 21 legs)''<br>29 November",
                        "| RD2='''Final''' ''(best of 21 legs)''<br>29 November"] + [
        f"| RD1-team{i} = {{{{PDCFlag|{p}|avg=}}}}" for i, p in enumerate(["S1P1", "S1P5", "S2P1", "S2P5"], 1)] + [
        "| RD2-team1 = {{PDCFlag||avg=}}", "| RD2-team2 = {{PDCFlag||avg=}}", "}}"])  # unplayed, as on the pages
    draw = bracket.build_draw("Players Championship Finals", "\n".join(["==Draw==", finals, _section(1), _section(2)]))
    assert [r.name for r in draw.rounds] == ["First round", "Second round", "Semi-finals", "Final"]
    assert [len(r.matches) for r in draw.rounds] == [8, 4, 2, 1]
    assert len(draw.players) == 16 and draw.rounds[2].matches[1].player_a == "S2P1"


def test_format_conversion_keeps_typical_and_rewards_favourite_in_longer_matches():
    assert np.isclose(formats.match_probability(0.7, formats.TYPICAL_FIRST_TO), 0.7, atol=1e-6)
    assert formats.match_probability(0.7, 3) < 0.7 < formats.match_probability(0.7, 10)
    assert np.isclose(formats.match_probability(0.5, 7, "sets"), 0.5)


def test_live_simulation_respects_played_matches():
    draw = _draw()
    slots = pd.DataFrame({"slot": range(4), "player_name": draw.players, "strength": [0.0, 3.0, 0.0, 0.0]})
    sim = tournament.simulate(draw, slots, fix_played=True, n_sims=2000)
    final = sim[sim.round_name == "Final"].set_index("player_name")["p_reach"]
    # B is much stronger but lost the played semi-final; C advanced on a walkover.
    assert final["Player A"] == 1.0 and final["Player B"] == 0.0 and final["Player C"] == 1.0
    pre = tournament.simulate(draw, slots, fix_played=False, n_sims=2000)
    assert pre[pre.round_name == "Final"].set_index("player_name")["p_reach"]["Player B"] > 0.9


def test_a_running_event_stores_the_strength_without_form_and_the_level():
    """Live mode adds the form to the strength; the strength without it and the level are stored for the next refresh."""
    from datetime import date

    from analytics import overview

    draw = bracket.Draw("test", bracket.parse_blocks(WIKITEXT)[0]["rounds"])
    cal = pd.DataFrame([{"has_draw": True, "wiki_title": "Test", "tournament_key": 1, "tournament_name": "Test",
                         "edition": 2026, "start_date": pd.Timestamp("2026-11-01")}])
    players = pd.DataFrame({"player_key": [1, 2, 3, 4], "player_name": ["Player A", "Player B", "Player C", "Player D"]})
    current = pd.DataFrame({"player_key": [1, 2, 3, 4], "strength": [0.5, 0.2, 0.0, -0.3],
                            "avg_major": [99.0, 97.0, 95.0, 93.0]})
    elo_now = pd.DataFrame({"player_key": [1, 2, 3, 4], "elo": [1600, 1550, 1500, 1450]})
    out = overview.draw_outputs(cal, {"Test": draw}, players, current, elo_now, None, date(2026, 11, 2),
                                event_adjust=lambda c: pd.Series({1: 0.25}))
    pred = out["tournament_predictions"].drop_duplicates("player_key").set_index("player_key")
    assert (pred["mode"] == "live").all()
    assert pred.loc[1, "strength"] == 0.75 and pred.loc[1, "base_strength"] == 0.5
    assert pred.loc[2, "strength"] == pred.loc[2, "base_strength"] == 0.2
    assert pred.loc[3, "form_level"] == 95.0


def test_backtests_of_the_same_model_are_reused():
    """A finished major is simulated once per model version; later refreshes reuse it."""
    from datetime import date

    from analytics import overview

    text = WIKITEXT.replace("| RD2-team1 = {{PDCFlag|Player A|avg=}}", "| RD2-team1 = {{PDCFlag|Player A|avg=}}\n| RD2-score1 = 2") \
                   .replace("| RD2-team2 = {{PDCFlag|Player C|avg=}}", "| RD2-team2 = {{PDCFlag|Player C|avg=}}\n| RD2-score2 = 0")
    draw = bracket.Draw("test", bracket.parse_blocks(text)[0]["rounds"])
    assert draw.rounds[-1].matches[0].winner == "Player A"
    cal = pd.DataFrame([{"has_draw": True, "wiki_title": "Test", "tournament_key": 1, "tournament_name": "Test",
                         "edition": 2026, "start_date": pd.Timestamp("2026-01-01")}])
    players = pd.DataFrame({"player_key": [1, 2, 3, 4], "player_name": ["Player A", "Player B", "Player C", "Player D"]})
    strengths = pd.DataFrame({"player_key": [1, 2, 3, 4], "strength": [0.5, 0.2, 0.0, -0.3]})
    elo_now = pd.DataFrame({"player_key": [1, 2, 3, 4], "elo": [1600, 1550, 1500, 1450]})

    class History:
        def at(self, _):
            return strengths, elo_now

    first = overview.draw_outputs(cal, {"Test": draw}, players, strengths, elo_now, History, date(2026, 11, 1))

    def must_not_run():
        raise AssertionError("a reused backtest must not rebuild the strength history")

    again = overview.draw_outputs(cal, {"Test": draw}, players, strengths, elo_now, must_not_run, date(2026, 11, 2),
                                  previous=first)
    for table in overview.BACKTEST_TABLES:
        pd.testing.assert_frame_equal(first[table].reset_index(drop=True), again[table].reset_index(drop=True))


def test_snapshot_types_match_the_warehouse():
    from datetime import date
    from decimal import Decimal

    from analytics import snapshot
    raw = pd.DataFrame({"at": pd.to_datetime(["2026-11-20 10:00"]).tz_localize("Europe/Prague"),
                        "pi": [Decimal("7.25")], "day": [date(2026, 11, 20)], "name": ["Littler"]})
    raw.attrs["metrics"] = object()  # Spark Connect's plan metrics: not JSON serialisable
    df = snapshot.normalize(raw)
    assert not df.attrs
    assert str(df["at"].dtype).startswith("datetime64[") and df["at"].iloc[0].hour == 9
    assert df["pi"].dtype == float and str(df["day"].dtype).startswith("datetime64") and df["name"].iloc[0] == "Littler"


def test_played_match_keeps_its_chance_from_before():
    from analytics import overview
    base = {"wiki_title": "GS", "round_order": 2, "player_a": "A", "player_b": "B"}
    old = pd.DataFrame([{**base, "slot": 0, "mode": "live", "winner": None, "p_a": 0.47},
                        {**base, "slot": 1, "mode": "live", "winner": None, "p_a": 0.60}])
    new = pd.DataFrame([{**base, "slot": 0, "mode": "live", "winner": "B", "p_a": 0.50},   # played since: frozen
                        {**base, "slot": 1, "mode": "live", "winner": None, "p_a": 0.62},  # still open: new value
                        {**base, "slot": 2, "mode": "live", "winner": "A", "p_a": 0.55}])  # never seen open: as is
    out = overview.prematch_chances(new, old).set_index("slot")["p_a"]
    assert out.to_dict() == {0: 0.47, 1: 0.62, 2: 0.55}


def test_match_decided_between_two_refreshes_uses_the_form_from_the_same_day():
    """Round 1 and round 2 on the same day: the round-2 match was never seen open. Its chance comes from the previous
    refresh's strengths without form plus the form from the round-1 match only (not from round 2 itself)."""
    from analytics import overview
    from analytics.formats import match_probability
    meta = {"wiki_title": "PCF", "tournament_key": 9, "mode": "live", "first_to": 6, "unit": "legs"}
    old = pd.DataFrame([{**meta, "round_order": 1, "slot": 0, "player_a": "A", "player_b": "C", "winner": None, "p_a": 0.6},
                        {**meta, "round_order": 1, "slot": 1, "player_a": "B", "player_b": "D", "winner": None, "p_a": 0.6}])
    new = pd.DataFrame([{**meta, "round_order": 1, "slot": 0, "player_a": "A", "player_b": "C", "winner": "A", "p_a": 0.9},
                        {**meta, "round_order": 1, "slot": 1, "player_a": "B", "player_b": "D", "winner": "B", "p_a": 0.9},
                        {**meta, "round_order": 2, "slot": 0, "player_a": "A", "player_b": "B", "winner": "A", "p_a": 0.9}])
    old_pred = pd.DataFrame({"wiki_title": "PCF", "mode": "pre-tournament", "player_name": ["A", "B", "C", "D"],
                             "player_key": [1, 2, 3, 4], "strength": [0.5, 0.2, 0.0, 0.0],
                             "base_strength": [0.5, 0.2, 0.0, 0.0], "form_level": [95.0, 95.0, 95.0, 95.0]})
    day = pd.Timestamp("2026-11-27")
    pm = pd.DataFrame({"match_key": [3, 1, 2, 3], "player_key": [1, 1, 2, 2], "opponent_key": [2, 3, 4, 1],
                       "tournament_key": 9, "match_date": day, "round": ["Last 32", "Last 64", "Last 64", "Last 32"],
                       "points": [360.0, 330.0, 300.0, 240.0], "darts": [9.0] * 4})
    cal = pd.DataFrame({"wiki_title": ["PCF"], "start_date": [day]})
    out = overview.prematch_chances(new, old, old_pred, pm, cal, beta_event=0.1).set_index(["round_order", "slot"])["p_a"]
    assert out[(1, 0)] == 0.6 and out[(1, 1)] == 0.6                    # seen open: kept
    f_a, f_b = (110 - 95) / 3, (100 - 95) / 3                           # one earlier match each, shrunk 1 / (1 + 2)
    s = (0.5 + 0.1 * f_a) - (0.2 + 0.1 * f_b)
    assert abs(out[(2, 0)] - match_probability(1 / (1 + np.exp(-s)), 6, "legs")) < 1e-12


def test_oom_ranks_are_the_ranking_before_the_event():
    from analytics import overview
    dm = pd.DataFrame({"wiki_title": ["E", "E"], "player_a": ["Luke Littler", "Unknown Guy"],
                       "player_b": ["Gerwyn Price", None]})
    cal = pd.DataFrame({"wiki_title": ["E"], "start_date": [pd.Timestamp("2026-11-27")]})
    rankings = pd.DataFrame({"snapshot_date": ["2026-11-20", "2026-11-20", "2026-11-30", "2026-11-30"],
                             "player_key": [1, 2, 1, 2], "rank": [1, 9, 1, 4]})
    players = pd.DataFrame({"player_key": [1, 2], "player_name": ["Luke Littler", "Gerwyn Price"]})
    out = overview.add_oom_ranks(dm, cal, rankings, players)
    assert out["oom_a"].tolist()[0] == 1 and out["oom_b"].tolist()[0] == 9  # the 20 Nov ranking, not 30 Nov
    assert pd.isna(out["oom_a"].iloc[1]) and pd.isna(out["oom_b"].iloc[1])


def test_names_match_across_spellings():
    """Letters only: ł, double spaces, hyphens and apostrophes do not stop a match (a Wikipedia draw vs the data)."""
    n = bracket.normalize_name
    assert n("Sebastian Białecki") == n("Sebastian Bialecki")
    assert n("Michael  Smith") == n("Michael Smith")
    assert n("Chi-Jui Tseng") == n("Chi Jui Tseng") and n("Rhian O'Sullivan") == n("Rhian O Sullivan")
    assert n("Niels Heinsøe") == n("Niels Heinsoe") and n("Luke Littler") != n("Luke Humphries")


def test_a_duplicate_spelling_resolves_to_the_key_with_data():
    players = pd.DataFrame({"player_key": [10, 11, 12], "player_name": ["Niels Heinsoe", "Niels Heinsøe", "Luke Littler"]})
    assert bracket.name_index(players, {11})[bracket.normalize_name("Niels Heinsøe")] == 11
    assert bracket.name_index(players, {10})[bracket.normalize_name("Niels Heinsoe")] == 10
    assert bracket.name_index(players)[bracket.normalize_name("Luke Littler")] == 12


def test_draw_without_a_finals_bracket_gets_its_finals_from_the_sections():
    """World Championship 2027 in early December: 2 section brackets of 16 and no finals bracket yet. The section
    winners meet in a final whose format comes from the page's format table."""
    def section(s):
        rows = [f"| RD{r}=Round {r} (best of 5 sets)" for r in range(1, 5)]
        rows += [f"| RD1-team{i:02d}=Player {s}{i}" for i in range(1, 17)]
        rows += ["| RD4-team01='''Player 1'''", "| RD4-score01=4", "| RD4-team02=Player 9", "| RD4-score02=1"] if s == "A" \
            else ["| RD4-team01=Player 2", "| RD4-team02=Player 3"]
        return f"\n===Section {s}===\n{{{{16TeamBracket\n" + "\n".join(rows) + "\n}}\n"
    text = "{|\n!Round\n!Best of (sets)\n|-\n|Final || 13 || 7\n|}\n" + section("A") + section("B")
    draw = bracket.build_draw("test", text)
    assert draw is not None and len(draw.players) == 32
    final = draw.rounds[-1]
    assert (final.name, final.first_to, final.unit) == ("Final", 7, "sets")
    assert final.matches[0].player_a == "Player 1" and final.matches[0].player_b is None  # section B not decided


def test_chances_of_an_older_draw_logic_are_replayed_from_the_start():
    """A fixed error: chances stored by an older draw logic are not kept; played matches are replayed from the
    strengths at the event's start plus the form from the earlier matches, and stored ones of this logic are kept."""
    from analytics import overview
    from analytics.formats import match_probability
    meta = {"wiki_title": "WC", "tournament_key": 1, "mode": "live", "first_to": 3, "unit": "sets"}
    new = pd.DataFrame([{**meta, "round_order": 1, "slot": 0, "player_a": "A", "player_b": "C", "winner": "A", "p_a": 0.9},
                        {**meta, "round_order": 1, "slot": 1, "player_a": "B", "player_b": "D", "winner": "B", "p_a": 0.9},
                        {**meta, "round_order": 2, "slot": 0, "player_a": "A", "player_b": "B", "winner": "B", "p_a": 0.9}])
    old = new.assign(p_a=0.39, winner=None, draw_logic=overview.DRAW_LOGIC - 1)
    old_pred = pd.DataFrame({"wiki_title": "WC", "mode": "live", "player_name": ["A", "B", "C", "D"],
                             "player_key": [1, 2, 3, 4], "strength": [9.0] * 4, "base_strength": [9.0] * 4,
                             "form_level": [95.0] * 4, "draw_logic": overview.DRAW_LOGIC - 1})
    assert overview.stale_events(new, old) == {"WC"}
    assert overview.stale_events(new, old.assign(draw_logic=overview.DRAW_LOGIC)) == set()
    day = pd.Timestamp("2026-12-11")
    pm = pd.DataFrame({"match_key": [1, 2, 3, 3], "player_key": [1, 2, 1, 2], "opponent_key": [3, 4, 2, 1],
                       "tournament_key": 1, "match_date": [day, day, day + pd.Timedelta(days=3), day + pd.Timedelta(days=3)],
                       "round": ["First round", "First round", "Second round", "Second round"],
                       "points": [330.0, 300.0, 240.0, 360.0], "darts": [9.0] * 4})
    cal = pd.DataFrame({"wiki_title": ["WC"], "start_date": [day]})
    replay = {"WC": pd.DataFrame({"player_name": ["A", "B", "C", "D"], "player_key": [1, 2, 3, 4],
                                  "strength": [0.5, 0.2, 0.0, -1.0], "base_strength": [0.5, 0.2, 0.0, -1.0],
                                  "form_level": [95.0, 95.0, np.nan, np.nan]})}
    out = overview.prematch_chances(new, old, old_pred, pm, cal, 0.1, replay).set_index(["round_order", "slot"])["p_a"]
    p = lambda s: match_probability(1 / (1 + np.exp(-s)), 3, "sets")  # noqa: E731
    assert abs(out[(1, 0)] - p(0.5)) < 1e-12 and abs(out[(1, 1)] - p(1.2)) < 1e-12   # no earlier match: no form
    s = (0.5 + 0.1 * (110 - 95) / 3) - (0.2 + 0.1 * (100 - 95) / 3)
    assert abs(out[(2, 0)] - p(s)) < 1e-12


def test_a_kept_chance_gets_its_form_and_the_chance_without_it():
    """A played match stored before the form columns existed keeps its chance; it gets the form from the earlier
    matches of the event and the chance without the form, worked back so that the two add up to the kept chance."""
    from analytics import overview
    from analytics.formats import match_probability
    meta = {"wiki_title": "WC", "tournament_key": 1, "mode": "live", "first_to": 3, "unit": "sets"}
    new = pd.DataFrame([{**meta, "round_order": 1, "slot": 0, "player_a": "A", "player_b": "C", "winner": "A", "p_a": 0.9},
                        {**meta, "round_order": 1, "slot": 1, "player_a": "B", "player_b": "D", "winner": "B", "p_a": 0.9},
                        {**meta, "round_order": 2, "slot": 0, "player_a": "A", "player_b": "B", "winner": "A", "p_a": 0.9}])
    old = new.assign(p_a=[0.8, 0.7, 0.47], draw_logic=overview.DRAW_LOGIC)
    day = pd.Timestamp("2026-12-11")
    pm = pd.DataFrame({"match_key": [1, 2, 3, 3], "player_key": [1, 2, 1, 2], "opponent_key": [3, 4, 2, 1],
                       "tournament_key": 1, "match_date": [day, day, day + pd.Timedelta(days=3), day + pd.Timedelta(days=3)],
                       "round": ["First round", "First round", "Second round", "Second round"],
                       "points": [253.5, 300.3, 300.9, 282.0], "darts": [9.0] * 4})  # averages 84.5, 100.1, 100.3, 94.0
    cal = pd.DataFrame({"wiki_title": ["WC"], "start_date": [day]})
    current = pd.DataFrame({"wiki_title": "WC", "mode": "live", "player_name": ["A", "B", "C", "D"],
                            "player_key": [1, 2, 3, 4], "form_level": [95.6, 94.8, np.nan, np.nan]})
    out = overview.prematch_chances(new, old, None, pm, cal, 0.0855, current=current).set_index(["round_order", "slot"])
    r2 = out.loc[(2, 0)]
    assert r2["p_a"] == 0.47                                             # the kept chance does not move
    assert abs(r2["form_a"] - (84.5 - 95.6) / 3) < 1e-9 and abs(r2["form_b"] - (100.1 - 94.8) / 3) < 1e-9
    assert r2["p_a_pi"] > 0.55                                           # without the form A was the favourite
    # PI alone plus the form gives back the kept chance
    from analytics import tournament
    t = tournament._format_table(3, "sets")
    pi_typ = float(np.interp(r2["p_a_pi"], t, tournament._GRID))
    s = np.log(pi_typ / (1 - pi_typ)) + 0.0855 * (r2["form_a"] - r2["form_b"])
    assert abs(match_probability(1 / (1 + np.exp(-s)), 3, "sets") - 0.47) < 1e-3
    r1 = out.loc[(1, 0)]                                                 # nothing before it; C outside the top 150
    assert r1["form_a"] == 0 and r1["form_b"] == 0 and abs(r1["p_a_pi"] - r1["p_a"]) < 1e-3


def test_a_later_round_spelling_is_aligned_with_the_first_round():
    m = bracket.Match
    rounds = [bracket.Round("First round", 3, "sets", [m(0, "Ross Smith", "Rusty-Jake Rodriguez", score_a=3, score_b=1),
                                                       m(1, "Rob Owen", "David Cameron", score_a=3, score_b=0),
                                                       m(2, "Rob Smith", "Ross Smith"), m(3, "Robert Snow", "Ian White")]),
              bracket.Round("Second round", 3, "sets", [m(0, "Ross Smith", "Robert Owen", score_a=1, score_b=3),
                                                        m(1, "Robert Smith", "Bob Snow")])]
    bracket._align_names(rounds)
    final = rounds[1].matches
    assert (final[0].player_b, final[0].winner) == ("Rob Owen", "Rob Owen")
    assert final[1].player_a == "Robert Smith"   # both feeder players fit: left as it is
    assert final[1].player_b == "Bob Snow"       # another first initial: left as it is
