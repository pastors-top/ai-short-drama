package com.pastors.novel;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/** {@code characters} 表的 JdbcTemplate 访问（无 JPA）。 */
@Repository
public class CharacterRepository {

    private static final String COLUMNS = "id, novel_id, name, description, created_at";

    private final JdbcTemplate jdbc;

    public CharacterRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public Character insert(UUID novelId, String name, String description) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO characters (" + COLUMNS + ") VALUES (?, ?, ?, ?, now())",
                id, novelId, name, description);
        return findById(id).orElseThrow(() -> new IllegalStateException("characters insert 回读失败: " + id));
    }

    public java.util.Optional<Character> findById(UUID id) {
        List<Character> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM characters WHERE id = ?",
                CharacterRepository::mapRow, id);
        return rows.isEmpty() ? java.util.Optional.empty() : java.util.Optional.of(rows.get(0));
    }

    public List<Character> findByNovelId(UUID novelId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM characters WHERE novel_id = ? ORDER BY created_at ASC",
                CharacterRepository::mapRow, novelId);
    }

    private static Character mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new Character(
                rs.getObject("id", UUID.class),
                rs.getObject("novel_id", UUID.class),
                rs.getString("name"),
                rs.getString("description"),
                rs.getObject("created_at", java.time.OffsetDateTime.class));
    }
}
