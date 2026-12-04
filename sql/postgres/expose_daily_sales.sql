CREATE EXTENSION IF NOT EXISTS aurora_analytics;
CREATE SCHEMA IF NOT EXISTS gold;
CREATE FOREIGN TABLE IF NOT EXISTS gold.daily_sales (
    sold_on date, sale_count bigint, net_amount numeric(18,2)
) SERVER aurora_analytics_server OPTIONS (format 'iceberg', location {gold_arn});
