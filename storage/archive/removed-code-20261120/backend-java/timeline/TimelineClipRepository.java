package com.pastors.timeline;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * {@code timeline_clips} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p>片段无版本语义：直接落行，读回按 {@code order_index} 升序。
 */
@Repository
public class TimelineClipRepository {

    private static final String COLUMNS = "id, track_id, asset_ref, start_ms, end_ms, order_index, created_at";

    private final JdbcTemplate jdbc;

    public TimelineClipRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 插入一条片段。 */
    public TimelineClip insert(UUID trackId, String assetRef, int startMs, int endMs, int orderIndex) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO timeline_clips (" + COLUMNS + ") VALUES (?, ?, ?, ?, ?, ?, now())",
                id, trackId, assetRef, startMs, endMs, orderIndex);
        return findById(id).orElseThrow(() -> new IllegalStateException("timeline_clips insert 回读失败: " + id));
    }

    public Optional<TimelineClip> findById(UUID id) {
        List<TimelineClip> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM timeline_clips WHERE id = ?",
                TimelineClipRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 该轨道的全部片段，按 {@code order_index} 升序。 */
    public List<TimelineClip> findByTrackId(UUID trackId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM timeline_clips WHERE track_id = ? ORDER BY order_index ASC",
                TimelineClipRepository::mapRow, trackId);
    }

    private static TimelineClip mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new TimelineClip(
                rs.getObject("id", UUID.class),
                rs.getObject("track_id", UUID.class),
                rs.getString("asset_ref"),
                rs.getInt("start_ms"),
                rs.getInt("end_ms"),
                rs.getInt("order_index"),
                rs.getObject("created_at", OffsetDateTime.class));
    }
}
