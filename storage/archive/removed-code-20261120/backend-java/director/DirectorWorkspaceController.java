package com.pastors.director;
import com.pastors.production.ProductionService;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.*;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** Project-scoped director document. Generation, narrative and edit order remain separate. */
@RestController
@RequestMapping("/api/v1/projects/{projectId}/director-workspace")
public class DirectorWorkspaceController {
    private final JdbcTemplate db; private final ObjectMapper json; private final ProductionService production;
    public DirectorWorkspaceController(JdbcTemplate db,ObjectMapper json,ProductionService production){this.db=db;this.json=json;this.production=production;}
    private ResponseStatusException bad(String s){return new ResponseStatusException(HttpStatus.BAD_REQUEST,s);}
    private ResponseStatusException missing(String s){return new ResponseStatusException(HttpStatus.NOT_FOUND,s);}
    private ResponseStatusException conflict(){return new ResponseStatusException(HttpStatus.CONFLICT,"导演台已更新，请刷新后重试");}
    private UUID uuid(JsonNode n,String name){try {if(!n.isTextual())throw new IllegalArgumentException(); return UUID.fromString(n.asText());}catch(Exception e){throw bad(name+" 必须是 UUID");}}
    private boolean exists(String sql,Object...args){return Boolean.TRUE.equals(db.queryForObject(sql,Boolean.class,args));}
    private void project(UUID p,boolean lock){if(!exists("SELECT EXISTS(SELECT 1 FROM projects WHERE id=?)",p))throw missing("项目不存在");if(lock)db.queryForObject("SELECT id FROM projects WHERE id=? FOR UPDATE",UUID.class,p);}
    private ObjectNode initial(){ObjectNode d=json.createObjectNode();d.put("revision",0);d.putNull("scriptVersionId");d.putNull("productionRunId");d.put("aspectRatio","9:16");d.put("outputResolution","720P");for(String x:List.of("storylines","scenes","shots","assets","dependencies","editOrder"))d.putArray(x);return d;}
    private ObjectNode load(UUID p){var rows=db.queryForList("SELECT revision,document::text AS document FROM director_workspaces WHERE project_id=?",p);if(rows.isEmpty())return initial();try{ObjectNode d=(ObjectNode)json.readTree(rows.get(0).get("document").toString());d.put("revision",((Number)rows.get(0).get("revision")).intValue());detectSourceChanges(p,d);return d;}catch(Exception e){throw new IllegalStateException(e);}}
    @GetMapping @Transactional(readOnly=true) public ObjectNode get(@PathVariable UUID projectId){project(projectId,false);return load(projectId);}
    private void array(ObjectNode d,String n){if(!d.path(n).isArray()||d.path(n).size()>1000)throw bad(n+" 必须是数组（最多 1000 项）");}
    private void text(JsonNode n,String field,int max){if(!n.path(field).isTextual()||n.path(field).asText().length()>max)throw bad(field+" 无效");}
    private UUID optional(JsonNode d,String field){return !d.hasNonNull(field)?null:uuid(d.path(field),field);}
    private void validate(UUID p,ObjectNode d){
        if(!Set.of("9:16","16:9","21:9","3:4","4:3","1:1").contains(d.path("aspectRatio").asText())||!Set.of("480P","720P","1080P","4K").contains(d.path("outputResolution").asText()))throw bad("输出规格无效");
        UUID script=optional(d,"scriptVersionId"),run=optional(d,"productionRunId");
        if(script!=null&&!exists("SELECT EXISTS(SELECT 1 FROM rw_versions WHERE id=? AND project_id=? AND kind='SCRIPT')",script,p))throw missing("剧本版本不属于此项目");
        if(run!=null&&!exists("SELECT EXISTS(SELECT 1 FROM production_runs WHERE id=? AND project_id=?)",run,p))throw missing("制作任务不属于此项目");
        if(!d.has("storylines"))d.putArray("storylines");for(String s:List.of("storylines","scenes","shots","assets","dependencies","editOrder"))array(d,s); Set<UUID> storylines=new HashSet<>(); for(JsonNode line:d.path("storylines")){if(!storylines.add(uuid(line.path("id"),"storyline.id")))throw bad("剧情线 ID 重复");text(line,"title",1000);}
        Set<UUID> scenes=new HashSet<>(),shots=new HashSet<>(),frames=new HashSet<>();Map<UUID,UUID> sourceScenes=new HashMap<>();Map<UUID,JsonNode> assets=new HashMap<>();
        for(JsonNode a:d.path("assets")){UUID id=uuid(a.path("id"),"asset.id");if(assets.put(id,a)!=null)throw bad("资产 ID 重复");text(a,"name",1000);if(!Set.of("CHARACTER","SCENE","OTHER").contains(a.path("kind").asText()))throw bad("资产类型无效");UUID v=optional(a,"versionId");if(v!=null&&!exists("SELECT EXISTS(SELECT 1 FROM visual_assets WHERE id=? AND (?='OTHER' OR asset_type=lower(?)))",v,a.path("kind").asText(),a.path("kind").asText()))throw missing("资产版本不存在或类型不匹配");}
        for(JsonNode s:d.path("scenes")){UUID id=uuid(s.path("id"),"scene.id");if(!scenes.add(id))throw bad("场景 ID 重复");text(s,"title",1000);UUID line=optional(s,"storylineId");if(line!=null&&!storylines.contains(line))throw bad("剧情线不存在");UUID source=optional(s,"scriptSceneId");if(source!=null&&!exists("SELECT EXISTS(SELECT 1 FROM scenes c JOIN episodes e ON e.id=c.episode_id JOIN scripts s ON s.id=e.script_id WHERE c.id=? AND s.project_id=?)",source,p))throw missing("剧本场景不属于此项目");sourceScenes.put(id,source);}
        for(JsonNode s:d.path("shots")){UUID id=uuid(s.path("id"),"shot.id"),scene=uuid(s.path("sceneId"),"shot.sceneId");if(!shots.add(id)||!scenes.contains(scene))throw bad("镜头 ID 重复或场景不存在");text(s,"title",1000);text(s,"prompt",100000);UUID source=optional(s,"scriptShotId");if(source!=null&&(!exists("SELECT EXISTS(SELECT 1 FROM shots h JOIN scenes c ON c.id=h.scene_id JOIN episodes e ON e.id=c.episode_id JOIN scripts s ON s.id=e.script_id WHERE h.id=? AND s.project_id=?)",source,p)||(sourceScenes.get(scene)!=null&&!exists("SELECT EXISTS(SELECT 1 FROM shots WHERE id=? AND scene_id=?)",source,sourceScenes.get(scene)))))throw missing("剧本镜头不属于此项目或场景");
            if(!s.path("frames").isArray()||!s.path("assetRefs").isArray()||s.path("frames").size()>100||s.path("assetRefs").size()>100)throw bad("镜头帧或资产引用无效");Set<String> ends=new HashSet<>();
            for(JsonNode f:s.path("frames")){if(!frames.add(uuid(f.path("id"),"frame.id")))throw bad("关键帧 ID 重复");String kind=f.path("kind").asText();if(!Set.of("START","END","INTERMEDIATE").contains(kind)||!f.path("position").isNumber()||f.path("position").asDouble()<0||f.path("position").asDouble()>1||kind.equals("START")&&f.path("position").asDouble()!=0||kind.equals("END")&&f.path("position").asDouble()!=1||(!kind.equals("INTERMEDIATE")&&!ends.add(kind)))throw bad("关键帧位置无效");UUID media=optional(f,"assetId");if(media!=null&&!exists("SELECT EXISTS(SELECT 1 FROM slice_assets WHERE id=? AND project_id=? AND media_type='image/png')",media,p))throw missing("关键帧素材不属于此项目");}
            if(s.has("referenceImages")){ObjectNode check=json.createObjectNode().put("prompt","reference validation");check.set("referenceImages",s.path("referenceImages"));com.pastors.generation.H3TaskInputs.validate(db,p,check);}
            for(JsonNode ref:s.path("assetRefs")){UUID asset=uuid(ref.path("assetId"),"assetRef.assetId"),version=uuid(ref.path("versionId"),"assetRef.versionId");JsonNode a=assets.get(asset);if(a==null||!exists("SELECT EXISTS(SELECT 1 FROM visual_assets WHERE id=?)",version))throw missing("镜头资产或版本不存在");UUID current=optional(a,"versionId");if(current==null||!exists("SELECT EXISTS(SELECT 1 FROM visual_assets v JOIN visual_assets c ON v.asset_type=c.asset_type AND v.name=c.name WHERE v.id=? AND c.id=?)",version,current))throw bad("资产版本不匹配");}
        }
        Set<String> edges=new HashSet<>();Map<UUID,List<UUID>> graph=new HashMap<>();for(JsonNode edge:d.path("dependencies")){UUID from=uuid(edge.path("fromShotId"),"fromShotId"),to=uuid(edge.path("toShotId"),"toShotId");String kind=edge.path("kind").asText();if(!shots.contains(from)||!shots.contains(to)||from.equals(to)||!Set.of("NARRATIVE","GENERATION","STORY","DEPENDS","REFERENCE","CONTINUATION").contains(kind)||!edges.add(from+":"+to+":"+kind))throw bad("镜头依赖无效");if(Set.of("GENERATION","DEPENDS","CONTINUATION").contains(kind))graph.computeIfAbsent(from,k->new ArrayList<>()).add(to);}
        for(UUID id:shots)cycle(id,graph,new HashSet<>(),new HashSet<>());
        Set<UUID> order=new HashSet<>();for(JsonNode x:d.path("editOrder")){UUID id=uuid(x,"editOrder");if(!shots.contains(id)||!order.add(id))throw bad("剪辑顺序无效");}if(!order.equals(shots))throw bad("剪辑顺序必须包含每个镜头一次");
    }
    private void cycle(UUID id,Map<UUID,List<UUID>> graph,Set<UUID> path,Set<UUID> done){if(path.contains(id))throw bad("生成依赖不能成环");if(!done.add(id))return;path.add(id);for(UUID next:graph.getOrDefault(id,List.of()))cycle(next,graph,path,done);path.remove(id);}
    private Map<String,JsonNode> index(JsonNode a){Map<String,JsonNode> m=new HashMap<>();for(JsonNode n:a)m.put(n.path("id").asText(),n);return m;}
    private JsonNode content(JsonNode n){ObjectNode c=((ObjectNode)n).deepCopy();c.remove("status");return c;}
    private void mark(ObjectNode d,ObjectNode old){Map<String,JsonNode> prior=index(old.path("shots")),oldAssets=index(old.path("assets")),newAssets=index(d.path("assets"));Set<String> changed=new HashSet<>();boolean sourceChanged=!Objects.equals(d.path("scriptVersionId"),old.path("scriptVersionId"));
        for(JsonNode node:d.path("shots")){ObjectNode shot=(ObjectNode)node;String id=shot.path("id").asText();JsonNode before=prior.get(id);boolean stale=sourceChanged||before!=null&&!content(before).equals(content(shot));for(JsonNode ref:shot.path("assetRefs")){String asset=ref.path("assetId").asText();if(!Objects.equals(oldAssets.get(asset),newAssets.get(asset)))stale=true;JsonNode a=newAssets.get(asset);if(a!=null&&a.hasNonNull("versionId")&&!a.path("versionId").equals(ref.path("versionId")))stale=true;}if(stale)changed.add(id);shot.put("status",before==null?"DRAFT":stale?"STALE":before.path("status").asText("DRAFT"));}
        Map<String,JsonNode> oldScenes=index(old.path("scenes")),newScenes=index(d.path("scenes"));for(JsonNode shot:d.path("shots"))if(!Objects.equals(oldScenes.get(shot.path("sceneId").asText()),newScenes.get(shot.path("sceneId").asText())))changed.add(shot.path("id").asText()); Set<String> oldEdges=new HashSet<>(),newEdges=new HashSet<>();for(JsonNode e:old.path("dependencies"))if(Set.of("GENERATION","DEPENDS","CONTINUATION").contains(e.path("kind").asText()))oldEdges.add(e.toString());for(JsonNode e:d.path("dependencies"))if(Set.of("GENERATION","DEPENDS","CONTINUATION").contains(e.path("kind").asText())){newEdges.add(e.toString());if(!oldEdges.contains(e.toString()))changed.add(e.path("toShotId").asText());}for(JsonNode e:old.path("dependencies"))if(Set.of("GENERATION","DEPENDS","CONTINUATION").contains(e.path("kind").asText())&&!newEdges.contains(e.toString()))changed.add(e.path("toShotId").asText()); for(JsonNode shot:d.path("shots"))if(shot.path("status").asText().equals("STALE"))changed.add(shot.path("id").asText());boolean repeat;do{repeat=false;for(JsonNode e:d.path("dependencies"))if(Set.of("GENERATION","DEPENDS","CONTINUATION").contains(e.path("kind").asText())&&changed.contains(e.path("fromShotId").asText()))repeat|=changed.add(e.path("toShotId").asText());}while(repeat);for(JsonNode shot:d.path("shots"))if(changed.contains(shot.path("id").asText())&&prior.containsKey(shot.path("id").asText()))((ObjectNode)shot).put("status","STALE");
    }
    /** Structured script authoring uses mutable rows; remember source revisions so later edits become visible. */
    private ObjectNode sourceRevisions(UUID p,ObjectNode d){ObjectNode stamps=json.createObjectNode();
        for(JsonNode s:d.path("scenes")){UUID id=optional(s,"scriptSceneId");if(id!=null){var rows=db.queryForList("SELECT c.version FROM scenes c JOIN episodes e ON e.id=c.episode_id JOIN scripts s ON s.id=e.script_id WHERE c.id=? AND s.project_id=?",id,p);if(!rows.isEmpty())stamps.put("scene:"+id,((Number)rows.get(0).get("version")).intValue());}}
        for(JsonNode s:d.path("shots")){UUID id=optional(s,"scriptShotId");if(id!=null){var rows=db.queryForList("SELECT h.revision FROM shots h JOIN scenes c ON c.id=h.scene_id JOIN episodes e ON e.id=c.episode_id JOIN scripts s ON s.id=e.script_id WHERE h.id=? AND s.project_id=?",id,p);if(!rows.isEmpty())stamps.put("shot:"+id,((Number)rows.get(0).get("revision")).intValue());}}return stamps;}
    private void detectSourceChanges(UUID p,ObjectNode d){if(!d.path("_sourceRevisions").isObject())return;JsonNode old=d.path("_sourceRevisions"),now=sourceRevisions(p,d);Set<String> changed=new HashSet<>();Set<String> sceneIds=new HashSet<>();
        for(JsonNode scene:d.path("scenes"))if(scene.hasNonNull("scriptSceneId")){String key="scene:"+scene.path("scriptSceneId").asText();if(!old.path(key).equals(now.path(key)))sceneIds.add(scene.path("id").asText());}
        for(JsonNode shot:d.path("shots")){boolean stale=sceneIds.contains(shot.path("sceneId").asText());if(shot.hasNonNull("scriptShotId")){String key="shot:"+shot.path("scriptShotId").asText();stale|=!old.path(key).equals(now.path(key));}if(stale)changed.add(shot.path("id").asText());}
        boolean repeat;do{repeat=false;for(JsonNode e:d.path("dependencies"))if(Set.of("GENERATION","DEPENDS","CONTINUATION").contains(e.path("kind").asText())&&changed.contains(e.path("fromShotId").asText()))repeat|=changed.add(e.path("toShotId").asText());}while(repeat);for(JsonNode shot:d.path("shots"))if(changed.contains(shot.path("id").asText()))((ObjectNode)shot).put("status","STALE");}
    private ObjectNode save(UUID p,ObjectNode d,int revision){d.set("_sourceRevisions",sourceRevisions(p,d));d.put("revision",revision+1);db.update("INSERT INTO director_workspaces(project_id,revision,document) VALUES (?,?,CAST(? AS jsonb)) ON CONFLICT(project_id) DO UPDATE SET revision=EXCLUDED.revision,document=EXCLUDED.document,updated_at=now()",p,revision+1,d.toString());return d;}
    private void revision(JsonNode body,ObjectNode old){if(!body.path("revision").isIntegralNumber()||!body.path("revision").canConvertToInt()||body.path("revision").asInt()!=old.path("revision").asInt())throw conflict();}
    @PutMapping @Transactional public ObjectNode put(@PathVariable UUID projectId,@RequestBody ObjectNode body){project(projectId,true);ObjectNode old=load(projectId);revision(body,old);validate(projectId,body);mark(body,old);return save(projectId,body,old.path("revision").asInt());}
    @PostMapping("/sync-production") @Transactional public Map<String,Object> sync(@PathVariable UUID projectId,@RequestBody ObjectNode body){
        project(projectId,true);ObjectNode doc=load(projectId);revision(body,doc);UUID run=optional(doc,"productionRunId");if(run==null)throw bad("请先关联制作任务");
        if(!body.path("productionRevision").isIntegralNumber())throw bad("缺少制作任务修订号");
        Map<String,Object> current=production.get(projectId,run);JsonNode oldPlan=(JsonNode)current.get("plan");
        if(!"SCRIPT".equals(current.get("stage"))||!"REVIEW".equals(current.get("state")))throw new ResponseStatusException(HttpStatus.CONFLICT,"制作任务须处于剧本审核阶段");
        Map<String,JsonNode> byId=index(doc.path("shots"));ObjectNode plan=json.createObjectNode();plan.put("title",oldPlan.path("title").asText("导演台剧本"));plan.put("summary",oldPlan.path("summary").asText("导演台分镜"));ArrayNode shots=plan.putArray("shots");int i=0;
        for(JsonNode id:doc.path("editOrder")){JsonNode shot=byId.get(id.asText());ObjectNode entry=shots.addObject();entry.put("title",shot.path("title").asText());entry.put("prompt",shot.path("prompt").asText());String narration=shot.path("narration").asText("");if(narration.isBlank()&&oldPlan.path("shots").has(i))narration=oldPlan.path("shots").get(i).path("narration").asText();entry.put("narration",narration);if(shot.has("referenceImages"))entry.set("referenceImages",shot.path("referenceImages"));
            for(JsonNode frame:shot.path("frames"))if(frame.hasNonNull("assetId")){
                String kind=frame.path("kind").asText();
                if(kind.equals("INTERMEDIATE"))throw bad("H3 首尾帧生成请先将中间帧拆为相邻镜头的尾帧和首帧，避免忽略约束");
                entry.set(kind.equals("START")?"firstFrameAssetId":"lastFrameAssetId",frame.path("assetId"));
            }
            for(JsonNode edge:doc.path("dependencies"))if(edge.path("kind").asText().equals("CONTINUATION")&&edge.path("toShotId").asText().equals(id.asText())){
                JsonNode previous=byId.get(edge.path("fromShotId").asText());JsonNode anchor=null;
                for(JsonNode frame:previous.path("frames"))if(frame.path("kind").asText().equals("END")&&frame.hasNonNull("assetId"))anchor=frame.path("assetId");
                if(anchor==null)throw bad("连续镜头需要先给前一镜头绑定尾帧图片");
                if(entry.has("firstFrameAssetId")&&!entry.path("firstFrameAssetId").equals(anchor))throw bad("连续镜头首帧必须使用前一镜头的尾帧图片");
                entry.set("firstFrameAssetId",anchor);
            }
            i++;}
        ObjectNode action=json.createObjectNode().put("revision",body.path("productionRevision").asInt()).put("action","save");action.set("plan",plan);Map<String,Object> result=production.action(projectId,run,action);
        db.update("UPDATE production_runs SET settings=jsonb_set(jsonb_set(settings,'{aspectRatio}',to_jsonb(CAST(? AS text))),'{outputResolution}',to_jsonb(CAST(? AS text))) WHERE id=? AND project_id=?",doc.path("aspectRatio").asText(),doc.path("outputResolution").asText(),run,projectId);return production.get(projectId,run);
    }
    @PostMapping("/approve") @Transactional public ObjectNode approve(@PathVariable UUID projectId,@RequestBody ObjectNode body){project(projectId,true);ObjectNode d=load(projectId);revision(body,d);if(!body.path("shotIds").isArray()||body.path("shotIds").isEmpty())throw bad("请选择镜头");Set<String> ids=new HashSet<>();for(JsonNode x:body.path("shotIds"))if(!ids.add(uuid(x,"shotId").toString()))throw bad("镜头重复");for(JsonNode shot:d.path("shots"))if(ids.remove(shot.path("id").asText()))((ObjectNode)shot).put("status","APPROVED");if(!ids.isEmpty())throw missing("镜头不存在");return save(projectId,d,d.path("revision").asInt());}
}




