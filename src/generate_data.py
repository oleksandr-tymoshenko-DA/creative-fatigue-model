"""Synthetic ad-delivery data with a known truth about creative fatigue.

Every creative has a hidden response multiplier. It stays at 1 until people have seen the ad too many
times, then decays. The model only sees the noisy daily counts; the hidden multiplier goes to a
separate file and is used for evaluation only.

Confounders that look like fatigue but are not:
  * audience shift    - the whole ad group drops at once
  * auction inflation - impressions get dearer for the whole campaign
  * tracking break    - conversions or viewability of one creative jump overnight
  * learning phase, weekday effect, daily overdispersion, small volumes
"""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd

from build_weights import FORMATS, OPTIMISATIONS, PLATFORMS, VIDEO, format_allowed

ROOT = Path(__file__).resolve().parents[1]
BRANDS = ["Northwind Home", "Lumen Bank", "Pico Foods", "Atlas Travel", "Verde Fashion", "Orbit Telecom"]
START = pd.Timestamp("2025-01-06")  # a Monday

CPM = {"Meta": 4.5, "TikTok": 3.2, "DV360": 2.8, "Google Ads": 3.6}
CTR = {"Meta": .011, "TikTok": .008, "DV360": .0022, "Google Ads": .006}
FMT_CTR = {"static_image": 1.0, "carousel": 1.15, "html5_banner": .9, "short_video": .95, "long_video": .8, "bumper": .35}
# How strongly each rate follows the hidden response multiplier.
ELASTICITY = dict(ctr=1.0, er=1.0, hook=.75, view=.7, watch=.45, complete=.55, recall=.7, lpv=.1, cvr=.35, viewability=.05)
AUCTION_ELASTICITY = -.30   # a tired creative also pays more per impression
FATIGUED_BELOW = .82        # truth label: the week lost at least 18% of the response


