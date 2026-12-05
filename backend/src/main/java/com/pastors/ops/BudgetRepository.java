package com.pastors.ops;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * {@code budgets} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p><b>只追加不覆盖</b>：{@link #insert} 每次落一行新预算行，旧行保留；
 * {@link #findLatest} 取 {@code created_at} 最新的一行即当前生效预算。
 */
@Repository
public class BudgetRepository {

    private static final String COLUMNS = "id, project_id, limit_cents, currency, created_at";

    private final JdbcTemplate jdbc;

    public BudgetRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /**
     * 插入一条预算记录（不覆盖同项目旧行）。
     *
     * @param projectId  所属项目（可为 {@code null}）
     * @param limitCents 预算上限，单位「分」
     */
    public Budget insert(UUID projectId, int limitCents) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO budgets (id, project_id, limit_cents) VALUES (?, ?, ?)",
                id, projectId, limitCents);
        return findById(id).orElseThrow(() -> new IllegalStateException("budgets insert 回读失败: " + id));
    }

    public Optional<Budget> findById(UUID id) {
        List<Budget> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM budgets WHERE id = ?",
                BudgetRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 按项目查全部预算行（{@code created_at} 降序，最新在前）。 */
    public List<Budget> findByProjectId(UUID projectId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM budgets WHERE project_id = ? ORDER BY created_at DESC",
                BudgetRepository::mapRow, projectId);
    }

    /** 取该项目当前生效预算（{@code created_at} 最新的一行）；无预算返回 {@link Optional#empty()}。 */
    public Optional<Budget> findLatest(UUID projectId) {
        List<Budget> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM budgets WHERE project_id = ? "
                        + "ORDER BY created_at DESC, id DESC LIMIT 1",
                BudgetRepository::mapRow, projectId);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    private static Budget mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new Budget(
                rs.getObject("id", UUID.class),
                rs.getObject("project_id", UUID.class),
                rs.getInt("limit_cents"),
                rs.getString("currency"),
                rs.getObject("created_at", OffsetDateTime.class));
    }
}
