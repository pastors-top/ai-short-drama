CREATE TABLE director_workspaces (
 project_id UUID PRIMARY KEY REFERENCES projects(id), revision INT NOT NULL DEFAULT 0,
 document JSONB NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
