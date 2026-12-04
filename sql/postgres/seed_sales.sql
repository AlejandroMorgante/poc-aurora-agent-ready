INSERT INTO public.sales (sale_id, sold_on, quantity, unit_price)
VALUES (1, DATE '2026-12-01', 2, 15), (2, DATE '2026-12-01', 1, 70)
ON CONFLICT (sale_id) DO UPDATE SET
    sold_on = excluded.sold_on,
    quantity = excluded.quantity,
    unit_price = excluded.unit_price;
