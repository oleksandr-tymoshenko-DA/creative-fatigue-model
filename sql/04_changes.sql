-- Change of every metric against the baseline as a log ratio, signed so that "+" is always better.
-- Shrinkage: a change is multiplied by tau^2 / (tau^2 + se^2), so a metric with few events pulls towards
-- zero smoothly instead of being switched on and off by a hard minimum.
CREATE OR REPLACE TABLE changes AS
WITH ratios AS (
    SELECT l.creative_id, l.week_start, l.metric, l.direction,
           b.num / NULLIF(b.den, 0) AS base_value,
           l.num / NULLIF(l.den, 0) AS week_value,
           CASE WHEN l.is_cost
                THEN LN((l.num / (l.den + 0.5)) / (b.num / (b.den + 0.5)))
                ELSE LN(((l.num + 0.5) / l.den) / ((b.num + 0.5) / b.den)) END AS log_ratio,
           SQRT(1.0 / (l.events + 0.5) + 1.0 / (b.events + 0.5) + POWER(p.noise_floor, 2)) AS se
    FROM metrics_long l
    JOIN baseline b USING (creative_id, metric)
    CROSS JOIN params p
    WHERE l.is_eligible AND l.week_start > b.baseline_end
      AND l.den > 0 AND b.den > 0 AND l.num >= 0
), steps AS (
    -- Week-over-week step; the first scored week is compared with the baseline itself.
    SELECT r.*, r.log_ratio - COALESCE(LAG(r.log_ratio) OVER w, 0) AS step
    FROM ratios r WINDOW w AS (PARTITION BY r.creative_id, r.metric ORDER BY r.week_start)
), breaks AS (
    -- People tire of an ad gradually. A metric that moves :break_ratio times within one week is tracking or
    -- settings, so it is left out of the score from that week on.
    SELECT s.*, BOOL_OR(ABS(s.step) >= LN(p.break_ratio) AND ABS(s.step) > 4 * s.se)
               OVER (PARTITION BY s.creative_id, s.metric ORDER BY s.week_start) AS is_broken
    FROM steps s CROSS JOIN params p
)
SELECT b.*,
       b.direction * GREATEST(-LN(p.cap), LEAST(LN(p.cap), b.log_ratio))
           * POWER(p.tau, 2) / (POWER(p.tau, 2) + POWER(b.se, 2)) AS signed_change
FROM breaks b CROSS JOIN params p;
