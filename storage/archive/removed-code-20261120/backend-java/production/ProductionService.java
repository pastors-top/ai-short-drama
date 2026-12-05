package com.pastors.production;

import com.fasterxml.jackson.databind.*;
import com.pastors.generation.GenerationTaskService;
import com.pastors.generation.H3TaskInputs;
import com.pastors.project.VisualStyleService;
import com.fasterxml.jackson.databind.node.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.web.server.ResponseStatusException;

/** Durable orchestration: each model owns a queue task; reviews are explicit boundaries. */
@Service
public class ProductionService {
    private final JdbcTemplate db; private final ObjectMapper json; private final GenerationTaskService tasks;
    private final VisualStyleService visualStyles;
    private final String model, voice;
    public ProductionService(JdbcTemplate db, ObjectMapper json, GenerationTaskService tasks, VisualStyleService visualStyles,
        @Value("${app.ollama.model:qwen3-4b}") String model,
        @Value("${PRODUCTION_VOICE_ID:Microsoft Huihui Desktop - Chinese (Simplified)}") String voice) {
        this.db=db; this.json=json; this.tasks=tasks; this.visualStyles=visualStyles; this.model=model; this.voice=voice;
    }
    private static ResponseStatusException bad(String s) { return new ResponseStatusException(HttpStatus.BAD_REQUEST,s); }
    private static ResponseStatusException conflict(String s) { return new ResponseStatusException(HttpStatus.CONFLICT,s); }
    private JsonNode parse(Object value) { try { return value==null?null:json.readTree(value.toString()); } catch(Exception e){throw new IllegalStateException(e);} }
    private Map<String,Object> row(UUID project, UUID id, boolean lock) {
        var rows=db.queryForList("SELECT *,request::text AS request_json,settings::text AS settings_json,plan::text AS plan_json FROM production_runs WHERE project_id=? AND id=?"+(lock?" FOR UPDATE":""),project,id);
        if(rows.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"制作任务不存在"); return rows.get(0);
    }
    public Map<String,Object> capabilities() { return Map.of("scriptModel",model,"videoModel","MiniMax H3 · 独立本地推理","supportsReferenceFrames",true,"referenceRuntimeStatus","REAL_GPU_VERIFIED","voice",voice,"maxSourceCharacters",200000,"workers",tasks.workers()); }
    @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    public List<Map<String,Object>> list(UUID project) {
        if(!Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM projects WHERE id=?)",Boolean.class,project)))throw new ResponseStatusException(HttpStatus.NOT_FOUND,"项目不存在");
        return db.query("SELECT id FROM production_runs WHERE project_id=? ORDER BY created_at DESC LIMIT 30",(rs,i)->rs.getObject(1,UUID.class),project).stream().map(id->get(project,id)).toList();
    }
    @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    public Map<String,Object> get(UUID project, UUID id) {
        var r=row(project,id,false); var out=new LinkedHashMap<String,Object>();
        for(String key:List.of("id","stage","state","revision","error"))out.put(key,r.get(key));
        out.put("createdAt",r.get("created_at")); out.put("referenceId",r.get("reference_id")); out.put("settings",parse(r.get("settings_json"))); out.put("plan",parse(r.get("plan_json")));
        out.put("mediaWorkerId",r.get("media_worker_id"));
        out.put("steps",db.query("SELECT s.slot,s.current,t.id,t.type,t.state,t.attempt,t.error,t.result::text AS result,m.id AS asset_id FROM production_steps s JOIN generation_tasks t ON t.id=s.task_id LEFT JOIN media_assets m ON m.task_id=t.id WHERE s.run_id=? ORDER BY s.created_at,t.created_at",(rs,i)->{
            var step=new LinkedHashMap<String,Object>(); step.put("slot",rs.getString("slot"));step.put("current",rs.getBoolean("current"));step.put("taskId",rs.getObject("id"));step.put("type",rs.getString("type"));step.put("state",rs.getString("state"));step.put("attempt",rs.getInt("attempt"));step.put("error",rs.getString("error"));step.put("result",parse(rs.getString("result")));step.put("assetId",rs.getObject("asset_id"));return step;
        },id)); return out;
    }
    @Transactional
    public Map<String,Object> create(UUID project,String key,JsonNode body) {
        if(key==null||key.isBlank()||key.length()>200||body==null||!body.isObject())throw bad("缺少请求标识或制作设置");
        var projects=db.queryForList("SELECT id FROM projects WHERE id=? FOR UPDATE",project);
        if(projects.isEmpty())throw new ResponseStatusException(HttpStatus.NOT_FOUND,"项目不存在");
        var previous=db.queryForList("SELECT id,project_id,request::text FROM production_runs WHERE request_key=?",key);
        if(!previous.isEmpty()) { var old=previous.get(0); if(!project.equals(old.get("project_id"))||!body.equals(parse(old.get("request"))))throw conflict("请求标识已用于其他设置");return get(project,(UUID)old.get("id")); }
        if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM production_runs WHERE project_id=? AND state IN ('RUNNING','REVIEW','FAILED'))",Boolean.class,project)))throw conflict("请先完成或停止当前制作");
        UUID reference;try{reference=UUID.fromString(body.path("referenceId").asText());}catch(Exception e){throw bad("请选择参考小说");}
        var refs=db.queryForList("SELECT decoded,text_sha256,file_name FROM rw_references WHERE id=? AND project_id=?",reference,project);
        if(refs.isEmpty())throw new ResponseStatusException(HttpStatus.NOT_FOUND,"参考小说不属于此项目");
        String source=(String)refs.get(0).get("decoded"); int count=source.codePointCount(0,source.length());
        int start=body.path("start").asInt(-1),end=body.path("end").asInt(-1),shots=body.path("shots").asInt(-1);
        if(!body.path("start").isIntegralNumber()||!body.path("start").canConvertToInt()||!body.path("end").isIntegralNumber()||!body.path("end").canConvertToInt()||start<0||end<=start||end>count||end-start>200000)throw bad("请选择不超过 20 万字的原文范围");
        if(!body.path("shots").isIntegralNumber()||!body.path("shots").canConvertToInt()||shots<1||shots>12)throw bad("镜头数量为 1–12 个");
        String style=body.path("style").asText(), ratio=body.path("aspectRatio").asText(body.path("aspect").asText().equals("LANDSCAPE")?"16:9":"9:16"), resolution=body.path("outputResolution").asText("720P"); String aspect=Set.of("9:16","3:4").contains(ratio)?"PORTRAIT":"LANDSCAPE";
        if(!Set.of("CINEMATIC","ANIME").contains(style)||!Set.of("9:16","16:9","21:9","3:4","4:3","1:1").contains(ratio)||!Set.of("480P","720P","1080P","4K").contains(resolution)||!body.path("narration").isBoolean())throw bad("无效的画面或配音设置");
        String quality=body.path("quality").asText("DRAFT");if(!Set.of("DRAFT","STANDARD").contains(quality))throw bad("无效的制作质量");
        String brief=body.path("brief").asText("");if(brief.length()>2000)throw bad("创作要求最多 2000 字");
        var settings=json.createObjectNode();settings.put("aspectRatio",ratio).put("outputResolution",resolution);settings.put("start",start).put("end",end).put("shots",shots).put("style",style).put("aspect",aspect).put("narration",body.path("narration").asBoolean()).put("brief",brief).put("quality",quality).put("model",model).put("voice",voice).put("sourceName",refs.get(0).get("file_name").toString()).put("sourceSha256",refs.get(0).get("text_sha256").toString());
        settings.set("visualStyle",visualStyles.snapshot(project,false));
        UUID id=UUID.randomUUID();int inserted=db.update("INSERT INTO production_runs(id,project_id,reference_id,request_key,request,settings,stage,state) VALUES (?,?,?,?,CAST(? AS jsonb),CAST(? AS jsonb),'SCRIPT','RUNNING') ON CONFLICT(request_key) DO NOTHING",id,project,reference,key,body.toString(),settings.toString());if(inserted==0)throw conflict("请求标识已用于其他制作");
        var parameters=settings.deepCopy();parameters.put("sourceText",source.substring(source.offsetByCodePoints(0,start),source.offsetByCodePoints(0,end)));
        enqueue(project,id,"script","PRODUCTION_SCRIPT",parameters);return get(project,id);
    }
    private UUID enqueue(UUID project,UUID run,String slot,String type,JsonNode parameters) {
        if(type.equals("VIDEO")) {
            ObjectNode p=(ObjectNode)parameters;
            ObjectNode validation=p.deepCopy();validation.remove("visualStyle");validation.remove("runtimeSnapshot");validation.remove("referenceSources");H3TaskInputs.validate(db,project,validation);
            if(!p.has("visualStyle")) { JsonNode frozen=parse(row(project,run,false).get("settings_json")).path("visualStyle"); if(!frozen.isObject())throw conflict("历史制作缺少冻结的视觉风格，请重新开始制作"); p.set("visualStyle",frozen.deepCopy()); }
            ((ObjectNode)p.path("visualStyle")).put("videoModel","minimax_h3_fl2va_native");
            if(!p.has("runtimeSnapshot"))p.set("runtimeSnapshot",H3TaskInputs.runtimeSnapshot(json));
            if(p.has("referenceImages") && !p.has("referenceSources"))p.set("referenceSources",H3TaskInputs.referenceSources(db,json,project,p.path("referenceImages")));
        }
        UUID task=UUID.randomUUID();db.update("UPDATE production_steps SET current=false WHERE run_id=? AND slot=? AND current",run,slot);
        db.update("INSERT INTO generation_tasks(id,project_id,type,state,parameters,idempotency_key) VALUES (?,?,?,'QUEUED',CAST(? AS jsonb),?)",task,project,type,parameters.toString(),"production:"+task);
        db.update("INSERT INTO slice_task_events(task_id,from_state,to_state) VALUES (?,'VALIDATING','QUEUED')",task);
        db.update("INSERT INTO production_steps(run_id,slot,task_id) VALUES (?,?,?)",run,slot,task); return task;
    }
    private void update(UUID id,String stage,String state,String error) {
        db.update("UPDATE production_runs SET stage=?,state=?,error=?,revision=revision+1,updated_at=now() WHERE id=?",stage,state,error,id);
    }
    private void bindMediaWorker(UUID id,JsonNode settings) {
        if(db.queryForObject("SELECT media_worker_id FROM production_runs WHERE id=?",String.class,id)!=null)return;
        var owners=db.queryForList("SELECT DISTINCT t.worker_id FROM production_steps s JOIN generation_tasks t ON t.id=s.task_id WHERE s.run_id=? AND s.current AND s.slot LIKE 'media:%' AND t.worker_id IS NOT NULL AND t.state IN ('RUNNING','SUCCEEDED')",String.class,id);
        owners=new ArrayList<>(owners);
        var frameOwners=db.queryForList("SELECT DISTINCT a.worker_id FROM production_steps s JOIN generation_tasks t ON t.id=s.task_id CROSS JOIN LATERAL jsonb_each_text(t.parameters) f JOIN slice_assets m ON m.id::text=f.value JOIN task_attempts a ON a.task_id=m.task_id AND a.attempt=m.attempt WHERE s.run_id=? AND s.current AND t.type='VIDEO' AND f.key IN ('firstFrameAssetId','lastFrameAssetId') AND a.state='SUCCEEDED'",String.class,id);
        for(String owner:frameOwners)if(!owners.contains(owner))owners.add(owner);
        var refOwners=db.queryForList("SELECT DISTINCT a.worker_id FROM production_steps s JOIN generation_tasks t ON t.id=s.task_id CROSS JOIN LATERAL jsonb_array_elements(COALESCE(t.parameters->'referenceImages','[]'::jsonb)) ref JOIN slice_assets m ON m.id::text=ref->>'assetId' JOIN task_attempts a ON a.task_id=m.task_id AND a.attempt=m.attempt WHERE s.run_id=? AND s.current AND t.type='VIDEO' AND a.state='SUCCEEDED'",String.class,id);
        for(String owner:refOwners)if(!owners.contains(owner))owners.add(owner);

        if(owners.size()>1) {
            update(id,"MEDIA","FAILED","已有素材分布在不同工作节点，请停止此制作后重新开始，以保证本地素材可以合成");return;
        }
        var types=json.createArrayNode().add("VIDEO").add("PRODUCTION_RENDER");
        if(settings.path("narration").asBoolean())types.add("PRODUCTION_AUDIO");
        if(owners.isEmpty())owners=db.queryForList("SELECT worker_id FROM worker_nodes WHERE last_seen_at>now()-interval '90 seconds' AND capabilities @> CAST(? AS jsonb) ORDER BY worker_id LIMIT 1",String.class,types.toString());
        if(!owners.isEmpty())db.update("UPDATE production_runs SET media_worker_id=? WHERE id=?",owners.get(0),id);
    }
    private void validatePlan(JsonNode plan,JsonNode settings) {
        ProductionPlan.validate(plan);
        if(plan.path("shots").size()!=settings.path("shots").asInt())throw bad("请保留所选镜头数量");
    }
    @Transactional
    public void advance(UUID project,UUID id) {
        var r=row(project,id,true);if(!"RUNNING".equals(r.get("state")))return;
        String stage=r.get("stage").toString(); String prefix=stage.equals("SCRIPT")?"script":stage.equals("RENDER")?"render":"media:%";
        if(stage.equals("MEDIA") && r.get("media_worker_id")==null) {
            bindMediaWorker(id,parse(r.get("settings_json")));
            if(!"RUNNING".equals(row(project,id,false).get("state")))return;
        }
        var steps=db.queryForList("SELECT t.state,t.error,t.result::text FROM production_steps s JOIN generation_tasks t ON t.id=s.task_id WHERE s.run_id=? AND s.current AND s.slot LIKE ?",id,prefix);
        if(steps.isEmpty())return;
        for(var step:steps)if(Set.of("FAILED","CANCELLED").contains(step.get("state"))) {update(id,stage,"FAILED",step.get("error")==null?"制作子任务已取消":step.get("error").toString());return;}
        if(steps.stream().anyMatch(s->!"SUCCEEDED".equals(s.get("state"))))return;
        if(stage.equals("SCRIPT"))db.update("UPDATE production_runs SET plan=CAST(? AS jsonb) WHERE id=?",parse(steps.get(0).get("result")).path("plan").toString(),id);
        update(id,stage,stage.equals("RENDER")?"SUCCEEDED":"REVIEW",null);
    }
    @Transactional
    public Map<String,Object> action(UUID project,UUID id,JsonNode body) {
        if(body==null||!body.isObject())throw bad("缺少制作操作");
        var r=row(project,id,true); if(!body.path("revision").isIntegralNumber()||!body.path("revision").canConvertToInt()||body.path("revision").asInt()!=((Number)r.get("revision")).intValue())throw conflict("制作状态已更新，请刷新后操作");
        String action=body.path("action").asText(),stage=r.get("stage").toString(),state=r.get("state").toString();
        JsonNode settings=parse(r.get("settings_json"));
        if(action.equals("cancel")) {
            if(Set.of("SUCCEEDED","CANCELLED").contains(state))throw conflict("制作已经结束");
            var ids=db.query("SELECT t.id FROM production_steps s JOIN generation_tasks t ON t.id=s.task_id WHERE s.run_id=? AND t.state IN ('QUEUED','RUNNING','CANCEL_REQUESTED') FOR UPDATE OF t",(rs,i)->rs.getObject(1,UUID.class),id);
            for(UUID task:ids)tasks.requestCancel(task);update(id,stage,"CANCELLED",null);
        } else if(action.equals("save")&&state.equals("REVIEW")&&stage.equals("SCRIPT")) {
            JsonNode plan=body.path("plan");validatePlan(plan,settings);
            db.update("UPDATE production_runs SET plan=CAST(? AS jsonb) WHERE id=?",plan.toString(),id);
            update(id,stage,state,null);
        } else if(action.equals("approve")&&state.equals("REVIEW")&&stage.equals("SCRIPT")) {
            JsonNode plan=body.path("plan");validatePlan(plan,settings);
            db.update("UPDATE production_runs SET plan=CAST(? AS jsonb) WHERE id=?",plan.toString(),id);
            int i=0;for(JsonNode shot:plan.path("shots")) {
                var p=json.createObjectNode();p.put("prompt",shot.path("prompt").asText());boolean portrait=settings.path("aspect").asText().equals("PORTRAIT");int shortSide=288,longSide=512;p.put("width",portrait?shortSide:longSide).put("height",portrait?longSide:shortSide).put("frames",22).put("fps",24).put("steps",8).put("seed",Math.abs(UUID.randomUUID().getLeastSignificantBits()%4294967296L));
                for(String field:List.of("firstFrameAssetId","lastFrameAssetId","grounding","referenceImages"))if(shot.hasNonNull(field))p.set(field,shot.path(field));
                int[] size=generationDimensions(settings.path("aspectRatio").asText(portrait?"9:16":"16:9"));p.put("width",size[0]).put("height",size[1]);
                enqueue(project,id,"media:"+i+":video","VIDEO",p);
                if(settings.path("narration").asBoolean())enqueue(project,id,"media:"+i+":audio","PRODUCTION_AUDIO",json.createObjectNode().put("text",shot.path("narration").asText()).put("voiceId",settings.path("voice").asText()));i++;
            }update(id,"MEDIA","RUNNING",null);bindMediaWorker(id,settings);
        } else if(action.equals("approve")&&state.equals("REVIEW")&&stage.equals("MEDIA")) {
            JsonNode plan=parse(r.get("plan_json"));var p=json.createObjectNode();boolean portrait=settings.path("aspect").asText().equals("PORTRAIT");String ratio=settings.path("aspectRatio").asText(portrait?"9:16":"16:9"), resolution=settings.path("outputResolution").asText("720P");int[] dimensions=outputDimensions(ratio,resolution);p.put("width",dimensions[0]).put("height",dimensions[1]).put("aspectRatio",ratio).put("outputResolution",resolution);var clips=p.putArray("clips");
            for(int i=0;i<plan.path("shots").size();i++) {
                var clip=clips.addObject();clip.set("video",asset(id,"media:"+i+":video"));if(settings.path("narration").asBoolean())clip.set("audio",asset(id,"media:"+i+":audio"));clip.put("text",plan.path("shots").get(i).path("narration").asText());
            }
            enqueue(project,id,"render","PRODUCTION_RENDER",p);update(id,"RENDER","RUNNING",null);
        } else if(action.equals("retry")&&state.equals("FAILED")) {
            if(body.has("quality")&&(!body.path("quality").asText().equals("DRAFT")||!stage.equals("MEDIA")))throw bad("仅画面阶段可以降低规格重试");
            String prefix=stage.equals("SCRIPT")?"script":stage.equals("RENDER")?"render":"media:%";
            var failed=db.queryForList("SELECT s.slot,t.type,t.parameters::text FROM production_steps s JOIN generation_tasks t ON t.id=s.task_id WHERE s.run_id=? AND s.current AND s.slot LIKE ? AND t.state IN ('FAILED','CANCELLED')",id,prefix);
            for(var step:failed) {
                JsonNode parameters=parse(step.get("parameters"));
                if(body.path("quality").asText().equals("DRAFT")&&step.get("type").equals("VIDEO")) {
                    boolean portrait=settings.path("aspect").asText().equals("PORTRAIT");
                    int[] size=generationDimensions(settings.path("aspectRatio").asText(portrait?"9:16":"16:9"));
                    ((ObjectNode)parameters).put("width",size[0]).put("height",size[1]).put("frames",22).put("fps",24).put("steps",8);
                }
                enqueue(project,id,step.get("slot").toString(),step.get("type").toString(),parameters);
            }
            if(body.path("quality").asText().equals("DRAFT")&&stage.equals("MEDIA"))db.update("UPDATE production_runs SET settings=jsonb_set(settings,'{quality}','\"DRAFT\"'::jsonb) WHERE id=?",id);
            update(id,stage,"RUNNING",null);
        } else if(action.equals("regenerate")&&state.equals("REVIEW")) {
            String slot=body.path("slot").asText();if(!(stage.equals("SCRIPT")&&slot.equals("script")||stage.equals("MEDIA")&&slot.matches("media:[0-9]+:(video|audio)")))throw bad("请选择当前阶段的镜头或剧本");
            var old=db.queryForList("SELECT t.type,t.parameters::text FROM production_steps s JOIN generation_tasks t ON t.id=s.task_id WHERE s.run_id=? AND s.slot=? AND s.current",id,slot);if(old.isEmpty())throw bad("制作子任务不存在");
            JsonNode params=parse(old.get(0).get("parameters"));if(slot.endsWith(":video"))((ObjectNode)params).put("seed",Math.abs(UUID.randomUUID().getLeastSignificantBits()%4294967296L));enqueue(project,id,slot,old.get(0).get("type").toString(),params);update(id,stage,"RUNNING",null);
        } else throw conflict("当前阶段不支持此操作");
        return get(project,id);
    }
    static int[] generationDimensions(String ratio) { return switch(ratio){case "9:16"->new int[]{288,512};case "16:9"->new int[]{512,288};case "21:9"->new int[]{672,288};case "3:4"->new int[]{288,384};case "4:3"->new int[]{384,288};case "1:1"->new int[]{384,384};default->throw bad("无效的画面比例");}; }
    static int[] outputDimensions(String ratio,String resolution) { int side=switch(resolution){case "480P"->480;case "720P"->720;case "1080P"->1080;case "4K"->2160;default->throw bad("无效的输出规格");}; String[] parts=ratio.split(":");int w=Integer.parseInt(parts[0]),h=Integer.parseInt(parts[1]),shortRatio=Math.min(w,h);return new int[]{(int)(Math.round((double)side*w/shortRatio/2)*2),(int)(Math.round((double)side*h/shortRatio/2)*2)}; }
    private JsonNode asset(UUID run,String slot) {
        var a=db.queryForMap("SELECT m.object_key,m.sha256,t.result::text FROM production_steps s JOIN generation_tasks t ON t.id=s.task_id JOIN media_assets m ON m.task_id=t.id WHERE s.run_id=? AND s.slot=? AND s.current AND t.state='SUCCEEDED'",run,slot);
        return json.createObjectNode().put("key",a.get("object_key").toString()).put("sha256",a.get("sha256").toString()).put("durationMs",parse(a.get("result")).path("durationMs").asLong());
    }
}

