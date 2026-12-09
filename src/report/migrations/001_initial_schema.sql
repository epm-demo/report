CREATE TABLE products (
    product_id uuid PRIMARY KEY,
    name text NOT NULL,
    product_version bigint NOT NULL
);

CREATE TABLE orders (
    order_id uuid PRIMARY KEY,
    client_id uuid NOT NULL,
    sold_at timestamptz NOT NULL
);

CREATE TABLE order_lines (
    order_id uuid NOT NULL REFERENCES orders (order_id),
    line_no integer NOT NULL,
    product_id uuid NOT NULL,
    unit_name text,
    coefficient numeric NOT NULL,
    quantity numeric NOT NULL,
    unit_price numeric NOT NULL,
    PRIMARY KEY (order_id, line_no)
);

CREATE INDEX idx_orders_sold_at ON orders (sold_at);
