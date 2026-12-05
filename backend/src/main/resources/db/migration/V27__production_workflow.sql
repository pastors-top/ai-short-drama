ALTER TABLE generation_tasks DROP CONSTRAINT generation_tasks_type_check;
ALTER TABLE generation_tasks ADD CONSTRAINT generation_tasks_type_check CHECK (type IN ('OUTLINE','CONCEPT_IMAGE','RENDER_EXPORT','VIDEO','AUDIO_TTS','AUDIO_ASR','SCRIPT_GENERATION','REFERENCE_SUMMARY','REFERENCE_REDUCE','REFERENCE_SETTINGS','REFERENCE_OUTLINE','REFERENCE_NOVEL_GENERATE','REFERENCE_NOVEL_POLISH','REFERENCE_SCRIPT','PRODUCTION_SCRIPT','PRODUCTION_AUDIO','PRODUCTION_RENDER'));
CREATE TABLE production_runs (
 id UUID PRIMARY KEY, project_id UUID NOT NULL REFERENCES projects(id),
 reference_id UUID NOT NULL REFERENCES rw_references(id),
 request_key TEXT NOT NULL UNIQUE, request JSONB NOT NULL, settings JSONB NOT NULL,
 stage TEXT NOT NULL CHECK(stage IN ('SCRIPT','MEDIA','RENDER')),
 state TEXT NOT NULL CHECK(state IN ('RUNNING','REVIEW','FAILED','CANCELLED','SUCCEEDED')),
 revision INT NOT NULL DEFAULT 1, plan JSONB, error TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX production_one_active ON production_runs(project_id) WHERE state IN ('RUNNING','REVIEW','FAILED');
CREATE TABLE production_steps (
 run_id UUID NOT NULL REFERENCES production_runs(id), slot TEXT NOT NULL,
 task_id UUID NOT NULL UNIQUE REFERENCES generation_tasks(id), current BOOLEAN NOT NULL DEFAULT true,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(run_id,task_id)
);
CREATE UNIQUE INDEX production_current_slot ON production_steps(run_id,slot) WHERE current;
