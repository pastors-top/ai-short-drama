-- M4 visual asset and image generation schema.
-- Repeatable execution: every statement is guarded with IF NOT EXISTS.
-- No seed data is inserted by this migration.
-- Hierarchy: visual_assets -> image_generations / reference_links.
-- visual_assets.asset_type 取值 character / scene / costume / prop。

CREATE TABLE IF NOT EXISTS visual_assets (
    id          UUID        NOT NULL DEFAULT gen_random_uuid(),
    asset_type  TEXT        NOT NULL,
    name        TEXT        NOT NULL,
    description TEXT,
    version     INT         NOT NULL DEFAULT 1,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT visual_assets_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS visual_assets_asset_type_idx ON visual_assets (asset_type);

CREATE TABLE IF NOT EXISTS image_generations (
    id              UUID        NOT NULL DEFAULT gen_random_uuid(),
    asset_id        UUID        NOT NULL REFERENCES visual_assets (id),
    prompt          TEXT        NOT NULL,
    negative_prompt TEXT,
    seed            BIGINT      NOT NULL,
    width           INT         NOT NULL,
    height          INT         NOT NULL,
    parameters      JSONB,
    vram_peak_mb    INT,
    model_key       TEXT        NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT image_generations_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS image_generations_asset_id_idx ON image_generations (asset_id, created_at DESC);

CREATE TABLE IF NOT EXISTS reference_links (
    id                 UUID        NOT NULL DEFAULT gen_random_uuid(),
    asset_id           UUID        NOT NULL REFERENCES visual_assets (id),
    reference_asset_id UUID        NOT NULL REFERENCES visual_assets (id),
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT reference_links_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS reference_links_asset_id_idx ON reference_links (asset_id);
