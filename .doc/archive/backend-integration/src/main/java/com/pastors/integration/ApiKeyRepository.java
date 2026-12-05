package com.pastors.integration;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

/**
 * {@code api_keys} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p><b>只存摘要</b>：{@link #insert} 收的 {@code keyHash} 是明文 key 的 SHA-256 摘要，
 * 本类不收、不存、不回读明文 key —— 表中没有明文 key 列。
 * 吊销为软删：只回填 {@code revoked_at}，行保留可读。
 */
@Repository
public class ApiKeyRepository {

    private static final String COLUMNS = "id, name, key_hash, created_at, revoked_at";

    private final JdbcTemplate jdbc;

    public ApiKeyRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /**
     * 插入一条 key 记录。
     *
     * @param name    key 用途名称
     * @param keyHash 明文 key 的 SHA-256 摘要（小写十六进制）
     */
    public ApiKey insert(String name, String keyHash) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO api_keys (id, name, key_hash) VALUES (?, ?, ?)",
                id, name, keyHash);
        return findById(id).orElseThrow(() -> new IllegalStateException("api_keys insert 回读失败: " + id));
    }

    public Optional<ApiKey> findById(UUID id) {
        List<ApiKey> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM api_keys WHERE id = ?",
                ApiKeyRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 按摘要查 key（校验时用：把来方明文算成摘要再查，库里不存明文）。 */
    public Optional<ApiKey> findByKeyHash(String keyHash) {
        List<ApiKey> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM api_keys WHERE key_hash = ?",
                ApiKeyRepository::mapRow, keyHash);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 全部 key 记录，按 {@code created_at} 降序（最新在前）。 */
    public List<ApiKey> findAll() {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM api_keys ORDER BY created_at DESC",
                ApiKeyRepository::mapRow);
    }

    /**
     * 吊销一条 key：回填 {@code revoked_at = now()}（软删，行保留）。
     *
     * @throws IllegalStateException 主键不存在
     */
    public ApiKey revoke(UUID id) {
        int rows = jdbc.update("UPDATE api_keys SET revoked_at = now() WHERE id = ? AND revoked_at IS NULL", id);
        if (rows == 0) {
            ApiKey existing = findById(id)
                    .orElseThrow(() -> new IllegalStateException("API Key 不存在: " + id));
            return existing;
        }
        return findById(id).orElseThrow(() -> new IllegalStateException("api_keys revoke 回读失败: " + id));
    }

    private static ApiKey mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new ApiKey(
                rs.getObject("id", UUID.class),
                rs.getString("name"),
                rs.getString("key_hash"),
                rs.getObject("created_at", OffsetDateTime.class),
                rs.getObject("revoked_at", OffsetDateTime.class));
    }
}
