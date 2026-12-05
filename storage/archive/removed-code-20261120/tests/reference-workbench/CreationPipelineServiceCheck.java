package com.pastors.novel;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.*;
import org.flywaydb.core.Flyway;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.*;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.multipart.MultipartFile;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;
import java.util.function.Supplier;

/** Isolated PostgreSQL protocol doubles. No model-semantic or full-book acceptance claims. */
public final class CreationPipelineServiceCheck {
    private static final ObjectMapper JSON=new ObjectMapper();
    private static JdbcTemplate db;
    private static TransactionTemplate tx;
    private static ReferenceWorkbenchService service;
    private static UUID project,reference;
    private static int checks;
    private static <T>T call(Supplier<T> action){return tx.execute(status->action.get());}
    private static void yes(boolean value,String message){if(!value)throw new AssertionError(message);checks++;}
    private static void rejects(Runnable action,String message){try{action.run();}catch(RuntimeException expected){checks++;return;}throw new AssertionError("Unexpected acceptance: "+message);}
    private static void publicationRejected(Runnable action,String message){try{action.run();}catch(org.springframework.web.server.ResponseStatusException ex){yes(ex.getStatusCode().value()==409&&Objects.toString(ex.getReason(),"").toLowerCase(Locale.ROOT).contains("publication"),message);return;}throw new AssertionError("Legacy publication was accepted: "+message);}
    private static UUID id(Map<String,Object> value,String field){return UUID.fromString(value.get(field).toString());}
    private static ObjectNode object(){return JSON.createObjectNode();}
    private static JsonNode parse(String value){try{return JSON.readTree(value);}catch(Exception ex){throw new IllegalStateException(ex);}}
    private static String hash(String value){try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8)));}catch(Exception ex){throw new IllegalStateException(ex);}}
    private static ObjectNode policy(){ObjectNode out=object();out.putObject("generator").put("name","protocol-generator").put("digest","a".repeat(64));out.putObject("reviewer").put("name","protocol-reviewer").put("digest","b".repeat(64));return out;}
    private static JsonNode params(UUID task){return parse(db.queryForObject("SELECT parameters::text FROM generation_tasks WHERE id=?",String.class,task));}
    private static ObjectNode result(UUID task,JsonNode content){
        JsonNode params=params(task),snapshot=params.path("snapshot");String type=snapshot.path("type").asText();
        ObjectNode result=object();result.set("content",content);result.put("model","protocol-generator").put("promptVersion","protocol-double-only-v1");
        ObjectNode metadata=result.putObject("metadata");metadata.put("snapshotSha256",params.path("snapshotSha256").asText());ObjectNode quality=metadata.putObject("quality");quality.put("version",2).put("contentSha256",ReferenceAdaptationTrace.digest(content));
        boolean creative=CreationPipelineContract.creative(snapshot),derived=DerivedAnalysisQuality.required(snapshot);quality.put("policy",derived?"DERIVED_ANALYSIS":creative?"CREATIVE":"FAITHFUL");ArrayNode evidence=quality.putArray("evidence");List<String> support=new ArrayList<>();
        if(derived){ArrayNode sources=DerivedAnalysisQuality.sources(snapshot);quality.set("derivedSources",sources);sources.forEach(source->support.add(source.path("id").asText()));}
        else if(!creative){JsonNode segment=snapshot.path("segment");ObjectNode item=object();String text=segment.path("text").asText();item.put("sourceId",snapshot.path("referenceId").asText()).put("start",segment.path("start").asInt()).put("end",segment.path("end").asInt()).put("quote",text).put("claim","协议双桩原文").put("kind","FACT").put("speaker","");String eid=hash(ReferenceAdaptationTrace.canonical(item)).substring(0,16);item.put("id",eid);evidence.add(item);support.add(eid);quality.putObject("readingCoverage").put("version",1).put("scope","read-all-input-not-exhaustive-facts").put("sourceSha256",segment.path("sha256").asText()).put("start",segment.path("start").asInt()).put("end",segment.path("end").asInt());}
        ObjectNode review=quality.putObject("review");ObjectNode check=review.putObject("checks");for(String key:List.of("facts","attribution","continuity","plan"))check.put(key,"PASS");review.putArray("findings");ArrayNode claims=review.putArray("claims");
        for(String path:ReferenceQuality.units(content).keySet()){ObjectNode claim=claims.addObject();claim.put("path",path).put("kind",derived?"INFERENCE":creative?"FICTION":"FACT").put("support","SUPPORTED").put("speaker","");ArrayNode ids=claim.putArray("evidenceIds");support.forEach(ids::add);}
        ArrayNode states=review.putArray("states");Map<String,JsonNode> memory=new LinkedHashMap<>();snapshot.path("creativeContext").path("stateMemory").forEach(state->memory.put(state.path("entity").asText()+"/"+state.path("attribute").asText(),state));
        if(snapshot.path("creativeDraft").asBoolean()){
            String after=content.asText().contains("高桥")?"高桥":"新港口";JsonNode prior=memory.get("洛岚/location");ObjectNode state=states.addObject();state.put("entity","洛岚").put("attribute","location").put("before",prior==null?"UNKNOWN":prior.path("after").asText()).put("after",after).put("quote",content.asText()).put("causeQuote","");memory.put("洛岚/location",state);
            ObjectNode creationReview=quality.putObject("creationReview");creationReview.put("version",1).put("contentSha256",ReferenceAdaptationTrace.digest(content));ObjectNode c=creationReview.putObject("checks");for(String field:List.of("canon","plan","continuity"))c.put(field,"PASS");creationReview.putArray("findings");
        }
        ArrayNode cumulative=quality.putArray("stateMemory");memory.values().forEach(cumulative::add);
        ObjectNode proof=quality.putObject("reviewProof");proof.put("version",1).put("status","PASSED").put("attestation","worker-observed-local-ollama").put("distinctDigests",true).put("snapshotSha256",params.path("snapshotSha256").asText()).put("contentSha256",ReferenceAdaptationTrace.digest(content));proof.set("generator",policy().path("generator"));proof.set("reviewer",policy().path("reviewer"));
        try{var method=ReferenceAdaptationTrace.class.getDeclaredMethod("build",JsonNode.class,JsonNode.class,JsonNode.class);method.setAccessible(true);quality.set("adaptationTrace",(JsonNode)method.invoke(null,snapshot,content,quality));}catch(Exception ex){throw new IllegalStateException(ex);}
        return result;
    }
    private static void complete(UUID task,JsonNode content){complete(task,content,true);}
    private static void complete(UUID task,JsonNode content,boolean callback){JsonNode params=params(task);ObjectNode result=result(task,content);call(()->{service.complete(task,project,params.path("snapshot").path("type").asText(),params,result);db.update("UPDATE generation_tasks SET state='SUCCEEDED',result=CAST(? AS jsonb) WHERE id=?",result.toString(),task);if(callback)service.afterTaskStateChange(task);return null;});}
    private static UUID approve(UUID task){return id(call(()->service.decide(project,task,object().put("decision","APPROVE").put("note","Protocol double; not semantic acceptance"))),"versionId");}
    private static UUID stage(String name,JsonNode content){ObjectNode body=object().put("referenceId",reference.toString()).put("stage",name);if(name.equals("STORY_BLUEPRINT"))body.put("direction","在独立世界中创作迁徙主题故事。");UUID task=id(call(()->service.createCreationStageTask(project,body,"stage:"+UUID.randomUUID())),"taskId");complete(task,content);return approve(task);}
    private static ObjectNode core(){ObjectNode out=object();for(String key:List.of("summary","themes","characters","world","conflicts","structure"))out.put(key,"原著摘要的二级分析。");return out;}
    private static ObjectNode story(){ObjectNode out=object();for(String key:List.of("title","premise","world","characters","conflict","masterOutline","ending","immutableRules"))out.put(key,"独立新故事的明确设定。");return out;}
    private static ObjectNode plan(){ObjectNode out=object();out.putArray("chapters").addObject().put("title","出发").put("brief","洛岚准备迁徙。");((ArrayNode)out.path("chapters")).addObject().put("title","继续").put("brief","洛岚继续准备迁徙。");return out;}
    private static List<UUID> queued(String type){return db.query("SELECT id FROM generation_tasks WHERE project_id=? AND type=? AND state='QUEUED' ORDER BY created_at,id",(rs,i)->rs.getObject(1,UUID.class),project,type);}
    private static class Upload implements MultipartFile {
        private final byte[] bytes;
        Upload(){this("第一章 开端\n甲在港口等待。\n第二章 后续\n乙抵达港口。\n");}
        Upload(String text){bytes=text.getBytes(StandardCharsets.UTF_8);}
        public String getName(){return "file";}public String getOriginalFilename(){return "protocol-book.txt";}public String getContentType(){return "text/plain";}public boolean isEmpty(){return false;}public long getSize(){return bytes.length;}public byte[] getBytes(){return bytes;}public InputStream getInputStream(){return new ByteArrayInputStream(bytes);}public void transferTo(File file)throws IOException{Files.write(file.toPath(),bytes);}
    }
    private static void configurePolicy(boolean unavailable){
        try{var field=ReferenceWorkbenchService.class.getDeclaredField("reviewPolicy");field.setAccessible(true);field.set(service,new ReferenceReviewPolicy(JSON,"http://127.0.0.1:1","protocol-generator","protocol-reviewer"){@Override public ObjectNode policy(){if(unavailable)throw new org.springframework.web.server.ResponseStatusException(org.springframework.http.HttpStatus.SERVICE_UNAVAILABLE,"Protocol fixture inventory unavailable");return CreationPipelineServiceCheck.policy();}});}catch(Exception ex){throw new IllegalStateException(ex);}
    }
    private static void newProject(Upload upload){project=UUID.randomUUID();db.update("INSERT INTO projects(id,name) VALUES (?,?)",project,"Creation protocol doubles "+project);call(()->service.mode(project,object().put("mode","CREATION")));reference=id(call(()->{try{return service.upload(project,upload,"UTF-8");}catch(Exception ex){throw new IllegalStateException(ex);}}),"id");}
    private static UUID startRun(String direction){return id(call(()->service.startCreationRun(project,object().put("referenceId",reference.toString()).put("direction",direction),"auto:"+UUID.randomUUID())),"id");}
    private static void automaticChecks(){
        newProject(new Upload());UUID run=startRun("自动独立新故事");
        rejects(()->startRun("同项目冲突流程"),"one automatic run per project");
        for(UUID task:queued("REFERENCE_SUMMARY"))complete(task,JSON.getNodeFactory().textNode("章节港口事件的摘要。"));for(UUID task:queued("REFERENCE_REDUCE"))complete(task,JSON.getNodeFactory().textNode("全部章节摘要形成港口主题分析。"));
        Map<String,Object> status=service.creationRun(project,run);yes("CORE_ELEMENTS".equals(status.get("stage")),"reading automatically schedules core");UUID firstCore=id(status,"currentTaskId");
        call(()->service.pauseCreationRun(project,run));yes("CANCELLED".equals(db.queryForObject("SELECT state FROM generation_tasks WHERE id=?",String.class,firstCore)),"pause cancels unclaimed run stage");
        status=call(()->service.resumeCreationRun(project,run));UUID coreTask=id(status,"currentTaskId");yes(!firstCore.equals(coreTask)&&run.toString().equals(params(coreTask).path("snapshot").path("creationRunId").asText()),"resume creates an explicitly run-bound retry");
        complete(coreTask,core(),false);yes("CORE_ELEMENTS".equals(service.creationRun(project,run).get("stage")),"missed callback leaves durable successful task for recovery");
        configurePolicy(true);service.reconcileCreationRuns();status=service.creationRun(project,run);
        yes("FAILED".equals(status.get("state"))&&"STORY_BLUEPRINT".equals(status.get("stage")),"failed downstream dispatch is persisted");
        yes("SUCCEEDED".equals(db.queryForObject("SELECT state FROM generation_tasks WHERE id=?",String.class,coreTask))&&db.queryForObject("SELECT count(*) FROM rw_versions WHERE task_id=? AND adopted",Integer.class,coreTask)==1,"dispatch failure preserves successful output and approved version");
        configurePolicy(false);status=call(()->service.resumeCreationRun(project,run));yes("STORY_BLUEPRINT".equals(status.get("stage"))&&status.get("currentTaskId")!=null,"resume continues after preserved successful stage");
        service.afterTaskStateChange(coreTask);service.reconcileCreationRuns();yes(db.queryForObject("SELECT count(*) FROM rw_versions WHERE task_id=?",Integer.class,coreTask)==1,"replayed recovery does not duplicate stage versions");
        for(int i=0;i<10;i++){
            status=service.creationRun(project,run);if("SUCCEEDED".equals(status.get("state")))break;yes("RUNNING".equals(status.get("state")),"automatic flow remains runnable");UUID task=id(status,"currentTaskId");String stage=(String)status.get("stage");
            if("STORY_BLUEPRINT".equals(stage)){
                db.update("UPDATE generation_tasks SET state='RUNNING' WHERE id=?",task);call(()->service.pauseCreationRun(project,run));complete(task,story());yes("PAUSED".equals(service.creationRun(project,run).get("state"))&&"PENDING_REVIEW".equals(service.review(project,task).get("status")),"running stage completion while paused cannot auto-adopt");call(()->service.resumeCreationRun(project,run));
            }else if("CHAPTER_PLAN".equals(stage))complete(task,plan());else if("CHAPTER_DRAFT".equals(stage))complete(task,JSON.getNodeFactory().textNode("洛岚站在新港口。"));else throw new AssertionError(stage);
        }
        status=service.creationRun(project,run);yes("SUCCEEDED".equals(status.get("state"))&&"COMPLETE".equals(status.get("stage"))&&status.get("publicationReferenceId")!=null,"one requested run reaches automatic reviewed publication");
        String runKey=db.queryForObject("SELECT request_key FROM rw_creation_runs WHERE id=?",String.class,run);yes(id(call(()->service.startCreationRun(project,object().put("referenceId",reference.toString()).put("direction","自动独立新故事"),runKey)),"id").equals(run),"completed run idempotency replay survives source publication switch");
        yes(Boolean.TRUE.equals(((Map<?,?>)service.workspace(project).get("reference")).get("publicationVerified")),"automatic publication exposes verified qualification");
        yes(db.queryForObject("SELECT count(*) FROM rw_versions v JOIN rw_creation_run_tasks rt ON rt.task_id=v.task_id WHERE rt.run_id=?",Integer.class,run)==5,"only five explicitly bound completed tasks become stage/chapter versions");
        UUID pub=id(status,"publicationReferenceId");rejects(()->call(()->service.createTask(project,"qualified-but-not-reanalyzed:"+UUID.randomUUID(),object().put("type","REFERENCE_SETTINGS").put("referenceId",pub.toString()))),"qualified publication still requires its own adaptation source analysis");
        // A failed reading must stop replenishment, while existing queued work may finish.
        StringBuilder large=new StringBuilder();for(int i=1;i<=70;i++)large.append("第").append(i).append("章 阅读块\n甲在港口等待。\n");newProject(new Upload(large.toString()));UUID old=startRun("旧流程");call(()->service.pauseCreationRun(project,old));UUID current=startRun("新流程");call(()->service.pauseCreationRun(project,old));yes(Boolean.TRUE.equals(db.queryForObject("SELECT active FROM rw_analysis_runs WHERE reference_id=?",Boolean.class,reference)),"repeated pause of old run cannot pause the new run");
        List<UUID> leaves=queued("REFERENCE_SUMMARY");yes(leaves.size()==64,"automatic reading queue is bounded");UUID failed=leaves.get(0);call(()->{db.update("UPDATE generation_tasks SET state='FAILED',error='Protocol fixture failure',updated_at=now() WHERE id=?",failed);service.afterTaskStateChange(failed);return null;});
        yes("FAILED".equals(service.creationRun(project,current).get("state"))&&!db.queryForObject("SELECT active FROM rw_analysis_runs WHERE reference_id=?",Boolean.class,reference),"reading failure stops the run and queue refill");complete(leaves.get(1),JSON.getNodeFactory().textNode("该章原著的摘要。"));
        yes(db.queryForObject("SELECT count(*) FROM generation_tasks WHERE project_id=? AND type='REFERENCE_SUMMARY'",Integer.class,project)==64,"late reading success cannot replenish failed run");service.reconcileCreationRuns();yes("FAILED".equals(service.creationRun(project,current).get("state")),"scheduler does not retry a failed run");
        call(()->service.resumeCreationRun(project,current));yes("RUNNING".equals(service.creationRun(project,current).get("state")),"explicit resume retries failed reading");UUID cancelled=queued("REFERENCE_SUMMARY").get(0);call(()->{db.update("UPDATE generation_tasks SET state='CANCELLED',updated_at=now() WHERE id=?",cancelled);service.afterTaskStateChange(cancelled);return null;});yes("FAILED".equals(service.creationRun(project,current).get("state")),"cancelled reading cannot leave run indefinitely running");
        call(()->service.resumeCreationRun(project,current));yes("RUNNING".equals(service.creationRun(project,current).get("state")),"explicit resume recovers cancelled reading");call(()->service.pauseCreationRun(project,current));
        // A historical publication has no full-book/canon chain and must stay read-only for adaptation.
        newProject(new Upload());UUID legacyPlan=UUID.randomUUID();db.update("INSERT INTO rw_creative_plans(id,project_id,reference_id) VALUES (?,?,?)",legacyPlan,project,reference);db.update("INSERT INTO rw_creative_publications(reference_id,plan_id,chapter_versions) VALUES (?,?,'[]'::jsonb)",reference,legacyPlan);
        yes(Boolean.FALSE.equals(((Map<?,?>)service.workspace(project).get("reference")).get("publicationVerified")),"legacy publication never exposes verified qualification");
        publicationRejected(()->call(()->service.createTask(project,"legacy-create:"+UUID.randomUUID(),object().put("type","REFERENCE_SETTINGS").put("referenceId",reference.toString()))),"legacy publication cannot create adaptation tasks");
        UUID legacy=call(()->service.enqueue(project,"REFERENCE_SETTINGS",service.base(project,reference,"REFERENCE_SETTINGS"),"legacy-task:"+UUID.randomUUID(),null));db.update("UPDATE generation_tasks SET state='FAILED' WHERE id=?",legacy);
        publicationRejected(()->call(()->service.retry(project,legacy,"legacy-retry:"+UUID.randomUUID())),"legacy publication cannot retry adaptation tasks");db.update("INSERT INTO rw_reviews(task_id,project_id,status,result) VALUES (?,?,'PENDING_REVIEW','{}'::jsonb)",legacy,project);
        publicationRejected(()->call(()->service.decide(project,legacy,object().put("decision","APPROVE").put("note","legacy").put("acceptStale",true))),"legacy publication cannot approve old adaptation review");
        publicationRejected(()->call(()->service.saveSettings(project,object().set("content",story()))),"legacy publication cannot bypass through manual adaptation settings");
        UUID episode=UUID.randomUUID(),version=UUID.randomUUID(),config=db.queryForObject("SELECT id FROM rw_modes WHERE project_id=? ORDER BY created_at DESC LIMIT 1",UUID.class,project);ObjectNode oldSnapshot=service.base(project,reference,"REFERENCE_SCRIPT");
        db.update("INSERT INTO rw_versions(id,project_id,mode,config_version_id,kind,episode_id,content,status,adopted,input_snapshot) VALUES (?,?,'CREATION',?,'SCRIPT',?,CAST(? AS jsonb),'APPROVED',true,CAST(? AS jsonb))",version,project,config,episode,JSON.getNodeFactory().textNode("旧剧本").toString(),oldSnapshot.toString());
        publicationRejected(()->call(()->service.adopt(project,episode,"script",version)),"legacy publication cannot adopt an old script candidate");
        publicationRejected(()->call(()->service.handoffScript(project,episode,version,object())),"legacy publication cannot hand off an old adopted script");
    }
    public static void main(String[] args)throws Exception{
        var source=new DriverManagerDataSource(args[0],"postgres","");db=new JdbcTemplate(source);tx=new TransactionTemplate(new DataSourceTransactionManager(source));
        Flyway.configure().dataSource(source).locations("filesystem:"+Path.of(args[1],"backend/src/main/resources/db/migration").toAbsolutePath()).load().migrate();
        service=new ReferenceWorkbenchService(db,JSON,"protocol-generator");var field=ReferenceWorkbenchService.class.getDeclaredField("reviewPolicy");field.setAccessible(true);field.set(service,new ReferenceReviewPolicy(JSON,"http://127.0.0.1:1","protocol-generator","protocol-reviewer"){@Override public ObjectNode policy(){return CreationPipelineServiceCheck.policy();}});
        project=UUID.randomUUID();db.update("INSERT INTO projects(id,name) VALUES (?,?)",project,"Creation protocol doubles "+project);call(()->service.mode(project,object().put("mode","CREATION")));reference=id(call(()->{try{return service.upload(project,new Upload(),"UTF-8");}catch(Exception ex){throw new IllegalStateException(ex);}}),"id");
        rejects(()->call(()->service.createCreativePlan(project,object().put("referenceId",reference.toString()).set("chapters",plan().path("chapters")))),"legacy direct chapter plan");
        rejects(()->stage("CORE_ELEMENTS",core()),"core cannot precede full reading");
        Map<String,Object> initial=call(()->service.startAnalysis(project,reference));yes(((Number)initial.get("total")).intValue()==2&&!Boolean.TRUE.equals(initial.get("rootReady")),"Real headings must produce two complete blocks");
        for(UUID task:queued("REFERENCE_SUMMARY"))complete(task,JSON.getNodeFactory().textNode("原著中的港口事件。"));
        yes(!Boolean.TRUE.equals(call(()->service.analysis(project,reference)).get("rootReady")),"Reading completion cannot substitute for reduction");
        for(UUID task:queued("REFERENCE_REDUCE"))complete(task,JSON.getNodeFactory().textNode("各章摘要呈现围绕港口的事件结构。"));
        Map<String,Object> pipeline=call(()->service.creationPipeline(project));Map<?,?> av=(Map<?,?>)pipeline.get("analysisVersion");yes(av!=null&&((Number)av.get("totalSegments")).intValue()==2,"Full immutable analysis must freeze");UUID analysis=UUID.fromString(av.get("id").toString());
        yes(((Map<?,?>)call(()->service.creationPipeline(project)).get("analysisVersion")).get("id").equals(analysis),"Repeated status preserves analysis version");
        yes(((Number)service.analysisManifest(project,analysis,0,30).get("total")).intValue()==2,"Manifest exposes every source block");
        rejects(()->call(()->{db.update("UPDATE rw_analysis_versions SET coverage_hash='modified' WHERE id=?",analysis);return null;}),"analysis immutable database guard");
        UUID core=stage("CORE_ELEMENTS",core()),story=stage("STORY_BLUEPRINT",story()),planVersion=stage("CHAPTER_PLAN",plan());
        rejects(()->call(()->{db.update("UPDATE rw_versions SET content='{}'::jsonb WHERE id=?",story);return null;}),"story version immutable database guard");
        Map<String,Object> materialized=call(()->service.createCreativePlan(project,object().put("referenceId",reference.toString()).put("chapterPlanVersionId",planVersion.toString())));UUID planId=id(materialized,"id");List<?> chapters=(List<?>)materialized.get("chapters");UUID c1=UUID.fromString(((Map<?,?>)chapters.get(0)).get("id").toString()),c2=UUID.fromString(((Map<?,?>)chapters.get(1)).get("id").toString());
        yes(id(call(()->service.createCreativePlan(project,object().put("referenceId",reference.toString()).put("chapterPlanVersionId",planVersion.toString()))),"id").equals(planId),"materialization idempotent by immutable plan version");
        rejects(()->call(()->service.generateCreativeChapter(project,planId,c2,"chapter:"+UUID.randomUUID())),"preceding chapter adoption is mandatory");
        UUID first=id(call(()->service.generateCreativeChapter(project,planId,c1,"chapter:"+UUID.randomUUID())),"taskId");yes(!params(first).path("snapshot").has("sourceText")&&!params(first).path("snapshot").path("episode").has("ranges"),"new canon replaces reference excerpts");complete(first,JSON.getNodeFactory().textNode("洛岚站在新港口。"));UUID v1=approve(first);call(()->service.adopt(project,c1,"novel",v1));
        UUID second=id(call(()->service.generateCreativeChapter(project,planId,c2,"chapter:"+UUID.randomUUID())),"taskId");complete(second,JSON.getNodeFactory().textNode("洛岚站在新港口。"));UUID v2=approve(second);call(()->service.adopt(project,c2,"novel",v2));
        UUID replacement=id(call(()->service.generateCreativeChapter(project,planId,c1,"chapter:"+UUID.randomUUID())),"taskId");complete(replacement,JSON.getNodeFactory().textNode("洛岚站在高桥。"));UUID v1b=approve(replacement);call(()->service.adopt(project,c1,"novel",v1b));
        rejects(()->call(()->service.adopt(project,c2,"novel",v2)),"prior adopted chapter replacement invalidates old continuity");rejects(()->call(()->service.publishCreativePlan(project,planId)),"stale chapter cannot publish");
        UUID revised=id(call(()->service.generateCreativeChapter(project,planId,c2,"chapter:"+UUID.randomUUID())),"taskId");complete(revised,JSON.getNodeFactory().textNode("洛岚站在高桥。"));UUID v2b=approve(revised);call(()->service.adopt(project,c2,"novel",v2b));
        Map<String,Object> publication=call(()->service.publishCreativePlan(project,planId));yes(publication.get("publicationPlanId").equals(planId)&&publication.get("sourceReferenceId").equals(reference),"Published novel records immutable source plan");
        // Test fixture resets the selection to test upstream replacement independently of publication.
        db.update("UPDATE rw_mode_references SET reference_id=? WHERE project_id=? AND mode='CREATION'",reference,project);
        UUID pending=id(call(()->service.generateCreativeChapter(project,planId,c2,"chapter:"+UUID.randomUUID())),"taskId");complete(pending,JSON.getNodeFactory().textNode("洛岚站在高桥。"));stage("CORE_ELEMENTS",core());
        yes(Boolean.TRUE.equals(call(()->service.creativePlan(project,planId)).get("stale")),"new adopted core invalidates downstream plan");
        rejects(()->call(()->service.decide(project,pending,object().put("decision","APPROVE").put("note","stale").put("acceptStale",true))),"acceptStale cannot bypass creation gate");
        rejects(()->call(()->service.generateCreativeChapter(project,planId,c1,"chapter:"+UUID.randomUUID())),"stale canon blocks new chapter tasks");
        rejects(()->call(()->service.adopt(project,c2,"novel",v2b)),"stale canon blocks adoption");rejects(()->call(()->service.publishCreativePlan(project,planId)),"stale canon blocks publication");
        yes(db.queryForObject("SELECT count(*) FROM rw_versions WHERE project_id=?",Integer.class,project)>=8,"old versions remain auditable");
        UUID priorReading=db.queryForObject("SELECT r.task_id FROM rw_creation_readings r JOIN rw_creation_blocks b ON b.id=r.block_id WHERE b.reference_id=? ORDER BY b.block_index LIMIT 1",UUID.class,reference);
        UUID rereading=call(()->service.enqueue(project,"REFERENCE_SUMMARY",(ObjectNode)params(priorReading).path("snapshot"),"rereading:"+UUID.randomUUID(),null));complete(rereading,JSON.getNodeFactory().textNode("新版本重新分析了港口事件。"));
        yes(!Boolean.TRUE.equals(call(()->service.analysis(project,reference)).get("rootReady")),"Old root must not satisfy a replaced reading manifest");
        rejects(()->stage("CORE_ELEMENTS",core()),"new reading version must finish new reduction before core");
        for(UUID task:queued("REFERENCE_REDUCE"))complete(task,JSON.getNodeFactory().textNode("新版本章节摘要形成新的二级分析。"));
        Map<?,?> newAnalysis=(Map<?,?>)call(()->service.creationPipeline(project)).get("analysisVersion");yes(!newAnalysis.get("id").equals(analysis),"Rereading creates a new immutable analysis version");
        yes(db.queryForObject("SELECT count(*) FROM rw_creation_reading_history WHERE task_id=?",Integer.class,priorReading)==1,"Prior reading remains in history");
        yes(service.analysisManifest(project,analysis,0,30).toString().contains(priorReading.toString()),"Old manifest remains bound to the old reading task");
        call(()->service.mode(project,object().put("mode","ORIGINAL")));call(()->service.startAnalysis(project,reference));
        List<UUID> faithful=queued("REFERENCE_SUMMARY");yes(!faithful.isEmpty()&&faithful.stream().allMatch(task->ReferenceEventCoverage.required(params(task).path("snapshot"))&&!params(task).path("snapshot").has("analysisPurpose")),"Original mode retains faithful event-coverage task protocol");
        rejects(()->call(()->service.createTask(project,"original-generation:"+UUID.randomUUID(),object().put("referenceId",reference.toString()).put("type","REFERENCE_NOVEL_GENERATE"))),"Original mode cannot generate independent novel");
        automaticChecks();
        System.out.println("PASS "+checks+" creation pipeline service checks; protocol doubles only; project="+project);
    }
}
