-- M8 open integration schema.
-- Repeatable execution: every statement is guarded with IF NOT EXISTS.
-- No seed data is inserted by this migration.
-- Hierarchy: api_keys (standalone); webhook_subscriptions -> webhook_deliveries.
-- Secrets are never stored in plaintext: api_keys.key_hash and
-- webhook_subscriptions.hmac_secret_hash hold SHA-256 digests (lowercase hex) only.
-- webhook_subscriptions.event_type 取值见 IntegrationService.EVENT_TYPES（库内为 TEXT，不建枚举类型）。
-- webhook_deliveries.status 取值 PENDING / DELIVERED / FAILED（库内为 TEXT，默认 PENDING）。

CREATE TABLE IF NOT EXISTS api_keys (
    id           UUID        NOT NULL DEFAULT gen_random_uuid(),
    name         TEXT        NOT NULL,
    key_hash     TEXT        NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    revoked_at   TIMESTAMPTZ,
    CONSTRAINT api_keys_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS api_keys_key_hash_idx ON api_keys (key_hash);

CREATE TABLE IF NOT EXISTS webhook_subscriptions (
    id                UUID        NOT NULL DEFAULT gen_random_uuid(),
    event_type        TEXT        NOT NULL,
    target_url        TEXT        NOT NULL,
    hmac_secret_hash  TEXT        NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT webhook_subscriptions_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS webhook_subscriptions_event_type_idx ON webhook_subscriptions (event_type);

CREATE TABLE IF NOT EXISTS webhook_deliveries (
    id               UUID        NOT NULL DEFAULT gen_random_uuid(),
    subscription_id  UUID        NOT NULL REFERENCES webhook_subscriptions (id),
    event_type       TEXT        NOT NULL,
    payload          JSONB       NOT NULL,
    signature        TEXT        NOT NULL,
    status           TEXT        NOT NULL DEFAULT 'PENDING',
    attempt_count    INT         NOT NULL DEFAULT 1,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT webhook_deliveries_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS webhook_deliveries_subscription_id_idx ON webhook_deliveries (subscription_id);
CREATE INDEX IF NOT EXISTS webhook_deliveries_status_idx ON webhook_deliveries (status);
