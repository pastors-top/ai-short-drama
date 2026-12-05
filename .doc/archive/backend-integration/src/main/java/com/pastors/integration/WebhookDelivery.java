package com.pastors.integration;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * Webhook 投递记录（表 {@code webhook_deliveries}）。
 *
 * <p>一次投递 = 一行：{@code payload} 为投递体 JSON 文本（库内 JSONB），
 * {@code signature} 为 {@link HmacSigner#sign} 对本行 payload 算出的 HMAC-SHA256 小写十六进制摘要。
 * 本段投递一律 Mock（不发起真实 HTTP），行由 {@code PENDING} 直接回填 {@code DELIVERED}。
 *
 * @param id             记录主键
 * @param subscriptionId 所属订阅主键（外键 {@code webhook_subscriptions.id}）
 * @param eventType      事件类型（见 {@code IntegrationService#EVENT_TYPES}）
 * @param payload        投递体 JSON 文本
 * @param signature      payload 的 HMAC-SHA256 签名（小写十六进制）
 * @param status         投递状态（PENDING / DELIVERED / FAILED）
 * @param attemptCount   尝试次数（Mock 单次投递，不累加）
 * @param createdAt      创建时间
 */
public record WebhookDelivery(
        UUID id,
        UUID subscriptionId,
        String eventType,
        String payload,
        String signature,
        String status,
        int attemptCount,
        OffsetDateTime createdAt) {
}
