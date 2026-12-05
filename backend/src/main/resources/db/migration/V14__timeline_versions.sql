-- Immutable project-owned render snapshots. Existing V7 drafts remain legacy data.
ALTER TABLE scripts ADD CONSTRAINT scripts_id_project_unique UNIQUE (id, project_id);
ALTER TABLE slice_assets ADD CONSTRAINT slice_assets_id_project_unique UNIQUE (id, project_id);
CREATE TABLE timeline_versions (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES projects(id),
    script_id UUID NOT NULL,
    version INT NOT NULL CHECK (version > 0),
    parent_id UUID REFERENCES timeline_versions(id),
    snapshot JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (script_id, version),
    UNIQUE (id, project_id),
    FOREIGN KEY (script_id, project_id) REFERENCES scripts(id, project_id)
);
CREATE TABLE timeline_version_assets (
    timeline_version_id UUID NOT NULL,
    project_id UUID NOT NULL,
    asset_id UUID NOT NULL,
    object_key TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    media_type TEXT NOT NULL,
    PRIMARY KEY (timeline_version_id, asset_id),
    FOREIGN KEY (timeline_version_id, project_id) REFERENCES timeline_versions(id, project_id),
    FOREIGN KEY (asset_id, project_id) REFERENCES slice_assets(id, project_id)
);
CREATE FUNCTION forbid_timeline_version_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'timeline versions and their assets are immutable';
END;
$$;
CREATE TRIGGER timeline_versions_immutable BEFORE UPDATE OR DELETE ON timeline_versions
    FOR EACH ROW EXECUTE FUNCTION forbid_timeline_version_mutation();
CREATE TRIGGER timeline_version_assets_immutable BEFORE UPDATE OR DELETE ON timeline_version_assets
    FOR EACH ROW EXECUTE FUNCTION forbid_timeline_version_mutation();
