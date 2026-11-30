# Databricks notebook source
# MAGIC %md
# MAGIC # Gold: Health report
# MAGIC Is the data fresh and complete, did every source work, is the model trustworthy? One row per check with
# MAGIC status (green / yellow / red), what was measured, a message and the recommended action
# MAGIC (`darts_gold.health_report`, history in `darts_gold.health_history`). A red check fails this task, so the
# MAGIC job fails and the failure e-mail goes out. Checks: src/analytics/health.py. Last, it exports the app's tables for
# MAGIC the public app.

# COMMAND ----------

import os
import sys
from datetime import date

import pandas as pd

sys.path.append(os.path.abspath(".."))
from analytics import health, snapshot

dbutils.widgets.text("catalog", "workspace")
catalog = dbutils.widgets.get("catalog")
spark.sql(f"USE CATALOG {catalog}")
today = date.today()

def table(name: str) -> pd.DataFrame | None:
    return spark.table(name).toPandas() if spark.catalog.tableExists(name) else None

# COMMAND ----------

calendar = table("darts_gold.majors_calendar")
major_running = bool(calendar is not None and (calendar["status"] == "in progress").any())

manifest_all = table("darts_bronze.ingestion_manifest")
if manifest_all is not None and len(manifest_all):
    last = manifest_all["run_id"].max()
    manifest = manifest_all[manifest_all["run_id"] == last]
    last_run = pd.to_datetime(last[:10])
else:
    manifest, last_run = pd.DataFrame(columns=["source", "dataset", "rows", "status", "error"]), None

last_match = spark.sql("SELECT max(match_date) FROM darts_silver.matches").first()[0]

no_rows = spark.sql("""
    SELECT p.player_name,
           EXISTS (SELECT 1 FROM darts_silver.matches r WHERE p.player_key IN (r.winner_key, r.loser_key)) AS has_results
    FROM darts_silver.players p
    WHERE p.is_tracked AND NOT EXISTS (SELECT 1 FROM darts_silver.player_matches m WHERE m.player_key = p.player_key)
""").toPandas()
tracked_without_history = no_rows.loc[~no_rows["has_results"], "player_name"].tolist()
tracked_without_stats = no_rows.loc[no_rows["has_results"], "player_name"].tolist()

registry_latest = None
if spark.catalog.tableExists("darts_gold.pi_model_registry"):
    rows = spark.sql("SELECT * FROM darts_gold.pi_model_registry ORDER BY decided_at DESC LIMIT 1").collect()
    registry_latest = rows[0].asDict() if rows else None

bench = None
if registry_latest and spark.catalog.tableExists("darts_gold.pi_benchmark"):
    active = spark.sql("SELECT version FROM darts_gold.pi_model_registry WHERE status = 'active' "
                       "ORDER BY decided_at DESC LIMIT 1").collect()
    if active:
        bench = spark.sql(f"SELECT * FROM darts_gold.pi_benchmark WHERE version = '{active[0][0]}'").toPandas()

open_matches = table("darts_silver.upcoming_matches")

# Keys that must be unique in the tables the app reads (table -> key columns).
UNIQUE_KEYS = {"darts_gold.performance_index": "as_of_date, player_key", "darts_silver.players": "player_key"}
duplicates = {t: spark.sql(f"SELECT count(*) - count(DISTINCT {k}) AS n FROM {t}").first()["n"]
              for t, k in UNIQUE_KEYS.items() if spark.catalog.tableExists(t)}

# COMMAND ----------

checks = (
    health.ingestion(manifest, last_run, today, major_running)
    + [health.freshness(last_match), health.overdue_matches(open_matches, today)]
    + (health.draws(calendar, today) if calendar is not None else [])
    + health.player_matching(tracked_without_history, tracked_without_stats)
    + [health.model(registry_latest)] + health.benchmark(bench)
    + [health.unique_rows(duplicates)]
)
report = health.report(checks).assign(checked_at=pd.Timestamp.now(tz="UTC"))
overall = health.overall(report)

spark.createDataFrame(report).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable("darts_gold.health_report")
spark.createDataFrame(report.assign(overall=overall)).write.mode("append").option("mergeSchema", "true") \
    .saveAsTable("darts_gold.health_history")
display(report)

# COMMAND ----------

# MAGIC %md
# MAGIC Snapshot of the app's tables for the public app (src/analytics/snapshot.py). Written before a red report
# MAGIC fails the task, so the public app shows the same state, red included.

# COMMAND ----------

out = snapshot.APP_SNAPSHOT_DIR.format(catalog=catalog)
os.makedirs(out, exist_ok=True)
spark.conf.set("spark.sql.session.timeZone", "UTC")
for name, schema in snapshot.APP_TABLES.items():
    if spark.catalog.tableExists(f"{schema}.{name}"):
        snapshot.normalize(spark.table(f"{schema}.{name}").toPandas()).to_parquet(f"{out}/{name}.parquet", index=False)
print("snapshot:", sorted(os.listdir(out)))

# COMMAND ----------

if overall == health.RED:
    reds = report[report["status"] == health.RED]
    raise RuntimeError("Health report is RED: " + " | ".join(f"{r.check}: {r.message}" for r in reds.itertuples()))
print("overall:", overall)
