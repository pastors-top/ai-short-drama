ALTER TABLE projects ADD COLUMN visual_style_id TEXT NOT NULL DEFAULT 'cinematic_realism' CHECK (visual_style_id IN ('cinematic_realism','chinese_3d','chinese_2d'));
ALTER TABLE projects ADD COLUMN visual_style_version BIGINT NOT NULL DEFAULT 1;
ALTER TABLE worker_nodes ADD COLUMN visual_styles JSONB NOT NULL DEFAULT '[]'::jsonb;
