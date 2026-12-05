package com.pastors.novel;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.server.ResponseStatusException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;

/** Resumable, complete-source reading. The purpose is core analysis, not exhaustive event adaptation. */
final class CreationBookAnalysis {
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final ReferenceWorkbenchService tasks;
    private static final int WINDOW=64;
    private static final Set<String> ACTIVE=Set.of("CREATED","VALIDATING","QUEUED","RUNNING","UPLOADING");
    CreationBookAnalysis(JdbcTemplate db,ObjectMapper json,ReferenceWorkbenchService tasks){this.db=db;this.json=json;this.tasks=tasks;}
    private static ResponseStatusException conflict(String value){return new ResponseStatusException(HttpStatus.CONFLICT,value);}
    private JsonNode parse(String value){try{return json.readTree(value);}catch(Exception ex){throw new IllegalStateException(ex);}}
    private static String hash(String text){try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(text.getBytes(StandardCharsets.UTF_8)));}catch(Exception ex){throw new IllegalStateException(ex);}}
    private Map<String,Object> reference(UUID p,UUID ref){return db.queryForMap("SELECT id,code_points,text_sha256 FROM rw_references WHERE project_id=? AND id=?",p,ref);}
    boolean hasRun(UUID p,UUID ref){return Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM rw_analysis_runs WHERE project_id=? AND reference_id=?)",Boolean.class,p,ref));}
    private boolean active(UUID ref){return Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM rw_analysis_runs WHERE reference_id=? AND active)",Boolean.class,ref));}
    private void ensureBlocks(UUID p,UUID ref){
        reference(p,ref);if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM rw_creation_blocks WHERE reference_id=?)",Boolean.class,ref)))return;
        db.queryForObject("SELECT id FROM rw_references WHERE id=? FOR UPDATE",UUID.class,ref);
        if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM rw_creation_blocks WHERE reference_id=?)",Boolean.class,ref)))return;
        tasks.chapters(p,ref,0,1,"");
        List<Map<String,Object>> chapters=db.queryForList("SELECT chapter_index,start_offset,end_offset FROM rw_chapters WHERE reference_id=? ORDER BY chapter_index",ref);
        String text=db.queryForObject("SELECT decoded FROM rw_references WHERE id=?",String.class,ref);
        int cp=0,charAt=0,index=0;
        for(Map<String,Object> chapter:chapters){
            int start=(int)chapter.get("start_offset"),end=(int)chapter.get("end_offset");
            if(start!=cp)throw conflict("Chapter inventory does not cover the complete source");
            while(cp<end){
                int stop=Math.min(end,cp+6000),charEnd=text.offsetByCodePoints(charAt,stop-cp);
                if(stop<end){int min=text.offsetByCodePoints(charAt,3000);for(int k=charEnd-1;k>=min;k--)if(text.charAt(k)=='\n'){charEnd=k+1;stop=cp+text.codePointCount(charAt,charEnd);break;}}
                String part=text.substring(charAt,charEnd);
                db.update("INSERT INTO rw_creation_blocks(id,reference_id,block_index,chapter_index,start_offset,end_offset,sha256,content) VALUES (?,?,?,?,?,?,?,?)",
                    UUID.randomUUID(),ref,index++,chapter.get("chapter_index"),cp,stop,hash(part),part);
                cp=stop;charAt=charEnd;
            }
        }
        if(cp!=text.codePointCount(0,text.length()))throw conflict("Reading blocks omit the source tail");
    }
    private List<Map<String,Object>> rows(UUID p,UUID ref){
        return db.queryForList("SELECT b.id,b.block_index,b.chapter_index,b.start_offset,b.end_offset,b.sha256,r.task_id,latest.id AS latest_task,latest.state AS latest_state,(run.active AND latest.state IN ('FAILED','CANCELLED') AND latest.updated_at<run.updated_at) AS retry_requested FROM rw_creation_blocks b LEFT JOIN rw_creation_readings r ON r.block_id=b.id AND r.quality->>'version'='2' AND ((r.quality->'reviewProof'->>'status'='PASSED' AND r.quality->'reviewProof'->>'distinctDigests'='true' AND r.quality->'readingCoverage'->>'scope'='read-all-input-not-exhaustive-facts') OR r.quality->>'policy'='WHITESPACE') LEFT JOIN (SELECT DISTINCT ON (t.parameters->'snapshot'->'segment'->>'id') t.id,t.state,t.updated_at,t.parameters->'snapshot'->'segment'->>'id' AS block_id FROM generation_tasks t WHERE t.project_id=? AND t.type='REFERENCE_SUMMARY' AND t.parameters->'snapshot'->>'referenceId'=? AND t.parameters->'snapshot'->>'analysisGeneration'='creation-core-v1' ORDER BY t.parameters->'snapshot'->'segment'->>'id',t.created_at DESC,t.id DESC) latest ON latest.block_id=b.id::text LEFT JOIN rw_analysis_runs run ON run.reference_id=b.reference_id WHERE b.reference_id=? ORDER BY b.block_index",p,ref.toString(),ref);
    }
    private ObjectNode base(UUID p,UUID ref,String type){
        ObjectNode snapshot=tasks.base(p,ref,type);
        snapshot.put("mode","CREATION");snapshot.put("configVersionId",db.queryForObject("SELECT id FROM rw_modes WHERE project_id=? AND mode='CREATION' ORDER BY created_at DESC LIMIT 1",UUID.class,p).toString());
        snapshot.put("analysisPurpose","CREATION_CORE");snapshot.put("analysisGeneration","creation-core-v1");return snapshot;
    }
    Map<String,Object> start(UUID p,UUID ref){
        ensureBlocks(p,ref);db.update("INSERT INTO rw_analysis_runs(reference_id,project_id,active) VALUES (?,?,true) ON CONFLICT(reference_id) DO UPDATE SET active=true,updated_at=now()",ref,p);
        fill(p,ref,true);retryReductions(p,ref);return status(p,ref,true);
    }
    private void retryReductions(UUID p,UUID ref){
        List<Map<String,Object>> readings=rows(p,ref);if(readings.stream().anyMatch(row->row.get("task_id")==null))return;
        String scope=scope(manifest(readings));List<Map<String,Object>> failures=db.queryForList("SELECT id,parameters FROM (SELECT DISTINCT ON (parameters->'snapshot'->>'level',parameters->'snapshot'->>'groupIndex') id,state,parameters::text AS parameters FROM generation_tasks WHERE project_id=? AND type='REFERENCE_REDUCE' AND parameters->'snapshot'->>'referenceId'=? AND parameters->'snapshot'->>'scope'=? ORDER BY parameters->'snapshot'->>'level',parameters->'snapshot'->>'groupIndex',created_at DESC,id DESC) t WHERE state IN ('FAILED','CANCELLED')",p,ref.toString(),scope);
        for(Map<String,Object> failure:failures)tasks.enqueue(p,"REFERENCE_REDUCE",(ObjectNode)parse((String)failure.get("parameters")).path("snapshot"),"creation-reduce-retry:"+failure.get("id")+":"+UUID.randomUUID(),null);
    }
    Map<String,Object> pause(UUID p,UUID ref){reference(p,ref);db.update("UPDATE rw_analysis_runs SET active=false,updated_at=now() WHERE reference_id=? AND project_id=?",ref,p);return status(p,ref,false);}
    private void fill(UUID p,UUID ref,boolean retryFailures){
        if(!active(ref))return;
        List<Map<String,Object>> rows=rows(p,ref);int inFlight=0;
        for(Map<String,Object> row:rows)if(row.get("task_id")==null&&ACTIVE.contains(Objects.toString(row.get("latest_state"),"")))inFlight++;
        ObjectNode template=null;
        for(Map<String,Object> row:rows){
            if(inFlight>=WINDOW)break;
            String state=Objects.toString(row.get("latest_state"),"");
            if(row.get("task_id")!=null||ACTIVE.contains(state)||(!retryFailures&&!Boolean.TRUE.equals(row.get("retry_requested"))&&Set.of("FAILED","CANCELLED").contains(state)))continue;
            if(template==null)template=base(p,ref,"REFERENCE_SUMMARY");
            ObjectNode snapshot=template.deepCopy(),segment=snapshot.putObject("segment");
            segment.put("id",row.get("id").toString());segment.put("index",(int)row.get("block_index"));segment.put("chapterIndex",(int)row.get("chapter_index"));
            segment.put("start",(int)row.get("start_offset"));segment.put("end",(int)row.get("end_offset"));segment.put("sha256",(String)row.get("sha256"));
            segment.put("text",db.queryForObject("SELECT content FROM rw_creation_blocks WHERE id=?",String.class,row.get("id")));
            ObjectNode context=segment.putObject("context");context.put("sourceId",ref.toString()).put("start",segment.path("start").asInt()).put("end",segment.path("end").asInt()).put("text",segment.path("text").asText());
            String key="creation-reading-v1:"+row.get("id");if(row.get("latest_task")!=null)key+=":"+UUID.randomUUID();
            tasks.enqueue(p,"REFERENCE_SUMMARY",snapshot,key,null);inFlight++;
        }
    }
    void completed(UUID p,UUID ref){if(!active(ref))return;db.queryForObject("SELECT id FROM projects WHERE id=? FOR UPDATE",UUID.class,p);fill(p,ref,false);status(p,ref,true);}
    void saveReading(UUID p,UUID task,JsonNode snapshot,JsonNode result){
        UUID block=UUID.fromString(snapshot.path("segment").path("id").asText());
        Map<String,Object> stored=db.queryForMap("SELECT b.sha256,b.start_offset,b.end_offset,b.content FROM rw_creation_blocks b JOIN rw_references r ON r.id=b.reference_id WHERE b.id=? AND b.reference_id=? AND r.project_id=?",block,UUID.fromString(snapshot.path("referenceId").asText()),p);
        JsonNode segment=snapshot.path("segment");
        if(!stored.get("sha256").equals(segment.path("sha256").asText())||!stored.get("content").equals(segment.path("text").asText())
            ||(int)stored.get("start_offset")!=segment.path("start").asInt()||(int)stored.get("end_offset")!=segment.path("end").asInt())throw conflict("Reading snapshot differs from complete stored source block");
        db.update("INSERT INTO rw_creation_reading_history(task_id,block_id,summary,quality,created_at) SELECT task_id,block_id,summary,quality,created_at FROM rw_creation_readings WHERE block_id=? ON CONFLICT(task_id) DO NOTHING",block);
        db.update("INSERT INTO rw_creation_readings(block_id,task_id,summary,quality) VALUES (?,?,?,CAST(? AS jsonb)) ON CONFLICT(block_id) DO UPDATE SET task_id=EXCLUDED.task_id,summary=EXCLUDED.summary,quality=EXCLUDED.quality,created_at=now()",block,task,result.path("content").asText(),result.path("metadata").path("quality").toString());
    }
    private ArrayNode manifest(List<Map<String,Object>> rows){
        ArrayNode out=json.createArrayNode();for(Map<String,Object> row:rows){ObjectNode item=out.addObject();item.put("segmentId",row.get("id").toString()).put("index",(int)row.get("block_index")).put("chapterIndex",(int)row.get("chapter_index")).put("start",(int)row.get("start_offset")).put("end",(int)row.get("end_offset")).put("sha256",(String)row.get("sha256"));if(row.get("task_id")!=null)item.put("summaryTaskId",row.get("task_id").toString());}return out;
    }
    private String scope(ArrayNode manifest){return "C1:ALL:"+ReferenceAdaptationTrace.digest(manifest);}
    Map<String,Object> status(UUID p,UUID ref,boolean advance){
        ensureBlocks(p,ref);List<Map<String,Object>> rows=rows(p,ref);int done=0,failed=0,running=0,queued=0,cancelled=0,unsubmitted=0;
        Map<Integer,List<Map<String,Object>>> chapters=new LinkedHashMap<>();
        for(Map<String,Object> row:rows){
            chapters.computeIfAbsent((int)row.get("chapter_index"),unused->new ArrayList<>()).add(row);
            if(row.get("task_id")!=null){done++;continue;}
            if(Boolean.TRUE.equals(row.get("retry_requested"))){unsubmitted++;continue;}
            switch(Objects.toString(row.get("latest_state"),"")){case "FAILED"->failed++;case "CANCELLED"->cancelled++;case "RUNNING","UPLOADING"->running++;case "CREATED","VALIDATING","QUEUED"->queued++;default->unsubmitted++;}
        }
        int chapterDone=0,chapterFailed=0;for(var group:chapters.values()){if(group.stream().allMatch(row->row.get("task_id")!=null))chapterDone++;else if(group.stream().anyMatch(row->row.get("task_id")==null&&!Boolean.TRUE.equals(row.get("retry_requested"))&&"FAILED".equals(row.get("latest_state"))))chapterFailed++;}
        ArrayNode manifest=manifest(rows);String scope=scope(manifest);
        Map<String,Object> analysisVersion=done==rows.size()?freeze(p,ref,scope,manifest):null;
        if(analysisVersion==null&&done==rows.size()&&advance&&active(ref))schedule(p,ref,scope,rows);
        int levels=rows.size(),reductionTotal=0;do{levels=(levels+7)/8;reductionTotal+=levels;}while(levels>1);
        Integer reductionDone=db.queryForObject("SELECT count(*) FROM rw_reductions WHERE reference_id=? AND scope=?",Integer.class,ref,scope);
        Integer reductionFailed=db.queryForObject("SELECT count(*) FROM (SELECT DISTINCT ON (parameters->'snapshot'->>'level',parameters->'snapshot'->>'groupIndex') state FROM generation_tasks WHERE project_id=? AND type='REFERENCE_REDUCE' AND parameters->'snapshot'->>'referenceId'=? AND parameters->'snapshot'->>'scope'=? ORDER BY parameters->'snapshot'->>'level',parameters->'snapshot'->>'groupIndex',created_at DESC,id DESC) t WHERE state='FAILED'",Integer.class,p,ref.toString(),scope);
        Integer reductionCancelled=db.queryForObject("SELECT count(*) FROM (SELECT DISTINCT ON (parameters->'snapshot'->>'level',parameters->'snapshot'->>'groupIndex') state FROM generation_tasks WHERE project_id=? AND type='REFERENCE_REDUCE' AND parameters->'snapshot'->>'referenceId'=? AND parameters->'snapshot'->>'scope'=? ORDER BY parameters->'snapshot'->>'level',parameters->'snapshot'->>'groupIndex',created_at DESC,id DESC) t WHERE state='CANCELLED'",Integer.class,p,ref.toString(),scope);
        Map<String,Object> out=new LinkedHashMap<>();out.put("total",rows.size());out.put("succeeded",done);out.put("failed",failed);out.put("pending",rows.size()-done-failed);out.put("running",running);out.put("queued",queued);out.put("cancelled",cancelled);out.put("unsubmitted",unsubmitted);out.put("rootReady",analysisVersion!=null);out.put("scope",scope);out.put("active",active(ref));out.put("analysisPurpose","CREATION_CORE");out.put("coverageMeaning","read-all-input-not-exhaustive-facts");out.put("requestedStart",0);out.put("requestedEnd",reference(p,ref).get("code_points"));out.put("coveredStart",0);out.put("coveredEnd",reference(p,ref).get("code_points"));
        out.put("chapters",Map.of("total",chapters.size(),"succeeded",chapterDone,"failed",chapterFailed,"pending",chapters.size()-chapterDone-chapterFailed));
        out.put("reduction",Map.of("total",reductionTotal,"succeeded",reductionDone,"failed",reductionFailed,"cancelled",reductionCancelled,"pending",Math.max(0,reductionTotal-reductionDone-reductionFailed)));
        out.put("analysisVersionId",analysisVersion==null?null:analysisVersion.get("id"));return out;
    }
    private void schedule(UUID p,UUID ref,String scope,List<Map<String,Object>> rows){
        if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM generation_tasks WHERE project_id=? AND type='REFERENCE_REDUCE' AND parameters->'snapshot'->>'referenceId'=? AND parameters->'snapshot'->>'scope'=? AND state IN ('CREATED','VALIDATING','QUEUED','RUNNING','UPLOADING'))",Boolean.class,p,ref.toString(),scope)))return;
        Map<Object,Map<String,Object>> data=new HashMap<>();for(var item:db.queryForList("SELECT r.block_id,r.summary,r.quality::text AS quality FROM rw_creation_readings r JOIN rw_creation_blocks b ON b.id=r.block_id WHERE b.reference_id=?",ref))data.put(item.get("block_id"),item);
        List<ObjectNode> children=new ArrayList<>();
        for(var row:rows){var reading=data.get(row.get("id"));ObjectNode child=json.createObjectNode();child.put("id",row.get("task_id").toString());child.put("content",(String)reading.get("summary"));child.putArray("coverage").add(row.get("id").toString());JsonNode quality=parse((String)reading.get("quality"));child.set("evidence",quality.path("evidence"));child.put("evidenceOmitted",quality.path("evidenceOmitted").asLong());children.add(child);}
        int level=1;ObjectNode template=null;
        while(!children.isEmpty()){
            int groups=(children.size()+7)/8;List<ObjectNode> next=new ArrayList<>();
            for(int index=0;index<groups;index++){
                List<ObjectNode> group=children.subList(index*8,Math.min(children.size(),(index+1)*8));ArrayNode coverage=json.createArrayNode();for(JsonNode child:group)child.path("coverage").forEach(coverage::add);
                List<Map<String,Object>> existing=db.queryForList("SELECT task_id,content,coverage::text AS coverage,quality::text AS quality FROM rw_reductions WHERE reference_id=? AND scope=? AND level=? AND group_index=?",ref,scope,level,index);
                if(existing.isEmpty()){
                    List<String> states=db.query("SELECT state FROM generation_tasks WHERE project_id=? AND type='REFERENCE_REDUCE' AND parameters->'snapshot'->>'referenceId'=? AND parameters->'snapshot'->>'scope'=? AND parameters->'snapshot'->>'level'=? AND parameters->'snapshot'->>'groupIndex'=? ORDER BY created_at DESC,id DESC LIMIT 1",(rs,i)->rs.getString(1),p,ref.toString(),scope,""+level,""+index);
                    if(!states.isEmpty())continue;
                    if(template==null)template=base(p,ref,"REFERENCE_REDUCE");ObjectNode snapshot=template.deepCopy();snapshot.put("scope",scope).put("level",level).put("groupIndex",index).put("coverageHash",coverageHash(coverage));
                    ArrayNode selected=snapshot.putArray("children");List<ArrayNode> evidence=new ArrayList<>();long available=0,inherited=0;
                    for(ObjectNode child:group){ObjectNode copy=child.deepCopy();evidence.add((ArrayNode)copy.path("evidence"));available+=copy.path("evidence").size();inherited+=copy.path("evidenceOmitted").asLong();copy.putArray("evidence");selected.add(copy);}
                    int chosen=0;for(int round=0;chosen<24;round++){boolean any=false;for(int c=0;c<selected.size()&&chosen<24;c++)if(round<evidence.get(c).size()){((ArrayNode)selected.get(c).path("evidence")).add(evidence.get(c).get(round));chosen++;any=true;}if(!any)break;}
                    snapshot.putObject("evidenceSelection").put("available",available).put("selected",chosen).put("omitted",available-chosen).put("inheritedOmitted",inherited);
                    tasks.enqueue(p,"REFERENCE_REDUCE",snapshot,"creation-reduce-v1:"+ref+":"+scope+":"+level+":"+index,null);
                }else{var row=existing.get(0);ObjectNode child=json.createObjectNode();child.put("id",row.get("task_id").toString()).put("content",(String)row.get("content"));child.set("coverage",parse((String)row.get("coverage")));JsonNode quality=parse((String)row.get("quality"));child.set("evidence",quality.path("evidence"));child.put("evidenceOmitted",quality.path("evidenceOmitted").asLong());next.add(child);}
            }
            if(next.size()!=groups||groups==1)return;children=next;level++;
        }
    }
    static String coverageHash(JsonNode coverage){List<String> ids=new ArrayList<>();coverage.forEach(id->ids.add(id.asText()));return hash(String.join(",",ids));}
    private Map<String,Object> freeze(UUID p,UUID ref,String scope,ArrayNode manifest){
        if(manifest.isEmpty())return null;
        List<Map<String,Object>> roots=db.queryForList("SELECT r.task_id,r.coverage::text AS coverage,r.quality::text AS quality FROM rw_reductions r JOIN generation_tasks t ON t.id=r.task_id WHERE r.reference_id=? AND r.scope=? AND jsonb_array_length(r.coverage)=? AND t.parameters->'snapshot'->>'analysisPurpose'='CREATION_CORE' ORDER BY r.level DESC LIMIT 1",ref,scope,manifest.size());
        if(roots.isEmpty())return null;ArrayNode expected=json.createArrayNode();int cursor=0;
        for(JsonNode item:manifest){if(!item.hasNonNull("summaryTaskId")||item.path("start").asInt()!=cursor)throw conflict("Incomplete book manifest");cursor=item.path("end").asInt();expected.add(item.path("segmentId"));}
        Map<String,Object> source=reference(p,ref);if(cursor!=(int)source.get("code_points"))throw conflict("Book manifest omits source tail");
        var root=roots.get(0);if(!expected.equals(parse((String)root.get("coverage"))))throw conflict("Root coverage differs from full ordered reading manifest");
        JsonNode quality=parse((String)root.get("quality"));if(!"PASSED".equals(quality.path("reviewProof").path("status").asText())||!quality.path("reviewProof").path("distinctDigests").asBoolean())throw conflict("Root lacks independent review");
        String manifestHash=ReferenceAdaptationTrace.digest(manifest);UUID id=UUID.randomUUID();
        db.update("INSERT INTO rw_analysis_versions(id,project_id,reference_id,text_sha256,manifest_sha256,manifest,root_task_id,coverage_hash,total_segments) VALUES (?,?,?,?,?,CAST(? AS jsonb),?,?,?) ON CONFLICT(reference_id,manifest_sha256) DO NOTHING",id,p,ref,source.get("text_sha256"),manifestHash,manifest.toString(),root.get("task_id"),coverageHash(expected),manifest.size());
        return db.queryForMap("SELECT id,reference_id AS \"referenceId\",text_sha256 AS \"textSha256\",manifest_sha256 AS \"manifestSha256\",root_task_id AS \"rootTaskId\",coverage_hash AS \"coverageHash\",total_segments AS \"totalSegments\",created_at AS \"createdAt\" FROM rw_analysis_versions WHERE project_id=? AND reference_id=? AND manifest_sha256=?",p,ref,manifestHash);
    }
    Map<String,Object> current(UUID p,UUID ref){ensureBlocks(p,ref);var rows=rows(p,ref);if(rows.stream().anyMatch(row->row.get("task_id")==null))return null;ArrayNode manifest=manifest(rows);return freeze(p,ref,scope(manifest),manifest);}
    ObjectNode root(UUID p,UUID analysis){
        var row=db.queryForMap("SELECT r.task_id,r.content,r.coverage::text AS coverage,r.quality::text AS quality,a.coverage_hash FROM rw_analysis_versions a JOIN rw_reductions r ON r.task_id=a.root_task_id WHERE a.id=? AND a.project_id=?",analysis,p);
        ObjectNode root=json.createObjectNode();root.put("id",row.get("task_id").toString()).put("content",(String)row.get("content")).put("coverageHash",(String)row.get("coverage_hash"));root.set("coverage",parse((String)row.get("coverage")));JsonNode quality=parse((String)row.get("quality"));root.set("evidence",quality.path("evidence"));root.put("evidenceOmitted",quality.path("evidenceOmitted").asLong());if(quality.has("evidenceSelection"))root.set("evidenceSelection",quality.path("evidenceSelection"));return root;
    }
    Map<String,Object> manifest(UUID p,UUID id,int page,int size){
        if(page<0||page>1000000||size<1||size>100)throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"Invalid pagination");
        JsonNode manifest=parse(db.queryForObject("SELECT manifest::text FROM rw_analysis_versions WHERE id=? AND project_id=?",String.class,id,p));ArrayNode items=json.createArrayNode();long from=(long)page*size;
        for(int index=(int)Math.min(from,manifest.size());index<Math.min(from+size,manifest.size());index++){
            ObjectNode item=((ObjectNode)manifest.get(index)).deepCopy();item.put("chapterTitle",db.queryForObject("SELECT c.title FROM rw_chapters c JOIN rw_analysis_versions a ON a.reference_id=c.reference_id WHERE a.id=? AND c.chapter_index=?",String.class,id,item.path("chapterIndex").asInt()));items.add(item);
        }
        return Map.of("items",items,"total",manifest.size(),"page",page,"size",size);
    }
}
