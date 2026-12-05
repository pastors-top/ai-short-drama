ALTER TABLE generation_tasks DROP CONSTRAINT generation_tasks_type_check;
ALTER TABLE generation_tasks ADD CONSTRAINT generation_tasks_type_check CHECK (type IN ('OUTLINE','CONCEPT_IMAGE','RENDER_EXPORT','VIDEO','AUDIO_TTS','AUDIO_ASR','SCRIPT_GENERATION'));
ALTER TABLE task_attempts ADD COLUMN evidence JSONB;
CREATE TABLE script_generation_reviews (
 task_id UUID PRIMARY KEY REFERENCES generation_tasks(id), project_id UUID NOT NULL REFERENCES projects(id), novel_id UUID NOT NULL REFERENCES novels(id),
 snapshot_sha256 TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('PENDING_REVIEW','APPROVED','REJECTED')),
 result JSONB NOT NULL, script_id UUID UNIQUE REFERENCES scripts(id), review_note TEXT, reviewed_at TIMESTAMPTZ,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE script_generation_scene_sources (
 scene_id UUID PRIMARY KEY REFERENCES scenes(id), task_id UUID NOT NULL REFERENCES script_generation_reviews(task_id),
 chapter_id UUID NOT NULL, chapter_version INT NOT NULL, source_quote TEXT NOT NULL
);