def simulate(seed: int, n_campaigns: int, weeks: int = 20, retire: bool = False):
    """retire=True: the media team switches a worn-out creative off 3-7 weeks after fatigue sets in."""
    rng = np.random.default_rng(seed)
    daily, reach, truth, dims, events = [], [], [], [], []
    cid = 0
    for c in range(n_campaigns):
        platform = PLATFORMS[c % len(PLATFORMS)]
        brand = BRANDS[rng.integers(len(BRANDS))]
        opts = [o for o in OPTIMISATIONS if any(format_allowed(platform, o, f) for f in FORMATS)]
        opt = opts[rng.integers(len(opts))]
        fmts = [f for f in FORMATS if format_allowed(platform, opt, f)]
        n_days = int(rng.integers(8, 15)) * 7
        first = int(rng.integers(0, max(1, weeks * 7 - n_days + 1)))
        t = np.arange(n_days)
        campaign = f"C{c + 1:03d}"

        inflation = np.ones(n_days)
        if rng.random() < .20:
            s = int(rng.integers(28, n_days - 14))
            inflation[s:] = rng.uniform(1.25, 1.6)
            events.append((campaign, "", "", "auction_inflation", START + pd.Timedelta(days=first + s)))

        for g in range(int(rng.integers(1, 4))):
            group = f"{campaign}-G{g + 1}"
            audience = rng.lognormal(np.log(220_000), .6)
            shift = np.ones(n_days)
            if rng.random() < .22:
                s = int(rng.integers(28, n_days - 14))
                shift[s:] = rng.uniform(.60, .80)
                events.append((campaign, group, "", "audience_shift", START + pd.Timedelta(days=first + s)))
            group_noise = np.exp(rng.normal(0, .04, n_days))

            for _ in range(int(rng.integers(2, 6))):
                cid += 1
                creative = f"CR{cid:04d}"
                fmt = fmts[rng.integers(len(fmts))]
                is_video = fmt in VIDEO
                quality = np.exp(rng.normal(0, .25))
                late = int(rng.integers(0, 21)) if rng.random() < .3 else 0
                volume = rng.lognormal(np.log(6500), .7)
                weekday = 1 + .12 * np.sin(2 * np.pi * (t + first) / 7)
                imps = rng.poisson(volume * weekday * np.exp(rng.normal(0, .12, n_days)))
                imps[:late] = 0

                # Frequency saturates as the audience is used up; fatigue starts at a creative-specific threshold.
                cum = np.cumsum(imps)
                reach_cum = audience * (1 - np.exp(-cum / audience))
                freq = np.where(reach_cum > 0, cum / np.maximum(reach_cum, 1), 0)
                threshold = 1 + rng.lognormal(np.log(1.0), .6)
                onset = int(np.argmax(freq > threshold)) if (freq > threshold).any() else n_days
                speed = rng.uniform(.06, .22)
                m = np.maximum(np.exp(-speed * np.maximum(0, t - onset) / 7), .40)

                if retire and onset < n_days:
                    imps[onset + int(rng.integers(21, 50)):] = 0

                learning = np.where(t - late < 5, .80 + .04 * np.maximum(t - late, 0), 1.0)
                rate = quality * shift * group_noise * learning * np.exp(rng.normal(0, .05, n_days))

                def p(base, key, cap=.98):
                    return np.clip(base * rate * m ** ELASTICITY[key], 0, cap)

                def draw(n, prob):
                    return rng.binomial(n, prob)

                row = dict.fromkeys(["clicks", "engagements", "ad_recallers", "viewable_impressions", "views_3s", "views",
                                     "video_starts", "watch_quartiles", "video_completes", "landing_page_views", "conversions"])
                row["clicks"] = draw(imps, p(CTR[platform] * FMT_CTR[fmt], "ctr", .3))
                if platform != "DV360":
                    row["engagements"] = draw(imps, p(.018 if platform == "TikTok" else .012, "er", .4))
                if platform == "Meta":
                    row["ad_recallers"] = draw(imps, p(.035, "recall", .5))
                if platform in {"DV360", "Google Ads"}:
                    v = np.clip(rng.uniform(.55, .78) * m ** ELASTICITY["viewability"] * np.exp(rng.normal(0, .03, n_days)), 0, .95)
                    if rng.random() < .04:
                        s = int(rng.integers(28, n_days - 7)); v[s:] *= .12
                        events.append((campaign, group, creative, "tracking_break", START + pd.Timedelta(days=first + s)))
                    row["viewable_impressions"] = draw(imps, v)
                if is_video:
                    starts = draw(imps, np.full(n_days, .92))
                    row["video_starts"] = starts
                    if fmt != "bumper":
                        row["views_3s"] = draw(imps, p(.34 if fmt == "short_video" else .28, "hook", .9))
                        row["views"] = draw(row["views_3s"], np.clip((.55 if fmt == "short_video" else .38) * (rate * m ** .3) ** .5, 0, .95))
                        q = np.clip((.42 if fmt == "short_video" else .27) * (rate ** .5) * m ** ELASTICITY["watch"], .02, .9)
                        row["watch_quartiles"] = draw(starts * 4, q)
                        row["video_completes"] = draw(starts, np.clip(q * .55 * m ** .1, .005, .8))
                if opt in {"clicks", "landing_page_views", "leads", "purchases"}:
                    row["landing_page_views"] = draw(row["clicks"], np.clip(.74 * m ** ELASTICITY["lpv"], 0, .95))
                if opt in {"leads", "purchases"}:
                    cvr = np.clip((.075 if opt == "leads" else .035) * quality ** .4 * m ** ELASTICITY["cvr"], 0, .5)
                    if rng.random() < .05:
                        s = int(rng.integers(28, n_days - 7)); cvr[s:] *= .10
                        events.append((campaign, group, creative, "tracking_break", START + pd.Timedelta(days=first + s)))
                    row["conversions"] = draw(row["clicks"], cvr)

                spend = imps / 1000 * CPM[platform] * inflation * m ** AUCTION_ELASTICITY * np.exp(rng.normal(0, .06, n_days))
                dates = START + pd.to_timedelta(first + t, unit="D")
                live = imps > 0
                frame = {"date": dates[live], "creative_id": creative, "impressions": imps[live], "spend": spend[live].round(2)}
                frame |= {k: (v[live] if v is not None else np.full(live.sum(), np.nan)) for k, v in row.items()}
                daily.append(pd.DataFrame(frame))
                # Unique reach cannot be summed from days, so platforms report it per week: a separate table.
                wk = pd.DataFrame({"week_start": dates - pd.to_timedelta(dates.weekday, unit="D"), "imps": imps}).groupby("week_start").imps.sum()
                wk = wk[wk > 0]
                reach.append(pd.DataFrame({"week_start": wk.index, "creative_id": creative,
                                           "reach": (audience * (1 - np.exp(-wk.values / audience))).round().astype(int)}))
                truth.append(pd.DataFrame({"date": dates[live], "creative_id": creative, "response_multiplier": m[live].round(4)}))
                dims.append((creative, group, campaign, brand, platform, opt, fmt, dates[live][0]))

    daily = pd.concat(daily, ignore_index=True)
    counts = [c for c in daily.columns if c not in {"date", "creative_id", "spend"}]
    daily[counts] = daily[counts].astype("Int64")
    dims = pd.DataFrame(dims, columns=["creative_id", "ad_group_id", "campaign_id", "brand", "platform", "optimisation", "format", "first_day"])
    events = pd.DataFrame(events, columns=["campaign_id", "ad_group_id", "creative_id", "event", "date"])
    return daily, pd.concat(reach, ignore_index=True), dims, pd.concat(truth, ignore_index=True), events


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--campaigns", type=int, default=72)
    ap.add_argument("--out", default=str(ROOT / "data"))
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    daily, reach, dims, truth, events = simulate(a.seed, a.campaigns)
    daily.to_csv(out / "ad_daily.csv", index=False)
    reach.to_csv(out / "ad_weekly_reach.csv", index=False)
    dims.to_csv(out / "creatives.csv", index=False)
    truth.to_csv(out / "truth_daily.csv", index=False)
    events.to_csv(out / "truth_events.csv", index=False)
    print(f"{len(daily):,} daily rows | {len(dims)} creatives | {dims.ad_group_id.nunique()} ad groups | {dims.campaign_id.nunique()} campaigns")
    print(events.event.value_counts().to_dict())
    last = truth.groupby("creative_id").response_multiplier.last()
    print(f"creatives truly fatigued at the end: {(last <= FATIGUED_BELOW).mean():.0%}")
