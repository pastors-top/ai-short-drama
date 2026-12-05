package com.pastors.script;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/** {@code shots} 表的 JdbcTemplate 访问（无 JPA）。 */
@Repository
public class ShotRepository {

    private static final String COLUMNS =
            "id, scene_id, shot_number, shot_type, camera, action, duration_ms, created_at";

    private final JdbcTemplate jdbc;

    public ShotRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 插入一行并返回落库后的实体（时间戳以库为准，回读取出）。 */
    public Shot insert(UUID sceneId, int shotNumber, String shotType, String camera,
            String action, int durationMs) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO shots (" + COLUMNS + ") VALUES (?, ?, ?, ?, ?, ?, ?, now())",
                id, sceneId, shotNumber, shotType, camera, action, durationMs);
        return findById(id).orElseThrow(() -> new IllegalStateException("shots insert 回读失败: " + id));
    }

    public Optional<Shot> findById(UUID id) {
        List<Shot> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM shots WHERE id = ?",
                ShotRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 该场次的全部镜头卡，按 {@code shot_number} 升序。 */
    public List<Shot> findBySceneId(UUID sceneId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM shots WHERE scene_id = ? ORDER BY shot_number ASC",
                ShotRepository::mapRow, sceneId);
    }

    private static Shot mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new Shot(
                rs.getObject("id", UUID.class),
                rs.getObject("scene_id", UUID.class),
                rs.getInt("shot_number"),
                rs.getString("shot_type"),
                rs.getString("camera"),
                rs.getString("action"),
                rs.getInt("duration_ms"),
                rs.getObject("created_at", java.time.OffsetDateTime.class));
    }
}
