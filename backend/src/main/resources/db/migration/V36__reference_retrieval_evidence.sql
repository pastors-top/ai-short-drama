CREATE TABLE rw_reference_evidence (
    project_id UUID NOT NULL REFERENCES projects(id),
    reference_id UUID NOT NULL REFERENCES rw_references(id),
    task_id UUID NOT NULL REFERENCES generation_tasks(id),
    evidence_id TEXT NOT NULL,
    source_version INTEGER NOT NULL,
    start_offset INTEGER NOT NULL,
    end_offset INTEGER NOT NULL,
    quote TEXT NOT NULL,
    claim TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('FACT','STATEMENT','INFERENCE')),
    speaker TEXT,
    PRIMARY KEY(task_id,evidence_id)
);
CREATE INDEX rw_reference_evidence_lookup ON rw_reference_evidence(project_id,reference_id,start_offset,end_offset);
CREATE TABLE rw_version_states (
    project_id UUID NOT NULL REFERENCES projects(id),
    version_id UUID NOT NULL REFERENCES rw_versions(id),
    mode TEXT NOT NULL,
    episode_id UUID NOT NULL,
    plan_id UUID,
    ordinal INTEGER NOT NULL,
    state JSONB NOT NULL,
    PRIMARY KEY(version_id,ordinal)
);
CREATE INDEX rw_version_states_history ON rw_version_states(project_id,mode,plan_id,version_id);
