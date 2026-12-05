package com.pastors.script;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/** {@code storyboards} 表的 JdbcTemplate 访问（无 JPA）。 */
@Repository
public class StoryboardRepository {

    private static final String COLUMNS = "id, shot_id, image_ref, prompt, version, created_at";

    private final JdbcTemplate jdbc;

    public StoryboardRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 插入一行并返回落库后的实体（时间戳以库为准，回读取出）。 */
    public Storyboard insert(UUID shotId, String imageRef, String prompt, int version) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO storyboards (" + COLUMNS + ") VALUES (?, ?, ?, ?, ?, now())",
                id, shotId, imageRef, prompt, version);
        return findById(id).orElseThrow(() -> new IllegalStateException("storyboards insert 回读失败: " + id));
    }

    public Optional<Storyboard> findById(UUID id) {
        List<Storyboard> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM storyboards WHERE id = ?",
                StoryboardRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 该镜头的全部分镜行，按 {@code version} 升序。 */
    public List<Storyboard> findByShotId(UUID shotId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM storyboards WHERE shot_id = ? ORDER BY version ASC",
                StoryboardRepository::mapRow, shotId);
    }

    private static Storyboard mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new Storyboard(
                rs.getObject("id", UUID.class),
                rs.getObject("shot_id", UUID.class),
                rs.getString("image_ref"),
                rs.getString("prompt"),
                rs.getInt("version"),
                rs.getObject("created_at", java.time.OffsetDateTime.class));
    }
}
