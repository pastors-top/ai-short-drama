package com.pastors.novel;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/** {@code novels} 表的 JdbcTemplate 访问（无 JPA）。 */
@Repository
public class NovelRepository {

    private static final String COLUMNS = "id, project_id, name, created_at, updated_at";

    private final JdbcTemplate jdbc;

    public NovelRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 插入一行并返回落库后的实体（时间戳以库为准，回读取出）。 */
    public Novel insert(UUID projectId, String name) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO novels (" + COLUMNS + ") VALUES (?, ?, ?, now(), now())",
                id, projectId, name);
        return findById(id).orElseThrow(() -> new IllegalStateException("novels insert 回读失败: " + id));
    }

    public Optional<Novel> findById(UUID id) {
        List<Novel> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM novels WHERE id = ?",
                NovelRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    public List<Novel> findAll(UUID projectId) {
        return jdbc.query("SELECT " + COLUMNS + " FROM novels WHERE project_id = ? ORDER BY created_at ASC",
                NovelRepository::mapRow, projectId);
    }

    private static Novel mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new Novel(
                rs.getObject("id", UUID.class),
                rs.getObject("project_id", UUID.class),
                rs.getString("name"),
                rs.getObject("created_at", java.time.OffsetDateTime.class),
                rs.getObject("updated_at", java.time.OffsetDateTime.class));
    }
}
