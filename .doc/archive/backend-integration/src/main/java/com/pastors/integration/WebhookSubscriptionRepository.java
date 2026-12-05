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
 * {@code webhook_subscriptions} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p><b>只存摘要</b>：{@link #insert} 收的 {@code hmacSecretHash} 是 secret 的 SHA-256 摘要，
 * 表中没有明文 secret 列。
 */
@Repository
public class WebhookSubscriptionRepository {

    private static final String COLUMNS = "id, event_type, target_url, hmac_secret_hash, created_at";

    private final JdbcTemplate jdbc;

    public WebhookSubscriptionRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /**
     * 插入一条订阅记录。
     *
     * @param eventType      事件类型
     * @param targetUrl      回调目标地址
     * @param hmacSecretHash secret 的 SHA-256 摘要（小写十六进制）
     */
    public WebhookSubscription insert(String eventType, String targetUrl, String hmacSecretHash) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO webhook_subscriptions (id, event_type, target_url, hmac_secret_hash) "
                        + "VALUES (?, ?, ?, ?)",
                id, eventType, targetUrl, hmacSecretHash);
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("webhook_subscriptions insert 回读失败: " + id));
    }

    public Optional<WebhookSubscription> findById(UUID id) {
        List<WebhookSubscription> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM webhook_subscriptions WHERE id = ?",
                WebhookSubscriptionRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 全部订阅，按 {@code created_at} 降序（最新在前）。 */
    public List<WebhookSubscription> findAll() {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM webhook_subscriptions ORDER BY created_at DESC",
                WebhookSubscriptionRepository::mapRow);
    }

    /** 按事件类型查订阅，按 {@code created_at} 降序。 */
    public List<WebhookSubscription> findByEventType(String eventType) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM webhook_subscriptions WHERE event_type = ? ORDER BY created_at DESC",
                WebhookSubscriptionRepository::mapRow, eventType);
    }

    private static WebhookSubscription mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new WebhookSubscription(
                rs.getObject("id", UUID.class),
                rs.getString("event_type"),
                rs.getString("target_url"),
                rs.getString("hmac_secret_hash"),
                rs.getObject("created_at", OffsetDateTime.class));
    }
}
