package com.pastors.task;

import com.pastors.task.TaskService.Lease;
import com.pastors.task.TaskService.Registration;
import com.pastors.task.TaskService.Report;
import jakarta.servlet.http.HttpServletRequest;
import java.io.IOException;
import java.util.Map;
import java.util.UUID;
import org.springframework.core.io.FileSystemResource;
import org.springframework.core.io.Resource;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

/** Worker protocol: workers pull tasks and exchange files only through these endpoints. */
@RestController
@RequestMapping("/api/v1/worker")
public class WorkerController {
    private static final String AUTH = "Authorization";
    private final TaskService tasks;

    public WorkerController(TaskService tasks) { this.tasks = tasks; }

    public record ClaimBody(String workerId) {}

    @PostMapping("/register")
    public Map<String, Object> register(@RequestHeader(name = AUTH, required = false) String h, @RequestBody Registration b) { return tasks.register(h, b); }

    @PostMapping("/heartbeat")
    public Map<String, Object> heartbeat(@RequestHeader(name = AUTH, required = false) String h, @RequestBody Registration b) { return tasks.heartbeat(h, b); }

    @PostMapping("/tasks/claim")
    public ResponseEntity<?> claim(@RequestHeader(name = AUTH, required = false) String h, @RequestBody ClaimBody b) {
        var task = tasks.claim(h, b == null ? null : b.workerId());
        return task == null ? ResponseEntity.noContent().build() : ResponseEntity.ok(task);
    }

    @PostMapping("/tasks/{id}/renew")
    public Map<String, Object> renew(@RequestHeader(name = AUTH, required = false) String h, @PathVariable UUID id, @RequestBody Lease b) { return tasks.renew(h, id, b); }

    @PutMapping("/tasks/{id}/artifacts/{index}")
    public Map<String, Object> upload(@RequestHeader(name = AUTH, required = false) String h, @PathVariable UUID id, @PathVariable int index,
                                      @RequestHeader("X-Worker-Id") String workerId, @RequestHeader("X-Attempt") int attempt,
                                      @RequestHeader("X-Lease-Token") UUID lease, HttpServletRequest request) throws IOException {
        return tasks.upload(h, id, index, new Lease(workerId, attempt, lease), request.getInputStream());
    }

    @PostMapping("/tasks/{id}/complete")
    public Map<String, Object> complete(@RequestHeader(name = AUTH, required = false) String h, @PathVariable UUID id, @RequestBody Report b) throws IOException { return tasks.complete(h, id, b); }

    @PostMapping("/tasks/{id}/fail")
    public Map<String, Object> fail(@RequestHeader(name = AUTH, required = false) String h, @PathVariable UUID id, @RequestBody Report b) { return tasks.fail(h, id, b); }

    @PostMapping("/tasks/{id}/cancelled")
    public Map<String, Object> cancelled(@RequestHeader(name = AUTH, required = false) String h, @PathVariable UUID id, @RequestBody Report b) { return tasks.cancelled(h, id, b); }

    @GetMapping("/assets/{assetId}")
    public ResponseEntity<Resource> input(@RequestHeader(name = AUTH, required = false) String h, @RequestHeader("X-Worker-Id") String workerId, @PathVariable UUID assetId) {
        return ResponseEntity.ok().contentType(MediaType.APPLICATION_OCTET_STREAM).body(new FileSystemResource(tasks.input(h, workerId, assetId)));
    }
}
