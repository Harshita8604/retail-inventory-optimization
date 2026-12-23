-- Business questions answered in SQL (SQLite dialect).

-- One row per product and week, full weeks only. Weeks without sales are absent.
CREATE VIEW weekly_demand AS
SELECT s.stock_code, s.week, SUM(s.quantity) AS units, SUM(s.revenue) AS revenue
FROM sales s JOIN weeks w ON w.week = s.week
GROUP BY s.stock_code, s.week;

-- Q1. Which products generate the most revenue? ABC classes by cumulative share.
CREATE VIEW product_abc AS
WITH names AS (          -- most frequent description per product
    SELECT stock_code, description,
           ROW_NUMBER() OVER (PARTITION BY stock_code ORDER BY COUNT(*) DESC, description) AS rn
    FROM sales WHERE description IS NOT NULL
    GROUP BY stock_code, description
),
totals AS (
    SELECT stock_code, SUM(revenue) AS revenue, SUM(quantity) AS units,
           COUNT(DISTINCT invoice) AS orders, MAX(week) AS last_sale_week
    FROM sales GROUP BY stock_code
),
ranked AS (
    SELECT *, RANK() OVER (ORDER BY revenue DESC) AS revenue_rank,
           SUM(revenue) OVER (ORDER BY revenue DESC, stock_code
                              ROWS UNBOUNDED PRECEDING) - revenue AS revenue_before,
           SUM(revenue) OVER () AS total_revenue
    FROM totals
)
SELECT r.stock_code, n.description, r.revenue_rank, r.revenue, r.units, r.orders, r.last_sale_week,
       r.revenue / r.total_revenue AS revenue_share,
       CASE WHEN r.revenue_before < 0.80 * r.total_revenue THEN 'A'
            WHEN r.revenue_before < 0.95 * r.total_revenue THEN 'B' ELSE 'C' END AS abc_class
FROM ranked r LEFT JOIN names n ON n.stock_code = r.stock_code AND n.rn = 1;

-- Q2. How do monthly sales and returns move, and what is the growth?
CREATE VIEW monthly_sales AS
WITH s AS (SELECT substr(invoice_date, 1, 7) AS month, SUM(revenue) AS revenue,
                  COUNT(DISTINCT invoice) AS orders FROM sales GROUP BY 1),
     r AS (SELECT substr(invoice_date, 1, 7) AS month, -SUM(revenue) AS returned
           FROM returns GROUP BY 1)
SELECT s.month, s.revenue, s.orders, COALESCE(r.returned, 0) AS returned,
       s.revenue / LAG(s.revenue, 12) OVER (ORDER BY s.month) - 1 AS yoy_growth
FROM s LEFT JOIN r ON r.month = s.month;

-- Q3. Which products lose revenue through returns?
CREATE VIEW product_returns AS
SELECT p.stock_code, p.revenue, COALESCE(-SUM(r.revenue), 0) AS returned,
       COALESCE(-SUM(r.revenue), 0) / p.revenue AS return_rate
FROM product_abc p LEFT JOIN returns r ON r.stock_code = p.stock_code
GROUP BY p.stock_code, p.revenue;

-- Q4. Which important products have gone quiet? (no sale in the last 8 full weeks)
CREATE VIEW stale_products AS
SELECT p.stock_code, p.description, p.abc_class, p.revenue, p.last_sale_week,
       CAST((julianday((SELECT MAX(week) FROM weeks)) - julianday(p.last_sale_week)) / 7 AS INT) AS weeks_silent
FROM product_abc p
WHERE julianday((SELECT MAX(week) FROM weeks)) - julianday(p.last_sale_week) >= 56;
