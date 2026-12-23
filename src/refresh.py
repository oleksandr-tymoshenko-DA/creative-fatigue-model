"""Weekly refresh for the dashboard: cut the simulated media account at the last full week, score it, export one table.

The simulator is deterministic, so past weeks never change: every run only adds the newest one, the way a real
account grows. All the logic of the exported table is in sql/07_dashboard.sql.
"""
import argparse
import pandas as pd

import generate_data
from build_weights import build
from run_pipeline import ROOT, run

LIVE_START, LIVE_WEEKS, LIVE_CAMPAIGNS, LIVE_SEED = pd.Timestamp("2026-06-29"), 104, 270, 11


def refresh(as_of: pd.Timestamp) -> pd.DataFrame:
    last_sunday = as_of.normalize() - pd.Timedelta(days=(as_of.weekday() + 1) % 7)
    generate_data.START = LIVE_START
    daily, reach, dims, _, _ = generate_data.simulate(LIVE_SEED, LIVE_CAMPAIGNS, LIVE_WEEKS, retire=True)
    daily, reach = daily[daily.date <= last_sunday], reach[reach.week_start <= last_sunday]
    dims = dims[dims.creative_id.isin(daily.creative_id)]
    con = run(dict(ad_daily=daily, ad_weekly_reach=reach, creatives=dims, metric_weights=build()))
    return con.sql("SELECT * FROM dashboard ORDER BY week_start, creative_id").df()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default=None, help="YYYY-MM-DD, default today")
    a = ap.parse_args()
    out = refresh(pd.Timestamp(a.as_of) if a.as_of else pd.Timestamp.today())
    (ROOT / "dashboard").mkdir(exist_ok=True)
    out.to_csv(ROOT / "dashboard" / "creative_fatigue.csv", index=False)
    last = out[out.latest_week == "Yes"]
    print(f"{len(out):,} rows, {last.week_label.iloc[0]}, {len(last)} live creatives:", last.status_group.value_counts().to_dict())
