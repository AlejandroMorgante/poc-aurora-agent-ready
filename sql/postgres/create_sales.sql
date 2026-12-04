CREATE TABLE IF NOT EXISTS public.sales (
    sale_id bigint PRIMARY KEY,
    sold_on date NOT NULL,
    quantity integer NOT NULL CHECK (quantity > 0),
    unit_price numeric(12,2) NOT NULL CHECK (unit_price >= 0)
);
