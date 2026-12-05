package com.pastors.novel;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/** {@code character_relationships} 表的 JdbcTemplate 访问（无 JPA）。 */
@Repository
public class CharacterRelationshipRepository {

    private static final String COLUMNS =
            "id, novel_id, character_a_id, character_b_id, relationship_type, created_at";

    private final JdbcTemplate jdbc;

    public CharacterRelationshipRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public CharacterRelationship insert(
            UUID novelId, UUID characterAId, UUID characterBId, String relationshipType) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO character_relationships (" + COLUMNS + ") VALUES (?, ?, ?, ?, ?, now())",
                id, novelId, characterAId, characterBId, relationshipType);
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("character_relationships insert 回读失败: " + id));
    }

    public Optional<CharacterRelationship> findById(UUID id) {
        List<CharacterRelationship> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM character_relationships WHERE id = ?",
                CharacterRelationshipRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    public List<CharacterRelationship> findByNovelId(UUID novelId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM character_relationships WHERE novel_id = ? "
                        + "ORDER BY created_at ASC",
                CharacterRelationshipRepository::mapRow, novelId);
    }

    private static CharacterRelationship mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new CharacterRelationship(
                rs.getObject("id", UUID.class),
                rs.getObject("novel_id", UUID.class),
                rs.getObject("character_a_id", UUID.class),
                rs.getObject("character_b_id", UUID.class),
                rs.getString("relationship_type"),
                rs.getObject("created_at", java.time.OffsetDateTime.class));
    }
}
