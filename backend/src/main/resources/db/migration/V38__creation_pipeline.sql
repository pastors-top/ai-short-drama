ALTER TABLE generation_tasks DROP CONSTRAINT generation_tasks_type_check;
ALTER TABLE generation_tasks ADD CONSTRAINT generation_tasks_type_check CHECK (type IN
 ('OUTLINE','CONCEPT_IMAGE','RENDER_EXPORT','VIDEO','AUDIO_TTS','AUDIO_ASR','SCRIPT_GENERATION',
 'REFERENCE_SUMMARY','REFERENCE_REDUCE','REFERENCE_SETTINGS','REFERENCE_OUTLINE',
 'REFERENCE_NOVEL_GENERATE','REFERENCE_NOVEL_POLISH','REFERENCE_SCRIPT',
 'REFERENCE_CORE_ELEMENTS','REFERENCE_STORY_BLUEPRINT','REFERENCE_CHAPTER_PLAN',
 'PRODUCTION_SCRIPT','PRODUCTION_AUDIO','PRODUCTION_RENDER'));
ALTER TABLE rw_versions DROP CONSTRAINT rw_versions_kind_check;
ALTER TABLE rw_versions ADD CONSTRAINT rw_versions_kind_check CHECK (kind IN
 ('SETTINGS','OUTLINE','NOVEL','SCRIPT','CORE_ELEMENTS','STORY_BLUEPRINT','CHAPTER_PLAN'));

-- The run records intent. A bounded queue can be resumed without recreating successful leaves.
CREATE TABLE rw_analysis_runs (
 reference_id UUID PRIMARY KEY REFERENCES rw_references(id),
 project_id UUID NOT NULL REFERENCES projects(id),
 active BOOLEAN NOT NULL DEFAULT true,
 started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Complete reading blocks follow real source headings and code-point offsets, never title numbers.
CREATE TABLE rw_creation_blocks (
 id UUID PRIMARY KEY,
 reference_id UUID NOT NULL REFERENCES rw_references(id),
 block_index INT NOT NULL,
 chapter_index INT NOT NULL,
 start_offset INT NOT NULL,
 end_offset INT NOT NULL,
 sha256 TEXT NOT NULL,
 content TEXT NOT NULL,
 UNIQUE(reference_id,block_index),
 CHECK(end_offset>start_offset AND end_offset-start_offset<=6000)
);
CREATE TABLE rw_creation_readings (
 block_id UUID PRIMARY KEY REFERENCES rw_creation_blocks(id),
 task_id UUID NOT NULL UNIQUE REFERENCES generation_tasks(id),
 summary TEXT NOT NULL,
 quality JSONB NOT NULL,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE rw_creation_reading_history (
 task_id UUID PRIMARY KEY REFERENCES generation_tasks(id),
 block_id UUID NOT NULL REFERENCES rw_creation_blocks(id),
 summary TEXT NOT NULL,
 quality JSONB NOT NULL,
 created_at TIMESTAMPTZ NOT NULL
);
-- A manifest names EVERY immutable source segment and its reviewed summary task.
-- New summary versions create a new scope; an old reduction can never satisfy the new gate.
CREATE TABLE rw_analysis_versions (
 id UUID PRIMARY KEY,
 project_id UUID NOT NULL REFERENCES projects(id),
 reference_id UUID NOT NULL REFERENCES rw_references(id),
 text_sha256 TEXT NOT NULL,
 manifest_sha256 TEXT NOT NULL,
 manifest JSONB NOT NULL,
 root_task_id UUID NOT NULL REFERENCES rw_reductions(task_id),
 coverage_hash TEXT NOT NULL,
 total_segments INT NOT NULL CHECK (total_segments > 0),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(reference_id,manifest_sha256)
);
ALTER TABLE rw_creative_plans
 ADD COLUMN analysis_version_id UUID REFERENCES rw_analysis_versions(id),
 ADD COLUMN core_elements_version_id UUID REFERENCES rw_versions(id),
 ADD COLUMN story_blueprint_version_id UUID REFERENCES rw_versions(id),
 ADD COLUMN chapter_plan_version_id UUID UNIQUE REFERENCES rw_versions(id);
ALTER TABLE rw_creative_plan_chapters ALTER COLUMN start_offset DROP NOT NULL;
ALTER TABLE rw_creative_plan_chapters ALTER COLUMN end_offset DROP NOT NULL;
CREATE INDEX rw_analysis_task_lookup ON generation_tasks
 ((parameters->'snapshot'->>'referenceId'),(parameters->'snapshot'->'segment'->>'id'),created_at DESC)
 WHERE type='REFERENCE_SUMMARY';
CREATE INDEX rw_reduction_task_lookup ON generation_tasks
 ((parameters->'snapshot'->>'referenceId'),(parameters->'snapshot'->>'scope'),created_at DESC)
 WHERE type='REFERENCE_REDUCE';

CREATE FUNCTION rw_immutable_analysis_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'Analysis versions are immutable'; END;
$$;
CREATE TRIGGER rw_analysis_version_immutable BEFORE UPDATE ON rw_analysis_versions
 FOR EACH ROW EXECUTE FUNCTION rw_immutable_analysis_version();
CREATE FUNCTION rw_immutable_creation_content() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF OLD.input_snapshot->>'creationPipelineVersion'='1' AND
    (NEW.content IS DISTINCT FROM OLD.content OR NEW.input_snapshot IS DISTINCT FROM OLD.input_snapshot
     OR NEW.task_id IS DISTINCT FROM OLD.task_id OR NEW.kind IS DISTINCT FROM OLD.kind
     OR NEW.episode_id IS DISTINCT FROM OLD.episode_id OR NEW.project_id IS DISTINCT FROM OLD.project_id
     OR NEW.mode IS DISTINCT FROM OLD.mode OR NEW.config_version_id IS DISTINCT FROM OLD.config_version_id) THEN
   RAISE EXCEPTION 'Creation version content and dependencies are immutable';
 END IF;
 RETURN NEW;
END;
$$;
CREATE TRIGGER rw_creation_version_immutable BEFORE UPDATE ON rw_versions
 FOR EACH ROW EXECUTE FUNCTION rw_immutable_creation_content();
