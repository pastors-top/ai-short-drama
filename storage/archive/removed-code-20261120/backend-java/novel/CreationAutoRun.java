package com.pastors.novel;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.server.ResponseStatusException;
import java.util.*;

/** Persistent opt-in orchestration. Only explicitly linked run tasks may be auto-adopted. */
final class CreationAutoRun {
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final ReferenceWorkbenchService workbench;
    private final CreationBookAnalysis reading;
    CreationAutoRun(JdbcTemplate db,ObjectMapper json,ReferenceWorkbenchService workbench,CreationBookAnalysis reading){this.db=db;this.json=json;this.workbench=workbench;this.reading=reading;}
    private static ResponseStatusException conflict(String reason){return new ResponseStatusException(HttpStatus.CONFLICT,reason);}
    private JsonNode parse(String value){try{return json.readTree(value);}catch(Exception ex){throw new IllegalStateException(ex);}}
    private Map<String,Object> row(UUID p,UUID run){List<Map<String,Object>> rows=db.queryForList("SELECT * FROM rw_creation_runs WHERE id=? AND project_id=?",run,p);if(rows.isEmpty())throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Creation run not found");return rows.get(0);}
    Map<String,Object> get(UUID p,UUID run){
        Map<String,Object> row=row(p,run),out=new LinkedHashMap<>();out.put("id",row.get("id"));out.put("referenceId",row.get("reference_id"));out.put("direction",row.get("direction"));out.put("state",row.get("state"));out.put("stage",row.get("stage"));out.put("currentTaskId",row.get("current_task_id"));out.put("analysisVersionId",row.get("analysis_version_id"));out.put("coreElementsVersionId",row.get("core_elements_version_id"));out.put("storyBlueprintVersionId",row.get("story_blueprint_version_id"));out.put("chapterPlanVersionId",row.get("chapter_plan_version_id"));out.put("planId",row.get("plan_id"));out.put("chapterNumber",row.get("chapter_number"));out.put("publicationReferenceId",row.get("publication_reference_id"));out.put("error",row.get("error"));out.put("createdAt",row.get("created_at"));out.put("updatedAt",row.get("updated_at"));return out;
    }
    Map<String,Object> latest(UUID p){List<UUID> ids=db.query("SELECT id FROM rw_creation_runs WHERE project_id=? ORDER BY created_at DESC,id DESC LIMIT 1",(rs,i)->rs.getObject(1,UUID.class),p);return ids.isEmpty()?null:get(p,ids.get(0));}
    Map<String,Object> start(UUID p,UUID ref,String direction,String key){
        if(key==null||key.isBlank()||key.length()>200||direction.isBlank()||direction.length()>4000)throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"Idempotency-Key and new story direction (max 4000 characters) required");
        ObjectNode request=json.createObjectNode().put("referenceId",ref.toString()).put("direction",direction);String digest=ReferenceAdaptationTrace.digest(request);
        List<Map<String,Object>> existing=db.queryForList("SELECT id,project_id,request_sha256 FROM rw_creation_runs WHERE request_key=?",key);if(!existing.isEmpty()){var old=existing.get(0);if(!p.equals(old.get("project_id"))||!digest.equals(old.get("request_sha256")))throw conflict("Creation run idempotency key already used");return get(p,(UUID)old.get("id"));}
        workbench.validateCreationRunSource(p,ref);
        if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM rw_creation_runs WHERE project_id=? AND state='RUNNING')",Boolean.class,p)))throw conflict("Pause the current automatic creation run first");
        UUID id=UUID.randomUUID();db.update("INSERT INTO rw_creation_runs(id,project_id,reference_id,direction,request_key,request_sha256,state,stage) VALUES (?,?,?,?,?,?,'RUNNING','READING')",id,p,ref,direction,key,digest);
        try{reading.start(p,ref);advance(p,id);}catch(ResponseStatusException|IllegalArgumentException ex){failed(id,message(ex));}return get(p,id);
    }
    Map<String,Object> pause(UUID p,UUID id){
        var row=row(p,id);if("SUCCEEDED".equals(row.get("state")))throw conflict("Completed creation run cannot be paused");if(!"RUNNING".equals(row.get("state"))){if("FAILED".equals(row.get("state")))db.update("UPDATE rw_creation_runs SET state='PAUSED',updated_at=now() WHERE id=?",id);return get(p,id);}db.update("UPDATE rw_creation_runs SET state='PAUSED',updated_at=now() WHERE id=?",id);reading.pause(p,(UUID)row.get("reference_id"));
        if(row.get("current_task_id")!=null)cancelQueued((UUID)row.get("current_task_id"));return get(p,id);
    }
    private void cancelQueued(UUID task){
        List<String> state=db.query("SELECT state FROM generation_tasks WHERE id=? FOR UPDATE",(rs,i)->rs.getString(1),task);if(!state.isEmpty()&&Set.of("CREATED","VALIDATING","QUEUED").contains(state.get(0))){db.update("UPDATE generation_tasks SET state='CANCELLED',updated_at=now() WHERE id=?",task);db.update("INSERT INTO slice_task_events(task_id,from_state,to_state) VALUES (?,?,'CANCELLED')",task,state.get(0));}
    }
    Map<String,Object> resume(UUID p,UUID id){
        Map<String,Object> row=row(p,id);if("SUCCEEDED".equals(row.get("state")))return get(p,id);
        if(Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM rw_creation_runs WHERE project_id=? AND id<>? AND state='RUNNING')",Boolean.class,p,id)))throw conflict("Another automatic creation run is active");
        db.update("UPDATE rw_creation_runs SET state='RUNNING',error=NULL,updated_at=now() WHERE id=?",id);
        try{
            assertDependencies(p,row);
            if("READING".equals(row.get("stage")))reading.start(p,(UUID)row.get("reference_id"));
            else if(row.get("current_task_id")!=null){UUID task=(UUID)row.get("current_task_id");String state=db.queryForObject("SELECT state FROM generation_tasks WHERE id=?",String.class,task);if(Set.of("FAILED","CANCELLED").contains(state)){
                UUID next=UUID.fromString(workbench.retry(p,task,"creation-run-retry:"+id+":"+UUID.randomUUID()).get("taskId").toString());link(id,next,(String)row.get("stage"),(int)row.get("chapter_number"));
            }}
            advance(p,id);
        }catch(ResponseStatusException|IllegalArgumentException ex){failed(id,message(ex));}return get(p,id);
    }
    private void link(UUID run,UUID task,String stage,int chapter){
        db.update("INSERT INTO rw_creation_run_tasks(run_id,task_id,stage,chapter_number) VALUES (?,?,?,?)",run,task,stage,chapter);
        db.update("UPDATE rw_creation_runs SET current_task_id=?,updated_at=now() WHERE id=?",task,run);
    }
    private void assertDependencies(UUID p,Map<String,Object> row){
        List<String> mode=db.query("SELECT mode FROM rw_modes WHERE project_id=? ORDER BY created_at DESC LIMIT 1",(rs,i)->rs.getString(1),p);
        List<UUID> source=db.query("SELECT reference_id FROM rw_mode_references WHERE project_id=? AND mode='CREATION'",(rs,i)->rs.getObject(1,UUID.class),p);
        if(mode.isEmpty()||!"CREATION".equals(mode.get(0))||source.isEmpty()||!source.get(0).equals(row.get("reference_id")))throw conflict("Automatic creation source or mode changed");
        if(row.get("analysis_version_id")!=null){var current=reading.current(p,(UUID)row.get("reference_id"));if(current==null||!current.get("id").equals(row.get("analysis_version_id")))throw conflict("Automatic creation analysis version changed");}
        for(String kind:List.of("CORE_ELEMENTS","STORY_BLUEPRINT","CHAPTER_PLAN")){
            Object expected=row.get(kind.toLowerCase(Locale.ROOT)+"_version_id");if(expected==null)continue;
            List<UUID> chosen=db.query("SELECT id FROM rw_versions WHERE project_id=? AND mode='CREATION' AND kind=? AND adopted",(rs,i)->rs.getObject(1,UUID.class),p,kind);
            if(chosen.size()!=1||!chosen.get(0).equals(expected))throw conflict("Automatic creation upstream version changed: "+kind);
        }
    }
    void afterTask(UUID task){
        var taskRow=db.queryForMap("SELECT project_id,parameters::text AS parameters,state FROM generation_tasks WHERE id=?",task);UUID p=(UUID)taskRow.get("project_id");JsonNode snapshot=parse((String)taskRow.get("parameters")).path("snapshot");
        if(!snapshot.path("type").asText().startsWith("REFERENCE_"))return;db.queryForObject("SELECT id FROM projects WHERE id=? FOR UPDATE",UUID.class,p);
        List<UUID> runs=db.query("SELECT id FROM rw_creation_runs WHERE project_id=? AND state='RUNNING' AND (current_task_id=? OR (stage='READING' AND reference_id::text=?)) ORDER BY created_at",(rs,i)->rs.getObject(1,UUID.class),p,task,snapshot.path("referenceId").asText());
        for(UUID id:runs)try{advance(p,id);}catch(ResponseStatusException|IllegalArgumentException ex){failed(id,message(ex));}
        if("CREATION_CORE".equals(snapshot.path("analysisPurpose").asText())&&Set.of("REFERENCE_SUMMARY","REFERENCE_REDUCE").contains(snapshot.path("type").asText())&&"SUCCEEDED".equals(taskRow.get("state")))reading.completed(p,UUID.fromString(snapshot.path("referenceId").asText()));
        for(UUID id:runs)try{advance(p,id);}catch(ResponseStatusException|IllegalArgumentException ex){failed(id,message(ex));}
    }
    void schedulingFailure(UUID task){
        List<UUID> runs=db.query("SELECT id FROM rw_creation_runs WHERE state='RUNNING' AND (current_task_id=? OR (stage='READING' AND reference_id::text=(SELECT parameters->'snapshot'->>'referenceId' FROM generation_tasks WHERE id=?)))",(rs,i)->rs.getObject(1,UUID.class),task,task);
        for(UUID run:runs)failed(run,"Automatic scheduling failed; completed model output was preserved. Resume after resolving the scheduling error.");
    }
    private static String message(RuntimeException ex){return ex instanceof ResponseStatusException status?Objects.toString(status.getReason(),"Creation stage rejected"):Objects.toString(ex.getMessage(),"Creation stage rejected");}
    private void failed(UUID id,String error){var rows=db.queryForList("SELECT project_id,reference_id FROM rw_creation_runs WHERE id=? AND state='RUNNING'",id);if(rows.isEmpty())return;db.update("UPDATE rw_creation_runs SET state='FAILED',error=?,updated_at=now() WHERE id=?",error.substring(0,Math.min(error.length(),2000)),id);reading.pause((UUID)rows.get(0).get("project_id"),(UUID)rows.get(0).get("reference_id"));}
    void reconcile(UUID p,UUID id){db.queryForObject("SELECT id FROM projects WHERE id=? FOR UPDATE",UUID.class,p);try{var run=row(p,id);if(!"RUNNING".equals(run.get("state")))return;assertDependencies(p,run);advance(p,id);run=row(p,id);if("RUNNING".equals(run.get("state"))&&"READING".equals(run.get("stage"))){reading.completed(p,(UUID)run.get("reference_id"));advance(p,id);}}catch(ResponseStatusException|IllegalArgumentException ex){failed(id,message(ex));}}
    void reconciliationFailure(UUID id){failed(id,"Automatic scheduling failed; completed model output was preserved. Resume after resolving the scheduling error.");}
    private void advance(UUID p,UUID id){
        for(int steps=0;steps<8;steps++){
            Map<String,Object> row=row(p,id);if(!"RUNNING".equals(row.get("state")))return;assertDependencies(p,row);String stage=(String)row.get("stage");UUID ref=(UUID)row.get("reference_id");
            if(row.get("current_task_id")!=null){
                UUID task=(UUID)row.get("current_task_id");var taskRow=db.queryForMap("SELECT state,error,parameters::text AS parameters FROM generation_tasks WHERE id=?",task);String state=(String)taskRow.get("state");
                if(Set.of("FAILED","CANCELLED").contains(state)){failed(id,Objects.toString(taskRow.get("error"),"Automatic stage task "+state));return;}if(!"SUCCEEDED".equals(state))return;
                JsonNode snapshot=parse((String)taskRow.get("parameters")).path("snapshot");if(!id.toString().equals(snapshot.path("creationRunId").asText())||db.queryForObject("SELECT count(*) FROM rw_creation_run_tasks WHERE run_id=? AND task_id=? AND stage=?",Integer.class,id,task,stage)!=1)throw conflict("Task is not explicitly bound to this automatic run");
                UUID version=UUID.fromString(workbench.decide(p,task,json.createObjectNode().put("decision","APPROVE").put("note","Automatically adopted by explicitly requested creation run after independent review and current-dependency checks.")).get("versionId").toString());
                if("CHAPTER_DRAFT".equals(stage)){
                    workbench.adopt(p,UUID.fromString(snapshot.path("episode").path("episodeId").asText()),"novel",version);
                    db.update("UPDATE rw_creation_runs SET current_task_id=NULL,chapter_number=chapter_number+1,updated_at=now() WHERE id=?",id);
                }else{
                    String column=stage.toLowerCase(Locale.ROOT)+"_version_id";String next="CORE_ELEMENTS".equals(stage)?"STORY_BLUEPRINT":"STORY_BLUEPRINT".equals(stage)?"CHAPTER_PLAN":"CHAPTER_DRAFT";
                    db.update("UPDATE rw_creation_runs SET "+column+"=?,current_task_id=NULL,stage=?,updated_at=now() WHERE id=?",version,next,id);
                    if("CHAPTER_PLAN".equals(stage)){UUID plan=UUID.fromString(workbench.createCreativePlan(p,json.createObjectNode().put("referenceId",ref.toString()).put("chapterPlanVersionId",version.toString())).get("id").toString());db.update("UPDATE rw_creation_runs SET plan_id=? WHERE id=?",plan,id);}
                }
                continue;
            }
            if("READING".equals(stage)){
                var progress=reading.status(p,ref,true);if(((Number)progress.get("failed")).intValue()>0||((Number)progress.get("cancelled")).intValue()>0||((Number)((Map<?,?>)progress.get("reduction")).get("failed")).intValue()>0||((Number)((Map<?,?>)progress.get("reduction")).get("cancelled")).intValue()>0){failed(id,"Full-book reading or reduction has failed/cancelled tasks; resume explicitly to retry.");return;}
                var analysis=reading.current(p,ref);if(analysis==null)return;db.update("UPDATE rw_creation_runs SET analysis_version_id=?,stage='CORE_ELEMENTS',updated_at=now() WHERE id=?",analysis.get("id"),id);continue;
            }
            if(CreationPipelineContract.STAGES.contains(stage)){
                ObjectNode body=json.createObjectNode().put("referenceId",ref.toString()).put("stage",stage);if("STORY_BLUEPRINT".equals(stage))body.put("direction",(String)row.get("direction"));
                UUID task=UUID.fromString(workbench.createCreationStageTask(p,body,"creation-run:"+id+":"+stage+":"+UUID.randomUUID(),id).get("taskId").toString());link(id,task,stage,(int)row.get("chapter_number"));return;
            }
            if("CHAPTER_DRAFT".equals(stage)){
                int number=(int)row.get("chapter_number");List<UUID> chapters=db.query("SELECT id FROM rw_creative_plan_chapters WHERE plan_id=? AND chapter_number=?",(rs,i)->rs.getObject(1,UUID.class),row.get("plan_id"),number);
                if(chapters.isEmpty()){db.update("UPDATE rw_creation_runs SET stage='PUBLISH',updated_at=now() WHERE id=?",id);continue;}
                UUID task=UUID.fromString(workbench.generateCreativeChapter(p,(UUID)row.get("plan_id"),chapters.get(0),"creation-run:"+id+":chapter:"+number+":"+UUID.randomUUID(),id).get("taskId").toString());link(id,task,stage,number);return;
            }
            if("PUBLISH".equals(stage)){
                UUID publication=UUID.fromString(workbench.publishCreativePlan(p,(UUID)row.get("plan_id")).get("id").toString());db.update("UPDATE rw_creation_runs SET state='SUCCEEDED',stage='COMPLETE',publication_reference_id=?,error=NULL,updated_at=now() WHERE id=?",publication,id);return;
            }
        }
        throw conflict("Automatic stage transition limit exceeded");
    }
}
