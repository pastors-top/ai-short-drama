-- M5 video generation center schema.
-- Repeatable execution: every statement is guarded with IF NOT EXISTS.
-- No seed data is inserted by this migration.
-- Hierarchy: video_generations is a standalone task table (one row per generation task).
-- video_generations.task_state 取值见 com.pastors.model.TaskState（11 状态状态机），库内为 TEXT。

CREATE TABLE IF NOT EXISTS video_generations (
    id           UUID        NOT NULL DEFAULT gen_random_uuid(),
    prompt       TEXT        NOT NULL,
    duration_ms  BIGINT      NOT NULL,
    resolution   TEXT        NOT NULL,
    parameters   JSONB,
    task_state   TEXT        NOT NULL DEFAULT 'CREATED',
    model_key    TEXT        NOT NULL,
    asset_ref    TEXT,
    vram_peak_mb INT,
    cost_cents   INT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at   TIMESTAMPTZ,
    finished_at  TIMESTAMPTZ,
    CONSTRAINT video_generations_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS video_generations_created_at_idx ON video_generations (created_at DESC);

CREATE INDEX IF NOT EXISTS video_generations_task_state_idx ON video_generations (task_state);
