package com.pastors.production;
import com.fasterxml.jackson.databind.JsonNode;
import java.util.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
public class ProductionController {
    private final ProductionService service;
    public ProductionController(ProductionService service) { this.service=service; }
    @GetMapping("/production/capabilities") public Map<String,Object> capabilities() { return service.capabilities(); }
    @GetMapping("/projects/{projectId}/productions") public List<Map<String,Object>> list(@PathVariable UUID projectId) { return service.list(projectId); }
    @PostMapping("/projects/{projectId}/productions") public Map<String,Object> create(@PathVariable UUID projectId,@RequestHeader(name="Idempotency-Key",required=false) String key,@RequestBody JsonNode body) { return service.create(projectId,key,body); }
    @GetMapping("/projects/{projectId}/productions/{id}") public Map<String,Object> get(@PathVariable UUID projectId,@PathVariable UUID id) { return service.get(projectId,id); }
    @PostMapping("/projects/{projectId}/productions/{id}/actions") public Map<String,Object> action(@PathVariable UUID projectId,@PathVariable UUID id,@RequestBody JsonNode body) { return service.action(projectId,id,body); }
}
