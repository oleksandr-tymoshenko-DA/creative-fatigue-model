-- Fatigue score: weighted geometric mean of the changes, minus 1. -0.20 = metrics are a fifth worse on average.
CREATE OR REPLACE TABLE scores AS
WITH weighted AS (
    SELECT c.creative_id, c.week_start,
           SUM(c.signed_change * w.weight) FILTER (WHERE NOT c.is_broken)
               / NULLIF(SUM(w.weight) FILTER (WHERE NOT c.is_broken), 0)        AS log_score,
           -- the same mean without prices: did people respond worse, or did the auction get dearer?
           SUM(c.signed_change * w.weight) FILTER (WHERE NOT c.is_broken AND c.direction = 1)
               / NULLIF(SUM(w.weight) FILTER (WHERE NOT c.is_broken AND c.direction = 1), 0) AS log_response,
           COALESCE(SUM(w.weight) FILTER (WHERE NOT c.is_broken), 0)            AS coverage,
           BOOL_OR(c.is_broken)                                                 AS has_break,
           ARG_MIN(c.metric, c.signed_change * w.weight) FILTER (WHERE NOT c.is_broken) AS worst_metric
    FROM changes c
    JOIN creatives d USING (creative_id)
    JOIN metric_weights w
      ON w.platform = d.platform AND w.optimisation = d.optimisation
     AND w.format = d.format AND w.metric = c.metric
    WHERE w.weight > 0
    GROUP BY 1, 2
)
SELECT s.creative_id, d.ad_group_id, d.campaign_id, s.week_start, s.log_score,
       EXP(s.log_score) - 1 AS score, EXP(s.log_response) - 1 AS response_score, s.coverage, s.has_break, s.worst_metric,
       k.impressions, k.spend, k.impressions / NULLIF(r.reach, 0) AS frequency,
       s.log_score - COALESCE(LAG(s.log_score) OVER (PARTITION BY s.creative_id ORDER BY s.week_start), 0) AS step
FROM weighted s
JOIN creatives d USING (creative_id)
JOIN weekly k USING (creative_id, week_start)
LEFT JOIN ad_weekly_reach r USING (creative_id, week_start)
WHERE s.log_score IS NOT NULL;
