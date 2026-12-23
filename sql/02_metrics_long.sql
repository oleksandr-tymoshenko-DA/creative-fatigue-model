-- Unpivot to one row per creative, week and metric: numerator, denominator and direction.
-- "events" is the count that carries the sampling noise: the numerator of a rate, the denominator of a cost.
CREATE OR REPLACE TABLE metrics_long AS
SELECT w.creative_id, w.week_start, w.is_eligible, m.metric, m.direction, m.is_cost, m.num, m.den,
       CASE WHEN m.is_cost THEN m.den ELSE m.num END AS events
FROM weekly w
CROSS JOIN LATERAL (VALUES
    ('cpm',             -1, TRUE,  w.spend,                w.impressions),
    ('viewability',      1, FALSE, w.viewable_impressions, w.impressions),
    ('hook_rate',        1, FALSE, w.views_3s,             w.impressions),
    ('view_rate',        1, FALSE, w.views,                w.impressions),
    ('hold_rate',        1, FALSE, w.views,                w.views_3s),
    ('avg_watch_pct',    1, FALSE, w.watch_quartiles,      w.video_starts_x4),
    ('completion_rate',  1, FALSE, w.video_completes,      w.video_starts),
    ('cpv',             -1, TRUE,  w.spend,                w.views),
    ('cpcv',            -1, TRUE,  w.spend,                w.video_completes),
    ('ctr',              1, FALSE, w.clicks,               w.impressions),
    ('cpc',             -1, TRUE,  w.spend,                w.clicks),
    ('engagement_rate',  1, FALSE, w.engagements,          w.impressions),
    ('ad_recall_rate',   1, FALSE, w.ad_recallers,         w.impressions),
    ('lp_view_rate',     1, FALSE, w.landing_page_views,   w.clicks),
    ('cvr',              1, FALSE, w.conversions,          w.clicks),
    ('cpa',             -1, TRUE,  w.spend,                w.conversions)
) AS m(metric, direction, is_cost, num, den)
WHERE m.num IS NOT NULL AND m.den IS NOT NULL;
