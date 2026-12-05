package com.pastors.ops;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * {@code cost_records} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p><b>金额是整数分</b>：{@code amount_cents} 读写作 {@code int}，不经过浮点。
 *
 * <p><b>对账在这里做分组聚合</b>：{@link #sumByKind} 用一条 {@code GROUP BY kind} 的 SQL
 * 返回「kind -> 总额（分）」，不在 Java 侧拉全表再累加，避免大表内存放大。
 */
@Repository
public class CostRecordRepository {

    private static final String COLUMNS =
            "id, project_id, kind, amount_cents, currency, task_ref, created_at";

    private final JdbcTemplate jdbc;

    public CostRecordRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /**
     * 插入一条成本记录。
     *
     * @param projectId   所属项目（可为 {@code null}）
     * @param kind        记账类型（ESTIMATED / ACTUAL / RETRY / FAILED）
     * @param amountCents 金额，单位「分」
     * @param taskRef     关联任务引用（可为 {@code null}）
     */
    public CostRecord insert(UUID projectId, String kind, int amountCents, String taskRef) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO cost_records (id, project_id, kind, amount_cents, task_ref) "
                        + "VALUES (?, ?, ?, ?, ?)",
                id, projectId, kind, amountCents, taskRef);
        return findById(id).orElseThrow(() -> new IllegalStateException("cost_records insert 回读失败: " + id));
    }

    public Optional<CostRecord> findById(UUID id) {
        List<CostRecord> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM cost_records WHERE id = ?",
                CostRecordRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 按项目查全部成本记录（{@code created_at} 降序）。 */
    public List<CostRecord> findByProjectId(UUID projectId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM cost_records WHERE project_id = ? ORDER BY created_at DESC",
                CostRecordRepository::mapRow, projectId);
    }

    /** 按项目 + kind 查成本记录（{@code created_at} 降序）。 */
    public List<CostRecord> findByProjectIdAndKind(UUID projectId, String kind) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM cost_records WHERE project_id = ? AND kind = ? "
                        + "ORDER BY created_at DESC",
                CostRecordRepository::mapRow, projectId, kind);
    }

    /**
     * 按项目对账：一条 {@code GROUP BY kind} 聚合，返回 kind -> 总额（分）。
     *
     * <p>返回顺序按 kind 升序固定（{@link LinkedHashMap}），便于调用方对比与断言。
     */
    public Map<String, Integer> sumByKind(UUID projectId) {
        Map<String, Integer> out = new LinkedHashMap<>();
        jdbc.query("SELECT kind, COALESCE(SUM(amount_cents), 0) AS total_cents FROM cost_records "
                        + "WHERE project_id = ? GROUP BY kind ORDER BY kind ASC",
                (ResultSet rs) -> {
                    out.put(rs.getString("kind"), rs.getInt("total_cents"));
                }, projectId);
        return out;
    }

    private static CostRecord mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new CostRecord(
                rs.getObject("id", UUID.class),
                rs.getObject("project_id", UUID.class),
                rs.getString("kind"),
                rs.getInt("amount_cents"),
                rs.getString("currency"),
                rs.getString("task_ref"),
                rs.getObject("created_at", OffsetDateTime.class));
    }
}
