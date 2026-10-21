-- Expand only: old reservations are intentionally not backfilled or charged.
ALTER TABLE commerce.orders DROP CONSTRAINT orders_status_check;
ALTER TABLE commerce.orders ALTER COLUMN status SET DEFAULT 'reserved';
ALTER TABLE commerce.orders ADD CONSTRAINT orders_status_check
    CHECK (status IN ('reserved', 'confirmed', 'payment_failed'));

CREATE TABLE commerce.payments (
    id uuid PRIMARY KEY,
    order_id uuid NOT NULL UNIQUE REFERENCES commerce.orders(id),
    scenario text NOT NULL CHECK (scenario IN ('approve','decline','retry_once','always_fail')),
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','succeeded','declined','failed')),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 5),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE commerce.outbox_events (
    id uuid PRIMARY KEY,
    payment_id uuid NOT NULL REFERENCES commerce.payments(id),
    generation integer NOT NULL DEFAULT 0 CHECK (generation BETWEEN 0 AND 4),
    available_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz,
    publish_attempts integer NOT NULL DEFAULT 0,
    UNIQUE(payment_id,generation)
);
CREATE INDEX outbox_due_idx ON commerce.outbox_events (available_at,published_at);
CREATE TABLE commerce.payment_inbox (
    event_id uuid PRIMARY KEY REFERENCES commerce.outbox_events(id),
    outcome text NOT NULL CHECK (outcome IN ('succeeded','declined','retry','failed','duplicate')),
    processed_at timestamptz NOT NULL DEFAULT now()
);
-- Simulated provider owns a separate transaction. Its unique payment key
-- survives a worker crash between the fake charge and local settlement.
CREATE TABLE commerce.fake_charges (
    payment_id uuid PRIMARY KEY REFERENCES commerce.payments(id),
    total_minor bigint NOT NULL CHECK (total_minor >= 0),
    currency text NOT NULL CHECK (currency = 'INR'),
    scenario text NOT NULL,
    requests integer NOT NULL DEFAULT 0 CHECK (requests >= 0),
    outcome text NOT NULL DEFAULT 'retry' CHECK (outcome IN ('retry','approved','declined')),
    updated_at timestamptz NOT NULL DEFAULT now()
);
