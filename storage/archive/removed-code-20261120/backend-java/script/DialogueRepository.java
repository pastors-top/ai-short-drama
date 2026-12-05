package com.pastors.script;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/** {@code dialogues} 表的 JdbcTemplate 访问（无 JPA）。 */
@Repository
public class DialogueRepository {

    private static final String COLUMNS = "id, scene_id, character_id, line, order_index, created_at";

    private final JdbcTemplate jdbc;

    public DialogueRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 插入一行并返回落库后的实体（时间戳以库为准，回读取出）。 */
    public Dialogue insert(UUID sceneId, UUID characterId, String line, int orderIndex) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO dialogues (" + COLUMNS + ") VALUES (?, ?, ?, ?, ?, now())",
                id, sceneId, characterId, line, orderIndex);
        return findById(id).orElseThrow(() -> new IllegalStateException("dialogues insert 回读失败: " + id));
    }

    public Optional<Dialogue> findById(UUID id) {
        List<Dialogue> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM dialogues WHERE id = ?",
                DialogueRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 该场次的全部对白，按 {@code order_index} 升序。 */
    public List<Dialogue> findBySceneId(UUID sceneId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM dialogues WHERE scene_id = ? ORDER BY order_index ASC",
                DialogueRepository::mapRow, sceneId);
    }

    private static Dialogue mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new Dialogue(
                rs.getObject("id", UUID.class),
                rs.getObject("scene_id", UUID.class),
                rs.getObject("character_id", UUID.class),
                rs.getString("line"),
                rs.getInt("order_index"),
                rs.getObject("created_at", java.time.OffsetDateTime.class));
    }
}
