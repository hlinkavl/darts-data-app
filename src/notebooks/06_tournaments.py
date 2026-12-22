# Databricks notebook source
# MAGIC %md
# MAGIC # Gold: Tournament Overview
# MAGIC - **Season calendar** of the majors: dates from Wikipedia infoboxes, winners from Orakel.
# MAGIC - **Draws** parsed from Wikipedia. Finished events are **backtested** with strengths as of the start date
# MAGIC   (weights refitted on earlier matches only). Events with a draw that are not finished get **predictions**:
# MAGIC   a Monte Carlo of the draw, with played matches fixed (live bracket).
# MAGIC - **Upcoming matches**: the open matches of the Wikipedia draws: PI vs PI, win probability, head-to-head.
# MAGIC The logic lives in src/analytics/overview.py (also used for the local app snapshot).
# MAGIC Methodology: docs/METHODOLOGY.md.

# COMMAND ----------

# MAGIC %pip install -q statsmodels==0.15.0 scikit-learn

# COMMAND ----------

import os
import sys
from datetime import date

import pandas as pd
import yaml

sys.path.append(os.path.abspath(".."))
from analytics import elo, overview, pipeline

dbutils.widgets.text("catalog", "workspace")
catalog = dbutils.widgets.get("catalog")
spark.sql(f"USE CATALOG {catalog}")
today = date.today()

with open("../../config/majors.yml") as f:
    MAJORS = yaml.safe_load(f)["majors"]

# COMMAND ----------

pages = spark.sql("SELECT title, wikitext FROM darts_silver.tournament_pages WHERE error IS NULL").toPandas()
events = spark.sql("SELECT tournament_key, event_date, winner_name, winner_avg FROM darts_silver.events WHERE is_major").toPandas()
players = spark.sql("SELECT player_key, player_name FROM darts_silver.players").toPandas()
current = spark.sql("""
    SELECT player_key, strength_major AS strength, pi, pi_major, effective_average, avg_major, form_major
    FROM darts_gold.performance_index WHERE is_current
""").toPandas()
def active_version() -> str:
    """The active model (promotion policy); falls back to the latest fit before the registry existed."""
    if spark.catalog.tableExists("darts_gold.pi_model_registry"):
        rows = spark.sql("SELECT version FROM darts_gold.pi_model_registry WHERE status = 'active' "
                         "ORDER BY decided_at DESC LIMIT 1").collect()
        if rows:
            return rows[0][0]
    return spark.sql("SELECT max(version) FROM darts_gold.pi_coefficients").first()[0]

version = active_version()
predictors = spark.sql(f"SELECT predictor FROM darts_gold.pi_coefficients WHERE version = '{version}'").toPandas()["predictor"].tolist()
elo_row = spark.sql(f"SELECT k, major_multiplier FROM darts_gold.pi_elo_tuning WHERE version = '{version}' AND selected").first()
elo_params = elo.EloParams(float(elo_row.k), float(elo_row.major_multiplier))
print(f"model {version}, predictors {predictors}, {elo_params}")

def save(df: pd.DataFrame, table: str) -> None:
    out = df.assign(computed_at=pd.Timestamp.now(tz="UTC"), model_version=version)
    for col in out.columns:  # all-null columns have no type Spark can infer
        if out[col].isna().all():
            out[col] = out[col].astype("string")
    spark.createDataFrame(out).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"darts_gold.{table}")
    print(f"darts_gold.{table}: {len(out)} rows")

# COMMAND ----------

# MAGIC %md ## Season calendar

# COMMAND ----------

cal, draws = overview.season_calendar(pages, events, MAJORS, today)
save(cal, "majors_calendar")
display(cal)

# COMMAND ----------

# MAGIC %md ## Draws: backtests (finished) and predictions (not finished)

# COMMAND ----------

player_matches = spark.sql("""
    SELECT match_key, player_key, opponent_key, match_date, round, event_key, tournament_key, is_major, won, category,
           points, darts, first9_points, first9_darts, checkouts_hit, checkout_attempts, one_eighties,
           score_for, score_against
    FROM darts_silver.player_matches
""").toPandas()
matches = spark.sql("SELECT match_key, match_date, round, winner_key, loser_key, is_major, category, tournament_name "
                    "FROM darts_silver.matches").toPandas()
# Players without a PI are estimated from an Elo rated on PDC events only (elo.pdc_events), with the model's settings.
elo_latest = pipeline.latest_elo(pipeline.estimate_elo(matches, elo_params))
rankings = spark.sql("SELECT snapshot_date, player_key, rank FROM darts_silver.rankings").toPandas()

