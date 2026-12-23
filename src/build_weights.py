"""Build the metric-weight matrix from rules instead of typing weights by hand.

weight(platform, optimisation, format, metric) is proportional to
    stage importance for the optimisation
  x share of the metric inside its funnel stage
  x boost if the metric is the optimisation's own goal
  x availability (does the metric exist for this platform and format?)
then capped at MAX_WEIGHT and normalised to 1.
"""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
MAX_WEIGHT, GOAL_BOOST, MIN_WEIGHT = 0.35, 2.5, 0.02

PLATFORMS = ["Meta", "TikTok", "DV360", "Google Ads"]
VIDEO = {"short_video", "long_video", "bumper"}
FORMATS = ["static_image", "carousel", "html5_banner", "short_video", "long_video", "bumper"]
FORMATS_BY_PLATFORM = {
    "Meta": {"static_image", "carousel", "short_video", "long_video"},
    "TikTok": {"carousel", "short_video", "long_video"},
    "DV360": {"static_image", "html5_banner", "short_video", "long_video", "bumper"},
    "Google Ads": {"static_image", "html5_banner", "short_video", "long_video", "bumper"},
}

# metric: (funnel stage, share inside the stage, direction, numerator, denominator)
# direction -1 marks costs, where lower is better.
METRICS = {
    "cpm":             ("delivery",    1.0, -1, "spend", "impressions"),
    "viewability":     ("attention",   0.8,  1, "viewable_impressions", "impressions"),
    "hook_rate":       ("attention",   1.0,  1, "views_3s", "impressions"),
    "view_rate":       ("consumption", 1.0,  1, "views", "impressions"),
    "hold_rate":       ("consumption", 0.7,  1, "views", "views_3s"),
    "avg_watch_pct":   ("consumption", 0.8,  1, "watch_quartiles", "video_starts_x4"),
    "completion_rate": ("consumption", 0.8,  1, "video_completes", "video_starts"),
    "cpv":             ("consumption", 0.7, -1, "spend", "views"),
    "cpcv":            ("consumption", 0.5, -1, "spend", "video_completes"),
    "ctr":             ("response",    1.0,  1, "clicks", "impressions"),
    "cpc":             ("response",    0.6, -1, "spend", "clicks"),
    "engagement_rate": ("response",    0.6,  1, "engagements", "impressions"),
    "ad_recall_rate":  ("response",    0.5,  1, "ad_recallers", "impressions"),
    "lp_view_rate":    ("outcome",     0.6,  1, "landing_page_views", "clicks"),
    "cvr":             ("outcome",     1.0,  1, "conversions", "clicks"),
    "cpa":             ("outcome",     0.8, -1, "spend", "conversions"),
    # Frequency explains fatigue, it does not measure it: reported, never scored.
    "frequency":       ("context",     0.0, -1, "impressions", "reach"),
}

# optimisation: importance of (delivery, attention, consumption, response, outcome) and its goal metrics
OPTIMISATIONS = {
    "reach":              ((.30, .30, .20, .20, .00), ["cpm"]),
    "ad_recall":          ((.15, .30, .25, .30, .00), ["ad_recall_rate"]),
    "viewable_impr":      ((.20, .50, .15, .15, .00), ["viewability"]),
    "video_views":        ((.10, .20, .55, .15, .00), ["view_rate", "cpv"]),
    "completed_views":    ((.10, .15, .60, .15, .00), ["completion_rate", "cpcv"]),
    "engagement":         ((.05, .20, .15, .60, .00), ["engagement_rate"]),
    "clicks":             ((.05, .15, .10, .65, .05), ["ctr", "cpc"]),
    "landing_page_views": ((.05, .15, .05, .45, .30), ["lp_view_rate", "ctr"]),
    "leads":              ((.05, .10, .05, .30, .50), ["cvr", "cpa"]),
    "purchases":          ((.05, .10, .05, .25, .55), ["cvr", "cpa"]),
}
STAGES = ["delivery", "attention", "consumption", "response", "outcome"]
VIDEO_ONLY = {"hook_rate", "view_rate", "hold_rate", "avg_watch_pct", "completion_rate", "cpv", "cpcv"}


