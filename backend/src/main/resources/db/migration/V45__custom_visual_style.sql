ALTER TABLE projects DROP CONSTRAINT projects_visual_style_id_check;
ALTER TABLE projects ADD CONSTRAINT projects_visual_style_id_check CHECK (visual_style_id IN ('cinematic_realism','chinese_3d','chinese_2d','chinese_ancient_donghua','custom'));
ALTER TABLE projects ADD COLUMN visual_style_custom JSONB;
ALTER TABLE projects ADD COLUMN initial_visual_style JSONB;
ALTER TABLE projects ADD CONSTRAINT projects_visual_style_custom_check CHECK ((visual_style_id = 'custom') = (visual_style_custom IS NOT NULL));
