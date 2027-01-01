CREATE TABLE IF NOT EXISTS bookings (
    id uuid PRIMARY KEY,
    reference_code text NOT NULL UNIQUE,
    booking_type text NOT NULL CHECK (booking_type IN ('flight', 'hotel')),
    status text NOT NULL CHECK (status IN ('CONFIRMED_DEMO', 'CANCELLED')),
    idempotency_key text NOT NULL UNIQUE,
    user_id text NOT NULL,
    user_email text NOT NULL,
    traveler_name text NOT NULL,
    offer_snapshot jsonb NOT NULL,
    total_price numeric(12,2) NOT NULL,
    currency text NOT NULL,
    provider text NOT NULL,
    provider_booking_ref text,
    email_status text NOT NULL DEFAULT 'not_sent',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS bookings_user_created_idx
    ON bookings (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS bookings_reference_code_idx
    ON bookings (reference_code);
CREATE INDEX IF NOT EXISTS bookings_idempotency_key_idx
    ON bookings (idempotency_key);
