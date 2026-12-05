package com.pastors.task;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.io.InputStream;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

@Service
public class TaskService {
    private static final String ACTIVE = "('RUNNING','CANCEL_REQUESTED')";
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final TaskSpecs specs;
    private final ArtifactStore store;
    private final String token;

    public TaskService(JdbcTemplate db, ObjectMapper json, TaskSpecs specs, ArtifactStore store, @Value("${WORKER_TOKEN:}") String token) {
        this.db = db;
        this.json = json;
        this.specs = specs;
        this.store = store;
        this.token = token;
    }

    public record Lease(String workerId, Integer attempt, UUID leaseToken) {}
    public record Report(String workerId, Integer attempt, UUID leaseToken, JsonNode result, String error) {}
    public record Registration(String workerId, String version, List<String> types, JsonNode limits, List<String> providers) {}

    private static ResponseStatusException status(HttpStatus s, String m) { return new ResponseStatusException(s, m); }

    void auth(String header) {
        if (token.isBlank() || header == null || !MessageDigest.isEqual(("Bearer " + token).getBytes(StandardCharsets.UTF_8), header.getBytes(StandardCharsets.UTF_8)))
            throw status(HttpStatus.UNAUTHORIZED, "Worker authentication required");
    }

    private String encode(Object n) {
        try { return json.writeValueAsString(n); } catch (Exception e) { throw new IllegalStateException(e); }
    }

    private JsonNode parse(Object s) {
        try { return s == null ? null : json.readTree(s.toString()); } catch (Exception e) { throw new IllegalStateException(e); }
    }

    private void project(UUID id) {
        if (id == null || !Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM projects WHERE id=?)", Boolean.class, id)))
            throw status(HttpStatus.NOT_FOUND, "Project not found");
    }

    private void transition(UUID id, String from, String to) {
        if (!TaskState.canTransition(TaskState.valueOf(from), TaskState.valueOf(to))) throw new IllegalStateException("Illegal transition " + from + "->" + to);
        if (db.update("UPDATE generation_tasks SET state=?,updated_at=now() WHERE id=? AND state=?", to, id, from) != 1) throw status(HttpStatus.CONFLICT, "State changed");
        db.update("INSERT INTO slice_task_events(task_id,from_state,to_state) VALUES (?,?,?)", id, from, to);
    }

    // ---- user side ----

    @Transactional
    public Map<String, Object> create(UUID projectId, String key, String type, JsonNode parameters) {
        if (key == null || key.isBlank() || key.length() > 200) throw TaskSpecs.bad("Idempotency-Key required");
        if (type == null || !TaskSpecs.TYPES.contains(type)) throw TaskSpecs.bad("unsupported task type");
        project(projectId);
        var existing = db.queryForList("SELECT id,project_id,type FROM generation_tasks WHERE idempotency_key=?", key);
        if (!existing.isEmpty()) {
            var row = existing.get(0);
            if (!projectId.equals(row.get("project_id")) || !type.equals(row.get("type"))) throw status(HttpStatus.CONFLICT, "Idempotency-Key already used for another task");
            return task((UUID) row.get("id"));
        }
        TaskSpecs.Normalized n = specs.normalize(projectId, type, parameters);
        UUID id = UUID.randomUUID();
        db.update("INSERT INTO generation_tasks(id,project_id,type,state,parameters,idempotency_key) VALUES (?,?,?,'CREATED',CAST(? AS jsonb),?)",
                id, projectId, type, encode(n.parameters()), key);
        for (UUID input : n.inputs()) db.update("INSERT INTO task_inputs(task_id,asset_id) VALUES (?,?) ON CONFLICT DO NOTHING", id, input);
        transition(id, "CREATED", "VALIDATING");
        transition(id, "VALIDATING", "QUEUED");
        return task(id);
    }

    public Map<String, Object> task(UUID id) {
        var rows = db.queryForList("SELECT id,project_id,type,state,attempt,parameters::text AS parameters,result::text AS result,error,created_at,updated_at FROM generation_tasks WHERE id=?", id);
        if (rows.isEmpty()) throw status(HttpStatus.NOT_FOUND, "Task not found");
        return view(rows.get(0));
    }

