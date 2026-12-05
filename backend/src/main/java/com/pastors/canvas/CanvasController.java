package com.pastors.canvas;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** One canvas document per project, saved whole with optimistic revision checks. */
@RestController
@RequestMapping("/api/v1")
public class CanvasController {
    private static final int MAX_DOCUMENT_CHARS = 4 << 20;
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final ScriptLibrary library;

    public CanvasController(JdbcTemplate db, ObjectMapper json, ScriptLibrary library) {
        this.db = db;
        this.json = json;
        this.library = library;
    }

    public record SaveBody(Long revision, JsonNode document) {}

    private void project(UUID id) {
        if (!Boolean.TRUE.equals(db.queryForObject("SELECT EXISTS(SELECT 1 FROM projects WHERE id=?)", Boolean.class, id)))
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Project not found");
    }

    @GetMapping("/projects/{projectId}/canvas")
    public Map<String, Object> get(@PathVariable UUID projectId) throws Exception {
        project(projectId);
        var rows = db.queryForList("SELECT revision,document::text AS document,updated_at FROM canvas_documents WHERE project_id=?", projectId);
        if (rows.isEmpty()) return Map.of("revision", 0, "document", json.readTree("{\"nodes\":[],\"edges\":[]}"));
        var row = rows.get(0);
        return Map.of("revision", row.get("revision"), "document", json.readTree(row.get("document").toString()), "updatedAt", row.get("updated_at"));
    }

    @Transactional
    @PutMapping("/projects/{projectId}/canvas")
    public Map<String, Object> save(@PathVariable UUID projectId, @RequestBody SaveBody body) {
        project(projectId);
        if (body == null || body.revision() == null || body.document() == null || !body.document().isObject()
                || !body.document().path("nodes").isArray() || !body.document().path("edges").isArray())
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "document with nodes and edges required");
        String document = body.document().toString();
        if (document.length() > MAX_DOCUMENT_CHARS) throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE, "canvas document too large");
        int updated = body.revision() == 0
                ? db.update("INSERT INTO canvas_documents(project_id,revision,document) VALUES (?,1,CAST(? AS jsonb)) ON CONFLICT DO NOTHING", projectId, document)
                : db.update("UPDATE canvas_documents SET revision=revision+1,document=CAST(? AS jsonb),updated_at=now() WHERE project_id=? AND revision=?",
                            document, projectId, body.revision());
        if (updated != 1) throw new ResponseStatusException(HttpStatus.CONFLICT, "画布已在别处更新，请刷新后再保存。");
        return Map.of("revision", body.revision() + 1);
    }

    @GetMapping("/library")
    public List<Map<String, Object>> dramas() { return library.dramas(); }

    @GetMapping("/library/prompts")
    public Map<String, Object> prompts(@RequestParam String path) { return library.prompts(path); }

    @GetMapping("/library/shots")
    public Map<String, Object> shots(@RequestParam String path) { return library.shots(path); }

    @GetMapping("/library/voices")
    public List<Map<String, Object>> voices(@RequestParam String drama) { return library.voices(drama); }
}
