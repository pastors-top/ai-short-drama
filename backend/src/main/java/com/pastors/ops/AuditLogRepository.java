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
 * {@code audit_logs} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p><b>只写不清</b>：只有 {@link #insert} 与两个查询，不提供 update / delete ——
 * 审计行一旦写入即不可变。
 *
 * <p>{@code detail} 列是 {@code JSONB}：写入时用 {@code CAST(? AS JSONB)}，
 * 读出时用 {@code detail::text} 取回 JSON 文本。
 */
@Repository
public class AuditLogRepository {

    private static final String COLUMNS =
            "id, entity_type, entity_id, action, detail::text AS detail, created_at";

    private final JdbcTemplate jdbc;

    public AuditLogRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /**
     * 追加一条审计行。
     *
     * @param entityType 被操作实体类型
     * @param entityId   被操作实体主键（可为 {@code null}）
     * @param action     动作名
     * @param detail     明细 JSON 文本（可为 {@code null}；调用方负责脱敏）
     */
    public AuditLog insert(String entityType, UUID entityId, String action, String detail) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO audit_logs (id, entity_type, entity_id, action, detail) "
                        + "VALUES (?, ?, ?, ?, CAST(? AS JSONB))",
                id, entityType, entityId, action, detail);
        return findById(id).orElseThrow(() -> new IllegalStateException("audit_logs insert 回读失败: " + id));
    }

    public Optional<AuditLog> findById(UUID id) {
        List<AuditLog> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM audit_logs WHERE id = ?",
                AuditLogRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 按实体类型查审计行（{@code created_at} 降序）。 */
    public List<AuditLog> findByEntityType(String entityType) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM audit_logs WHERE entity_type = ? ORDER BY created_at DESC",
                AuditLogRepository::mapRow, entityType);
    }

    /** 按实体主键查审计行（{@code created_at} 降序）。 */
    public List<AuditLog> findByEntityId(UUID entityId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM audit_logs WHERE entity_id = ? ORDER BY created_at DESC",
                AuditLogRepository::mapRow, entityId);
    }

    private static AuditLog mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new AuditLog(
                rs.getObject("id", UUID.class),
                rs.getString("entity_type"),
                rs.getObject("entity_id", UUID.class),
                rs.getString("action"),
                rs.getString("detail"),
                rs.getObject("created_at", OffsetDateTime.class));
    }
}
