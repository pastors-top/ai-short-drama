-- M7 timeline and export schema.
-- Repeatable execution: every statement is guarded with IF NOT EXISTS.
-- No seed data is inserted by this migration.
-- Hierarchy: scripts -> timelines -> timeline_tracks -> timeline_clips; timelines -> exports.
-- timeline_tracks.track_type 取值 VIDEO / AUDIO / SUBTITLE（库内为 TEXT，不建枚举类型）。
-- exports.ffmpeg_params 由 MockFfmpegRenderer 产出，库内为 JSONB。

CREATE TABLE IF NOT EXISTS timelines (
    id           UUID        NOT NULL DEFAULT gen_random_uuid(),
    script_id    UUID        NOT NULL REFERENCES scripts (id),
    name         TEXT        NOT NULL,
    version      INT         NOT NULL DEFAULT 1,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT timelines_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS timelines_script_id_idx ON timelines (script_id, version);

CREATE TABLE IF NOT EXISTS timeline_tracks (
    id           UUID        NOT NULL DEFAULT gen_random_uuid(),
    timeline_id  UUID        NOT NULL REFERENCES timelines (id),
    track_type   TEXT        NOT NULL,
    order_index  INT         NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT timeline_tracks_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS timeline_tracks_timeline_id_idx ON timeline_tracks (timeline_id, order_index);

CREATE TABLE IF NOT EXISTS timeline_clips (
    id           UUID        NOT NULL DEFAULT gen_random_uuid(),
    track_id     UUID        NOT NULL REFERENCES timeline_tracks (id),
    asset_ref    TEXT        NOT NULL,
    start_ms     INT         NOT NULL,
    end_ms       INT         NOT NULL,
    order_index  INT         NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT timeline_clips_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS timeline_clips_track_id_idx ON timeline_clips (track_id, order_index);

CREATE TABLE IF NOT EXISTS exports (
    id             UUID        NOT NULL DEFAULT gen_random_uuid(),
    timeline_id    UUID        NOT NULL REFERENCES timelines (id),
    format         TEXT        NOT NULL,
    output_ref     TEXT,
    ffmpeg_params  JSONB,
    status         TEXT        NOT NULL DEFAULT 'PENDING',
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT exports_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS exports_timeline_id_idx ON exports (timeline_id);
CREATE INDEX IF NOT EXISTS exports_status_idx ON exports (status);
