SELECT
    l.product_id::text AS product_id,
    COALESCE(p.name, l.product_id::text) AS product_name,
    SUM(l.quantity * l.coefficient) AS base_quantity,
    SUM(l.quantity * l.unit_price) AS amount
FROM orders o
JOIN order_lines l ON l.order_id = o.order_id
LEFT JOIN products p ON p.product_id = l.product_id
WHERE o.client_id = %s::uuid
  AND o.sold_at >= (%s::date)::timestamp AT TIME ZONE 'UTC'
  AND o.sold_at < ((%s::date + 1))::timestamp AT TIME ZONE 'UTC'
GROUP BY l.product_id, p.name
ORDER BY amount DESC, product_name
