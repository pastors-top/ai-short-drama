ALTER TABLE generation_tasks DROP CONSTRAINT generation_tasks_type_check;
ALTER TABLE generation_tasks ADD CONSTRAINT generation_tasks_type_check CHECK (type IN ('OUTLINE','CONCEPT_IMAGE','RENDER_EXPORT','VIDEO','AUDIO_TTS','AUDIO_ASR','SCRIPT_GENERATION','REFERENCE_SUMMARY','REFERENCE_REDUCE','REFERENCE_SETTINGS','REFERENCE_OUTLINE','REFERENCE_NOVEL_GENERATE','REFERENCE_NOVEL_POLISH','REFERENCE_SCRIPT','REFERENCE_CORE_ELEMENTS','REFERENCE_STORY_BLUEPRINT','REFERENCE_CHAPTER_PLAN','PRODUCTION_SCRIPT','PRODUCTION_AUDIO','PRODUCTION_RENDER','REFERENCE_VIDEO_BEATS','REFERENCE_VIDEO_PLAN'));
CREATE TABLE rw_video_plan_jobs (
 id UUID PRIMARY KEY, project_id UUID NOT NULL REFERENCES projects(id), reference_id UUID NOT NULL REFERENCES rw_references(id), mode TEXT NOT NULL,
 request_key TEXT NOT NULL UNIQUE, request JSONB NOT NULL, expected_outline UUID REFERENCES rw_versions(id),
 state TEXT NOT NULL, phase TEXT NOT NULL, next_offset INT NOT NULL, end_offset INT NOT NULL,
 current_task_id UUID REFERENCES generation_tasks(id), batch JSONB, beats JSONB, episodes JSONB NOT NULL DEFAULT '[]', error TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX rw_video_plan_jobs_project ON rw_video_plan_jobs(project_id,created_at DESC);
CREATE TABLE rw_script_state_memory (
 version_id UUID PRIMARY KEY REFERENCES rw_versions(id), project_id UUID NOT NULL REFERENCES projects(id),
 state JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE rw_video_plan_jobs ADD COLUMN adopted_outline UUID REFERENCES rw_versions(id);
