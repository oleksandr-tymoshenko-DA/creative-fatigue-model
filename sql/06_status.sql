-- Is it the creative or its environment? Fatigue is a slope, a change of audience or auction is a step.
-- When the OTHER creatives of the ad group drop abruptly in the same week, that common step is removed from the
-- creative's score for good. A group that simply tires together has no abrupt step, so its fatigue stays visible.
-- Fatigue also has to show in how people respond: a drop made of prices alone is the auction, not the creative.
CREATE OR REPLACE TABLE fatigue_weekly AS
WITH peers AS (
    SELECT a.creative_id, a.week_start, MEDIAN(b.step) AS peer_step, MEDIAN(b.score) AS peer_score, COUNT(*) AS peers
    FROM scores a JOIN scores b
      ON b.ad_group_id = a.ad_group_id AND b.week_start = a.week_start AND b.creative_id <> a.creative_id
    GROUP BY 1, 2
), shocks AS (
    SELECT s.*, x.peer_score, COALESCE(x.peers, 0) AS peers,
           -- the common part of the drop: never more than the creative's own step
           CASE WHEN x.peer_step <= -p.group_step AND s.step <= -p.group_step / 2
                THEN GREATEST(x.peer_step, s.step) ELSE 0 END AS shock
    FROM scores s
    LEFT JOIN peers x USING (creative_id, week_start)
    CROSS JOIN params p
), adjusted AS (
    SELECT *, EXP(log_score - SUM(shock) OVER w) - 1 AS adjusted_score, SUM(shock) OVER w < 0 AS had_group_shock
    FROM shocks WINDOW w AS (PARTITION BY creative_id ORDER BY week_start)
), lagged AS (
    SELECT *, LAG(adjusted_score) OVER w AS prev_score, LAG(week_start) OVER w AS prev_week
    FROM adjusted WINDOW w AS (PARTITION BY creative_id ORDER BY week_start)
)
SELECT creative_id, ad_group_id, campaign_id, week_start, score, response_score, adjusted_score, peer_score, peers, had_group_shock,
       coverage, has_break, worst_metric, impressions, spend, frequency,
       CASE
           WHEN coverage < p.min_coverage                                          THEN 'Check data'
           WHEN adjusted_score <= p.burn AND response_score > p.response_gate         THEN 'Auction issue'
           WHEN adjusted_score <= p.burn AND prev_score <= p.burn
                AND prev_week = week_start - 7                                     THEN 'Fatigued'
           WHEN adjusted_score <= p.burn                                           THEN 'Early warning'
           WHEN score <= p.burn                                                    THEN 'Ad group issue'
           WHEN adjusted_score <= p.burn * 0.6                                     THEN 'Watch'
           WHEN adjusted_score >= p.improve                                        THEN 'Improving'
           ELSE 'Stable'
       END AS status
FROM lagged CROSS JOIN params p;
