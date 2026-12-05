-- M2 novel creation center schema.
-- Repeatable execution: every statement is guarded with IF NOT EXISTS.
-- No seed data is inserted by this migration.

CREATE TABLE IF NOT EXISTS novels (
    id          UUID        NOT NULL DEFAULT gen_random_uuid(),
    name        TEXT        NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT novels_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS novels_created_at_idx ON novels (created_at);

CREATE TABLE IF NOT EXISTS novel_chapters (
    id          UUID        NOT NULL DEFAULT gen_random_uuid(),
    novel_id    UUID        NOT NULL REFERENCES novels (id),
    title       TEXT        NOT NULL,
    content     TEXT        NOT NULL,
    version     INT         NOT NULL DEFAULT 1,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT novel_chapters_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS novel_chapters_novel_id_idx ON novel_chapters (novel_id);
CREATE INDEX IF NOT EXISTS novel_chapters_version_idx ON novel_chapters (novel_id, version);

CREATE TABLE IF NOT EXISTS story_bibles (
    id          UUID        NOT NULL DEFAULT gen_random_uuid(),
    novel_id    UUID        NOT NULL REFERENCES novels (id),
    content     JSONB       NOT NULL,
    version     INT         NOT NULL DEFAULT 1,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT story_bibles_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS story_bibles_novel_id_idx ON story_bibles (novel_id);
CREATE INDEX IF NOT EXISTS story_bibles_version_idx ON story_bibles (novel_id, version);

CREATE TABLE IF NOT EXISTS characters (
    id          UUID        NOT NULL DEFAULT gen_random_uuid(),
    novel_id    UUID        NOT NULL REFERENCES novels (id),
    name        TEXT        NOT NULL,
    description TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT characters_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS characters_novel_id_idx ON characters (novel_id);

CREATE TABLE IF NOT EXISTS character_relationships (
    id                UUID        NOT NULL DEFAULT gen_random_uuid(),
    novel_id          UUID        NOT NULL REFERENCES novels (id),
    character_a_id    UUID        NOT NULL REFERENCES characters (id),
    character_b_id    UUID        NOT NULL REFERENCES characters (id),
    relationship_type TEXT        NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT character_relationships_pkey PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS character_relationships_novel_id_idx
    ON character_relationships (novel_id);
