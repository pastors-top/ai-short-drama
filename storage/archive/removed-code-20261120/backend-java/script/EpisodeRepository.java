package com.pastors.script;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/** {@code episodes} 表的 JdbcTemplate 访问（无 JPA）。 */
@Repository
public class EpisodeRepository {

    private static final String COLUMNS = "id, script_id, episode_number, title, version, created_at";

    private final JdbcTemplate jdbc;

    public EpisodeRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 插入一行并返回落库后的实体（时间戳以库为准，回读取出）。 */
    public Episode insert(UUID scriptId, int episodeNumber, String title, int version) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO episodes (" + COLUMNS + ") VALUES (?, ?, ?, ?, ?, now())",
                id, scriptId, episodeNumber, title, version);
        return findById(id).orElseThrow(() -> new IllegalStateException("episodes insert 回读失败: " + id));
    }

    public Optional<Episode> findById(UUID id) {
        List<Episode> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM episodes WHERE id = ?",
                EpisodeRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 该剧本的全部分集，按 {@code episode_number} 升序。 */
    public List<Episode> findByScriptId(UUID scriptId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM episodes WHERE script_id = ? ORDER BY episode_number ASC",
                EpisodeRepository::mapRow, scriptId);
    }

    private static Episode mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new Episode(
                rs.getObject("id", UUID.class),
                rs.getObject("script_id", UUID.class),
                rs.getInt("episode_number"),
                rs.getString("title"),
                rs.getInt("version"),
                rs.getObject("created_at", java.time.OffsetDateTime.class));
    }
}
