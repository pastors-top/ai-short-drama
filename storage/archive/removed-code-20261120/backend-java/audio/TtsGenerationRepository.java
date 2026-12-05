package com.pastors.audio;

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
 * {@code tts_generations} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p>任务行先以 {@link TaskState#CREATED} 插入，之后由 {@link #updateState} 沿状态机推进；
 * 每次转移都先用 {@link TaskState#canTransition} 校验合法性，非法转移抛 {@link IllegalStateException}
 * 且不写库。列表按 {@code created_at} 降序（最新在前）。
 */
@Repository
public class TtsGenerationRepository {

    private static final String COLUMNS = "id, voice_profile_id, text, audio_ref, task_state, created_at";

    private final JdbcTemplate jdbc;

    public TtsGenerationRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 插入一条合成任务记录，{@code task_state} 固定为 {@link TaskState#CREATED}、{@code audio_ref} 为空。 */
    public TtsGeneration insert(UUID voiceProfileId, String text) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO tts_generations (id, voice_profile_id, text, task_state) VALUES (?, ?, ?, ?)",
                id, voiceProfileId, text, TaskState.CREATED.name());
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("tts_generations insert 回读失败: " + id));
    }

    public Optional<TtsGeneration> findById(UUID id) {
        List<TtsGeneration> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM tts_generations WHERE id = ?",
                TtsGenerationRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 全部合成任务，按 {@code created_at} 降序。 */
    public List<TtsGeneration> findAll() {
        return jdbc.query("SELECT " + COLUMNS + " FROM tts_generations ORDER BY created_at DESC",
                TtsGenerationRepository::mapRow);
    }

    /**
     * 推进任务状态（状态机校验后写库）。
     *
     * <p>先读当前状态，再用 {@link TaskState#canTransition} 判定 {@code src -> state}；
     * 不合法直接抛 {@link IllegalStateException}，不做任何写操作。
     *
     * @throws IllegalStateException 任务不存在或状态转移非法
     */
    public TtsGeneration updateState(UUID id, TaskState state) {
        if (state == null) {
            throw new IllegalArgumentException("目标状态不能为空");
        }
        TtsGeneration current = findById(id)
                .orElseThrow(() -> new IllegalStateException("配音任务不存在: " + id));
        TaskState src = current.taskState();
        if (!TaskState.canTransition(src, state)) {
            throw new IllegalStateException("配音任务状态转移非法: " + src + " -> " + state + " (id=" + id + ")");
        }
        jdbc.update("UPDATE tts_generations SET task_state = ? WHERE id = ?", state.name(), id);
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("tts_generations updateState 回读失败: " + id));
    }

    /** 回填音频产物引用（不改状态）。 */
    public TtsGeneration updateResult(UUID id, String audioRef) {
        jdbc.update("UPDATE tts_generations SET audio_ref = ? WHERE id = ?", audioRef, id);
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("tts_generations updateResult 回读失败: " + id));
    }

    private static TtsGeneration mapRow(ResultSet rs, int rowNum) throws SQLException {
        String stateText = rs.getString("task_state");
        TaskState state = stateText == null ? null : TaskState.valueOf(stateText.trim().toUpperCase());
        return new TtsGeneration(
                rs.getObject("id", UUID.class),
                rs.getObject("voice_profile_id", UUID.class),
                rs.getString("text"),
                rs.getString("audio_ref"),
                state,
                rs.getObject("created_at", OffsetDateTime.class));
    }
}
