CREATE TABLE rw_summary_history (
    task_id UUID PRIMARY KEY REFERENCES generation_tasks(id),
    segment_id UUID NOT NULL REFERENCES rw_segments(id),
    summary TEXT NOT NULL,
    quality JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);
