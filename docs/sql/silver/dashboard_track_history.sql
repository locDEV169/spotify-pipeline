-- History is bounded by the selected week, including that week's appearance.
WITH scoped AS (
    SELECT chart_date, track_id, rank
    FROM music.fact_chart
    WHERE chart_type = 'weekly_top_songs' AND country = 'global'
          AND chart_date <= :week
), history AS (
    SELECT track_id, MIN(rank) AS best_rank, COUNT(*) AS weeks_in_history,
           MIN(chart_date) AS first_seen
    FROM scoped
    GROUP BY track_id
), weeks AS (
    SELECT DISTINCT chart_date FROM scoped
)
SELECT f.track_id, t.track_name, f.rank, h.best_rank, h.weeks_in_history,
       h.first_seen,
       (SELECT COUNT(*) FROM weeks w WHERE w.chart_date >= h.first_seen)
           - h.weeks_in_history AS gap_weeks
FROM scoped f
JOIN history h ON h.track_id = f.track_id
LEFT JOIN music.dim_track t ON t.track_id = f.track_id
WHERE f.chart_date = :week
ORDER BY f.rank, f.track_id;
