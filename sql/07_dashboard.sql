-- One flat table for the dashboard: every creative-week with delivery, readable names and the flags it filters on.
-- Weeks the model cannot score yet stay in as 'Not scored yet', so spend always adds up to the whole account.
CREATE OR REPLACE TABLE dashboard AS
WITH delivery AS (
    SELECT creative_id, CAST(DATE_TRUNC('week', date) AS DATE) AS week_start,
           SUM(spend) AS spend, SUM(impressions) AS impressions
    FROM ad_daily GROUP BY 1, 2
), calendar AS (
    SELECT week_start, DENSE_RANK() OVER (ORDER BY week_start DESC) AS weeks_back, MAX(week_start) OVER () AS last_week
    FROM (SELECT DISTINCT week_start FROM delivery)
), named AS (
    SELECT v.week_start, c.weeks_back, c.last_week, v.creative_id, d.brand, d.platform, d.ad_group_id,
           v.spend, v.impressions, v.impressions / NULLIF(r.reach, 0) AS frequency,
           f.score, f.adjusted_score, f.peer_score, COALESCE(f.peers, 0) AS peers, COALESCE(f.status, 'Not scored') AS status,
           DATE_DIFF('week', CAST(DATE_TRUNC('week', d.first_day) AS DATE), v.week_start) + 1 AS week_of_life,
           CASE d.optimisation WHEN 'viewable_impr' THEN 'Viewability'
                ELSE UPPER(LEFT(d.optimisation, 1)) || REPLACE(SUBSTR(d.optimisation, 2), '_', ' ') END AS campaign_goal,
           CASE d.format WHEN 'static_image' THEN 'Static' WHEN 'html5_banner' THEN 'HTML5 banner'
                ELSE UPPER(LEFT(d.format, 1)) || REPLACE(SUBSTR(d.format, 2), '_', ' ') END AS format,
           CASE WHEN d.format IN ('short_video', 'bumper') THEN 'Short video' WHEN d.format = 'long_video' THEN 'Long video'
                ELSE 'Static and banners' END AS format_family,
           CASE f.worst_metric
                WHEN 'cvr' THEN 'Conversion rate'      WHEN 'cpv' THEN 'Cost per view'   WHEN 'cpcv' THEN 'Cost per completed view'
                WHEN 'hook_rate' THEN '3-sec views'    WHEN 'avg_watch_pct' THEN 'Watch time'
                WHEN 'completion_rate' THEN 'Completion' WHEN 'engagement_rate' THEN 'Engagement'
                WHEN 'ad_recall_rate' THEN 'Ad recall' WHEN 'lp_view_rate' THEN 'Landing page views'
                WHEN 'ctr' THEN 'CTR' WHEN 'cpc' THEN 'CPC' WHEN 'cpm' THEN 'CPM' WHEN 'cpa' THEN 'CPA'
                ELSE COALESCE(UPPER(LEFT(f.worst_metric, 1)) || REPLACE(SUBSTR(f.worst_metric, 2), '_', ' '), '') END AS main_driver
    FROM delivery v
    JOIN calendar c USING (week_start)
    JOIN creatives d USING (creative_id)
    LEFT JOIN ad_weekly_reach r USING (creative_id, week_start)
    LEFT JOIN fatigue_weekly f USING (creative_id, week_start)
), grouped AS (
    SELECT *, CASE WHEN status = 'Fatigued' THEN 'Worn out'
                   WHEN status = 'Early warning' THEN 'Early warning'
                   WHEN status IN ('Ad group issue', 'Auction issue') THEN 'Not the creative'
                   WHEN status IN ('Not scored', 'Check data') THEN 'Not scored yet'
                   ELSE 'No action' END AS status_group
    FROM named
), per_creative AS (
    -- state on the latest week, and the first worn-out week for the lifespan curve
    SELECT creative_id,
           MAX(status_group) FILTER (WHERE weeks_back = 1)            AS latest_status,
           MAX(spend) FILTER (WHERE weeks_back = 1)                   AS latest_spend,
           MIN(week_of_life) FILTER (WHERE status_group = 'Worn out') AS worn_out_week
    FROM grouped GROUP BY 1
)
SELECT g.week_start,
       STRFTIME(g.last_week, '%-d %b') || ' – ' || STRFTIME(g.last_week + 6, '%-d %b %Y') AS week_label,
       CASE WHEN g.weeks_back = 1 THEN 'Yes' ELSE 'No' END   AS latest_week,
       CASE WHEN g.weeks_back = 2 THEN 'Yes' ELSE 'No' END   AS previous_week,
       CASE WHEN g.weeks_back <= 12 THEN 'Yes' ELSE 'No' END AS recent_weeks,
       g.creative_id, g.creative_id || '  ' || g.brand AS creative, g.brand, g.platform, g.campaign_goal, g.format,
       g.platform || ' · ' || g.format AS placement, g.format_family, g.ad_group_id, g.status, g.status_group, g.main_driver, g.week_of_life,
       ROUND(g.score, 4) AS score, ROUND(g.adjusted_score, 4) AS adjusted_score, ROUND(g.peer_score, 4) AS ad_group_score,
       CASE WHEN g.status_group <> 'Not scored yet' THEN 'Yes' ELSE 'No' END AS scored,
       CASE WHEN g.peers > 0 THEN 'Yes' ELSE 'No' END AS has_peers,
       ROUND(g.spend, 2) AS spend, CAST(g.impressions AS BIGINT) AS impressions, ROUND(g.frequency, 2) AS frequency,
       COALESCE(p.latest_status, 'Not live') AS latest_status, ROUND(COALESCE(p.latest_spend, 0), 2) AS latest_spend,
       CASE WHEN g.score IS NOT NULL AND g.week_of_life <= COALESCE(p.worn_out_week, 1000000) THEN 1 ELSE 0 END AS at_risk,
       CASE WHEN g.week_of_life = p.worn_out_week THEN 1 ELSE 0 END AS first_worn_out
FROM grouped g JOIN per_creative p USING (creative_id)
ORDER BY g.week_start, g.creative_id;
