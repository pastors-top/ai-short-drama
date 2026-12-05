ALTER TABLE generation_tasks DROP CONSTRAINT generation_tasks_type_check;
ALTER TABLE generation_tasks ADD CONSTRAINT generation_tasks_type_check CHECK (type IN ('OUTLINE','CONCEPT_IMAGE','RENDER_EXPORT'));
CREATE TABLE media_assets (id UUID PRIMARY KEY, project_id UUID NOT NULL REFERENCES projects(id), object_key TEXT NOT NULL, sha256 TEXT NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'), size_bytes BIGINT NOT NULL CHECK (size_bytes > 0), media_type TEXT NOT NULL, verification_source TEXT NOT NULL, task_id UUID UNIQUE REFERENCES generation_tasks(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(id,project_id), UNIQUE(project_id,object_key));
INSERT INTO media_assets(id,project_id,object_key,sha256,size_bytes,media_type,verification_source,task_id) SELECT id,project_id,object_key,sha256,size_bytes,media_type,verification_source,task_id FROM slice_assets;
CREATE FUNCTION mirror_slice_asset() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN INSERT INTO media_assets(id,project_id,object_key,sha256,size_bytes,media_type,verification_source,task_id) VALUES(NEW.id,NEW.project_id,NEW.object_key,NEW.sha256,NEW.size_bytes,NEW.media_type,NEW.verification_source,NEW.task_id); RETURN NEW; END; $$;
CREATE TRIGGER slice_asset_registry AFTER INSERT ON slice_assets FOR EACH ROW EXECUTE FUNCTION mirror_slice_asset();
ALTER TABLE timeline_version_assets DROP CONSTRAINT timeline_version_assets_asset_id_project_id_fkey;
ALTER TABLE timeline_version_assets ADD CONSTRAINT timeline_version_assets_media_fk FOREIGN KEY(asset_id,project_id) REFERENCES media_assets(id,project_id);
CREATE TRIGGER media_assets_immutable BEFORE UPDATE OR DELETE ON media_assets FOR EACH ROW EXECUTE FUNCTION forbid_timeline_version_mutation();
