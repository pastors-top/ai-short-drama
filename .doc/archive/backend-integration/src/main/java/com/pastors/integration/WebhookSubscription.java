package com.pastors.integration;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * Webhook 订阅记录（表 {@code webhook_subscriptions}）。
 *
 * <p><b>HMAC secret 不入库</b>：本记录只持 {@code hmacSecretHash}（secret 的 SHA-256 摘要，
 * 小写十六进制）。签名用的 secret 仅在 {@code IntegrationService#createSubscription} 返回值中
 * 出现一次，之后投递时由 `HmacSigner` 按调用方持有的 secret 计算，不从库内取回明文。
 *
 * @param id             记录主键
 * @param eventType      订阅的事件类型（见 {@code IntegrationService#EVENT_TYPES}）
 * @param targetUrl      回调目标地址（本段只落库，不发起真实 HTTP）
 * @param hmacSecretHash secret 的 SHA-256 摘要（小写十六进制）
 * @param createdAt      创建时间
 */
public record WebhookSubscription(
        UUID id,
        String eventType,
        String targetUrl,
        String hmacSecretHash,
        OffsetDateTime createdAt) {
}
