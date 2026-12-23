TOP_CUSTOMERS = """
WITH totals AS (
    SELECT substr(o.day, 1, 7) AS month, c.country, c.id, c.name, SUM(o.cents) AS total
    FROM orders o JOIN customers c ON c.id = o.customer_id
    WHERE o.status = 'paid'
    GROUP BY month, c.country, c.id
), ranked AS (
    SELECT *, RANK() OVER (PARTITION BY month, country ORDER BY total DESC) AS place FROM totals
)
SELECT month, country, name, total FROM ranked WHERE place = 1 ORDER BY month, country, name
"""
