-- M6 audio and subtitle schema.
-- Repeatable execution: every statement is guarded with IF NOT EXISTS.
-- No seed data is inserted by this migration.
-- Hierarchy: characters -> voice_profiles -> tts_generations; scenes -> subtitle_cues.
-- tts_generations.task_state 取值见 com.pastors.model.TaskState（11 状态状态机），库内为 TEXT。

CREATE TABLE IF NOT EXISTS voice_profiles (
    id           UUID        NOT NULL DEFAULT gen_random_uuid(),
    character_id UUID        NOT NULL REFERENCES characters (id),
    voice_key    TEXT        NOT NULL,
    params       JSONB,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT voice_profiles_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS voice_profiles_character_id_idx ON voice_profiles (character_id);
CREATE INDEX IF NOT EXISTS voice_profiles_voice_key_idx ON voice_profiles (voice_key);

CREATE TABLE IF NOT EXISTS subtitle_cues (
    id                    UUID        NOT NULL DEFAULT gen_random_uuid(),
    scene_id              UUID        NOT NULL REFERENCES scenes (id),
    start_ms              INT         NOT NULL,
    end_ms                INT         NOT NULL,
    text                  TEXT        NOT NULL,
    speaker_character_id  UUID        NOT NULL REFERENCES characters (id),
    order_index           INT         NOT NULL,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT subtitle_cues_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS subtitle_cues_scene_id_idx ON subtitle_cues (scene_id, order_index);

CREATE TABLE IF NOT EXISTS tts_generations (
    id                 UUID        NOT NULL DEFAULT gen_random_uuid(),
    voice_profile_id   UUID        NOT NULL REFERENCES voice_profiles (id),
    text               TEXT        NOT NULL,
    audio_ref          TEXT,
    task_state         TEXT        NOT NULL DEFAULT 'CREATED',
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT tts_generations_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS tts_generations_voice_profile_id_idx ON tts_generations (voice_profile_id);
CREATE INDEX IF NOT EXISTS tts_generations_task_state_idx ON tts_generations (task_state);
