package com.pastors.script;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/v1/projects/{projectId}/script-generation")
public class ScriptGenerationController {
    private final JdbcTemplate db; private final ObjectMapper json; private final String model;
    public ScriptGenerationController(JdbcTemplate db,ObjectMapper json,@Value("${app.ollama.model:qwen3-4b}") String model){this.db=db;this.json=json;this.model=model;}
    private static ResponseStatusException bad(String s){return new ResponseStatusException(HttpStatus.BAD_REQUEST,s);}
    private static ResponseStatusException missing(){return new ResponseStatusException(HttpStatus.NOT_FOUND,"Resource not found in project");}
    private static ResponseStatusException conflict(String s){return new ResponseStatusException(HttpStatus.CONFLICT,s);}
    private String encode(JsonNode n){try{return json.writeValueAsString(n);}catch(Exception e){throw bad("Invalid JSON");}}
    private JsonNode parse(String s){try{return json.readTree(s);}catch(Exception e){throw new IllegalStateException(e);}}
    private UUID uuid(JsonNode n){try{return UUID.fromString(n.asText());}catch(Exception e){throw bad("Invalid UUID");}}
    private void fields(JsonNode n,String... names){if(n==null || !n.isObject() || n.size()!=names.length) throw bad("Invalid object fields"); for(String name:names) if(!n.has(name)) throw bad("Missing field: "+name);}
    // Python json.dumps(ensure_ascii=False, sort_keys=True, separators=(',', ':')) for this integer/string/array/object schema.
    public static String canonical(JsonNode n){
        if(n.isObject()){List<String> keys=new ArrayList<>();n.fieldNames().forEachRemaining(keys::add);Collections.sort(keys);List<String> parts=new ArrayList<>();for(String k:keys)parts.add(quote(k)+":"+canonical(n.get(k)));return "{"+String.join(",",parts)+"}";}
        if(n.isArray()){List<String> parts=new ArrayList<>();n.forEach(x->parts.add(canonical(x)));return "["+String.join(",",parts)+"]";}
        if(n.isTextual())return quote(n.asText()); if(n.isIntegralNumber())return n.asText(); throw bad("Unsupported snapshot value");
    }
    private static String quote(String s){StringBuilder b=new StringBuilder("\"");for(int i=0;i<s.length();i++){char c=s.charAt(i);switch(c){case '"'->b.append("\\\"");case '\\'->b.append("\\\\");case '\b'->b.append("\\b");case '\f'->b.append("\\f");case '\n'->b.append("\\n");case '\r'->b.append("\\r");case '\t'->b.append("\\t");default->{if(c<32)b.append(String.format("\\u%04x",(int)c));else b.append(c);}}}return b.append('"').toString();}
    public static String digest(JsonNode n){try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(canonical(n).getBytes(StandardCharsets.UTF_8)));}catch(java.security.NoSuchAlgorithmException e){throw new IllegalStateException(e);}}
    @PostMapping("/tasks") @Transactional(isolation=Isolation.REPEATABLE_READ)
    public ResponseEntity<?> create(@PathVariable UUID projectId,@RequestHeader(name="Idempotency-Key",required=false) String key,@RequestBody JsonNode body){
        fields(body,"novelId","chapters"); if(key==null || key.isBlank() || key.length()>200)throw bad("Idempotency-Key required"); UUID novel=uuid(body.get("novelId")); JsonNode selected=body.get("chapters"); if(!selected.isArray() || selected.isEmpty() || selected.size()>20)throw bad("1 to 20 chapters required");
        if(Boolean.FALSE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM novels WHERE id=? AND project_id=?)",Boolean.class,novel,projectId)))throw missing();
        ObjectNode snapshot=json.createObjectNode();snapshot.put("project_id",projectId.toString());snapshot.put("novel_id",novel.toString());ArrayNode chapters=snapshot.putArray("chapters"); Set<UUID> seen=new HashSet<>(); int total=0;
        for(JsonNode item:selected){fields(item,"chapterId","version");UUID id=uuid(item.get("chapterId"));JsonNode v=item.get("version");if(!v.isIntegralNumber()||!v.canConvertToInt()||v.asInt()<1||!seen.add(id))throw bad("Invalid chapter version or duplicate"); List<Map<String,Object>> rows=db.queryForList("SELECT title,content FROM novel_chapters WHERE novel_id=? AND chapter_id=? AND version=?",novel,id,v.asInt());if(rows.isEmpty())throw missing();String title=(String)rows.get(0).get("title"), content=(String)rows.get(0).get("content");total+=content.length();if(title.isBlank()||title.length()>500||content.isBlank()||content.length()>20000||total>30000)throw bad("Chapter input exceeds bounds");ObjectNode c=chapters.addObject();c.put("id",id.toString());c.put("version",v.asInt());c.put("title",title);c.put("content",content);}
        ArrayNode chars=snapshot.putArray("characters");db.query("SELECT id,name FROM characters WHERE novel_id=? ORDER BY id",rs->{ObjectNode c=chars.addObject();c.put("id",rs.getObject(1).toString());c.put("name",rs.getString(2));},novel); if(chars.size()>100)throw bad("Too many characters");
        String hash=digest(snapshot);snapshot.put("snapshot_sha256",hash);ObjectNode params=json.createObjectNode();params.set("snapshot",snapshot);params.put("model",model);params.set("selection",body);
        UUID id=UUID.randomUUID();int inserted=db.update("INSERT INTO generation_tasks(id,project_id,type,state,parameters,idempotency_key) VALUES (?,?,'SCRIPT_GENERATION','CREATED',CAST(? AS jsonb),?) ON CONFLICT(idempotency_key) DO NOTHING",id,projectId,encode(params),key);
        Map<String,Object> existing=db.queryForMap("SELECT id,project_id,type,parameters::text AS parameters FROM generation_tasks WHERE idempotency_key=?",key);JsonNode old=parse((String)existing.get("parameters"));if(!projectId.equals(existing.get("project_id"))||!"SCRIPT_GENERATION".equals(existing.get("type"))||!body.equals(old.path("selection")))throw conflict("Idempotency key already used");id=(UUID)existing.get("id");
        if(inserted==1){db.update("UPDATE generation_tasks SET state='QUEUED' WHERE id=?",id);db.update("INSERT INTO slice_task_events(task_id,from_state,to_state) VALUES (?,'CREATED','VALIDATING'),(?,'VALIDATING','QUEUED')",id,id);}
        return ResponseEntity.status(inserted==1?201:200).body(Map.of("taskId",id,"snapshotSha256",old.path("snapshot").path("snapshot_sha256").asText()));
    }
    @GetMapping("/tasks/{taskId}/attempts") public List<Map<String,Object>> attempts(@PathVariable UUID projectId,@PathVariable UUID taskId){
        if(Boolean.FALSE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM generation_tasks WHERE id=? AND project_id=? AND type='SCRIPT_GENERATION')",Boolean.class,taskId,projectId)))throw missing();
        return db.query("SELECT attempt,state,error,evidence::text,started_at,finished_at FROM task_attempts WHERE task_id=? ORDER BY attempt",(rs,i)->{Map<String,Object> m=new LinkedHashMap<>();m.put("attempt",rs.getInt(1));m.put("state",rs.getString(2));m.put("error",rs.getString(3));m.put("evidence",rs.getString(4)==null?null:parse(rs.getString(4)));m.put("startedAt",rs.getObject(5));m.put("finishedAt",rs.getObject(6));return m;},taskId);
    }
    @GetMapping("/reviews/{taskId}") public Map<String,Object> get(@PathVariable UUID projectId,@PathVariable UUID taskId){List<Map<String,Object>> rows=db.queryForList("SELECT task_id,project_id,novel_id,snapshot_sha256,status,result::text AS result,script_id,review_note,reviewed_at FROM script_generation_reviews WHERE project_id=? AND task_id=?",projectId,taskId);if(rows.isEmpty())throw missing();Map<String,Object> out=new LinkedHashMap<>(rows.get(0));out.put("result",parse((String)out.get("result")));return out;}
    @PostMapping("/reviews/{taskId}/decision") @Transactional
    public Map<String,Object> review(@PathVariable UUID projectId,@PathVariable UUID taskId,@RequestBody JsonNode body){fields(body,"decision","note");String decision=body.path("decision").asText(),note=body.path("note").asText();if(!List.of("APPROVE","REJECT").contains(decision)||!body.path("note").isTextual()||note.length()>2000)throw bad("Invalid decision or note");
        List<Map<String,Object>> rows=db.queryForList("SELECT novel_id,status,result::text AS result,script_id,review_note FROM script_generation_reviews WHERE project_id=? AND task_id=? FOR UPDATE",projectId,taskId);if(rows.isEmpty())throw missing();Map<String,Object> row=rows.get(0);String desired=decision.equals("APPROVE")?"APPROVED":"REJECTED";if(!row.get("status").equals("PENDING_REVIEW")){if(row.get("status").equals(desired)&&Objects.equals(note,row.get("review_note")))return get(projectId,taskId);throw conflict("Review already decided");}
        UUID novel=(UUID)row.get("novel_id");if(Boolean.FALSE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM novels WHERE id=? AND project_id=?)",Boolean.class,novel,projectId)))throw conflict("Novel no longer belongs to project");UUID script=null;
        if(decision.equals("APPROVE")){JsonNode result=parse((String)row.get("result")), snapshot=result.path("input_snapshot"), tree=result.path("validated_script");ScriptGenerationValidation.validate(result,snapshot);script=UUID.randomUUID();db.update("INSERT INTO scripts(id,project_id,novel_id,title,version) VALUES (?,?,?,?,1)",script,projectId,novel,tree.path("title").asText());int en=0;for(JsonNode ep:tree.path("episodes")){UUID eid=UUID.randomUUID();db.update("INSERT INTO episodes(id,script_id,episode_number,title) VALUES (?,?,?,?)",eid,script,++en,ep.path("title").asText());int sn=0;for(JsonNode sc:ep.path("scenes")){UUID sid=UUID.randomUUID();db.update("INSERT INTO scenes(id,episode_id,scene_number,title,content) VALUES (?,?,?,?,?)",sid,eid,++sn,sc.path("title").asText(),sc.path("content").asText());String chapter=sc.path("chapter_id").asText();int version=0;for(JsonNode c:snapshot.path("chapters"))if(chapter.equals(c.path("id").asText()))version=c.path("version").asInt();db.update("INSERT INTO script_generation_scene_sources(scene_id,task_id,chapter_id,chapter_version,source_quote) VALUES (?,?,?,?,?)",sid,taskId,UUID.fromString(chapter),version,sc.path("source_quote").asText());int dn=0;for(JsonNode d:sc.path("dialogues")){UUID character=UUID.fromString(d.path("character_id").asText());if(Boolean.FALSE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM characters WHERE id=? AND novel_id=?)",Boolean.class,character,novel)))throw conflict("Character no longer belongs to novel");db.update("INSERT INTO dialogues(id,scene_id,character_id,line,order_index) VALUES (?,?,?,?,?)",UUID.randomUUID(),sid,character,d.path("line").asText(),dn++);}int hn=0;for(JsonNode h:sc.path("shots"))db.update("INSERT INTO shots(id,scene_id,shot_number,shot_type,camera,action,duration_ms) VALUES (?,?,?,?,?,?,?)",UUID.randomUUID(),sid,++hn,h.path("shot_type").asText(),h.path("camera").asText(),h.path("action").asText(),h.path("duration_ms").asInt());}}}
        db.update("UPDATE script_generation_reviews SET status=?,script_id=?,review_note=?,reviewed_at=now() WHERE task_id=?",desired,script,note,taskId);return get(projectId,taskId);
    }
}
