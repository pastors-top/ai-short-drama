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
 * {@code exports} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p>导出行先以 {@code status = PENDING} 插入，渲染完成后由 {@link #updateResult} 回填
 * {@code status} / {@code output_ref} / {@code ffmpeg_params}。列表按 {@code created_at} 降序（最新在前）。
 */
@Repository
public class ExportRepository {

    private static final String COLUMNS = "id, timeline_id, format, output_ref, ffmpeg_params, status, created_at";

    /** 导出初始状态。 */
    public static final String STATUS_PENDING = "PENDING";

    /** 导出完成状态。 */
    public static final String STATUS_COMPLETED = "COMPLETED";

    private final JdbcTemplate jdbc;

    public ExportRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 插入一条导出记录，{@code status} 固定为 {@link #STATUS_PENDING}、产物与参数为空。 */
    public Export insert(UUID timelineId, String format) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO exports (id, timeline_id, format, status) VALUES (?, ?, ?, ?)",
                id, timelineId, format, STATUS_PENDING);
        return findById(id).orElseThrow(() -> new IllegalStateException("exports insert 回读失败: " + id));
    }

    public Optional<Export> findById(UUID id) {
        List<Export> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM exports WHERE id = ?",
                ExportRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 该时间线的全部导出记录，按 {@code created_at} 降序。 */
    public List<Export> findByTimelineId(UUID timelineId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM exports WHERE timeline_id = ? ORDER BY created_at DESC",
                ExportRepository::mapRow, timelineId);
    }

    /**
     * 回填渲染结果：{@code status} + {@code output_ref} + {@code ffmpeg_params}。
     *
     * <p>{@code ffmpegParams} 为 JSON 文本，写库时显式 {@code CAST(? AS JSONB)}，
     * 与 {@code video_generations.parameters} 的写法一致。
     */
    public Export updateResult(UUID id, String status, String outputRef, String ffmpegParams) {
        if (status == null || status.isBlank()) {
            throw new IllegalArgumentException("导出状态不能为空");
        }
        jdbc.update("UPDATE exports SET status = ?, output_ref = ?, ffmpeg_params = CAST(? AS JSONB) WHERE id = ?",
                status, outputRef, ffmpegParams, id);
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("exports updateResult 回读失败: " + id));
    }

    private static Export mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new Export(
                rs.getObject("id", UUID.class),
                rs.getObject("timeline_id", UUID.class),
                rs.getString("format"),
                rs.getString("output_ref"),
                rs.getString("ffmpeg_params"),
                rs.getString("status"),
                rs.getObject("created_at", OffsetDateTime.class));
    }
}
