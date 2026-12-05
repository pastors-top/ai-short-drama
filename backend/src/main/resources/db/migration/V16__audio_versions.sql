CREATE TABLE project_voice_versions (
 id UUID PRIMARY KEY, project_id UUID NOT NULL REFERENCES projects(id),
 character_id UUID NOT NULL REFERENCES characters(id), version INT NOT NULL CHECK(version > 0),
 parent_id UUID REFERENCES project_voice_versions(id), voice_id TEXT NOT NULL,
 settings JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(character_id, version)
);
CREATE TABLE subtitle_track_versions (
 id UUID PRIMARY KEY, project_id UUID NOT NULL REFERENCES projects(id),
 scene_id UUID NOT NULL REFERENCES scenes(id), version INT NOT NULL CHECK(version > 0),
 parent_id UUID REFERENCES subtitle_track_versions(id), cues JSONB NOT NULL,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(scene_id, version)
);
CREATE FUNCTION forbid_audio_version_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'audio versions are immutable'; END;
$$;
CREATE TRIGGER voice_version_immutable BEFORE UPDATE OR DELETE ON project_voice_versions
 FOR EACH ROW EXECUTE FUNCTION forbid_audio_version_mutation();
CREATE TRIGGER subtitle_version_immutable BEFORE UPDATE OR DELETE ON subtitle_track_versions
 FOR EACH ROW EXECUTE FUNCTION forbid_audio_version_mutation();
