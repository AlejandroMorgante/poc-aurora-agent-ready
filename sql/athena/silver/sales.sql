SELECT sale_id, sold_on, CAST(quantity * unit_price AS DECIMAL(18,2)) AS net_amount
FROM "{raw_catalog}".bronze_shop.public_sales
WHERE sale_id > 0
