CREATE TABLE commerce.products (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    sku text NOT NULL UNIQUE CHECK (length(sku) BETWEEN 1 AND 80),
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 160),
    unit_price_minor bigint NOT NULL CHECK (unit_price_minor BETWEEN 0 AND 1000000000),
    currency text NOT NULL CHECK (currency = 'INR'),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE commerce.inventory (
    product_id uuid PRIMARY KEY REFERENCES commerce.products(id),
    available integer NOT NULL CHECK (available >= 0),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE commerce.orders (
    id uuid PRIMARY KEY,
    status text NOT NULL CHECK (status = 'reserved'),
    currency text NOT NULL CHECK (currency = 'INR'),
    total_minor bigint NOT NULL CHECK (total_minor >= 0),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE commerce.order_items (
    order_id uuid NOT NULL REFERENCES commerce.orders(id),
    product_id uuid NOT NULL REFERENCES commerce.products(id),
    sku text NOT NULL,
    product_name text NOT NULL,
    quantity integer NOT NULL CHECK (quantity BETWEEN 1 AND 100),
    unit_price_minor bigint NOT NULL CHECK (unit_price_minor BETWEEN 0 AND 1000000000),
    subtotal_minor bigint GENERATED ALWAYS AS (quantity::bigint * unit_price_minor) STORED,
    PRIMARY KEY (order_id, product_id)
);

-- Inserted before inventory changes in the SAME transaction. The deferred FK
-- lets the request reserve its key before the order row is written. Failed
-- transactions persist neither the key nor any stock/order changes.
CREATE TABLE commerce.order_requests (
    idempotency_key text PRIMARY KEY CHECK (length(idempotency_key) BETWEEN 8 AND 128),
    request_hash bytea NOT NULL CHECK (octet_length(request_hash) = 32),
    order_id uuid NOT NULL UNIQUE REFERENCES commerce.orders(id) DEFERRABLE INITIALLY DEFERRED,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX orders_created_at_idx ON commerce.orders (created_at DESC, id);
