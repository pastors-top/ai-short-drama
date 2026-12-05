package com.pastors.project;

import com.fasterxml.jackson.databind.JsonNode;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/v1/projects")
public class ProjectController {
  private final JdbcTemplate jdbc;

  public ProjectController(JdbcTemplate jdbc) {
    this.jdbc = jdbc;
  }

  public record Project(UUID id, String name, OffsetDateTime createdAt) {}

  private Project map(java.sql.ResultSet rs, int row) throws java.sql.SQLException {
    return new Project(
        rs.getObject("id", UUID.class),
        rs.getString("name"),
        rs.getObject("created_at", OffsetDateTime.class));
  }

  private static final String SELECT = "SELECT id,name,created_at FROM projects ";

  @GetMapping
  public List<Project> listProjects() {
    return jdbc.query(SELECT + "ORDER BY created_at DESC,id", this::map);
  }

  @GetMapping("/{id}")
  public Project project(@PathVariable UUID id) {
    var rows = jdbc.query(SELECT + "WHERE id=?", this::map, id);
    if (rows.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND, "项目不存在");
    return rows.get(0);
  }

  @Transactional
  @PostMapping
  public ResponseEntity<Project> createProject(
      @RequestHeader(name = "Idempotency-Key", required = false) String key,
      @RequestBody(required = false) JsonNode body) {
    if (key == null
        || key.isBlank()
        || key.length() > 200
        || body == null
        || !body.isObject()
        || body.size() != 1
        || !body.path("name").isTextual()
        || body.path("name").asText().isBlank()
        || body.path("name").asText().length() > 200)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "项目名称及有效的 Idempotency-Key 必填");
    String name = body.path("name").asText().trim();
    int inserted =
        jdbc.update(
            "INSERT INTO projects(id,name,idempotency_key) VALUES (?,?,?) ON CONFLICT(idempotency_key) DO NOTHING",
            UUID.randomUUID(),
            name,
            key);
    Project project = jdbc.queryForObject(SELECT + "WHERE idempotency_key=?", this::map, key);
    if (!project.name().equals(name))
      throw new ResponseStatusException(HttpStatus.CONFLICT, "Idempotency-Key 已用于不同项目");
    return ResponseEntity.status(inserted == 1 ? HttpStatus.CREATED : HttpStatus.OK).body(project);
  }
}
