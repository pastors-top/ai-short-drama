-- Local media paths can only be consumed by their owning worker.
ALTER TABLE production_runs ADD COLUMN media_worker_id TEXT;
UPDATE production_runs r SET media_worker_id = (
 SELECT min(t.worker_id) FROM production_steps s
 JOIN generation_tasks t ON t.id=s.task_id
 WHERE s.run_id=r.id AND s.current AND s.slot LIKE 'media:%'
 AND t.worker_id IS NOT NULL AND t.state IN ('RUNNING','SUCCEEDED')
 HAVING count(DISTINCT t.worker_id)=1
);
