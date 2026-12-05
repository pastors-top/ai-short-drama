CREATE TABLE rw_creation_runs (
 id UUID PRIMARY KEY,
 project_id UUID NOT NULL REFERENCES projects(id),
 reference_id UUID NOT NULL REFERENCES rw_references(id),
 direction TEXT NOT NULL,
 request_key TEXT NOT NULL UNIQUE,
 request_sha256 TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('RUNNING','PAUSED','FAILED','SUCCEEDED')),
 stage TEXT NOT NULL CHECK(stage IN ('READING','CORE_ELEMENTS','STORY_BLUEPRINT','CHAPTER_PLAN','CHAPTER_DRAFT','PUBLISH','COMPLETE')),
 current_task_id UUID REFERENCES generation_tasks(id),
 analysis_version_id UUID REFERENCES rw_analysis_versions(id),
 core_elements_version_id UUID REFERENCES rw_versions(id),
 story_blueprint_version_id UUID REFERENCES rw_versions(id),
 chapter_plan_version_id UUID REFERENCES rw_versions(id),
 plan_id UUID REFERENCES rw_creative_plans(id),
 chapter_number INT NOT NULL DEFAULT 1,
 publication_reference_id UUID REFERENCES rw_references(id),
 error TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX rw_creation_one_running ON rw_creation_runs(project_id) WHERE state='RUNNING';
CREATE TABLE rw_creation_run_tasks (
 run_id UUID NOT NULL REFERENCES rw_creation_runs(id),
 task_id UUID PRIMARY KEY REFERENCES generation_tasks(id),
 stage TEXT NOT NULL,
 chapter_number INT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX rw_creation_run_tasks_lookup ON rw_creation_run_tasks(run_id,created_at);
