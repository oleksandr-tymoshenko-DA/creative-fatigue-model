import sys
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import generate_data
import refresh as refresh_module
from build_weights import MAX_WEIGHT, build
from run_pipeline import run

WEIGHTS = build()


def test_weights_sum_to_one_and_respect_cap():
    g = WEIGHTS.groupby(["platform", "optimisation", "format"]).weight
    assert (g.sum() - 1).abs().max() < 1e-4
    assert g.max().max() <= MAX_WEIGHT + 1e-6


def test_frequency_is_never_scored():
    assert WEIGHTS[WEIGHTS.metric == "frequency"].weight.eq(0).all()


def scenario(ctr_by_week, spend=lambda week: 60.0):
    """Three static creatives of one ad group; ctr_by_week = {creative: [CTR of week 0, 1, ...]}."""
    daily, reach = [], []
    for creative, ctrs in ctr_by_week.items():
        for w, ctr in enumerate(ctrs):
            for d in range(7):
                date = pd.Timestamp("2025-01-06") + pd.Timedelta(days=7 * w + d)
                imps = 20_000
                daily.append(dict(date=date, creative_id=creative, impressions=imps, spend=spend(w), clicks=round(imps * ctr),
                                  viewable_impressions=14_000, engagements=round(imps * ctr * 1.5), landing_page_views=round(imps * ctr * .7)))
            reach.append(dict(week_start=pd.Timestamp("2025-01-06") + pd.Timedelta(days=7 * w), creative_id=creative, reach=90_000))
    daily = pd.DataFrame(daily)
    for col in ["ad_recallers", "views_3s", "views", "video_starts", "watch_quartiles", "video_completes", "conversions"]:
        daily[col] = pd.array([pd.NA] * len(daily), dtype="Int64")
    dims = pd.DataFrame([dict(creative_id=c, ad_group_id="G1", campaign_id="C1", brand="Test", platform="Google Ads",
                              optimisation="clicks", format="static_image", first_day=pd.Timestamp("2025-01-06")) for c in ctr_by_week])
    con = run(dict(ad_daily=daily, ad_weekly_reach=pd.DataFrame(reach), creatives=dims, metric_weights=WEIGHTS))
    return con.sql("SELECT * FROM fatigue_weekly").df().sort_values("week_start").groupby("creative_id").status.last()


FLAT = [.010] * 8


def test_gradual_decay_of_one_creative_is_fatigue():
    s = scenario({"A": [.010, .010, .010, .009, .008, .007, .006, .005], "B": FLAT, "C": FLAT})
    assert s["A"] == "Fatigued"
    assert s["B"] == s["C"] == "Stable"


def test_common_step_is_an_ad_group_issue():
    step = [.010] * 5 + [.006] * 3
    assert set(scenario({"A": step, "B": step, "C": step})) == {"Ad group issue"}


def test_group_that_tires_together_is_still_fatigue():
    slope = [.010, .010, .010, .0093, .0086, .0079, .0072, .0066]
    assert set(scenario({"A": slope, "B": slope, "C": slope})) == {"Fatigued"}


def test_dearer_auction_is_not_fatigue():
    dearer = lambda week: 60.0 if week < 5 else 60.0 * (1.2 if week == 5 else 1.5)
    assert set(scenario({"A": FLAT, "B": FLAT, "C": FLAT}, dearer)) .isdisjoint({"Fatigued", "Early warning"})


def test_flat_performance_is_stable():
    assert set(scenario({"A": FLAT, "B": FLAT, "C": FLAT})) == {"Stable"}


def test_dashboard_table_keeps_all_spend():
    d = refresh_module.refresh(pd.Timestamp("2026-09-15"))
    latest = d[d.latest_week == "Yes"]
    assert d.groupby(["creative_id", "week_start"]).size().max() == 1
    assert set(latest.status_group) <= {"Worn out", "Early warning", "Not the creative", "No action", "Not scored yet"}
    assert (latest[latest.score.isna()].status_group == "Not scored yet").all()
    daily = generate_data.simulate(refresh_module.LIVE_SEED, refresh_module.LIVE_CAMPAIGNS, refresh_module.LIVE_WEEKS, retire=True)[0]
    assert abs(d.spend.sum() - daily[daily.date <= pd.Timestamp("2026-09-13")].spend.sum()) < 1
