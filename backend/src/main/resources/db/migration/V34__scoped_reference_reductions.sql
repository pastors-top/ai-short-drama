ALTER TABLE rw_reductions ADD COLUMN scope TEXT NOT NULL DEFAULT 'ALL';
ALTER TABLE rw_reductions DROP CONSTRAINT rw_reductions_reference_id_level_group_index_key;
ALTER TABLE rw_reductions ADD CONSTRAINT rw_reductions_scope_key UNIQUE(reference_id,scope,level,group_index);
