package com.pastors.script;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/** {@code scenes} 表的 JdbcTemplate 访问（无 JPA）。 */
@Repository
public class SceneRepository {

    private static final String COLUMNS = "id, episode_id, scene_number, title, content, version, created_at";

    private final JdbcTemplate jdbc;

    public SceneRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 插入一行并返回落库后的实体（时间戳以库为准，回读取出）。 */
    public Scene insert(UUID episodeId, int sceneNumber, String title, String content, int version) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO scenes (" + COLUMNS + ") VALUES (?, ?, ?, ?, ?, ?, now())",
                id, episodeId, sceneNumber, title, content, version);
        return findById(id).orElseThrow(() -> new IllegalStateException("scenes insert 回读失败: " + id));
    }

    public Optional<Scene> findById(UUID id) {
        List<Scene> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM scenes WHERE id = ?",
                SceneRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 该分集的全部场次，按 {@code scene_number} 升序。 */
    public List<Scene> findByEpisodeId(UUID episodeId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM scenes WHERE episode_id = ? ORDER BY scene_number ASC",
                SceneRepository::mapRow, episodeId);
    }

    private static Scene mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new Scene(
                rs.getObject("id", UUID.class),
                rs.getObject("episode_id", UUID.class),
                rs.getInt("scene_number"),
                rs.getString("title"),
                rs.getString("content"),
                rs.getInt("version"),
                rs.getObject("created_at", java.time.OffsetDateTime.class));
    }
}
