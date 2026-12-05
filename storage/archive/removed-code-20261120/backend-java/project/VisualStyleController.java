package com.pastors.project;
import com.fasterxml.jackson.databind.JsonNode;
import java.util.Map;
import java.util.UUID;
import org.springframework.web.bind.annotation.*;
@RestController
@RequestMapping("/api/v1/projects/{projectId}/visual-style")
public class VisualStyleController {
    private final VisualStyleService service;
    public VisualStyleController(VisualStyleService service){this.service=service;}
    @GetMapping public Map<String,Object> get(@PathVariable UUID projectId){return service.get(projectId);}
    @PutMapping public Map<String,Object> set(@PathVariable UUID projectId,@RequestBody JsonNode body){return service.set(projectId,body);}
}
