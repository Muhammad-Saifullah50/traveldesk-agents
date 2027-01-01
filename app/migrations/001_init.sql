CREATE TABLE IF NOT EXISTS plans (
    id text PRIMARY KEY,
    user_id text NOT NULL,
    query text NOT NULL,
    status text NOT NULL,
    steps jsonb NOT NULL DEFAULT '[]'::jsonb,
    questions jsonb NOT NULL DEFAULT '[]'::jsonb,
    result jsonb,
    usage jsonb,
    clarifications jsonb NOT NULL DEFAULT '[]'::jsonb,
    error text,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    completed_at timestamptz
);

CREATE INDEX IF NOT EXISTS plans_user_created_idx
    ON plans (user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS llm_usage_events (
    id text PRIMARY KEY,
    plan_id text NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
    user_id text NOT NULL,
    agent text NOT NULL,
    model text NOT NULL,
    requests integer NOT NULL DEFAULT 1 CHECK (requests >= 0),
    input_tokens integer NOT NULL DEFAULT 0 CHECK (input_tokens >= 0),
    output_tokens integer NOT NULL DEFAULT 0 CHECK (output_tokens >= 0),
    total_tokens integer NOT NULL DEFAULT 0 CHECK (total_tokens >= 0),
    cached_tokens integer NOT NULL DEFAULT 0 CHECK (cached_tokens >= 0),
    reasoning_tokens integer NOT NULL DEFAULT 0 CHECK (reasoning_tokens >= 0),
    provider_cost_usd double precision,
    created_at timestamptz NOT NULL
);

CREATE INDEX IF NOT EXISTS llm_usage_events_plan_idx
    ON llm_usage_events (plan_id);

CREATE TABLE IF NOT EXISTS plan_usage_daily (
    user_id text NOT NULL,
    usage_date date NOT NULL,
    used integer NOT NULL DEFAULT 0 CHECK (used >= 0),
    PRIMARY KEY (user_id, usage_date)
);
