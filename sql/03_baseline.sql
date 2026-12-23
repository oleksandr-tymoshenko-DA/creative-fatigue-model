-- The creative is judged against itself: its first :baseline_weeks eligible weeks after the learning phase.
CREATE OR REPLACE TABLE baseline AS
WITH ranked AS (
    SELECT creative_id, week_start,
           ROW_NUMBER() OVER (PARTITION BY creative_id ORDER BY week_start) AS week_no
    FROM weekly WHERE is_eligible
)
SELECT l.creative_id, l.metric,
       SUM(l.num) AS num, SUM(l.den) AS den, SUM(l.events) AS events,
       MAX(l.week_start) AS baseline_end
FROM metrics_long l
JOIN ranked r USING (creative_id, week_start)
WHERE r.week_no <= (SELECT baseline_weeks FROM params)
GROUP BY 1, 2
HAVING COUNT(*) = (SELECT baseline_weeks FROM params);
