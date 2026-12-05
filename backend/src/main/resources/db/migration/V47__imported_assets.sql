-- Images imported from disk have no producing task.
ALTER TABLE project_assets ALTER COLUMN task_id DROP NOT NULL;
ALTER TABLE project_assets ALTER COLUMN attempt DROP NOT NULL;
ALTER TABLE project_assets ADD CONSTRAINT project_assets_origin_chk
  CHECK ((task_id IS NULL) = (attempt IS NULL) AND (task_id IS NOT NULL OR kind = 'IMAGE'));
