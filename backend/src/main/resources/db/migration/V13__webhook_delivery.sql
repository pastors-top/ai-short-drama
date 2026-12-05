ALTER TABLE webhook_subscriptions ADD COLUMN encrypted_secret TEXT;
ALTER TABLE webhook_deliveries ADD COLUMN idempotency_key TEXT;
ALTER TABLE webhook_deliveries ADD COLUMN signed_timestamp BIGINT;
ALTER TABLE webhook_deliveries ADD COLUMN last_http_status INTEGER;
CREATE UNIQUE INDEX webhook_delivery_idempotency_idx ON webhook_deliveries(subscription_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE TABLE webhook_delivery_attempts (
  delivery_id UUID NOT NULL REFERENCES webhook_deliveries(id),
  attempt INTEGER NOT NULL,
  attempted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  http_status INTEGER,
  outcome TEXT NOT NULL,
  PRIMARY KEY(delivery_id, attempt)
);
