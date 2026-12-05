ALTER TABLE generation_tasks DROP CONSTRAINT generation_tasks_type_check;
ALTER TABLE generation_tasks ADD CONSTRAINT generation_tasks_type_check CHECK (type IN ('OUTLINE','CONCEPT_IMAGE','RENDER_EXPORT','VIDEO'));
