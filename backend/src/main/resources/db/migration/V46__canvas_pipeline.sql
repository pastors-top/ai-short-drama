ALTER TABLE generation_tasks DROP CONSTRAINT generation_tasks_type_check;
ALTER TABLE generation_tasks ADD CONSTRAINT generation_tasks_type_check CHECK (type IN ('OUTLINE','CONCEPT_IMAGE','RENDER_EXPORT','VIDEO','AUDIO_TTS','AUDIO_ASR','SCRIPT_GENERATION','REFERENCE_SUMMARY','REFERENCE_REDUCE','REFERENCE_SETTINGS','REFERENCE_OUTLINE','REFERENCE_NOVEL_GENERATE','REFERENCE_NOVEL_POLISH','REFERENCE_SCRIPT','REFERENCE_CORE_ELEMENTS','REFERENCE_STORY_BLUEPRINT','REFERENCE_CHAPTER_PLAN','PRODUCTION_SCRIPT','PRODUCTION_AUDIO','PRODUCTION_RENDER','REFERENCE_VIDEO_BEATS','REFERENCE_VIDEO_PLAN','FRAME_EXTRACT','IMAGE_GENERATE','CANVAS_RENDER'));

ALTER TABLE worker_nodes ADD COLUMN limits JSONB NOT NULL DEFAULT '{}'::jsonb;

CREATE TABLE task_artifacts (
  task_id UUID NOT NULL REFERENCES generation_tasks(id),
  attempt INT NOT NULL,
  idx INT NOT NULL CHECK (idx BETWEEN 0 AND 15),
  staged_path TEXT NOT NULL,
  sha256 TEXT NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  size_bytes BIGINT NOT NULL CHECK (size_bytes > 0),
  media_type TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (task_id, attempt, idx),
  FOREIGN KEY (task_id, attempt) REFERENCES task_attempts(task_id, attempt)
);

CREATE TABLE project_assets (
  id UUID PRIMARY KEY,
  project_id UUID NOT NULL REFERENCES projects(id),
  task_id UUID NOT NULL REFERENCES generation_tasks(id),
  attempt INT NOT NULL,
  idx INT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('IMAGE','VIDEO','AUDIO','RENDER')),
  object_key TEXT NOT NULL UNIQUE,
  sha256 TEXT NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  size_bytes BIGINT NOT NULL CHECK (size_bytes > 0),
  media_type TEXT NOT NULL,
  width INT,
  height INT,
  frames INT,
  duration_ms BIGINT,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (task_id, attempt, idx),
  FOREIGN KEY (task_id, attempt) REFERENCES task_attempts(task_id, attempt)
);
CREATE INDEX project_assets_project_idx ON project_assets(project_id, created_at);

CREATE TABLE task_inputs (
  task_id UUID NOT NULL REFERENCES generation_tasks(id),
  asset_id UUID NOT NULL REFERENCES project_assets(id),
  PRIMARY KEY (task_id, asset_id)
);

CREATE TABLE credit_ledger (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  project_id UUID NOT NULL REFERENCES projects(id),
  task_id UUID NOT NULL REFERENCES generation_tasks(id),
  attempt INT NOT NULL,
  provider TEXT NOT NULL,
  estimated NUMERIC(12,2) NOT NULL,
  balance_before NUMERIC(14,2),
  balance_after NUMERIC(14,2),
  charged NUMERIC(14,2),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (task_id, attempt)
);

CREATE TABLE canvas_documents (
  project_id UUID PRIMARY KEY REFERENCES projects(id),
  revision BIGINT NOT NULL,
  document JSONB NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
