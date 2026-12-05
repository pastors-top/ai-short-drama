package com.pastors.task;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1")
public class TaskController {
    private final TaskService tasks;
    private final ProviderCatalog providers;

    public TaskController(TaskService tasks, ProviderCatalog providers) {
        this.tasks = tasks;
        this.providers = providers;
    }

    public record CreateBody(String type, JsonNode parameters) {}

    @PostMapping("/projects/{projectId}/tasks")
    public ResponseEntity<Map<String, Object>> create(@PathVariable UUID projectId, @RequestHeader(name = "Idempotency-Key", required = false) String key, @RequestBody CreateBody body) {
        return ResponseEntity.status(HttpStatus.CREATED).body(tasks.create(projectId, key, body == null ? null : body.type(), body == null ? null : body.parameters()));
    }

    @GetMapping("/projects/{projectId}/tasks")
    public List<Map<String, Object>> list(@PathVariable UUID projectId, @RequestParam List<UUID> ids) { return tasks.tasks(projectId, ids); }

    @GetMapping("/tasks/{id}")
    public Map<String, Object> get(@PathVariable UUID id) { return tasks.task(id); }

    @PostMapping("/tasks/{id}/cancel")
    public Map<String, Object> cancel(@PathVariable UUID id) { return tasks.cancel(id); }

    @GetMapping("/workers")
    public List<Map<String, Object>> workers() { return tasks.workers(); }

    @GetMapping("/image-providers")
    public Map<String, Object> imageProviders() {
        return Map.of("creditConfirmThreshold", providers.confirmThreshold(), "models", providers.describe());
    }
}
