-- Read-only local accounting views. Values are recorded facts, not inferred compute cost.
CREATE VIEW ops_task_resource_audit AS
SELECT t.project_id, t.id AS task_id, t.type, t.state,
       COUNT(a.attempt) AS attempts,
       COALESCE(SUM(EXTRACT(EPOCH FROM (a.finished_at - a.started_at)))
           FILTER (WHERE a.finished_at IS NOT NULL), 0)::numeric AS finished_attempt_seconds,
       COUNT(a.attempt) FILTER (WHERE a.finished_at IS NULL) AS unfinished_attempts,
       COALESCE((SELECT SUM(m.size_bytes) FROM media_assets m WHERE m.task_id = t.id), 0) AS recorded_asset_bytes
FROM generation_tasks t LEFT JOIN task_attempts a ON a.task_id = t.id
GROUP BY t.project_id, t.id, t.type, t.state;

CREATE VIEW ops_project_resource_audit AS
SELECT p.id AS project_id,
       (SELECT COUNT(*) FROM generation_tasks t WHERE t.project_id = p.id) AS task_count,
       (SELECT COUNT(*) FROM task_attempts a JOIN generation_tasks t ON t.id = a.task_id WHERE t.project_id = p.id) AS attempt_count,
       (SELECT COALESCE(SUM(m.size_bytes), 0) FROM media_assets m WHERE m.project_id = p.id) AS recorded_asset_bytes
FROM projects p;

-- Cost rows remain separated by kind and currency; estimates and actuals are not additive.
CREATE VIEW ops_project_cost_audit AS
SELECT project_id, task_ref, kind, currency, COUNT(*) AS record_count,
       SUM(amount_cents)::bigint AS amount_cents
FROM cost_records GROUP BY project_id, task_ref, kind, currency;
