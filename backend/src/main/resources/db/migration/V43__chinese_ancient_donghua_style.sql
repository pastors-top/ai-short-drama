ALTER TABLE projects DROP CONSTRAINT projects_visual_style_id_check;
ALTER TABLE projects ADD CONSTRAINT projects_visual_style_id_check CHECK (visual_style_id IN ('cinematic_realism','chinese_3d','chinese_2d','chinese_ancient_donghua'));
ALTER TABLE projects ALTER COLUMN visual_style_id SET DEFAULT 'chinese_ancient_donghua';
