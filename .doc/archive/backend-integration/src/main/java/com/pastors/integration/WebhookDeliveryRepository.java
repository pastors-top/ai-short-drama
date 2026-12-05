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
 * {@code webhook_deliveries} 表的 JdbcTemplate 访问（无 JPA）。
 *
 * <p>投递行先以 {@code status = PENDING} 插入（{@code attempt_count} 取库默认 1），
 * Mock 投递完成后由 {@link #updateStatus} 回填 {@code DELIVERED}。
 * 列表按 {@code created_at} 降序（最新在前）。
 */
@Repository
public class WebhookDeliveryRepository {

    private static final String COLUMNS =
            "id, subscription_id, event_type, payload, signature, status, attempt_count, created_at";

    /** 投递初始状态。 */
    public static final String STATUS_PENDING = "PENDING";

    /** 投递成功状态（Mock 单次即成功）。 */
    public static final String STATUS_DELIVERED = "DELIVERED";

    /** 投递失败状态（真实投递重试耗尽时使用）。 */
    public static final String STATUS_FAILED = "FAILED";

    private final JdbcTemplate jdbc;

    public WebhookDeliveryRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /**
     * 插入一条投递记录，{@code status} 固定为 {@link #STATUS_PENDING}、{@code attempt_count} 取库默认 1。
     *
     * @param subscriptionId 所属订阅主键
     * @param eventType      事件类型
     * @param payload        投递体 JSON 文本
     * @param signature      报文 HMAC-SHA256 签名（小写十六进制）
     */
    public WebhookDelivery insert(UUID subscriptionId, String eventType, String payload, String signature) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO webhook_deliveries (id, subscription_id, event_type, payload, signature, status) "
                        + "VALUES (?, ?, ?, CAST(? AS JSONB), ?, ?)",
                id, subscriptionId, eventType, payload, signature, STATUS_PENDING);
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("webhook_deliveries insert 回读失败: " + id));
    }

    public Optional<WebhookDelivery> findById(UUID id) {
        List<WebhookDelivery> rows = jdbc.query(
                "SELECT " + COLUMNS + " FROM webhook_deliveries WHERE id = ?",
                WebhookDeliveryRepository::mapRow, id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    /** 某订阅的全部投递记录，按 {@code created_at} 降序。 */
    public List<WebhookDelivery> findBySubscriptionId(UUID subscriptionId) {
        return jdbc.query(
                "SELECT " + COLUMNS + " FROM webhook_deliveries WHERE subscription_id = ? "
                        + "ORDER BY created_at DESC",
                WebhookDeliveryRepository::mapRow, subscriptionId);
    }

    /**
     * 回填投递状态（{@code attempt_count} 不变）。
     *
     * @throws IllegalArgumentException 状态为空
     */
    public WebhookDelivery updateStatus(UUID id, String status) {
        if (status == null || status.isBlank()) {
            throw new IllegalArgumentException("投递状态不能为空");
        }
        jdbc.update("UPDATE webhook_deliveries SET status = ? WHERE id = ?", status, id);
        return findById(id)
                .orElseThrow(() -> new IllegalStateException("webhook_deliveries updateStatus 回读失败: " + id));
    }

    private static WebhookDelivery mapRow(ResultSet rs, int rowNum) throws SQLException {
        return new WebhookDelivery(
                rs.getObject("id", UUID.class),
                rs.getObject("subscription_id", UUID.class),
                rs.getString("event_type"),
                rs.getString("payload"),
                rs.getString("signature"),
                rs.getString("status"),
                rs.getInt("attempt_count"),
                rs.getObject("created_at", OffsetDateTime.class));
    }
}
