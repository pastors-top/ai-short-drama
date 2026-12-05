ALTER TABLE novels ADD COLUMN IF NOT EXISTS project_id UUID REFERENCES projects(id);
ALTER TABLE scripts ADD COLUMN IF NOT EXISTS project_id UUID REFERENCES projects(id);
ALTER TABLE dialogues ADD COLUMN IF NOT EXISTS revision INT NOT NULL DEFAULT 1;
ALTER TABLE shots ADD COLUMN IF NOT EXISTS revision INT NOT NULL DEFAULT 1;
-- Existing duplicate sequence numbers are preserved; new operations serialize on the parent.
CREATE INDEX IF NOT EXISTS m3_scripts_project_idx ON scripts(project_id);
CREATE INDEX IF NOT EXISTS m3_novels_project_idx ON novels(project_id);
