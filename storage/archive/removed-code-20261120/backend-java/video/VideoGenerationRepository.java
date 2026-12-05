package com.pastors.video;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import com.pastors.generation.TaskState;

/**
 * {@code video_generations} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p>任务行先以 {@link TaskState#CREATED} 插入，之后由 {@link #updateState} 沿状态机推进；
 * 每次转移都先用 {@link TaskState#canTransition} 校验合法性，非法转移抛 {@link IllegalStateException}
 * 且不写库。列表按 {@code created_at} 降序（最新在前）。
 */
@Repository
public class VideoGenerationRepository {

    private static final String COLUMNS = "id, prompt, duration_ms, resolution, parameters, task_state, "
            + "model_key, asset_ref, vram_peak_mb, cost_cents, created_at, started_at, finished_at";

    private final JdbcTemplate jdbc;

    public VideoGenerationRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 插入一条任务记录，{@code task_state} 固定为 {@link TaskState#CREATED}、{@code started_at/finished_at} 为空。 */
    public VideoGeneration insert(
            String prompt,
            long durationMs,
            String resolution,
            String parameters,
            String modelKey) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO video_generations (id, prompt, duration_ms, resolution, parameters, "
                        + "task_state, model_key) "
                        + "VALUES (?, ?, ?, ?, CAST(? AS JSONB), ?, ?)",
                id, prompt, durationMs, resolution, parameters, TaskState.CREATED.name(), modelKey);
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("video_generations insert 回读失败: " + id));
    }

    public Optional<VideoGeneration> findById(UUID id) {
        List<VideoGeneration> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM video_generations WHERE id = ?",
                VideoGenerationRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 全部任务，按 {@code created_at} 降序。 */
    public List<VideoGeneration> findAll() {
        return jdbc.query("SELECT " + COLUMNS + " FROM video_generations ORDER BY created_at DESC",
                VideoGenerationRepository::mapRow);
    }

    /**
     * 推进任务状态（状态机校验后写库）。
     *
     * <p>先读当前状态，再用 {@link TaskState#canTransition} 判定 {@code src -> state}；
     * 不合法直接抛 {@link IllegalStateException}，不做任何写操作。
     * {@code startedAt} / {@code finishedAt} 传 {@code null} 表示该列保持原值不变。
     *
     * @throws IllegalStateException 任务不存在或状态转移非法
     */
    public VideoGeneration updateState(
            UUID id, TaskState state, OffsetDateTime startedAt, OffsetDateTime finishedAt) {
        if (state == null) {
            throw new IllegalArgumentException("目标状态不能为空");
        }
        VideoGeneration current = findById(id)
                .orElseThrow(() -> new IllegalStateException("视频任务不存在: " + id));
        TaskState src = current.taskState();
        if (!TaskState.canTransition(src, state)) {
            throw new IllegalStateException("视频任务状态转移非法: " + src + " -> " + state + " (id=" + id + ")");
        }
        jdbc.update("UPDATE video_generations SET task_state = ?, "
                        + "started_at = COALESCE(?, started_at), "
                        + "finished_at = COALESCE(?, finished_at) "
                        + "WHERE id = ?",
                state.name(), startedAt, finishedAt, id);
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("video_generations updateState 回读失败: " + id));
    }

    /** 回填产物引用 / 显存峰值 / 计费（不改状态）。 */
    public VideoGeneration updateResult(UUID id, String assetRef, Integer vramPeakMb, Integer costCents) {
        jdbc.update("UPDATE video_generations SET asset_ref = ?, vram_peak_mb = ?, cost_cents = ? WHERE id = ?",
                assetRef, vramPeakMb, costCents, id);
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("video_generations updateResult 回读失败: " + id));
    }

    private static VideoGeneration mapRow(ResultSet rs, int rowNum) throws SQLException {
        String stateText = rs.getString("task_state");
        TaskState state = stateText == null ? null : TaskState.valueOf(stateText.trim().toUpperCase());
        return new VideoGeneration(
                rs.getObject("id", UUID.class),
                rs.getString("prompt"),
                rs.getLong("duration_ms"),
                rs.getString("resolution"),
                rs.getString("parameters"),
                state,
                rs.getString("model_key"),
                rs.getString("asset_ref"),
                rs.getObject("vram_peak_mb", Integer.class),
                rs.getObject("cost_cents", Integer.class),
                rs.getObject("created_at", OffsetDateTime.class),
                rs.getObject("started_at", OffsetDateTime.class),
                rs.getObject("finished_at", OffsetDateTime.class));
    }
}
