CREATE UNIQUE INDEX rw_adopted_global_unique ON rw_versions(project_id,mode,kind) WHERE adopted AND episode_id IS NULL;
CREATE UNIQUE INDEX rw_adopted_episode_unique ON rw_versions(project_id,mode,kind,episode_id) WHERE adopted AND episode_id IS NOT NULL;