def format_allowed(platform: str, optimisation: str, fmt: str) -> bool:
    if fmt not in FORMATS_BY_PLATFORM[platform]:
        return False
    if optimisation in {"video_views", "completed_views"} and (fmt not in VIDEO or fmt == "bumper"):
        return False
    if optimisation == "ad_recall" and platform != "Meta":
        return False
    if fmt == "bumper" and optimisation not in {"reach", "viewable_impr"}:
        return False
    if optimisation == "viewable_impr" and platform in {"Meta", "TikTok"}:
        return False
    if optimisation == "engagement" and platform == "DV360":
        return False
    return True


def metric_available(platform: str, optimisation: str, fmt: str, metric: str) -> bool:
    if metric == "frequency":
        return True
    if metric in VIDEO_ONLY and fmt not in VIDEO:
        return False
    if fmt == "bumper" and metric in VIDEO_ONLY:
        return False  # non-skippable: watching to the end is not a choice
    if metric == "viewability" and platform in {"Meta", "TikTok"}:
        return False
    if metric == "ad_recall_rate" and platform != "Meta":
        return False
    if metric == "engagement_rate" and platform == "DV360":
        return False
    if metric in {"lp_view_rate", "cvr", "cpa"} and optimisation not in {
            "clicks", "landing_page_views", "leads", "purchases"}:
        return False
    if metric in {"cvr", "cpa"} and optimisation in {"clicks", "landing_page_views"}:
        return False
    return True


def cap_and_normalise(w: dict) -> dict:
    """Scale to 1 and hand anything above MAX_WEIGHT to the uncapped metrics."""
    total = sum(w.values())
    w = {k: v / total for k, v in w.items()}
    w = {k: v for k, v in w.items() if v >= MIN_WEIGHT}
    total = sum(w.values())
    w = {k: v / total for k, v in w.items()}
    capped = set()
    while any(v > MAX_WEIGHT + 1e-12 for k, v in w.items() if k not in capped):
        capped |= {k for k, v in w.items() if v > MAX_WEIGHT + 1e-12}
        free = sum(v for k, v in w.items() if k not in capped)
        if free <= 0:
            break
        left = 1 - MAX_WEIGHT * len(capped)
        w = {k: MAX_WEIGHT if k in capped else v * left / free for k, v in w.items()}
    return w


def build() -> pd.DataFrame:
    rows = []
    for platform in PLATFORMS:
        for opt, (importance, goals) in OPTIMISATIONS.items():
            stage_weight = dict(zip(STAGES, importance))
            for fmt in FORMATS:
                if not format_allowed(platform, opt, fmt):
                    continue
                avail = [m for m in METRICS if metric_available(platform, opt, fmt, m) and m != "frequency"]
                raw = {}
                for stage in STAGES:
                    inside = {m: METRICS[m][1] * (GOAL_BOOST if m in goals else 1)
                              for m in avail if METRICS[m][0] == stage}
                    total = sum(inside.values())
                    for m, share in inside.items():
                        raw[m] = stage_weight[stage] * share / total
                w = cap_and_normalise({m: v for m, v in raw.items() if v > 0})
                for m in METRICS:
                    rows.append((platform, opt, fmt, m, METRICS[m][0], METRICS[m][2], round(w.get(m, 0.0), 6)))
    return pd.DataFrame(rows, columns=["platform", "optimisation", "format", "metric", "stage", "direction", "weight"])


if __name__ == "__main__":
    df = build()
    df.to_csv(ROOT / "data" / "metric_weights.csv", index=False)
    combos = df.groupby(["platform", "optimisation", "format"]).weight.agg(["sum", "max"])
    print(f"{len(combos)} valid combinations x {df.metric.nunique()} metrics")
    print("weight sums:", combos["sum"].min().round(4), "-", combos["sum"].max().round(4), "| max weight:", combos["max"].max())
