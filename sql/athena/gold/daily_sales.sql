SELECT sold_on, count(*) AS sale_count, CAST(sum(net_amount) AS DECIMAL(18,2)) AS net_amount
FROM silver.sales
GROUP BY sold_on
