CREATE TABLE projects(id UUID PRIMARY KEY);
CREATE TABLE scripts(id UUID PRIMARY KEY, project_id UUID REFERENCES projects(id));
CREATE TABLE slice_assets(id UUID PRIMARY KEY, project_id UUID NOT NULL REFERENCES projects(id), object_key TEXT NOT NULL, sha256 TEXT NOT NULL, media_type TEXT NOT NULL);
