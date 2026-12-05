package com.pastors.novel;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * {@code story_bibles} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p>与章节一致按版本追加：每次写入插入新行、{@code version = 当前最大版本 + 1}。
 * {@code content} 列为 PostgreSQL {@code JSONB}，写入时以 {@code ?::jsonb} 显式转型。
 */
@Repository
public class StoryBibleRepository {

    private static final String COLUMNS = "id, novel_id, content, version, created_at";

    private final JdbcTemplate jdbc;
    private final com.fasterxml.jackson.databind.ObjectMapper mapper;

    public StoryBibleRepository(JdbcTemplate jdbc, com.fasterxml.jackson.databind.ObjectMapper mapper) {
        this.jdbc = jdbc;
        this.mapper = mapper;
    }

    public int maxVersion(UUID novelId) {
        Integer max = jdbc.queryForObject(
                "SELECT COALESCE(MAX(version), 0) FROM story_bibles WHERE novel_id = ?",
                Integer.class, novelId);
        return max == null ? 0 : max;
    }

    /** 插入新版本：{@code version = 当前最大版本 + 1}。 */
    public StoryBible insert(UUID novelId, String contentJson) {
        UUID id = UUID.randomUUID();
        int nextVersion = maxVersion(novelId) + 1;
        jdbc.update("INSERT INTO story_bibles (id, novel_id, content, version, created_at) "
                        + "VALUES (?, ?, ?::jsonb, ?, now())",
                id, novelId, contentJson, nextVersion);
        return findById(id).orElseThrow(() -> new IllegalStateException("story_bibles insert 回读失败: " + id));
    }

    public Optional<StoryBible> findById(UUID id) {
        List<StoryBible> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM story_bibles WHERE id = ?",
                this::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 该小说当前最高版本设定集；无记录时为空。 */
    public Optional<StoryBible> findLatest(UUID novelId) {
        List<StoryBible> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM story_bibles WHERE novel_id = ? "
                        + "ORDER BY version DESC LIMIT 1",
                this::mapRow, novelId);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    private StoryBible mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new StoryBible(
                rs.getObject("id", UUID.class),
                rs.getObject("novel_id", UUID.class),
                parseContent(rs.getString("content")),
                rs.getInt("version"),
                rs.getObject("created_at", java.time.OffsetDateTime.class));
    }
    public List<StoryBible> findVersions(UUID novelId) {
        return jdbc.query("SELECT " + COLUMNS + " FROM story_bibles WHERE novel_id = ? ORDER BY version, created_at, id", this::mapRow, novelId);
    }
    private com.fasterxml.jackson.databind.JsonNode parseContent(String json) throws SQLException {
        try { return mapper.readTree(json); } catch (java.io.IOException e) { throw new SQLException("Invalid story bible JSON", e); }
    }
}
