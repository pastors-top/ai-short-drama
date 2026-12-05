package com.pastors.generation;

import java.util.*;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import com.pastors.generation.GenerationTaskService.*;

@RestController
@RequestMapping("/api/v1")
public class VerticalSliceController {
    private final GenerationTaskService tasks;
    public VerticalSliceController(GenerationTaskService tasks) { this.tasks = tasks; }
    @PostMapping("/projects/{projectId}/stories")
    public ResponseEntity<?> story(@PathVariable UUID projectId, @RequestBody StoryBody body) { return ResponseEntity.status(201).body(tasks.story(projectId, body)); }
    @GetMapping("/projects/{projectId}/stories")
    public List<Map<String,Object>> stories(@PathVariable UUID projectId) { return tasks.stories(projectId); }
    @PostMapping("/slice/tasks")
    public ResponseEntity<?> create(@RequestHeader(name="Idempotency-Key",required=false) String key, @RequestBody CreateTask b) { var r = tasks.create(key, b); return ResponseEntity.status(r.created() ? 201 : 200).body(r.task()); }
    @GetMapping("/slice/tasks/{id}")
    public Map<String,Object> task(@PathVariable UUID id) { return tasks.task(id); }
    @GetMapping("/projects/{projectId}/outlines")
    public List<Map<String,Object>> outlines(@PathVariable UUID projectId) { return tasks.outlines(projectId); }
    @PostMapping("/projects/{projectId}/slice-assets/{assetId}/confirm-h3-reference")
    public Map<String,Object> confirmReference(@PathVariable UUID projectId,@PathVariable UUID assetId,@RequestBody(required=false) GenerationTaskService.ReferenceConfirmation body) { return tasks.confirmReference(projectId,assetId,body); }
    @GetMapping("/projects/{projectId}/slice-assets")
    public List<Map<String,Object>> assets(@PathVariable UUID projectId) { return tasks.assets(projectId); }
    @PostMapping("/worker/register")
    public Map<String,Object> register(@RequestHeader(name="Authorization",required=false) String header,@RequestBody WorkerRegistration b) { return tasks.register(header, b); }
    @PostMapping("/worker/heartbeat")
    public Map<String,Object> heartbeat(@RequestHeader(name="Authorization",required=false) String header,@RequestBody WorkerRegistration b) { return tasks.heartbeat(header, b); }
    @GetMapping("/workers")
    public List<Map<String,Object>> workers() { return tasks.workers(); }
    @PostMapping("/slice/tasks/{id}/cancel")
    public Map<String,Object> requestCancel(@PathVariable UUID id) { return tasks.requestCancel(id); }
    @PostMapping("/worker/tasks/{id}/renew")
    public Map<String,Object> renew(@RequestHeader(name="Authorization",required=false) String header,@PathVariable UUID id,@RequestBody Report b) { return tasks.renew(header, id, b); }
    @PostMapping("/worker/tasks/{id}/cancelled")
    public Map<String,Object> cancelled(@RequestHeader(name="Authorization",required=false) String header,@PathVariable UUID id,@RequestBody Report b) { return tasks.cancelled(header, id, b); }
    @PostMapping("/worker/tasks/claim")
    public ResponseEntity<?> claim(@RequestHeader(name="Authorization",required=false) String header,@RequestBody Claim b) { var r = tasks.claim(header, b); return r == null ? ResponseEntity.noContent().build() : ResponseEntity.ok(r); }
    @PostMapping("/worker/tasks/{id}/complete")
    public Map<String,Object> complete(@RequestHeader(name="Authorization",required=false) String header,@PathVariable UUID id,@RequestBody Report b) { return tasks.complete(header, id, b); }
    @PostMapping("/worker/tasks/{id}/fail")
    public Map<String,Object> fail(@RequestHeader(name="Authorization",required=false) String header,@PathVariable UUID id,@RequestBody Report b) { return tasks.fail(header, id, b); }
}
