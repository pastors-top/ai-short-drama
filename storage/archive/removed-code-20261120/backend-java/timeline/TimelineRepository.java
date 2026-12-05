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
 * {@code timelines} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p>版本追踪语义与 novel 模块章节一致：每次保存都 {@code INSERT} 新行、
 * {@code version = 该剧本当前最大版本 + 1}，旧行一律保留可读，不删除、不覆盖。
 */
@Repository
public class TimelineRepository {

    private static final String COLUMNS = "id, script_id, name, version, created_at";

    private final JdbcTemplate jdbc;

    public TimelineRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 该剧本当前最大版本号；无历史时返回 0（下一个版本即为 1）。 */
    public int maxVersion(UUID scriptId) {
        Integer max = jdbc.queryForObject(
                "SELECT COALESCE(MAX(version), 0) FROM timelines WHERE script_id = ?",
                Integer.class, scriptId);
        return max == null ? 0 : max;
    }

    /**
     * 插入新版本：{@code version = 当前最大版本 + 1}，旧版本行不删除、不覆盖。
     */
    public Timeline insert(UUID scriptId, String name) {
        UUID id = UUID.randomUUID();
        int nextVersion = maxVersion(scriptId) + 1;
        jdbc.update("INSERT INTO timelines (" + COLUMNS + ") VALUES (?, ?, ?, ?, now())",
                id, scriptId, name, nextVersion);
        return findById(id).orElseThrow(() -> new IllegalStateException("timelines insert 回读失败: " + id));
    }

    public Optional<Timeline> findById(UUID id) {
        List<Timeline> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM timelines WHERE id = ?",
                TimelineRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 该剧本的全部版本行，按 {@code version} 升序。 */
    public List<Timeline> findByScriptId(UUID scriptId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM timelines WHERE script_id = ? ORDER BY version ASC",
                TimelineRepository::mapRow, scriptId);
    }

    /** 全量版本历史，按 {@code version} 升序（含所有旧版本，均可读）。 */
    public List<Timeline> findVersions(UUID scriptId) {
        return findByScriptId(scriptId);
    }

    private static Timeline mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new Timeline(
                rs.getObject("id", UUID.class),
                rs.getObject("script_id", UUID.class),
                rs.getString("name"),
                rs.getInt("version"),
                rs.getObject("created_at", OffsetDateTime.class));
    }
}
