ALTER TABLE generation_tasks DROP CONSTRAINT generation_tasks_type_check;
ALTER TABLE generation_tasks ADD CONSTRAINT generation_tasks_type_check CHECK (type IN ('OUTLINE','CONCEPT_IMAGE','RENDER_EXPORT','VIDEO','AUDIO_TTS','AUDIO_ASR'));
CREATE TABLE audio_task_assets (
    task_id UUID PRIMARY KEY REFERENCES generation_tasks(id),
    asset_id UUID UNIQUE NOT NULL REFERENCES media_assets(id),
    project_id UUID NOT NULL REFERENCES projects(id),
    attempt INT NOT NULL,
    duration_ms BIGINT NOT NULL CHECK(duration_ms > 0),
    sample_rate INT NOT NULL CHECK(sample_rate BETWEEN 8000 AND 48000),
    channels INT NOT NULL CHECK(channels IN (1,2)),
    engine TEXT NOT NULL,
    voice_id TEXT NOT NULL,
    FOREIGN KEY(task_id, attempt) REFERENCES task_attempts(task_id, attempt),
    FOREIGN KEY(asset_id, project_id) REFERENCES media_assets(id, project_id)
);
CREATE TRIGGER audio_task_assets_immutable BEFORE UPDATE OR DELETE ON audio_task_assets FOR EACH ROW EXECUTE FUNCTION forbid_timeline_version_mutation();
