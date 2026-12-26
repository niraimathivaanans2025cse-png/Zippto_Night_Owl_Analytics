-- Zippto Night Owl Analytics — Auditable SQL Queries (SQLite / Standard SQL)
-- Definitions:
--   Night        = orders placed 00:00 to 03:59 IST (hour_ist BETWEEN 0 AND 3)
--   Day          = all other hours (04:00 to 23:59 IST)
--   Since launch = orders placed on or after 2026-09-28 00:00:00 IST

-- Q1: Cleaned delivered orders across all 16 weeks
SELECT
    COUNT(*) AS cleaned_delivered_orders
FROM cleaned_orders;

-- Q2: Net GMV (GMV minus refunds) by city since launch, ranked
SELECT
    city,
    ROUND(SUM(gmv - refund_gmv), 2) AS net_gmv,
    COUNT(*) AS delivered_orders
FROM cleaned_orders
WHERE since_launch = 1
GROUP BY city
ORDER BY net_gmv DESC;

-- Q3: Share of delivered orders since launch that are night orders (%)
SELECT
    ROUND(100.0 * SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_order_share_pct,
    SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_orders_since_launch
FROM cleaned_orders
WHERE since_launch = 1;

-- Q4: Average order value (GMV) of night and day orders since launch
SELECT
    CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
    ROUND(AVG(gmv), 2) AS average_order_value_gmv
FROM cleaned_orders
WHERE since_launch = 1
GROUP BY is_night
ORDER BY is_night DESC;

-- Q5: On-time delivery % (delivered within promised minutes) for night and day orders since launch
SELECT
    CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
    ROUND(100.0 * AVG(on_time), 2) AS on_time_pct
FROM cleaned_orders
WHERE since_launch = 1
GROUP BY is_night
ORDER BY is_night DESC;

-- Q6: Contribution margin per order (night vs day) since launch, including store-nights with zero orders
WITH night_fixed AS (
    SELECT SUM(store_night_cost) AS total_night_store_cost
    FROM night_store_nights
)
SELECT
    'Night' AS period,
    ROUND((SUM(c.contribution_before_store_cost) - MAX(nf.total_night_store_cost)) / COUNT(*), 2) AS contribution_margin_per_order
FROM cleaned_orders c
CROSS JOIN night_fixed nf
WHERE c.since_launch = 1 AND c.is_night = 1
UNION ALL
SELECT
    'Day' AS period,
    ROUND(AVG(contribution_before_store_cost), 2) AS contribution_margin_per_order
FROM cleaned_orders
WHERE since_launch = 1 AND is_night = 0;

-- Q7: City with the most negative contribution margin per night order (ranked worst to best)
WITH city_night_orders AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(contribution_before_store_cost) AS cm_before_store
    FROM cleaned_orders
    WHERE since_launch = 1 AND is_night = 1
    GROUP BY city
),
city_store_costs AS (
    SELECT
        city,
        SUM(store_night_cost) AS total_store_night_cost
    FROM night_store_nights
    GROUP BY city
)
SELECT
    o.city,
    o.night_orders,
    ROUND((o.cm_before_store - s.total_store_night_cost) / o.night_orders, 2) AS night_cm_per_order
FROM city_night_orders o
JOIN city_store_costs s ON o.city = s.city
ORDER BY night_cm_per_order ASC;

-- Q8: Night repeat rate (% of night customers since launch with 2+ night orders)
WITH customer_night_counts AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM cleaned_orders
    WHERE since_launch = 1 AND is_night = 1
    GROUP BY customer_id
)
SELECT
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_repeat_rate_pct,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
    COUNT(*) AS total_night_customers
FROM customer_night_counts;

-- Q9: Refund rate (refunded GMV as % of GMV) for night and day orders since launch
SELECT
    CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS period,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct
FROM cleaned_orders
WHERE since_launch = 1
GROUP BY is_night
ORDER BY is_night DESC;

-- Q10: Duplicate order rows removed during cleaning
SELECT
    COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_order_rows_removed
FROM raw_orders;

-- Q11: Raw rows stamped with UTC timestamps ('Z' suffix)
SELECT
    COUNT(*) AS raw_utc_timestamp_rows
FROM raw_orders
WHERE created_at LIKE '%Z';

-- Q12: Free-delivery experiment night orders per assigned user since launch and % lift
WITH user_rates AS (
    SELECT
        experiment_group,
        COUNT(DISTINCT customer_id) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        SUM(night_orders) * 1.0 / COUNT(DISTINCT customer_id) AS night_orders_per_user
    FROM experiment_user_night_orders
    GROUP BY experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    total_night_orders,
    ROUND(night_orders_per_user, 4) AS night_orders_per_user,
    ROUND(
        100.0 * (
            night_orders_per_user /
            (SELECT night_orders_per_user FROM user_rates WHERE experiment_group = 'control')
            - 1.0
        ),
        2
    ) AS lift_vs_control_pct
FROM user_rates
ORDER BY night_orders_per_user DESC;

