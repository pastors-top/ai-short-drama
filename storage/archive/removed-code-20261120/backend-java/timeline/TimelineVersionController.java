package com.pastors.timeline;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/timeline-versions")
public class TimelineVersionController {
    private final TimelineVersionService service;
    public TimelineVersionController(TimelineVersionService service) { this.service = service; }
    public record CreateBody(UUID projectId, UUID scriptId, UUID parentVersionId, JsonNode snapshot) {}
    @PostMapping
    public ResponseEntity<TimelineVersionService.Version> create(@RequestBody CreateBody body) {
        return ResponseEntity.status(HttpStatus.CREATED).body(service.create(body.projectId(), body.scriptId(), body.parentVersionId(), body.snapshot()));
    }
    @GetMapping("/{id}")
    public TimelineVersionService.Version get(@PathVariable UUID id, @RequestParam UUID projectId) {
        return service.get(projectId, id);
    }
    @GetMapping
    public java.util.List<TimelineVersionService.Version> list(@RequestParam UUID projectId, @RequestParam UUID scriptId) {
        return service.list(projectId, scriptId);
    }
}