    public List<Map<String, Object>> tasks(UUID projectId, List<UUID> ids) {
        project(projectId);
        if (ids == null || ids.isEmpty() || ids.size() > 200) throw TaskSpecs.bad("1-200 task ids required");
        String marks = String.join(",", Collections.nCopies(ids.size(), "?"));
        List<Object> args = new ArrayList<>(ids);
        args.add(projectId);
        List<Map<String, Object>> result = new ArrayList<>();
        for (var row : db.queryForList("SELECT id,project_id,type,state,attempt,parameters::text AS parameters,result::text AS result,error,created_at,updated_at FROM generation_tasks WHERE id IN (" + marks + ") AND project_id=?", args.toArray()))
            result.add(view(row));
        return result;
    }

    private Map<String, Object> view(Map<String, Object> row) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", row.get("id"));
        m.put("projectId", row.get("project_id"));
        m.put("type", row.get("type"));
        m.put("state", row.get("state"));
        m.put("attempt", row.get("attempt"));
        m.put("parameters", parse(row.get("parameters")));
        m.put("result", parse(row.get("result")));
        m.put("error", row.get("error"));
        m.put("createdAt", row.get("created_at"));
        m.put("updatedAt", row.get("updated_at"));
        m.put("assets", AssetController.list(db, json, "a.task_id=?", row.get("id")));
        return m;
    }

    @Transactional
    public Map<String, Object> cancel(UUID id) {
        var states = db.queryForList("SELECT state FROM generation_tasks WHERE id=? FOR UPDATE", String.class, id);
        if (states.isEmpty()) throw status(HttpStatus.NOT_FOUND, "Task not found");
        switch (states.get(0)) {
            case "QUEUED" -> transition(id, "QUEUED", "CANCELLED");
            case "RUNNING" -> transition(id, "RUNNING", "CANCEL_REQUESTED");
            case "CANCEL_REQUESTED", "CANCELLED" -> { }
            default -> throw status(HttpStatus.CONFLICT, "Task cannot be cancelled in its current state");
        }
        return task(id);
    }

    // ---- worker side ----

    public Map<String, Object> register(String header, Registration b) {
        auth(header);
        if (b == null || blank(b.workerId(), 200) || blank(b.version(), 200) || b.types() == null || b.types().isEmpty() || !TaskSpecs.TYPES.containsAll(b.types()))
            throw TaskSpecs.bad("Invalid registration");
        Map<String, Object> capabilities = new LinkedHashMap<>();
        capabilities.put("types", b.types());
        capabilities.put("providers", b.providers() == null ? List.of() : b.providers());
        db.update("INSERT INTO worker_nodes(worker_id,version,capabilities,limits) VALUES (?,?,CAST(? AS jsonb),CAST(? AS jsonb)) ON CONFLICT(worker_id) DO UPDATE SET version=excluded.version,capabilities=excluded.capabilities,limits=excluded.limits,last_seen_at=now()",
                b.workerId(), b.version(), encode(capabilities), encode(b.limits() == null || !b.limits().isObject() ? Map.of() : b.limits()));
        return Map.of("workerId", b.workerId(), "status", "ONLINE");
    }

    private static boolean blank(String s, int max) { return s == null || s.isBlank() || s.length() > max; }

    public Map<String, Object> heartbeat(String header, Registration b) {
        auth(header);
        if (b == null || b.workerId() == null || db.update("UPDATE worker_nodes SET last_seen_at=now() WHERE worker_id=?", b.workerId()) != 1)
            throw status(HttpStatus.NOT_FOUND, "Worker not registered");
        return Map.of("status", "ONLINE");
    }

    public List<Map<String, Object>> workers() {
        List<Map<String, Object>> result = new ArrayList<>();
        for (var row : db.queryForList("SELECT worker_id,version,capabilities::text AS capabilities,limits::text AS limits,last_seen_at,CASE WHEN last_seen_at>now()-interval '90 seconds' THEN 'ONLINE' ELSE 'OFFLINE' END AS status FROM worker_nodes ORDER BY worker_id")) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("workerId", row.get("worker_id"));
            m.put("version", row.get("version"));
            m.put("capabilities", parse(row.get("capabilities")));
            m.put("limits", parse(row.get("limits")));
            m.put("lastSeenAt", row.get("last_seen_at"));
            m.put("status", row.get("status"));
            result.add(m);
        }
        return result;
    }

    @Transactional
    public Map<String, Object> claim(String header, String workerId) {
        auth(header);
        var nodes = db.queryForList("SELECT capabilities::text AS capabilities,limits::text AS limits FROM worker_nodes WHERE worker_id=?", workerId == null ? "" : workerId);
        if (nodes.isEmpty()) throw status(HttpStatus.NOT_FOUND, "Worker not registered");
        JsonNode caps = parse(nodes.get(0).get("capabilities")), limits = parse(nodes.get(0).get("limits"));
        List<String> types = new ArrayList<>();
        caps.path("types").forEach(t -> types.add(t.asText()));
        List<String> providers = new ArrayList<>();
        caps.path("providers").forEach(t -> providers.add(t.asText()));
        if (types.isEmpty()) return null;
        for (UUID expired : db.queryForList("SELECT id FROM generation_tasks WHERE state='CANCEL_REQUESTED' AND lease_expires_at<now() FOR UPDATE SKIP LOCKED", UUID.class, new Object[0])) {
            transition(expired, "CANCEL_REQUESTED", "CANCELLED");
            db.update("UPDATE task_attempts SET state='EXPIRED',finished_at=now() WHERE task_id=? AND state='RUNNING'", expired);
        }
        List<Object> args = new ArrayList<>(types);
        String providerFilter = providers.isEmpty() ? "FALSE" : "t.parameters->>'provider' IN (" + String.join(",", Collections.nCopies(providers.size(), "?")) + ")";
        args.addAll(providers);
        args.add(limits.path("max_frames").asLong(TaskSpecs.H3_MAX_FRAMES));
        args.add(limits.path("max_pixels").asLong(TaskSpecs.H3_MAX_PIXELS));
        args.add(limits.path("max_pixel_frames").asLong(TaskSpecs.H3_MAX_PIXEL_FRAMES));
        var rows = db.queryForList("SELECT t.id,t.project_id,t.type,t.state,t.attempt,t.parameters::text AS parameters FROM generation_tasks t"
                + " WHERE (t.state='QUEUED' OR (t.state='RUNNING' AND t.lease_expires_at<now()))"
                + " AND t.type IN (" + String.join(",", Collections.nCopies(types.size(), "?")) + ")"
                + " AND (t.type<>'IMAGE_GENERATE' OR (" + providerFilter + " AND NOT EXISTS (SELECT 1 FROM generation_tasks r WHERE r.type='IMAGE_GENERATE' AND r.id<>t.id AND r.state IN " + ACTIVE + " AND r.lease_expires_at>now() AND r.parameters->>'provider'=t.parameters->>'provider')))"
                + " AND (t.type<>'VIDEO' OR ((t.parameters->>'frames')::bigint<=? AND (t.parameters->>'width')::bigint*(t.parameters->>'height')::bigint<=?"
                + " AND (t.parameters->>'width')::bigint*(t.parameters->>'height')::bigint*(t.parameters->>'frames')::bigint<=?))"
                + " ORDER BY t.created_at FOR UPDATE OF t SKIP LOCKED LIMIT 1", args.toArray());
        if (rows.isEmpty()) return null;
        var t = rows.get(0);
        UUID id = (UUID) t.get("id"), lease = UUID.randomUUID();
        int attempt = ((Number) t.get("attempt")).intValue() + 1;
        if ("RUNNING".equals(t.get("state"))) { transition(id, "RUNNING", "RETRY_WAIT"); transition(id, "RETRY_WAIT", "QUEUED"); }
        transition(id, "QUEUED", "RUNNING");
        db.update("UPDATE task_attempts SET state='EXPIRED',finished_at=now() WHERE task_id=? AND state='RUNNING'", id);
        db.update("UPDATE generation_tasks SET attempt=?,worker_id=?,lease_token=?,lease_expires_at=now()+interval '90 seconds',updated_at=now() WHERE id=?", attempt, workerId, lease, id);
        db.update("INSERT INTO task_attempts(task_id,attempt,worker_id,lease_token,state) VALUES (?,?,?,?,'RUNNING')", id, attempt, workerId, lease);
        Map<String, Object> response = new LinkedHashMap<>();
        response.put("id", id);
        response.put("projectId", t.get("project_id"));
        response.put("type", t.get("type"));
        response.put("attempt", attempt);
        response.put("leaseToken", lease);
        response.put("parameters", parse(t.get("parameters")));
        response.put("inputs", AssetController.list(db, json, "a.id IN (SELECT asset_id FROM task_inputs WHERE task_id=?)", id));
        return response;
    }

    private Map<String, Object> owned(UUID id, Lease b) {
        if (b == null || b.workerId() == null || b.attempt() == null || b.leaseToken() == null) throw TaskSpecs.bad("Lease required");
        var rows = db.queryForList("SELECT project_id,type,parameters::text AS parameters FROM generation_tasks WHERE id=? AND state='RUNNING' AND worker_id=? AND attempt=? AND lease_token=? AND lease_expires_at>now() FOR UPDATE",
                id, b.workerId(), b.attempt(), b.leaseToken());
        if (rows.isEmpty()) throw status(HttpStatus.CONFLICT, "Lease invalid, expired or already reported");
        return rows.get(0);
    }

    @Transactional
    public Map<String, Object> renew(String header, UUID id, Lease b) {
        auth(header);
        if (b == null || b.workerId() == null || b.attempt() == null || b.leaseToken() == null) throw TaskSpecs.bad("Lease required");
        var states = db.queryForList("SELECT state FROM generation_tasks WHERE id=? AND worker_id=? AND attempt=? AND lease_token=? AND lease_expires_at>now() AND state IN " + ACTIVE + " FOR UPDATE",
                String.class, id, b.workerId(), b.attempt(), b.leaseToken());
        if (states.isEmpty()) throw status(HttpStatus.CONFLICT, "Lease invalid or expired");
        db.update("UPDATE generation_tasks SET lease_expires_at=now()+interval '90 seconds',updated_at=now() WHERE id=?", id);
        return Map.of("state", states.get(0));
    }

    /** Streams one output file; the hash and media type recorded are the server's own. */
    public Map<String, Object> upload(String header, UUID id, int index, Lease lease, InputStream body) throws IOException {
        auth(header);
        if (lease == null || lease.workerId() == null || lease.attempt() == null || lease.leaseToken() == null) throw TaskSpecs.bad("Lease required");
        var rows = db.queryForList("SELECT type FROM generation_tasks WHERE id=? AND state='RUNNING' AND worker_id=? AND attempt=? AND lease_token=? AND lease_expires_at>now()",
                id, lease.workerId(), lease.attempt(), lease.leaseToken());
        if (rows.isEmpty()) throw status(HttpStatus.CONFLICT, "Lease invalid or expired");
        var task = rows.get(0);
        if (index < 0 || index > 15) throw TaskSpecs.bad("invalid artifact index");
        ArtifactStore.Staged staged = store.stage(id, lease.attempt(), index, body, specs.maxBytes((String) task.get("type")));
        if (!staged.mediaType().equals(TaskSpecs.mediaType((String) task.get("type")))) {
            java.nio.file.Files.deleteIfExists(staged.path());
            throw status(HttpStatus.UNSUPPORTED_MEDIA_TYPE, "artifact must be " + TaskSpecs.mediaType((String) task.get("type")));
        }
        db.update("INSERT INTO task_artifacts(task_id,attempt,idx,staged_path,sha256,size_bytes,media_type) VALUES (?,?,?,?,?,?,?) ON CONFLICT(task_id,attempt,idx) DO UPDATE SET staged_path=excluded.staged_path,sha256=excluded.sha256,size_bytes=excluded.size_bytes,media_type=excluded.media_type,created_at=now()",
                id, lease.attempt(), index, staged.path().toString(), staged.sha256(), staged.size(), staged.mediaType());
        return Map.of("index", index, "sha256", staged.sha256(), "sizeBytes", staged.size(), "mediaType", staged.mediaType());
    }

    /** Input bytes for a task the calling worker currently holds. */
    public java.nio.file.Path input(String header, String workerId, UUID assetId) {
        auth(header);
        var keys = db.queryForList("SELECT a.object_key FROM project_assets a WHERE a.id=? AND EXISTS (SELECT 1 FROM task_inputs i JOIN generation_tasks t ON t.id=i.task_id WHERE i.asset_id=a.id AND t.worker_id=? AND t.state IN " + ACTIVE + " AND t.lease_expires_at>now())",
                String.class, assetId, workerId == null ? "" : workerId);
        if (keys.isEmpty()) throw status(HttpStatus.NOT_FOUND, "Input not available to this worker");
        return store.resolve(keys.get(0));
    }

    private boolean replay(UUID id, Report b, boolean success) {
        if (b == null || b.workerId() == null || b.attempt() == null || b.leaseToken() == null) throw TaskSpecs.bad("Lease required");
        var rows = db.queryForList("SELECT state,worker_id,attempt,lease_token FROM generation_tasks WHERE id=? FOR UPDATE", id);
        if (rows.isEmpty()) throw status(HttpStatus.NOT_FOUND, "Task not found");
        var row = rows.get(0);
        String state = (String) row.get("state");
        if (!state.equals("SUCCEEDED") && !state.equals("FAILED")) return false;
        boolean owner = b.workerId().equals(row.get("worker_id")) && b.attempt().equals(row.get("attempt")) && b.leaseToken().equals(row.get("lease_token"));
        if (!owner || state.equals("SUCCEEDED") != success) throw status(HttpStatus.CONFLICT, "Conflicting report");
        return true;
    }

    @Transactional
    public Map<String, Object> complete(String header, UUID id, Report b) throws IOException {
        auth(header);
        if (replay(id, b, true)) return task(id);
        var t = owned(id, new Lease(b.workerId(), b.attempt(), b.leaseToken()));
        UUID projectId = (UUID) t.get("project_id");
        String type = (String) t.get("type");
        JsonNode params = parse(t.get("parameters"));
        Map<Integer, Map<String, Object>> staged = new HashMap<>();
        Map<Integer, String> stagedTypes = new HashMap<>();
        for (var row : db.queryForList("SELECT idx,staged_path,sha256,size_bytes,media_type FROM task_artifacts WHERE task_id=? AND attempt=?", id, b.attempt())) {
            int idx = ((Number) row.get("idx")).intValue();
            staged.put(idx, row);
            stagedTypes.put(idx, (String) row.get("media_type"));
        }
        List<TaskSpecs.Output> outputs = specs.outputs(type, params, b.result(), stagedTypes);
        transition(id, "RUNNING", "UPLOADING");
        String dir = switch (type) {
            case "IMAGE_GENERATE", "FRAME_EXTRACT" -> "assets";
            case "AUDIO_TTS", "AUDIO_SFX" -> "audio";
            case "VIDEO" -> "videos";
            default -> "renders";
        };
        String ext = switch (type) {
            case "IMAGE_GENERATE", "FRAME_EXTRACT" -> "png";
            case "AUDIO_TTS", "AUDIO_SFX" -> "wav";
            default -> "mp4";
        };
        for (TaskSpecs.Output o : outputs) {
            var s = staged.get(o.index());
            UUID asset = UUID.randomUUID();
            String key = dir + "/" + projectId + "/" + asset + "/1." + ext;
            db.update("INSERT INTO project_assets(id,project_id,task_id,attempt,idx,kind,object_key,sha256,size_bytes,media_type,width,height,frames,duration_ms,metadata) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,CAST(? AS jsonb))",
                    asset, projectId, id, b.attempt(), o.index(), o.kind(), key, s.get("sha256"), s.get("size_bytes"), o.mediaType(),
                    o.width(), o.height(), o.frames(), o.durationMs(), encode(o.metadata()));
            store.publish((String) s.get("staged_path"), key);
        }
        if (type.equals("IMAGE_GENERATE")) ledger(projectId, id, b.attempt(), params, b.result());
        transition(id, "UPLOADING", "SUCCEEDED");
        db.update("UPDATE task_attempts SET state='SUCCEEDED',finished_at=now() WHERE task_id=? AND attempt=?", id, b.attempt());
        db.update("UPDATE generation_tasks SET result=CAST(? AS jsonb),updated_at=now() WHERE id=?", encode(b.result()), id);
        return task(id);
    }

    private void ledger(UUID projectId, UUID id, int attempt, JsonNode params, JsonNode result) {
        if (result == null) return;
        BigDecimal before = result.path("balanceBefore").isNumber() ? result.path("balanceBefore").decimalValue() : null;
        BigDecimal after = result.path("balanceAfter").isNumber() ? result.path("balanceAfter").decimalValue() : null;
        BigDecimal charged = before != null && after != null ? before.subtract(after) : null;
        db.update("INSERT INTO credit_ledger(project_id,task_id,attempt,provider,estimated,balance_before,balance_after,charged) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(task_id,attempt) DO NOTHING",
                projectId, id, attempt, params.path("provider").asText(), params.path("estimatedCredits").decimalValue(), before, after, charged);
    }

    @Transactional
    public Map<String, Object> fail(String header, UUID id, Report b) {
        auth(header);
        if (replay(id, b, false)) return task(id);
        var t = owned(id, new Lease(b.workerId(), b.attempt(), b.leaseToken()));
        if (b.error() == null || b.error().isBlank()) throw TaskSpecs.bad("error required");
        String error = b.error().substring(0, Math.min(4000, b.error().length()));
        transition(id, "RUNNING", "FAILED");
        String evidence = b.result() == null ? null : encode(b.result());
        db.update("UPDATE task_attempts SET state='FAILED',error=?,evidence=CAST(? AS jsonb),finished_at=now() WHERE task_id=? AND attempt=?", error, evidence, id, b.attempt());
        db.update("UPDATE generation_tasks SET error=?,result=CAST(? AS jsonb),updated_at=now() WHERE id=?", error, evidence, id);
        if ("IMAGE_GENERATE".equals(t.get("type"))) ledger((UUID) t.get("project_id"), id, b.attempt(), parse(t.get("parameters")), b.result());
        return task(id);
    }

    @Transactional
    public Map<String, Object> cancelled(String header, UUID id, Report b) {
        auth(header);
        if (b == null || b.workerId() == null || b.attempt() == null || b.leaseToken() == null) throw TaskSpecs.bad("Lease required");
        var rows = db.queryForList("SELECT state,type,project_id,parameters::text AS parameters FROM generation_tasks WHERE id=? AND worker_id=? AND attempt=? AND lease_token=? AND (state='CANCELLED' OR lease_expires_at>now()) FOR UPDATE",
                id, b.workerId(), b.attempt(), b.leaseToken());
        if (rows.isEmpty()) throw status(HttpStatus.CONFLICT, "Lease invalid or expired");
        String state = (String) rows.get(0).get("state");
        if (state.equals("CANCEL_REQUESTED")) {
            transition(id, "CANCEL_REQUESTED", "CANCELLED");
            db.update("UPDATE task_attempts SET state='CANCELLED',finished_at=now() WHERE task_id=? AND attempt=?", id, b.attempt());
            if ("IMAGE_GENERATE".equals(rows.get(0).get("type")))
                ledger((UUID) rows.get(0).get("project_id"), id, b.attempt(), parse(rows.get(0).get("parameters")), b.result());
        } else if (!Objects.equals(state, "CANCELLED")) throw status(HttpStatus.CONFLICT, "Cancellation not requested");
        return task(id);
    }
}
