-- Existing summaries stay visible in history but are not v2 source evidence.
ALTER TABLE rw_summaries ADD COLUMN quality JSONB NOT NULL DEFAULT '{"version":1}'::jsonb;
ALTER TABLE rw_reductions ADD COLUMN quality JSONB NOT NULL DEFAULT '{"version":1}'::jsonb;
