package com.pastors.novel;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * {@code novel_chapters} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p>版本追踪语义：章节每次修改都 {@code INSERT} 新行、{@code version = 当前最大版本 + 1}，
 * 旧行一律保留可读，「最新版本」= 该小说下 {@code version} 最大的若干行中，
 * 按 {@code title} 归并后的每章最后一行。
 */
@Repository
public class NovelChapterRepository {

    private static final String COLUMNS = "id, chapter_id, novel_id, title, content, version, created_at";

    private final JdbcTemplate jdbc;

    public NovelChapterRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 当前最大版本号；无历史时返回 0（下一个版本即为 1）。 */
    public int maxVersion(UUID novelId) {
        Integer max = jdbc.queryForObject(
                "SELECT COALESCE(MAX(version), 0) FROM novel_chapters WHERE novel_id = ?",
                Integer.class, novelId);
        return max == null ? 0 : max;
    }

    /**
     * 插入新版本：{@code version = 当前最大版本 + 1}，旧版本行不删除、不覆盖。
     */
    public NovelChapter insert(UUID novelId, UUID chapterId, String title, String content) {
        UUID id = UUID.randomUUID();
        UUID stableId = chapterId == null ? id : chapterId;
        if (chapterId != null && jdbc.queryForObject("SELECT count(*) FROM novel_chapters WHERE novel_id = ? AND chapter_id = ?", Integer.class, novelId, stableId) == 0)
            throw new org.springframework.web.server.ResponseStatusException(org.springframework.http.HttpStatus.NOT_FOUND, "Chapter not found");
        Integer next = jdbc.queryForObject("SELECT COALESCE(MAX(version), 0) + 1 FROM novel_chapters WHERE novel_id = ? AND chapter_id = ?", Integer.class, novelId, stableId);
        jdbc.update("INSERT INTO novel_chapters (" + COLUMNS + ") VALUES (?, ?, ?, ?, ?, ?, now())", id, stableId, novelId, title, content, next);
        return findById(id).orElseThrow();
    }

    public Optional<NovelChapter> findById(UUID id) {
        List<NovelChapter> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM novel_chapters WHERE id = ?",
                NovelChapterRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 该小说当前最高版本的那一行；无章节时为空。 */
    public Optional<NovelChapter> findLatestByNovelId(UUID novelId) {
        List<NovelChapter> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM novel_chapters WHERE novel_id = ? "
                        + "ORDER BY version DESC LIMIT 1",
                NovelChapterRepository::mapRow, novelId);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 全量版本历史，按 {@code version} 升序（含所有旧版本，均可读）。 */
    public List<NovelChapter> findVersions(UUID novelId, UUID chapterId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM novel_chapters WHERE novel_id = ? AND chapter_id = ? "
                        + "ORDER BY version ASC",
                NovelChapterRepository::mapRow, novelId, chapterId);
    }

    /** 该小说的全部版本行，按 {@code version} 升序。 */
    public List<NovelChapter> findAllVersions(UUID novelId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM novel_chapters WHERE novel_id = ? ORDER BY version ASC",
                NovelChapterRepository::mapRow, novelId);
    }

    /** 该小说每个 chapter_id 的最新版本行（每章一行，version 取最大），按 chapter_id 升序。 */
    public List<NovelChapter> findLatestPerChapter(UUID novelId) {
        return jdbc.query(
                "SELECT DISTINCT ON (chapter_id) " + COLUMNS + " FROM novel_chapters WHERE novel_id = ? ORDER BY chapter_id, version DESC",
                NovelChapterRepository::mapRow, novelId);
    }

    private static NovelChapter mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new NovelChapter(
                rs.getObject("id", UUID.class),
                rs.getObject("chapter_id", UUID.class),
                rs.getObject("novel_id", UUID.class),
                rs.getString("title"),
                rs.getString("content"),
                rs.getInt("version"),
                rs.getObject("created_at", java.time.OffsetDateTime.class));
    }
}
