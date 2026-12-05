package com.pastors.novel;

import com.fasterxml.jackson.databind.JsonNode;
import org.springframework.http.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import java.util.*;

@RestController
@RequestMapping("/api/v1/projects/{projectId}/novel-workbench")
public class ReferenceWorkbenchController {
    private final ReferenceWorkbenchService service;
    private final ReferenceRetrievalService retrieval;
    public ReferenceWorkbenchController(ReferenceWorkbenchService service,ReferenceRetrievalService retrieval){this.service=service;this.retrieval=retrieval;}
    @GetMapping({"","/"}) public Map<String,Object> workspace(@PathVariable UUID projectId){return service.workspace(projectId);}
    @PutMapping("/mode") public Map<String,Object> mode(@PathVariable UUID projectId,@RequestBody JsonNode body){return service.mode(projectId, body);}
    @PostMapping(value="/references",consumes=MediaType.MULTIPART_FORM_DATA_VALUE) public ResponseEntity<?> upload(@PathVariable UUID projectId,@RequestPart("file") MultipartFile file,@RequestParam("encoding") String encoding) throws Exception {return ResponseEntity.status(201).body(service.upload(projectId, file, encoding));}
    @GetMapping("/references/{id}/publication-chapters") public Map<String,Object> publicationChapters(@PathVariable UUID projectId,@PathVariable UUID id){return service.publicationChapters(projectId,id);}
    @GetMapping("/references/{id}/segments") public Map<String,Object> segments(@PathVariable UUID projectId,@PathVariable UUID id,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size){return service.segments(projectId, id, page, size);}
    @GetMapping("/references/{id}/search") public Map<String,Object> search(@PathVariable UUID projectId,@PathVariable UUID id,@RequestParam String query,@RequestParam(required=false) Integer start,@RequestParam(required=false) Integer end,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size){service.chapters(projectId,id,0,1,"");return retrieval.search(projectId,id,query,start,end,page,size);}
    @GetMapping("/references/{id}/evidence") public Map<String,Object> evidence(@PathVariable UUID projectId,@PathVariable UUID id,@RequestParam(required=false) Integer start,@RequestParam(required=false) Integer end,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size){return retrieval.evidence(projectId,id,start,end,page,size);}
    @GetMapping("/references/{id}/chapters") public Map<String,Object> chapters(@PathVariable UUID projectId,@PathVariable UUID id,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="30") int size,@RequestParam(defaultValue="") String query){return service.chapters(projectId,id,page,size,query);}
    @GetMapping("/references/{id}/chapters/{index}") public Map<String,Object> chapter(@PathVariable UUID projectId,@PathVariable UUID id,@PathVariable int index,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="4000") int limit){return service.chapterText(projectId,id,index,offset,limit);}
    @GetMapping("/references/{id}/analysis/range") public Map<String,Object> rangeStatus(@PathVariable UUID projectId,@PathVariable UUID id,@RequestParam int start,@RequestParam int end){return service.rangeAnalysis(projectId,id,start,end);}
    @PostMapping("/references/{id}/analysis/range") public Map<String,Object> range(@PathVariable UUID projectId,@PathVariable UUID id,@RequestBody JsonNode body){return service.analyzeRange(projectId,id,body);}
    @PostMapping("/creative/plan-tasks") public Map<String,Object> planTask(@PathVariable UUID projectId,@RequestBody JsonNode body,@RequestHeader(name="Idempotency-Key",required=false) String key){return service.generateCreativePlan(projectId,body,key);}
    @GetMapping("/creative/pipeline") public Map<String,Object> pipeline(@PathVariable UUID projectId){return service.creationPipeline(projectId);}
    @PostMapping("/creative/stages/{stage}/versions") public Map<String,Object> saveStage(@PathVariable UUID projectId,@PathVariable String stage,@RequestBody JsonNode body){return service.saveStage(projectId,stage,body);}
    @PostMapping("/creative/runs") public Map<String,Object> startRun(@PathVariable UUID projectId,@RequestBody JsonNode body,@RequestHeader(name="Idempotency-Key",required=false) String key){return service.startCreationRun(projectId,body,key);}
    @GetMapping("/creative/runs/{id}") public Map<String,Object> run(@PathVariable UUID projectId,@PathVariable UUID id){return service.creationRun(projectId,id);}
    @PostMapping("/creative/runs/{id}/pause") public Map<String,Object> pauseRun(@PathVariable UUID projectId,@PathVariable UUID id){return service.pauseCreationRun(projectId,id);}
    @PostMapping("/creative/runs/{id}/resume") public Map<String,Object> resumeRun(@PathVariable UUID projectId,@PathVariable UUID id){return service.resumeCreationRun(projectId,id);}
    @PostMapping("/creative/stage-tasks") public Map<String,Object> stageTask(@PathVariable UUID projectId,@RequestBody JsonNode body,@RequestHeader(name="Idempotency-Key",required=false) String key){return service.createCreationStageTask(projectId,body,key);}
    @GetMapping("/creative/analysis-versions/{id}/manifest") public Map<String,Object> manifest(@PathVariable UUID projectId,@PathVariable UUID id,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="30") int size){return service.analysisManifest(projectId,id,page,size);}
    @GetMapping("/creative/plans") public List<Map<String,Object>> plans(@PathVariable UUID projectId){return service.creativePlans(projectId);}
    @GetMapping("/creative/plans/{plan}/states") public Map<String,Object> creativeStates(@PathVariable UUID projectId,@PathVariable UUID plan,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size){return service.creativeStates(projectId,plan,page,size);}
    @GetMapping("/creative/plans/{plan}") public Map<String,Object> plan(@PathVariable UUID projectId,@PathVariable UUID plan){return service.creativePlan(projectId,plan);}
    @PostMapping("/creative/plans") public Map<String,Object> planCreate(@PathVariable UUID projectId,@RequestBody JsonNode body){return service.createCreativePlan(projectId,body);}
    @PostMapping("/creative/plans/{plan}/chapters/{chapter}/generate") public Map<String,Object> chapterGenerate(@PathVariable UUID projectId,@PathVariable UUID plan,@PathVariable UUID chapter,@RequestHeader(name="Idempotency-Key",required=false) String key){return service.generateCreativeChapter(projectId,plan,chapter,key);}
    @PostMapping("/creative/plans/{plan}/chapters/{chapter}/manual-versions") public Map<String,Object> saveCreativeChapter(@PathVariable UUID projectId,@PathVariable UUID plan,@PathVariable UUID chapter,@RequestBody JsonNode body){return service.saveCreativeChapter(projectId,plan,chapter,body);}
    @PostMapping("/creative/plans/{plan}/chapters/{chapter}/manual-versions/{version}/review") public Map<String,Object> reviewCreativeChapter(@PathVariable UUID projectId,@PathVariable UUID plan,@PathVariable UUID chapter,@PathVariable UUID version,@RequestHeader(name="Idempotency-Key",required=false) String key){return service.reviewCreativeChapter(projectId,plan,chapter,version,key);}
    @PostMapping("/creative/plans/{plan}/publish") public Map<String,Object> publish(@PathVariable UUID projectId,@PathVariable UUID plan){return service.publishCreativePlan(projectId,plan);}
    @PostMapping("/episodes/{episodeId}/script-versions/{versionId}/handoff") public Map<String,Object> handoff(@PathVariable UUID projectId,@PathVariable UUID episodeId,@PathVariable UUID versionId,@RequestBody JsonNode body){return service.handoffScript(projectId,episodeId,versionId,body);}
    @PostMapping("/settings/versions") public Map<String,Object> saveSettings(@PathVariable UUID projectId,@RequestBody JsonNode body){return service.saveSettings(projectId, body);}
    @PostMapping("/outlines/versions") public Map<String,Object> saveOutline(@PathVariable UUID projectId,@RequestBody JsonNode body){return service.saveOutline(projectId, body);}
    @GetMapping("/episodes/{episodeId}/novel-versions") public List<Map<String,Object>> novels(@PathVariable UUID projectId,@PathVariable UUID episodeId){return service.novels(projectId, episodeId);}
    @PostMapping("/episodes/{episodeId}/novel-versions") public Map<String,Object> saveNovel(@PathVariable UUID projectId,@PathVariable UUID episodeId,@RequestBody JsonNode body){return service.saveNovel(projectId, episodeId, body);}
    @GetMapping("/episodes/{episodeId}/novel-versions/{versionId}/text") public Map<String,Object> novelText(@PathVariable UUID projectId,@PathVariable UUID episodeId,@PathVariable UUID versionId,@RequestParam(defaultValue="0") int offset,@RequestParam(defaultValue="4000") int limit){return service.novelText(projectId, episodeId, versionId, offset, limit);}
    @GetMapping("/episodes/{episodeId}/script-versions") public List<Map<String,Object>> scripts(@PathVariable UUID projectId,@PathVariable UUID episodeId){return service.scripts(projectId, episodeId);}
    @PostMapping("/episodes/{episodeId}/script-versions") public Map<String,Object> saveScript(@PathVariable UUID projectId,@PathVariable UUID episodeId,@RequestBody JsonNode body){return service.saveScript(projectId,episodeId,body);}
    @PostMapping("/episodes/{episodeId}/{kind}-versions/{versionId}/adopt") public Map<String,Object> adopt(@PathVariable UUID projectId,@PathVariable UUID episodeId,@PathVariable String kind,@PathVariable UUID versionId){return service.adopt(projectId, episodeId, kind, versionId);}
    @PostMapping("/references/{id}/analysis") public Map<String,Object> startAnalysis(@PathVariable UUID projectId,@PathVariable UUID id){return service.startAnalysis(projectId, id);}
    @PostMapping("/references/{id}/analysis/pause") public Map<String,Object> pauseAnalysis(@PathVariable UUID projectId,@PathVariable UUID id){return service.pauseAnalysis(projectId,id);}
    @GetMapping("/references/{id}/analysis") public Map<String,Object> analysis(@PathVariable UUID projectId,@PathVariable UUID id){return service.analysis(projectId, id);}
    @PostMapping("/episodes/{episodeId}/script-states/repair") public Map<String,Object> repairScriptStates(@PathVariable UUID projectId,@PathVariable UUID episodeId){return service.repairScriptStates(projectId,episodeId);}
    @PostMapping("/video-plans") public Map<String,Object> createVideoPlan(@PathVariable UUID projectId,@RequestBody JsonNode body,@RequestHeader(name="Idempotency-Key",required=false) String key){return service.createVideoPlan(projectId,body,key);}
    @GetMapping("/video-plans") public Map<String,Object> latestVideoPlan(@PathVariable UUID projectId,@RequestParam UUID referenceId){return service.latestVideoPlan(projectId,referenceId);}
    @GetMapping("/video-plans/{id}") public Map<String,Object> videoPlan(@PathVariable UUID projectId,@PathVariable UUID id){return service.videoPlan(projectId,id);}
    @PostMapping("/video-plans/{id}/advance") public Map<String,Object> advanceVideoPlan(@PathVariable UUID projectId,@PathVariable UUID id){return service.advanceVideoPlan(projectId,id);}
    @PostMapping("/video-plans/{id}/adopt") public Map<String,Object> adoptVideoPlan(@PathVariable UUID projectId,@PathVariable UUID id){return service.adoptVideoPlan(projectId,id);}
    @PostMapping("/tasks") public ResponseEntity<?> createTask(@PathVariable UUID projectId,@RequestHeader(name="Idempotency-Key",required=false) String key,@RequestBody JsonNode body){return ResponseEntity.status(201).body(service.createTask(projectId, key, body));}
    @PostMapping("/tasks/{taskId}/retry") public Map<String,Object> retry(@PathVariable UUID projectId,@PathVariable UUID taskId,@RequestHeader(name="Idempotency-Key",required=false) String key){return service.retry(projectId, taskId, key);}
    @GetMapping("/reviews/{taskId}") public Map<String,Object> review(@PathVariable UUID projectId,@PathVariable UUID taskId){return service.review(projectId, taskId);}
    @PostMapping("/reviews/{taskId}/decision") public Map<String,Object> decide(@PathVariable UUID projectId,@PathVariable UUID taskId,@RequestBody JsonNode body){return service.decide(projectId, taskId, body);}
}
