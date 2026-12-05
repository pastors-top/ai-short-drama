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
 * {@code timeline_tracks} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p>轨道无版本语义：直接落行，读回按 {@code order_index} 升序。
 */
@Repository
public class TimelineTrackRepository {

    private static final String COLUMNS = "id, timeline_id, track_type, order_index, created_at";

    private final JdbcTemplate jdbc;

    public TimelineTrackRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 插入一条轨道。 */
    public TimelineTrack insert(UUID timelineId, String trackType, int orderIndex) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO timeline_tracks (" + COLUMNS + ") VALUES (?, ?, ?, ?, now())",
                id, timelineId, trackType, orderIndex);
        return findById(id).orElseThrow(() -> new IllegalStateException("timeline_tracks insert 回读失败: " + id));
    }

    public Optional<TimelineTrack> findById(UUID id) {
        List<TimelineTrack> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM timeline_tracks WHERE id = ?",
                TimelineTrackRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 该时间线的全部轨道，按 {@code order_index} 升序。 */
    public List<TimelineTrack> findByTimelineId(UUID timelineId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM timeline_tracks WHERE timeline_id = ? ORDER BY order_index ASC",
                TimelineTrackRepository::mapRow, timelineId);
    }

    private static TimelineTrack mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new TimelineTrack(
                rs.getObject("id", UUID.class),
                rs.getObject("timeline_id", UUID.class),
                rs.getString("track_type"),
                rs.getInt("order_index"),
                rs.getObject("created_at", OffsetDateTime.class));
    }
}
