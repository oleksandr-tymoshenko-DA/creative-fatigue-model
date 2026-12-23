"""Score the model against the hidden truth of the simulator.

Thresholds are chosen on TRAIN seeds and reported on TEST seeds the tuning never saw. A creative-week is
truly fatigued when its hidden response multiplier lost at least 18% against its own baseline weeks.
"""
import itertools
import json
import pandas as pd

from build_weights import build
from generate_data import FATIGUED_BELOW, simulate
from run_pipeline import PARAMS, ROOT, run

TRAIN, TEST, CAMPAIGNS = [101, 102, 103], [501, 502, 503, 504, 505], 72
FLAGS = {"Fatigued", "Early warning"}


def tables(seed):
    daily, reach, dims, truth, events = simulate(seed, CAMPAIGNS)
    return dict(ad_daily=daily, ad_weekly_reach=reach, creatives=dims, metric_weights=build()), truth, events


def labelled(con, truth, events):
    """Model output joined with the truth of the same week."""
    con.register("truth_src", truth)
    f = con.sql("""
        WITH t AS (SELECT creative_id, CAST(DATE_TRUNC('week', date) AS DATE) AS week_start, AVG(response_multiplier) AS m FROM truth_src GROUP BY 1, 2),
        b AS (SELECT creative_id, MAX(baseline_end) AS baseline_end FROM baseline GROUP BY 1),
        base AS (SELECT t.creative_id, AVG(t.m) AS m0 FROM t JOIN weekly w USING (creative_id, week_start) JOIN b USING (creative_id)
                 WHERE w.is_eligible AND t.week_start <= b.baseline_end GROUP BY 1),
        ctr AS (SELECT creative_id, week_start, EXP(log_ratio) - 1 AS ctr_change FROM changes WHERE metric = 'ctr')
        SELECT f.*, t.m / base.m0 AS true_response, ctr.ctr_change
        FROM fatigue_weekly f JOIN t USING (creative_id, week_start) JOIN base USING (creative_id) LEFT JOIN ctr USING (creative_id, week_start)
    """).df()
    f["truth"] = f.true_response <= FATIGUED_BELOW
    ev = events[events.event == "audience_shift"].set_index("ad_group_id").date
    f["shifted"] = f.week_start >= f.ad_group_id.map(ev).fillna(pd.Timestamp.max.normalize())
    ev = events[events.event == "auction_inflation"].set_index("campaign_id").date
    f["inflated"] = f.week_start >= f.campaign_id.map(ev).fillna(pd.Timestamp.max.normalize())
    return f


def false_alarms(pred, truth, where):
    """Share of healthy creative-weeks under a confounder that were flagged as fatigue."""
    healthy = ~truth & where
    return (pred & healthy).sum() / max(healthy.sum(), 1)


def prf(pred, truth):
    tp, fp, fn = (pred & truth).sum(), (pred & ~truth).sum(), (~pred & truth).sum()
    p, r = tp / max(tp + fp, 1), tp / max(tp + fn, 1)
    return dict(precision=p, recall=r, f1=2 * p * r / max(p + r, 1e-9))


def tune(train, taus, gates=(-.03, -.05, -.07, -.09, -.12)):
    best, best_f1 = None, -1
    for tau, burn, step, gate in itertools.product(taus, [-.08, -.10, -.12, -.15], [.08, .10, .13], gates):
        prm = dict(tau=tau, burn=burn, group_step=step, response_gate=gate)
        f = pd.concat([labelled(run(t, prm), tr, ev) for t, tr, ev in train])
        f1 = prf(f.status.isin(FLAGS), f.truth)["f1"]
        if f1 > best_f1:
            best, best_f1 = prm, f1
    return best, best_f1


def main():
    train, test = [tables(s) for s in TRAIN], [tables(s) for s in TEST]

    best, best_f1 = tune(train, [.20, .30])
    flat, _ = tune(train, [10.0], (-.05, -.09))   # tau = 10 switches shrinkage off; its thresholds are tuned separately to be fair
    print("chosen on train:", best, "F1", round(best_f1, 3))

    tr = pd.concat([labelled(run(t, best), x, ev) for t, x, ev in train])
    ctr_cut = max([c / 100 for c in range(-40, -4)], key=lambda c: prf(tr.ctr_change <= c, tr.truth)["f1"])

    out = pd.concat([labelled(run(t, best), x, ev).assign(seed=s) for s, (t, x, ev) in zip(TEST, test)])
    variants = {
        "Full model": out.status.isin(FLAGS),
        "Score only, no group-step correction": out.score <= best["burn"],
        f"CTR rule, tuned ({ctr_cut:.0%})": out.ctr_change <= ctr_cut,
        "CTR rule, common -20%": out.ctr_change <= -.20,
    }
    no_shrink = pd.concat([labelled(run(t, flat), x, ev) for t, x, ev in test])
    def row(name, pred, f):
        return dict(method=name, **prf(pred, f.truth), false_alarms_audience_shift=false_alarms(pred, f.truth, f.shifted),
                    false_alarms_dearer_auction=false_alarms(pred, f.truth, f.inflated & ~f.shifted))
    rows = [row(k, v, out) for k, v in variants.items()]
    rows.append(row("Full model without shrinkage (re-tuned)", no_shrink.status.isin(FLAGS), no_shrink))
    rows.append(row("Full model without the price check", out.status.isin(FLAGS | {"Auction issue"}), out))
    res = pd.DataFrame(rows).round(3)
    per_seed = [prf(g.status.isin(FLAGS), g.truth)["f1"] for _, g in out.groupby("seed")]
    res.to_csv(ROOT / "data" / "evaluation.csv", index=False)
    (ROOT / "data" / "tuned_params.json").write_text(json.dumps({**PARAMS, **best}, indent=2))
    print(res.to_string(index=False))
    print("creative-weeks in test:", len(out), "| truly fatigued:", f"{out.truth.mean():.0%}", "| F1 by seed:", [round(float(x), 3) for x in per_seed])
    print(out.groupby("status").truth.agg(["count", "mean"]).round(2))


if __name__ == "__main__":
    main()
