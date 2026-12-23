-- One row per creative and calendar week. The first :warmup_days days are the learning phase and are left out.
CREATE OR REPLACE TABLE weekly AS
WITH first_day AS (
    SELECT creative_id, MIN(date) AS first_date FROM ad_daily WHERE impressions > 0 GROUP BY 1
)
SELECT
    d.creative_id,
    CAST(DATE_TRUNC('week', d.date) AS DATE) AS week_start,
    COUNT(*)                     AS active_days,
    SUM(d.impressions)           AS impressions,
    SUM(d.spend)                 AS spend,
    SUM(d.clicks)                AS clicks,
    SUM(d.engagements)           AS engagements,
    SUM(d.ad_recallers)          AS ad_recallers,
    SUM(d.viewable_impressions)  AS viewable_impressions,
    SUM(d.views_3s)              AS views_3s,
    SUM(d.views)                 AS views,
    SUM(d.video_starts)          AS video_starts,
    SUM(d.video_starts) * 4      AS video_starts_x4,
    SUM(d.watch_quartiles)       AS watch_quartiles,
    SUM(d.video_completes)       AS video_completes,
    SUM(d.landing_page_views)    AS landing_page_views,
    SUM(d.conversions)           AS conversions,
    COUNT(*) >= (SELECT min_active_days FROM params)
        AND SUM(d.impressions) >= (SELECT min_impressions FROM params) AS is_eligible
FROM ad_daily d
JOIN first_day f USING (creative_id)
WHERE d.impressions > 0
  AND d.date >= f.first_date + CAST((SELECT warmup_days FROM params) AS INTEGER)
GROUP BY 1, 2;
