-- M3 script and storyboard center schema.
-- Repeatable execution: every statement is guarded with IF NOT EXISTS.
-- No seed data is inserted by this migration.
-- Hierarchy: scripts -> episodes -> scenes -> dialogues / shots -> storyboards.

CREATE TABLE IF NOT EXISTS scripts (
    id          UUID        NOT NULL DEFAULT gen_random_uuid(),
    novel_id    UUID        NOT NULL REFERENCES novels (id),
    title       TEXT        NOT NULL,
    version     INT         NOT NULL DEFAULT 1,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT scripts_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS scripts_novel_id_idx ON scripts (novel_id);

CREATE TABLE IF NOT EXISTS episodes (
    id             UUID        NOT NULL DEFAULT gen_random_uuid(),
    script_id      UUID        NOT NULL REFERENCES scripts (id),
    episode_number INT         NOT NULL,
    title          TEXT        NOT NULL,
    version        INT         NOT NULL DEFAULT 1,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT episodes_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS episodes_script_id_idx ON episodes (script_id, episode_number);

CREATE TABLE IF NOT EXISTS scenes (
    id           UUID        NOT NULL DEFAULT gen_random_uuid(),
    episode_id   UUID        NOT NULL REFERENCES episodes (id),
    scene_number INT         NOT NULL,
    title        TEXT        NOT NULL,
    content      TEXT        NOT NULL,
    version      INT         NOT NULL DEFAULT 1,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT scenes_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS scenes_episode_id_idx ON scenes (episode_id, scene_number);

CREATE TABLE IF NOT EXISTS dialogues (
    id           UUID        NOT NULL DEFAULT gen_random_uuid(),
    scene_id     UUID        NOT NULL REFERENCES scenes (id),
    character_id UUID        NOT NULL REFERENCES characters (id),
    line         TEXT        NOT NULL,
    order_index  INT         NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT dialogues_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS dialogues_scene_id_idx ON dialogues (scene_id, order_index);

CREATE TABLE IF NOT EXISTS shots (
    id          UUID        NOT NULL DEFAULT gen_random_uuid(),
    scene_id    UUID        NOT NULL REFERENCES scenes (id),
    shot_number INT         NOT NULL,
    shot_type   TEXT        NOT NULL,
    camera      TEXT        NOT NULL,
    action      TEXT        NOT NULL,
    duration_ms INT         NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT shots_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS shots_scene_id_idx ON shots (scene_id, shot_number);

CREATE TABLE IF NOT EXISTS storyboards (
    id         UUID        NOT NULL DEFAULT gen_random_uuid(),
    shot_id    UUID        NOT NULL REFERENCES shots (id),
    image_ref  TEXT,
    prompt     TEXT        NOT NULL,
    version    INT         NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT storyboards_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS storyboards_shot_id_idx ON storyboards (shot_id);
