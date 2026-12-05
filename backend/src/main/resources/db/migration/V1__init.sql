-- M0 control-plane initial schema.
-- Repeatable execution: every statement is guarded with IF NOT EXISTS.
-- No seed data is inserted by this migration.

CREATE TABLE IF NOT EXISTS projects (
    id          UUID        NOT NULL DEFAULT gen_random_uuid(),
    name        TEXT        NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT projects_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS projects_created_at_idx ON projects (created_at);
