package com.pastors.script;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/** {@code scripts} 表的 JdbcTemplate 访问（无 JPA）。 */
@Repository
public class ScriptRepository {

    private static final String COLUMNS = "id, novel_id, title, version, created_at";

    private final JdbcTemplate jdbc;

    public ScriptRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 插入一行并返回落库后的实体（时间戳以库为准，回读取出）。 */
    public Script insert(UUID novelId, String title, int version) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO scripts (" + COLUMNS + ") VALUES (?, ?, ?, ?, now())",
                id, novelId, title, version);
        return findById(id).orElseThrow(() -> new IllegalStateException("scripts insert 回读失败: " + id));
    }

    public Optional<Script> findById(UUID id) {
        List<Script> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM scripts WHERE id = ?",
                ScriptRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 该小说下的全部剧本，按创建时间升序。 */
    public List<Script> findByNovelId(UUID novelId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM scripts WHERE novel_id = ? ORDER BY created_at ASC",
                ScriptRepository::mapRow, novelId);
    }

    private static Script mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new Script(
                rs.getObject("id", UUID.class),
                rs.getObject("novel_id", UUID.class),
                rs.getString("title"),
                rs.getInt("version"),
                rs.getObject("created_at", java.time.OffsetDateTime.class));
    }
}
