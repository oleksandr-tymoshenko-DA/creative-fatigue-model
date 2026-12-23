"""Load the CSV files into DuckDB and run the SQL model step by step."""
from pathlib import Path
import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PARAMS = dict(warmup_days=5, min_active_days=5, min_impressions=5000, baseline_weeks=2, noise_floor=0.04, tau=0.30,
              cap=2.5, break_ratio=2.5, min_coverage=0.6, burn=-0.12, improve=0.10, group_step=0.13, response_gate=-0.07)


def load(data: Path) -> dict:
    dates = {"ad_daily": ["date"], "ad_weekly_reach": ["week_start"], "creatives": ["first_day"], "metric_weights": []}
    base = {n: pd.read_csv((data if n != "metric_weights" else ROOT / "data") / f"{n}.csv", parse_dates=d) for n, d in dates.items()}
    return base


def run(tables: dict, params: dict | None = None) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    for name, frame in tables.items():
        con.register(f"{name}_src", frame)
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM {name}_src")
    con.execute("ALTER TABLE ad_daily ALTER date TYPE DATE")
    con.execute("ALTER TABLE ad_weekly_reach ALTER week_start TYPE DATE")
    con.register("params", pd.DataFrame([{**PARAMS, **(params or {})}]))
    for path in sorted((ROOT / "sql").glob("*.sql")):
        con.execute(path.read_text())
    return con


if __name__ == "__main__":
    con = run(load(ROOT / "data"))
    con.sql("SELECT f.*, d.brand, d.platform, d.optimisation, d.format FROM fatigue_weekly f JOIN creatives d USING (creative_id) "
            "ORDER BY week_start, creative_id").df().to_csv(ROOT / "data" / "fatigue_weekly.csv", index=False)
    print(con.sql("SELECT status, COUNT(*) AS creative_weeks, ROUND(AVG(score), 3) AS avg_score FROM fatigue_weekly GROUP BY 1 ORDER BY 2 DESC"))
