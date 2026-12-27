-- Structured SQL Inner and Outer Joins for Multi-Million Record Tables
-- Compatible with SQLite 3.39+ / PostgreSQL

-- 1. INNER JOIN: Matched customer-order records aggregated by region and tier
SELECT
    c.region,
    c.tier,
    COUNT(*) AS matched_orders,
    ROUND(SUM(o.amount), 2) AS total_revenue,
    ROUND(AVG(o.amount), 2) AS avg_order_amount
FROM customers AS c
INNER JOIN orders AS o
    ON c.customer_id = o.customer_id
WHERE o.amount >= :min_amount
GROUP BY c.region, c.tier
ORDER BY total_revenue DESC;

-- 2. LEFT OUTER JOIN: All customers, highlighting customers with zero orders
SELECT
    c.customer_id,
    c.customer_name,
    c.region,
    c.tier,
    COUNT(o.order_id) AS order_count,
    ROUND(COALESCE(SUM(o.amount), 0.0), 2) AS total_spend
FROM customers AS c
LEFT OUTER JOIN orders AS o
    ON c.customer_id = o.customer_id
GROUP BY c.customer_id, c.customer_name, c.region, c.tier
ORDER BY order_count ASC, c.customer_id ASC
LIMIT :limit;

-- 3. RIGHT OUTER JOIN: All orders, surfacing orphan orders without a customer record
SELECT
    o.order_id,
    o.customer_id AS order_customer_id,
    c.customer_name,
    o.category,
    ROUND(o.amount, 2) AS amount,
    o.order_date
FROM customers AS c
RIGHT OUTER JOIN orders AS o
    ON c.customer_id = o.customer_id
WHERE c.customer_id IS NULL
ORDER BY o.order_id ASC
LIMIT :limit;

-- 4. FULL OUTER JOIN: Reconcile matched, unmatched-customer, and orphan-order counts
SELECT
    CASE
        WHEN c.customer_id IS NOT NULL AND o.order_id IS NOT NULL THEN 'matched'
        WHEN c.customer_id IS NOT NULL AND o.order_id IS NULL THEN 'unmatched_customer'
        ELSE 'orphan_order'
    END AS match_status,
    COUNT(*) AS record_count,
    ROUND(COALESCE(SUM(o.amount), 0.0), 2) AS total_amount
FROM customers AS c
FULL OUTER JOIN orders AS o
    ON c.customer_id = o.customer_id
GROUP BY match_status
ORDER BY record_count DESC;
