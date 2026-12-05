package com.pastors.audio;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * {@code subtitle_cues} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p>插入后立即回读整行；按场景查询结果按 {@code order_index} 升序（字幕展示顺序）。
 */
@Repository
public class SubtitleCueRepository {

    private static final String COLUMNS =
            "id, scene_id, start_ms, end_ms, text, speaker_character_id, order_index, created_at";

    private final JdbcTemplate jdbc;

    public SubtitleCueRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /**
     * 插入一条字幕段落并回读。
     *
     * @param sceneId            所属场景主键，不可为空
     * @param startMs            起始时间（毫秒）
     * @param endMs              结束时间（毫秒）
     * @param text               字幕正文，不可为空
     * @param speakerCharacterId 说话角色主键，不可为空
     * @param orderIndex         场景内顺序
     */
    public SubtitleCue insert(
            UUID sceneId, int startMs, int endMs, String text, UUID speakerCharacterId, int orderIndex) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO subtitle_cues (id, scene_id, start_ms, end_ms, text, "
                        + "speaker_character_id, order_index) VALUES (?, ?, ?, ?, ?, ?, ?)",
                id, sceneId, startMs, endMs, text, speakerCharacterId, orderIndex);
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("subtitle_cues insert 回读失败: " + id));
    }

    public Optional<SubtitleCue> findById(UUID id) {
        List<SubtitleCue> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM subtitle_cues WHERE id = ?",
                SubtitleCueRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 某场景的全部字幕段落，按 {@code order_index} 升序。 */
    public List<SubtitleCue> findBySceneId(UUID sceneId) {
        return jdbc.query("SELECT " + COLUMNS + " FROM subtitle_cues WHERE scene_id = ? "
                        + "ORDER BY order_index ASC",
                SubtitleCueRepository::mapRow, sceneId);
    }

    private static SubtitleCue mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new SubtitleCue(
                rs.getObject("id", UUID.class),
                rs.getObject("scene_id", UUID.class),
                rs.getInt("start_ms"),
                rs.getInt("end_ms"),
                rs.getString("text"),
                rs.getObject("speaker_character_id", UUID.class),
                rs.getInt("order_index"),
                rs.getObject("created_at", OffsetDateTime.class));
    }
}