# Backtests of finished majors only change with the model or the draw logic: reuse the ones of the active version.
previous = {}
for table in overview.BACKTEST_TABLES:
    full = f"darts_gold.{table}"
    if spark.catalog.tableExists(full) and {"model_version", "draw_logic"} <= set(spark.table(full).columns):
        previous[table] = (spark.table(full)
                           .where(f"model_version = '{version}' AND draw_logic = {overview.DRAW_LOGIC}")
                           .drop("computed_at", "model_version", "draw_logic").toPandas())
# A running event: the form at this event (an event-only input of the model) adjusts the strengths for the rest of
# the draw, with the model's weight per point.
beta = spark.sql(f"SELECT predictor, beta_per_unit FROM darts_gold.pi_coefficients WHERE version = '{version}'").toPandas()
beta_event = dict(zip(beta["predictor"], beta["beta_per_unit"])).get("event_form")
event_adjust = None
if beta_event is not None:
    def event_adjust(c):
        return beta_event * overview.event_form_now(player_matches, current, c.tournament_key, c.start_date)
_history = []
def strength_history():
    """Built once, on first use (backtests, replays): Elo and the features over all matches take a few minutes."""
    if not _history:
        _history.append(pipeline.StrengthHistory(player_matches, matches, predictors, elo_params, rankings=rankings))
    return _history[0]

outputs = overview.draw_outputs(
    cal, draws, players, current, elo_latest,
    strength_history=strength_history,
    today=today, previous=previous, event_adjust=event_adjust, beta_event=beta_event)
# A played match keeps its chance from before it was played (today's PI already includes its result).
# A match decided between two refreshes (several rounds in one day): the previous refresh's strengths plus the
# form from all the player's earlier matches of the event.
if "tournament_draw_matches" in outputs and spark.catalog.tableExists("darts_gold.tournament_draw_matches"):
    old_predictions = (spark.table("darts_gold.tournament_predictions").where("mode != 'backtest'").toPandas()
                       if spark.catalog.tableExists("darts_gold.tournament_predictions") else None)
    old_draw_matches = spark.table("darts_gold.tournament_draw_matches").toPandas()
    # Chances stored by an older draw logic (a fixed error) are replayed from the strengths at the event's start.
    stale = overview.stale_events(outputs["tournament_draw_matches"], old_draw_matches)
    replay = overview.replay_strengths(cal, draws, players, strength_history(), stale) if stale else None
    print("replayed round by round:", sorted(stale) or "none")
    outputs["tournament_draw_matches"] = overview.prematch_chances(
        outputs["tournament_draw_matches"], old_draw_matches, old_predictions, player_matches, cal, beta_event, replay,
        current=outputs.get("tournament_predictions"))
# Both players' Order of Merit rank before the event: the app compares the model's picks with the ranking's.
if "tournament_draw_matches" in outputs:
    outputs["tournament_draw_matches"] = overview.add_oom_ranks(outputs["tournament_draw_matches"], cal, rankings, players)
for table, df in outputs.items():
    save(df.assign(draw_logic=overview.DRAW_LOGIC) if table in overview.BACKTEST_TABLES else df, table)
if "tournament_backtest_summary" in outputs:
    display(outputs["tournament_backtest_summary"])

# COMMAND ----------

# MAGIC %md ## Upcoming matches (open matches of the Wikipedia draws)

# COMMAND ----------

up = (spark.table("darts_silver.upcoming_matches").toPandas() if spark.catalog.tableExists("darts_silver.upcoming_matches")
      else pd.DataFrame(columns=["player_a_key", "player_b_key"]))
cards = overview.upcoming_cards(up, current, elo_latest, matches[["winner_key", "loser_key"]])
if len(cards):
    save(cards, "upcoming_matches")
    display(cards)
else:
    # Nothing scheduled: replace the table with an empty one, so old cards never linger.
    spark.sql("""
        CREATE OR REPLACE TABLE darts_gold.upcoming_matches (
          start_time TIMESTAMP, event_title STRING, round_name STRING, is_major BOOLEAN,
          player_a_key BIGINT, player_a_name STRING, player_b_key BIGINT, player_b_name STRING,
          pi_a DOUBLE, pi_b DOUBLE, pi_major_a DOUBLE, pi_major_b DOUBLE,
          effective_average_a DOUBLE, effective_average_b DOUBLE, avg_major_a DOUBLE, avg_major_b DOUBLE,
          form_major_a DOUBLE, form_major_b DOUBLE, p_a DOUBLE, h2h_wins_a BIGINT, h2h_wins_b BIGINT,
          computed_at TIMESTAMP, model_version STRING)""")
    print("no upcoming matches: darts_gold.upcoming_matches is empty")
