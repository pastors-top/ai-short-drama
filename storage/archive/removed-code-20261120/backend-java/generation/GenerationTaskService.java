package com.pastors.generation;

import java.util.*;
import java.security.MessageDigest;
import java.nio.charset.StandardCharsets;
import com.pastors.script.ScriptGenerationValidation;
import com.pastors.novel.ReferenceWorkbenchService;
import com.pastors.production.ProductionPlan;
import com.pastors.project.VisualStyleService;
import org.springframework.stereotype.Service;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

@Service
public class GenerationTaskService {
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final String token;
    private final ReferenceWorkbenchService workbench;
    private final VisualStyleService visualStyles;
    public GenerationTaskService(JdbcTemplate db, ObjectMapper json, @Value("${WORKER_TOKEN:}") String token, ReferenceWorkbenchService workbench, VisualStyleService visualStyles) { this.db=db; this.json=json; this.token=token; this.workbench=workbench; this.visualStyles=visualStyles; }
    public record CreateResult(boolean created, Map<String,Object> task) {}
    public record StoryBody(String content) {}
    public record CreateTask(UUID projectId, String type, JsonNode parameters) {}
    public record Claim(String workerId, List<String> types, UUID taskId) {}
    public record WorkerRegistration(String workerId, String version, List<String> types, JsonNode visualStyles) {}
    public record Report(String workerId, Integer attempt, UUID leaseToken, JsonNode result, String error) {}
    public record ReferenceConfirmation(String reviewerKind) {}
    private ResponseStatusException bad(String s) { return new ResponseStatusException(HttpStatus.BAD_REQUEST,s); }
    private void auth(String header) {
        if (token.isBlank() || header == null || !MessageDigest.isEqual(("Bearer " + token).getBytes(StandardCharsets.UTF_8), header.getBytes(StandardCharsets.UTF_8)))
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Worker authentication required");
    }
    private String encode(JsonNode n) { try { return json.writeValueAsString(n); } catch (Exception e) { throw bad("Invalid JSON"); } }
    private JsonNode parse(String n) { try { return n == null ? null : json.readTree(n); } catch (Exception e) { throw new IllegalStateException(e); } }
    private void project(UUID id) { if (id == null || Boolean.FALSE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM projects WHERE id=?)", Boolean.class,id))) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Project not found"); }
    private String required(JsonNode n, String key) { JsonNode v=n == null ? null : n.get(key); if(v == null || !v.isTextual() || v.asText().isBlank()) throw bad(key + " required"); return v.asText(); }
    public Map<String,Object> story(UUID projectId, StoryBody body) {
        project(projectId); if(body == null || body.content() == null || body.content().isBlank()) throw bad("content required");
        UUID id=UUID.randomUUID(); db.update("INSERT INTO slice_stories(id,project_id,content) VALUES (?,?,?)",id,projectId,body.content());
        return Map.of("id",id,"projectId",projectId,"content",body.content());
    }
    public List<Map<String,Object>> stories(UUID projectId) { project(projectId); return db.queryForList("SELECT id, project_id AS \"projectId\", content, created_at AS \"createdAt\" FROM slice_stories WHERE project_id=? ORDER BY created_at",projectId); }
    @Transactional
    public CreateResult create(String key, CreateTask b) {
        if(key == null || key.isBlank() || key.length()>200 || b == null || b.projectId()==null || b.type()==null || !List.of("OUTLINE","CONCEPT_IMAGE","RENDER_EXPORT","VIDEO","FRAME_EXTRACT","AUDIO_TTS","AUDIO_ASR").contains(b.type()) || b.parameters()==null || !b.parameters().isObject()) throw bad("Invalid task or Idempotency-Key");
        project(b.projectId());
        boolean visual=List.of("CONCEPT_IMAGE","VIDEO").contains(b.type());
        if (b.type().equals("VIDEO")) H3TaskInputs.validate(db, b.projectId(), (com.fasterxml.jackson.databind.node.ObjectNode)b.parameters());
        if(visual) {
            var input=(com.fasterxml.jackson.databind.node.ObjectNode)b.parameters();
            if(input.has("visualStyle"))throw bad("visualStyle is selected by the project");
            var old=db.queryForList("SELECT id,project_id,type,parameters::text AS parameters FROM generation_tasks WHERE idempotency_key=?",key);
            if(!old.isEmpty()) {
                var row=old.get(0);var original=(com.fasterxml.jackson.databind.node.ObjectNode)parse((String)row.get("parameters"));original.remove("visualStyle");original.remove("runtimeSnapshot");original.remove("referenceSources");
                if(!b.projectId().equals(row.get("project_id")) || !b.type().equals(row.get("type")) || !original.equals(input))throw new ResponseStatusException(HttpStatus.CONFLICT,"Idempotency-Key already used for another task");
                return new CreateResult(false,task((UUID)row.get("id")));
            }
        }
        if (b.type().equals("RENDER_EXPORT")) {
            if (b.parameters().size()!=1) throw bad("Only timelineVersionId is accepted");
            UUID version; try { version=UUID.fromString(required(b.parameters(),"timelineVersionId")); } catch (IllegalArgumentException e) { throw bad("Invalid timelineVersionId"); }
            if (Boolean.FALSE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM timeline_versions WHERE id=? AND project_id=?)",Boolean.class,version,b.projectId()))) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Timeline version not found in project");
        } else if (b.type().equals("AUDIO_TTS")) {
            if (b.parameters().size()!=2) throw bad("Only voiceVersionId and text are accepted");
            UUID voice; try { voice=UUID.fromString(required(b.parameters(),"voiceVersionId")); } catch (IllegalArgumentException e) { throw bad("Invalid voiceVersionId"); }
            String text=required(b.parameters(),"text"); if(text.length()>5000) throw bad("text too long");
            if(Boolean.FALSE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM project_voice_versions WHERE id=? AND project_id=?)",Boolean.class,voice,b.projectId()))) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Voice version not found in project");
        } else if (b.type().equals("AUDIO_ASR")) {
            if (b.parameters().size()!=1) throw bad("Only assetId is accepted");
            UUID asset; try { asset=UUID.fromString(required(b.parameters(),"assetId")); } catch (IllegalArgumentException e) { throw bad("Invalid assetId"); }
            if(Boolean.FALSE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM media_assets WHERE id=? AND project_id=? AND media_type='audio/wav')",Boolean.class,asset,b.projectId()))) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"WAV asset not found in project");
        } else if (b.type().equals("FRAME_EXTRACT")) {
            JsonNode p=b.parameters();
            if(p==null || !p.path("sourceAssetId").isTextual() || !p.path("position").isTextual() || !p.path("position").asText().equals("LAST")) throw bad("Invalid FRAME_EXTRACT parameters");
            try { UUID.fromString(p.path("sourceAssetId").asText()); } catch (IllegalArgumentException e) { throw bad("Invalid FRAME_EXTRACT sourceAssetId"); }
            if(p.size()!=2) throw bad("Unsupported FRAME_EXTRACT parameter");
        } else if (!b.type().equals("VIDEO")) required(b.parameters(),b.type().equals("OUTLINE") ? "story" : "prompt");
        if(visual) {
            var snapshot=visualStyles.snapshot(b.projectId(),b.type().equals("CONCEPT_IMAGE"));
            if(b.type().equals("VIDEO")) { snapshot.put("videoModel","minimax_h3_fl2va_native"); ((com.fasterxml.jackson.databind.node.ObjectNode)b.parameters()).set("runtimeSnapshot",H3TaskInputs.runtimeSnapshot(json)); if(b.parameters().has("referenceImages")) ((com.fasterxml.jackson.databind.node.ObjectNode)b.parameters()).set("referenceSources",H3TaskInputs.referenceSources(db,json,b.projectId(),b.parameters().path("referenceImages"))); }
            ((com.fasterxml.jackson.databind.node.ObjectNode)b.parameters()).set("visualStyle",snapshot);
        }
        UUID id=UUID.randomUUID(); int inserted=db.update("INSERT INTO generation_tasks(id,project_id,type,state,parameters,idempotency_key) VALUES (?,?,?,'CREATED',CAST(? AS jsonb),?) ON CONFLICT(idempotency_key) DO NOTHING",id,b.projectId(),b.type(),encode(b.parameters()),key);
        if (inserted == 1) { transition(id,"CREATED","VALIDATING"); transition(id,"VALIDATING","QUEUED"); } Map<String,Object> existing=db.queryForMap("SELECT id,project_id,type,parameters::text AS parameters FROM generation_tasks WHERE idempotency_key=?",key);
        if(!existing.get("project_id").equals(b.projectId()) || !existing.get("type").equals(b.type()) || !parse((String)existing.get("parameters")).equals(parse(encode(b.parameters())))) throw new ResponseStatusException(HttpStatus.CONFLICT,"Idempotency-Key already used for another task");
        return new CreateResult(inserted==1, task((UUID)existing.get("id")));
    }
    public Map<String,Object> task(UUID id) {
        List<Map<String,Object>> rows=db.query("SELECT * FROM generation_tasks WHERE id=?",(rs,i)-> { Map<String,Object> m=new LinkedHashMap<>(); m.put("id",rs.getObject("id")); m.put("projectId",rs.getObject("project_id")); m.put("type",rs.getString("type")); m.put("state",rs.getString("state")); m.put("attempt",rs.getInt("attempt")); m.put("parameters",parse(rs.getString("parameters"))); m.put("result",parse(rs.getString("result"))); m.put("error",rs.getString("error")); return m; },id);
        if(rows.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Task not found");
        Map<String,Object> result=rows.get(0);
        if (List.of("CONCEPT_IMAGE","VIDEO").contains(result.get("type"))) {
            JsonNode style=((JsonNode)result.get("parameters")).path("visualStyle");
            Long current=db.queryForObject("SELECT visual_style_version FROM projects WHERE id=?",Long.class,result.get("projectId"));
            result.put("visualStyleStale",!style.path("version").isIntegralNumber() || style.path("version").asLong()!=current);
        }
        if ("AUDIO_TTS".equals(result.get("type")) && "SUCCEEDED".equals(result.get("state"))) {
            UUID asset=db.queryForObject("SELECT asset_id FROM audio_task_assets WHERE task_id=?",UUID.class,id);
            result.put("assetId",asset);
        }
        return result;
    }
    public List<Map<String,Object>> outlines(UUID projectId) { project(projectId); return db.query("SELECT id,task_id,version,content::text,created_at FROM outline_versions WHERE project_id=? ORDER BY version",(rs,i)->Map.of("id",rs.getObject(1),"taskId",rs.getObject(2),"version",rs.getInt(3),"content",parse(rs.getString(4)),"createdAt",rs.getObject(5)),projectId); }
    @Transactional public Map<String,Object> confirmReference(UUID projectId, UUID assetId, ReferenceConfirmation body) {
        project(projectId); var row=H3TaskInputs.frame(db,projectId,json.getNodeFactory().textNode(assetId.toString()));
        String reviewer=body==null || body.reviewerKind()==null ? "UNKNOWN" : body.reviewerKind();
        if(!Set.of("UNKNOWN","USER","AGENT").contains(reviewer)) throw bad("Invalid reviewerKind");
        db.update("INSERT INTO h3_reference_confirmations(project_id,asset_id,sha256,reviewer_kind) VALUES (?,?,?,?) ON CONFLICT(project_id,asset_id) DO UPDATE SET sha256=EXCLUDED.sha256,reviewer_kind=EXCLUDED.reviewer_kind,confirmed_at=now()",projectId,assetId,row.get("sha256"),reviewer);
        return Map.of("assetId",assetId,"sha256",row.get("sha256"),"confirmed",true,"reviewerKind",reviewer);
    }
    public List<Map<String,Object>> assets(UUID projectId) { project(projectId); return db.queryForList("SELECT a.id,a.task_id AS \"taskId\",a.attempt,a.object_key AS \"objectKey\",a.sha256,a.size_bytes AS \"sizeBytes\",a.media_type AS \"mediaType\",a.model_version AS \"modelVersion\",a.prompt,a.seed,a.verification_source AS \"verificationSource\",(t.parameters->'visualStyle'->>'version' IS DISTINCT FROM p.visual_style_version::text) AS \"visualStyleStale\" FROM slice_assets a JOIN generation_tasks t ON t.id=a.task_id JOIN projects p ON p.id=a.project_id WHERE a.project_id=? ORDER BY a.created_at",projectId); }
    private void transition(UUID id, String from, String to) {
        if (!TaskState.canTransition(TaskState.valueOf(from), TaskState.valueOf(to))) throw new IllegalStateException("Illegal transition");
        if (db.update("UPDATE generation_tasks SET state=?,updated_at=now() WHERE id=? AND state=?",to,id,from)!=1) throw new ResponseStatusException(HttpStatus.CONFLICT,"State changed");
        db.update("INSERT INTO slice_task_events(task_id,from_state,to_state) VALUES (?,?,?)",id,from,to);
    }
    public Map<String,Object> register(String header,WorkerRegistration b) {
        auth(header); if (b==null || b.workerId()==null || b.workerId().isBlank() || b.workerId().length()>200 || b.version()==null || b.version().isBlank() || b.version().length()>200 || b.types()==null || b.types().isEmpty() || b.types().stream().anyMatch(t->t==null || !List.of("OUTLINE","CONCEPT_IMAGE","RENDER_EXPORT","VIDEO","FRAME_EXTRACT","AUDIO_TTS","AUDIO_ASR","SCRIPT_GENERATION","REFERENCE_SUMMARY","REFERENCE_REDUCE","REFERENCE_SETTINGS","REFERENCE_OUTLINE","REFERENCE_NOVEL_GENERATE","REFERENCE_NOVEL_POLISH","REFERENCE_SCRIPT","REFERENCE_CORE_ELEMENTS","REFERENCE_STORY_BLUEPRINT","REFERENCE_CHAPTER_PLAN","REFERENCE_VIDEO_BEATS","REFERENCE_VIDEO_PLAN","PRODUCTION_SCRIPT","PRODUCTION_AUDIO","PRODUCTION_RENDER").contains(t))) throw bad("Invalid registration");
        JsonNode styles=b.visualStyles()==null?json.createArrayNode():b.visualStyles();
        if(!styles.isArray() || styles.size()>3)throw bad("Invalid visual styles");
        var seen=new HashSet<String>();
        for(JsonNode entry:styles)if(!entry.isObject() || entry.size()!=2 || !entry.path("styleId").isTextual() || !List.of("chinese_ancient_donghua","cinematic_realism","chinese_3d","chinese_2d").contains(entry.path("styleId").asText()) || !seen.add(entry.path("styleId").asText()) || !entry.path("imageModel").isTextual() || entry.path("imageModel").asText().isBlank() || entry.path("imageModel").asText().length()>200)throw bad("Invalid visual style capability");
        db.update("INSERT INTO worker_nodes(worker_id,version,capabilities,visual_styles) VALUES (?,?,CAST(? AS jsonb),CAST(? AS jsonb)) ON CONFLICT(worker_id) DO UPDATE SET version=excluded.version,capabilities=excluded.capabilities,visual_styles=excluded.visual_styles,last_seen_at=now()",b.workerId(),b.version(),encode(json.valueToTree(b.types())),encode(styles));
        return Map.of("workerId",b.workerId(),"status","ONLINE");
    }
    public Map<String,Object> heartbeat(String header,WorkerRegistration b) {
        auth(header); if(b==null || b.workerId()==null || db.update("UPDATE worker_nodes SET last_seen_at=now() WHERE worker_id=?",b.workerId())!=1) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Worker not registered"); return Map.of("status","ONLINE");
    }
    public List<Map<String,Object>> workers() {
        return db.query("SELECT worker_id AS \"workerId\",version,capabilities::text AS capabilities,last_seen_at AS \"lastSeenAt\",CASE WHEN last_seen_at>now()-interval '90 seconds' THEN 'ONLINE' ELSE 'OFFLINE' END AS status FROM worker_nodes ORDER BY worker_id",(rs,i) -> { Map<String,Object> m=new LinkedHashMap<>(); m.put("workerId",rs.getString("workerId")); m.put("version",rs.getString("version")); m.put("capabilities",parse(rs.getString("capabilities"))); m.put("lastSeenAt",rs.getObject("lastSeenAt")); m.put("status",rs.getString("status")); return m; });
    }
    @Transactional
    public Map<String,Object> requestCancel(UUID id) {
        List<String> states=db.query("SELECT state FROM generation_tasks WHERE id=? FOR UPDATE",(rs,i)->rs.getString(1),id);
        if(states.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Task not found"); String state=states.get(0);
        if(state.equals("QUEUED")) transition(id,"QUEUED","CANCELLED");
        else if(state.equals("RUNNING")) transition(id,"RUNNING","CANCEL_REQUESTED");
        else if(!state.equals("CANCEL_REQUESTED") && !state.equals("CANCELLED")) throw new ResponseStatusException(HttpStatus.CONFLICT,"Task cannot be cancelled in current state");
        workbench.afterTaskStateChange(id);return task(id);
    }
    @Transactional
    public Map<String,Object> renew(String header,UUID id,Report b) {
        auth(header); if(b==null || b.workerId()==null || b.attempt()==null || b.leaseToken()==null) throw bad("Lease required");
        List<String> states=db.query("SELECT state FROM generation_tasks WHERE id=? AND worker_id=? AND attempt=? AND lease_token=? AND lease_expires_at>now() AND state IN ('RUNNING','CANCEL_REQUESTED') FOR UPDATE",(rs,i)->rs.getString(1),id,b.workerId(),b.attempt(),b.leaseToken());
        if(states.isEmpty()) throw new ResponseStatusException(HttpStatus.CONFLICT,"Lease invalid or expired");
        db.update("UPDATE generation_tasks SET lease_expires_at=now()+interval '90 seconds',updated_at=now() WHERE id=?",id); return Map.of("state",states.get(0));
    }
    @Transactional
    public Map<String,Object> cancelled(String header,UUID id,Report b) {
        auth(header); if(b==null || b.workerId()==null || b.attempt()==null || b.leaseToken()==null) throw bad("Lease required");
        List<String> states=db.query("SELECT state FROM generation_tasks WHERE id=? AND worker_id=? AND attempt=? AND lease_token=? AND (state='CANCELLED' OR lease_expires_at>now()) FOR UPDATE",(rs,i)->rs.getString(1),id,b.workerId(),b.attempt(),b.leaseToken());
        if(states.isEmpty()) throw new ResponseStatusException(HttpStatus.CONFLICT,"Lease invalid or expired");
        if(states.get(0).equals("CANCELLED")){workbench.afterTaskStateChange(id);return task(id);}
        if(!states.get(0).equals("CANCEL_REQUESTED")) throw new ResponseStatusException(HttpStatus.CONFLICT,"Cancellation not requested");
        transition(id,"CANCEL_REQUESTED","CANCELLED"); db.update("UPDATE task_attempts SET state='CANCELLED',finished_at=now() WHERE task_id=? AND attempt=?",id,b.attempt()); workbench.afterTaskStateChange(id);return task(id);
    }
    @Transactional
    public Map<String,Object> claim(String header,Claim b) {
        auth(header); if(b==null || b.workerId()==null || b.workerId().isBlank() || b.types()==null || b.types().isEmpty() || b.types().stream().anyMatch(t->!List.of("OUTLINE","CONCEPT_IMAGE","RENDER_EXPORT","VIDEO","FRAME_EXTRACT","AUDIO_TTS","AUDIO_ASR","SCRIPT_GENERATION","REFERENCE_SUMMARY","REFERENCE_REDUCE","REFERENCE_SETTINGS","REFERENCE_OUTLINE","REFERENCE_NOVEL_GENERATE","REFERENCE_NOVEL_POLISH","REFERENCE_SCRIPT","REFERENCE_CORE_ELEMENTS","REFERENCE_STORY_BLUEPRINT","REFERENCE_CHAPTER_PLAN","REFERENCE_VIDEO_BEATS","REFERENCE_VIDEO_PLAN","PRODUCTION_SCRIPT","PRODUCTION_AUDIO","PRODUCTION_RENDER").contains(t))) throw bad("Invalid worker or types");
        List<UUID> cancelled=db.query("SELECT id FROM generation_tasks WHERE state='CANCEL_REQUESTED' AND lease_expires_at<now() FOR UPDATE SKIP LOCKED",(rs,i)->rs.getObject(1,UUID.class));
        for(UUID expired:cancelled) { transition(expired,"CANCEL_REQUESTED","CANCELLED"); db.update("UPDATE task_attempts SET state='EXPIRED',finished_at=now() WHERE task_id=? AND state='RUNNING'",expired); workbench.afterTaskStateChange(expired); }
        var claimArgs=new ArrayList<Object>(b.types());claimArgs.add(b.workerId());claimArgs.add(b.workerId());claimArgs.add(b.workerId());claimArgs.add(b.workerId()); if(b.taskId()!=null)claimArgs.add(b.taskId());
        List<Map<String,Object>> rows=db.queryForList("SELECT t.id,t.project_id,t.type,t.state,t.attempt,t.parameters::text AS parameters FROM generation_tasks t WHERE (t.state='QUEUED' OR (t.state='RUNNING' AND t.lease_expires_at < now())) AND t.type IN (" + String.join(",",Collections.nCopies(b.types().size(),"?")) + ") AND NOT EXISTS (SELECT 1 FROM production_steps s JOIN production_runs r ON r.id=s.run_id WHERE s.task_id=t.id AND (NOT s.current OR r.state NOT IN ('RUNNING','FAILED') OR (t.type IN ('VIDEO','PRODUCTION_AUDIO','PRODUCTION_RENDER') AND (r.media_worker_id IS NULL OR r.media_worker_id<>?)))) AND (t.type<>'VIDEO' OR NOT EXISTS (SELECT 1 FROM jsonb_each_text(t.parameters) f WHERE f.key IN ('firstFrameAssetId','lastFrameAssetId') AND NOT EXISTS (SELECT 1 FROM slice_assets a JOIN task_attempts ta ON ta.task_id=a.task_id AND ta.attempt=a.attempt WHERE a.id::text=f.value AND a.project_id=t.project_id AND ta.worker_id=? AND ta.state='SUCCEEDED'))) AND (t.type<>'VIDEO' OR NOT EXISTS (SELECT 1 FROM jsonb_array_elements(COALESCE(t.parameters->'referenceImages','[]'::jsonb)) ref WHERE NOT EXISTS (SELECT 1 FROM slice_assets a JOIN task_attempts ta ON ta.task_id=a.task_id AND ta.attempt=a.attempt WHERE a.id::text=ref->>'assetId' AND a.project_id=t.project_id AND a.sha256=ref->>'sha256' AND ta.worker_id=? AND ta.state='SUCCEEDED'))) AND (t.type<>'CONCEPT_IMAGE' OR (jsonb_exists(t.parameters,'visualStyle') AND EXISTS (SELECT 1 FROM worker_nodes w CROSS JOIN LATERAL jsonb_array_elements(w.visual_styles) v WHERE w.worker_id=? AND v->>'styleId'=CASE WHEN t.parameters->'visualStyle'->>'styleId'='custom' THEN t.parameters->'visualStyle'->'customStyle'->>'baseStyleId' ELSE t.parameters->'visualStyle'->>'styleId' END AND v->>'imageModel'=t.parameters->'visualStyle'->>'imageModel'))) " + (b.taskId()!=null?" AND t.id=?":"") + " ORDER BY t.created_at FOR UPDATE OF t SKIP LOCKED LIMIT 1",claimArgs.toArray());
        if(rows.isEmpty()) return null; Map<String,Object> t=rows.get(0); UUID id=(UUID)t.get("id"), lease=UUID.randomUUID(); int attempt=(int)t.get("attempt")+1;
        if (t.get("state").equals("RUNNING")) { transition(id,"RUNNING","RETRY_WAIT"); transition(id,"RETRY_WAIT","QUEUED"); } transition(id,"QUEUED","RUNNING"); db.update("UPDATE task_attempts SET state='EXPIRED',finished_at=now() WHERE task_id=? AND state='RUNNING'",id);
        db.update("UPDATE generation_tasks SET attempt=?,worker_id=?,lease_token=?,lease_expires_at=now()+interval '90 seconds',updated_at=now() WHERE id=?",attempt,b.workerId(),lease,id);
        db.update("INSERT INTO task_attempts(task_id,attempt,worker_id,lease_token,state) VALUES (?,?,?,?,'RUNNING')",id,attempt,b.workerId(),lease);
        JsonNode parameters=parse((String)t.get("parameters"));
        if (t.get("type").equals("RENDER_EXPORT")) {
            UUID version=UUID.fromString(parameters.path("timelineVersionId").asText()); UUID project=(UUID)t.get("project_id");
            String snapshot=db.queryForObject("SELECT snapshot::text FROM timeline_versions WHERE id=? AND project_id=?",String.class,version,project);
            var envelope=json.createObjectNode(); envelope.set("snapshot",parse(snapshot)); var manifest=envelope.putObject("manifest"); manifest.put("project_id",project.toString()); manifest.put("timeline_version_id",version.toString()); var assets=manifest.putObject("assets");
            db.query("SELECT asset_id,object_key,sha256 FROM timeline_version_assets WHERE timeline_version_id=? AND project_id=?",rs->{ var a=assets.putObject(rs.getObject(1).toString()); a.put("key",rs.getString(2)); a.put("sha256",rs.getString(3)); },version,project);
            parameters=envelope;
        }
        if (t.get("type").equals("AUDIO_TTS")) {
            UUID voice=UUID.fromString(parameters.path("voiceVersionId").asText()); UUID project=(UUID)t.get("project_id");
            String voiceId=db.queryForObject("SELECT voice_id FROM project_voice_versions WHERE id=? AND project_id=?",String.class,voice,project);
            var envelope=json.createObjectNode(); envelope.put("voiceVersionId",voice.toString()); envelope.put("voiceId",voiceId); envelope.put("text",parameters.path("text").asText()); parameters=envelope;
        } else if (t.get("type").equals("AUDIO_ASR")) {
            UUID asset=UUID.fromString(parameters.path("assetId").asText()); UUID project=(UUID)t.get("project_id");
            Map<String,Object> item=db.queryForMap("SELECT object_key,sha256 FROM media_assets WHERE id=? AND project_id=? AND media_type='audio/wav'",asset,project);
            var envelope=json.createObjectNode(); envelope.put("assetId",asset.toString()); var manifest=envelope.putObject("manifest"); manifest.put("project_id",project.toString()); var entry=manifest.putObject("assets").putObject(asset.toString()); entry.put("key",(String)item.get("object_key")); entry.put("sha256",(String)item.get("sha256")); parameters=envelope;
        }
        var response=new LinkedHashMap<String,Object>();
        response.put("id",id);response.put("projectId",t.get("project_id"));response.put("type",t.get("type"));response.put("attempt",attempt);response.put("leaseToken",lease);response.put("parameters",parameters);
        if (t.get("type").equals("VIDEO")) response.put("inputManifest",H3TaskInputs.manifest(db,json,(UUID)t.get("project_id"),parameters,b.workerId()));
        else if (t.get("type").equals("FRAME_EXTRACT")) response.put("inputManifest",H3TaskInputs.frameSourceManifest(db,json,(UUID)t.get("project_id"),parameters,b.workerId()));
        return response;
    }
    @Transactional
    public Map<String,Object> complete(String header,UUID id,Report b) {
        auth(header); if (replay(id,b,true)) {workbench.afterTaskStateChange(id);return task(id);} Map<String,Object> t=owned(id,b); JsonNode result=b.result(); if(result==null || !result.isObject()) throw bad("result required"); UUID projectId=(UUID)t.get("project_id");
        transition(id,"RUNNING","UPLOADING"); if(((String)t.get("type")).startsWith("REFERENCE_")) {
            workbench.complete(id,projectId,(String)t.get("type"),parse((String)t.get("parameters")),result);
        } else if(t.get("type").equals("PRODUCTION_SCRIPT")) {
            ProductionPlan.validate(result.path("plan"));
            JsonNode params=parse((String)t.get("parameters"));
            if(result.path("plan").path("shots").size()!=params.path("shots").asInt() || !params.path("model").asText().equals(result.path("model").asText()))throw bad("Production plan mismatch");
        } else if(t.get("type").equals("PRODUCTION_AUDIO")) {
            String key=required(result,"objectKey"), hash=required(result,"sha256");
            JsonNode params=parse((String)t.get("parameters"));
            if(!key.equals("audio/"+projectId+"/"+id+"/"+b.attempt()+".wav") || !hash.matches("[a-f0-9]{64}") || !"audio/wav".equals(required(result,"mediaType")) || !params.path("voiceId").asText().equals(required(result,"voiceId")) || !"Windows SAPI.SpVoice".equals(required(result,"engine")) || !result.path("sizeBytes").isIntegralNumber() || !result.path("sizeBytes").canConvertToLong() || result.path("sizeBytes").asLong()<=0 || !result.path("durationMs").isIntegralNumber() || !result.path("durationMs").canConvertToLong() || result.path("durationMs").asLong()<=0 || result.path("durationMs").asLong()>120000)throw bad("Invalid production audio");
            db.update("INSERT INTO media_assets(id,project_id,object_key,sha256,size_bytes,media_type,verification_source,task_id) VALUES (?,?,?,?,?,?,'WORKER_REPORTED',?)",UUID.randomUUID(),projectId,key,hash,result.path("sizeBytes").asLong(),"audio/wav",id);
        } else if(t.get("type").equals("SCRIPT_GENERATION")) {
            JsonNode params=parse((String)t.get("parameters")), snapshot=params.path("snapshot");
            ScriptGenerationValidation.validate(result,snapshot);
            if (!params.path("model").asText().equals(result.path("model").asText())) throw bad("Model mismatch");
            UUID novel=UUID.fromString(snapshot.path("novel_id").asText());
            db.update("INSERT INTO script_generation_reviews(task_id,project_id,novel_id,snapshot_sha256,status,result) VALUES (?,?,?,?, 'PENDING_REVIEW',CAST(? AS jsonb))",id,projectId,novel,snapshot.path("snapshot_sha256").asText(),encode(result));
        } else if(t.get("type").equals("OUTLINE")) {
            JsonNode outline=result.get("outline"); required(outline,"title"); JsonNode chapters=outline.get("chapters"); if(chapters==null || !chapters.isArray() || chapters.isEmpty()) throw bad("chapters required"); for(JsonNode c:chapters) { required(c,"title"); required(c,"summary"); }
            db.queryForObject("SELECT id FROM projects WHERE id=? FOR UPDATE",UUID.class,projectId);
            db.update("INSERT INTO outline_versions(id,project_id,task_id,version,content) SELECT ?,?,?,COALESCE(MAX(version),0)+1,CAST(? AS jsonb) FROM outline_versions WHERE project_id=?",UUID.randomUUID(),projectId,id,encode(result),projectId);
        } else if (t.get("type").equals("AUDIO_TTS")) {
            JsonNode params=parse((String)t.get("parameters")); UUID voice=UUID.fromString(params.path("voiceVersionId").asText());
            String expected=db.queryForObject("SELECT voice_id FROM project_voice_versions WHERE id=? AND project_id=?",String.class,voice,projectId);
            String key=required(result,"objectKey"), hash=required(result,"sha256"), voiceId=required(result,"voiceId"), engine=required(result,"engine");
            long size=result.path("sizeBytes").asLong(), duration=result.path("durationMs").asLong(); int rate=result.path("sampleRate").asInt(), channels=result.path("channels").asInt();
            if (!key.equals("audio/"+projectId+"/"+id+"/"+b.attempt()+".wav") || !hash.matches("[a-f0-9]{64}") || !"audio/wav".equals(required(result,"mediaType")) || !"Windows SAPI.SpVoice".equals(engine) || !expected.equals(voiceId) || !result.path("sizeBytes").isIntegralNumber() || !result.path("sizeBytes").canConvertToLong() || !result.path("durationMs").isIntegralNumber() || !result.path("durationMs").canConvertToLong() || !result.path("sampleRate").isIntegralNumber() || !result.path("sampleRate").canConvertToInt() || !result.path("channels").isIntegralNumber() || !result.path("channels").canConvertToInt() || size<=0 || duration<=0 || duration>3600000 || rate<8000 || rate>48000 || (channels!=1 && channels!=2)) throw bad("Invalid audio metadata");
            UUID asset=UUID.randomUUID(); db.update("INSERT INTO media_assets(id,project_id,object_key,sha256,size_bytes,media_type,verification_source,task_id) VALUES (?,?,?,?,?,?,'WORKER_REPORTED',?)",asset,projectId,key,hash,size,"audio/wav",id);
            db.update("INSERT INTO audio_task_assets(task_id,asset_id,project_id,attempt,duration_ms,sample_rate,channels,engine,voice_id) VALUES (?,?,?,?,?,?,?,?,?)",id,asset,projectId,b.attempt(),duration,rate,channels,engine,voiceId);
        } else if (t.get("type").equals("AUDIO_ASR")) {
            JsonNode params=parse((String)t.get("parameters")); UUID asset=UUID.fromString(params.path("assetId").asText());
            String hash=db.queryForObject("SELECT sha256 FROM media_assets WHERE id=? AND project_id=?",String.class,asset,projectId);
            if (!asset.toString().equals(required(result,"assetId")) || !hash.equals(required(result,"inputSha256")) || !"System.Speech.Recognition".equals(required(result,"engine")) || required(result,"recognizerId").length()>256) throw bad("Invalid ASR metadata");
            JsonNode segments=result.get("segments"); long duration=result.path("durationMs").asLong(); if (segments==null || !segments.isArray() || segments.size()>10000 || !result.path("durationMs").isIntegralNumber() || !result.path("durationMs").canConvertToLong() || duration<=0 || duration>3600000) throw bad("Invalid ASR segments");
            long last=0; for(JsonNode segment:segments) { long start=segment.path("start_ms").asLong(-1), end=segment.path("end_ms").asLong(-1); String text=required(segment,"text"); if(!segment.path("start_ms").isIntegralNumber() || !segment.path("end_ms").isIntegralNumber() || start<last || end<=start || end>duration+50 || text.length()>2000 || text.indexOf('\ufffd')>=0) throw bad("Invalid ASR timestamps"); last=start; }
        } else if (t.get("type").equals("RENDER_EXPORT") || t.get("type").equals("PRODUCTION_RENDER")) {
            if(t.get("type").equals("PRODUCTION_RENDER")) {
                JsonNode params=parse((String)t.get("parameters"));
                if(!result.path("durationMs").isIntegralNumber() || !result.path("durationMs").canConvertToLong() || result.path("durationMs").asLong()<=0 || result.path("durationMs").asLong()>1441000 || !result.path("width").equals(params.path("width")) || !result.path("height").equals(params.path("height")) || result.path("sizeBytes").asLong()>104857600)throw bad("Invalid production render metadata");
            }
            String key=required(result,"objectKey"), hash=required(result,"sha256"), media=required(result,"mediaType");
            if (!key.equals("renders/"+projectId+"/"+id+"/"+b.attempt()+".mp4") || !hash.matches("[a-f0-9]{64}") || !media.equals("video/mp4") || !result.path("sizeBytes").isIntegralNumber() || !result.path("sizeBytes").canConvertToLong() || result.path("sizeBytes").asLong()<=0) throw bad("Invalid render metadata");
            db.update("INSERT INTO media_assets(id,project_id,object_key,sha256,size_bytes,media_type,verification_source,task_id) VALUES (?,?,?,?,?,?,'WORKER_REPORTED',?)",UUID.randomUUID(),projectId,key,hash,result.path("sizeBytes").asLong(),media,id);
        } else if (t.get("type").equals("VIDEO")) {
            String key=required(result,"objectKey"), hash=required(result,"sha256"), media=required(result,"mediaType");
            if (!key.equals("videos/"+projectId+"/"+id+"/"+b.attempt()+".mp4") || !hash.matches("[a-f0-9]{64}") || !media.equals("video/mp4") || !result.path("sizeBytes").isIntegralNumber() || !result.path("sizeBytes").canConvertToLong() || result.path("sizeBytes").asLong()<=0 || !result.path("durationMs").isIntegralNumber() || !result.path("durationMs").canConvertToLong() || result.path("durationMs").asLong()<=0 || !result.path("width").isIntegralNumber() || !result.path("width").canConvertToLong() || result.path("width").asLong()<=0 || result.path("width").asLong()%2!=0 || !result.path("height").isIntegralNumber() || !result.path("height").canConvertToLong() || result.path("height").asLong()<=0 || result.path("height").asLong()%2!=0) throw bad("Invalid video metadata");
            JsonNode params=parse((String)t.get("parameters"));
            if(!result.path("width").equals(params.path("width")) || !result.path("height").equals(params.path("height")) || Math.abs(result.path("durationMs").asLong()-Math.round(params.path("frames").asDouble()*1000/24))>150)throw bad("H3 result does not match requested dimensions or duration");
            if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM production_steps WHERE task_id=?)",Boolean.class,id))) {
                if(!result.path("width").equals(params.path("width")) || !result.path("height").equals(params.path("height")) || result.path("sizeBytes").asLong()>104857600)throw bad("Production video does not match requested dimensions or duration");
            }
            db.update("INSERT INTO media_assets(id,project_id,object_key,sha256,size_bytes,media_type,verification_source,task_id) VALUES (?,?,?,?,?,?,'WORKER_REPORTED',?)",UUID.randomUUID(),projectId,key,hash,result.path("sizeBytes").asLong(),media,id);
        } else if (t.get("type").equals("FRAME_EXTRACT")) {
            String key=required(result,"objectKey"), hash=required(result,"sha256"), media=required(result,"mediaType"), model=required(result,"modelVersion");
            if (!key.equals("assets/"+projectId+"/"+id+"/"+b.attempt()+".png") || !hash.matches("[a-f0-9]{64}") || !media.equals("image/png") || !model.equals("ffmpeg-frame-extract")
                    || !result.path("sizeBytes").isIntegralNumber() || result.path("sizeBytes").asLong()<=0 || result.path("sizeBytes").asLong()>104857600
                    || !result.path("width").isIntegralNumber() || !result.path("height").isIntegralNumber()
                    || result.path("width").asLong()<=0 || result.path("height").asLong()<=0) throw bad("Frame extraction result is invalid");
            db.update("INSERT INTO slice_assets(id,project_id,task_id,attempt,object_key,sha256,size_bytes,media_type,model_version,prompt,seed) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    UUID.randomUUID(), projectId, id, b.attempt(), key, hash, result.path("sizeBytes").asLong(), media, model,
                    "frame-extract:"+parse((String)t.get("parameters")).path("sourceAssetId").asText(), 0L);
        } else {
            String key=required(result,"objectKey"), hash=required(result,"sha256"), media=required(result,"mediaType"), model=required(result,"modelVersion"); JsonNode p=result.path("parameters"); String prompt=required(p,"prompt");
            JsonNode expected=parse((String)t.get("parameters")).path("visualStyle");
            if(!expected.isObject() || !expected.equals(p.path("visualStyle")) || !expected.path("imageModel").asText().equals(required(result,"imageModel")))throw bad("Visual style or model mismatch");
            if(!key.equals("assets/"+projectId+"/"+id+"/"+b.attempt()+".png") || !prompt.equals(parse((String)t.get("parameters")).path("prompt").asText()) || !hash.matches("[a-f0-9]{64}") || !media.equals("image/png") || !result.path("sizeBytes").canConvertToLong() || result.path("sizeBytes").asLong()<=0 || !p.path("seed").canConvertToLong()) throw bad("Invalid asset metadata");
            db.update("INSERT INTO slice_assets(id,project_id,task_id,attempt,object_key,sha256,size_bytes,media_type,model_version,prompt,seed) VALUES (?,?,?,?,?,?,?,?,?,?,?)",UUID.randomUUID(),projectId,id,b.attempt(),key,hash,result.path("sizeBytes").asLong(),media,model,prompt,p.path("seed").asLong());
        }
        transition(id,"UPLOADING","SUCCEEDED"); db.update("UPDATE task_attempts SET state='SUCCEEDED',finished_at=now() WHERE task_id=? AND attempt=?",id,b.attempt()); db.update("UPDATE generation_tasks SET result=CAST(? AS jsonb),updated_at=now() WHERE id=?",encode(result),id); workbench.afterTaskStateChange(id); return task(id);
    }
    @Transactional
    public Map<String,Object> fail(String header,UUID id,Report b) { auth(header); if (replay(id,b,false)) {workbench.afterTaskStateChange(id);return task(id);} owned(id,b); if(b.error()==null || b.error().isBlank()) throw bad("error required"); transition(id,"RUNNING","FAILED"); String error=b.error().substring(0,Math.min(4000,b.error().length())); db.update("UPDATE task_attempts SET state='FAILED',error=?,evidence=CAST(? AS jsonb),finished_at=now() WHERE task_id=? AND attempt=?",error,b.result()==null ? null : encode(b.result()),id,b.attempt()); db.update("UPDATE generation_tasks SET error=?,result=CAST(? AS jsonb),updated_at=now() WHERE id=?",error,b.result()==null ? null : encode(b.result()),id); workbench.afterTaskStateChange(id); return task(id); }
    private boolean replay(UUID id, Report b, boolean success) {
        if (b == null || b.workerId() == null || b.attempt() == null || b.leaseToken() == null) throw bad("Lease required");
        List<Map<String,Object>> rows = db.queryForList("SELECT state,worker_id,attempt,lease_token,result::text AS result,error FROM generation_tasks WHERE id=? FOR UPDATE", id);
        if (rows.isEmpty()) throw new ResponseStatusException(HttpStatus.CONFLICT,"Lease invalid");
        Map<String,Object> row=rows.get(0); String state=(String)row.get("state");
        if (!state.equals("SUCCEEDED") && !state.equals("FAILED")) return false;
        boolean owner=b.workerId().equals(row.get("worker_id")) && b.attempt().equals(row.get("attempt")) && b.leaseToken().equals(row.get("lease_token"));
        boolean same=success ? state.equals("SUCCEEDED") && Objects.equals(b.result(),parse((String)row.get("result"))) : state.equals("FAILED") && b.error()!=null && Objects.equals(b.error().substring(0,Math.min(4000,b.error().length())),row.get("error")) && Objects.equals(b.result(),parse((String)row.get("result")));
        if (!owner || !same) throw new ResponseStatusException(HttpStatus.CONFLICT,"Conflicting report");
        return true;
    }
    private Map<String,Object> owned(UUID id,Report b) {
        if(b==null || b.workerId()==null || b.attempt()==null || b.leaseToken()==null) throw bad("Lease required");
        List<Map<String,Object>> rows=db.queryForList("SELECT project_id,type,parameters::text AS parameters FROM generation_tasks WHERE id=? AND state='RUNNING' AND worker_id=? AND attempt=? AND lease_token=? AND lease_expires_at>now() FOR UPDATE",id,b.workerId(),b.attempt(),b.leaseToken());
        if(rows.isEmpty()) throw new ResponseStatusException(HttpStatus.CONFLICT,"Lease invalid, expired or already reported"); return rows.get(0);
    }
}








