package com.pastors.integration;

import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;

import org.springframework.stereotype.Service;

/**
 * 开放集成业务编排（M8 骨架）：API Key 鉴权物料 + Webhook 订阅 / 签名 / 投递记录。
 *
 * <p><b>秘密只存摘要</b>：API Key 与 HMAC secret 的明文只在
 * {@link #createApiKey} / {@link #createSubscription} 的返回值里出现一次，
 * 落库前统一走 {@link SecretHasher#sha256Hex} 摘要，库内没有明文列。
 *
 * <p>Webhook 密钥以 AES-GCM 加密保存；旧订阅必须重建。
 */
@Service
public class IntegrationService {

    /** 事件类型：任务入队。 */
    public static final String EVENT_TASK_QUEUED = "task.queued";

    /** 事件类型：任务开始。 */
    public static final String EVENT_TASK_STARTED = "task.started";

    /** 事件类型：任务进度。 */
    public static final String EVENT_TASK_PROGRESS = "task.progress";

    /** 事件类型：任务成功。 */
    public static final String EVENT_TASK_SUCCEEDED = "task.succeeded";

    /** 事件类型：任务失败。 */
    public static final String EVENT_TASK_FAILED = "task.failed";

    /** 事件类型：素材已生成。 */
    public static final String EVENT_ASSET_CREATED = "asset.created";

    /** 事件类型：导出完成。 */
    public static final String EVENT_EXPORT_COMPLETED = "export.completed";

    /** 全部 7 个可订阅事件类型。 */
    public static final Set<String> EVENT_TYPES = Set.of(
            EVENT_TASK_QUEUED,
            EVENT_TASK_STARTED,
            EVENT_TASK_PROGRESS,
            EVENT_TASK_SUCCEEDED,
            EVENT_TASK_FAILED,
            EVENT_ASSET_CREATED,
            EVENT_EXPORT_COMPLETED);

    private final ApiKeyRepository apiKeyRepository;
    private final WebhookSubscriptionRepository subscriptionRepository;
    private final WebhookDeliveryRepository deliveryRepository;
    private final SecretHasher hasher;
    private final HmacSigner signer;
    private final WebhookTransport transport;
    private final org.springframework.jdbc.core.JdbcTemplate jdbc;

    public IntegrationService(
            ApiKeyRepository apiKeyRepository,
            WebhookSubscriptionRepository subscriptionRepository,
            WebhookDeliveryRepository deliveryRepository,
            SecretHasher hasher,
            HmacSigner signer, WebhookTransport transport, org.springframework.jdbc.core.JdbcTemplate jdbc) {
        this.apiKeyRepository = apiKeyRepository;
        this.subscriptionRepository = subscriptionRepository;
        this.deliveryRepository = deliveryRepository;
        this.hasher = hasher;
        this.signer = signer;
        this.transport = transport;
        this.jdbc = jdbc;
    }

    /** 新建 API Key 的结果：记录 + 一次性明文 key（明文只在本次返回中出现）。 */
    public record CreatedApiKey(ApiKey apiKey, String plaintextKey) {
    }

    /** 新建订阅的结果：记录 + 一次性明文 secret（明文只在本次返回中出现）。 */
    public record CreatedSubscription(WebhookSubscription subscription, String plaintextSecret) {
    }

    /**
     * 新建 API Key：随机生成明文 key → 存 SHA-256 摘要 → 明文一次性返回。
     *
     * @throws IllegalArgumentException 名称为空
     */
    public CreatedApiKey createApiKey(String name) {
        if (name == null || name.isBlank()) {
            throw new IllegalArgumentException("API Key 名称不能为空");
        }
        String plaintext = hasher.randomApiKey();
        String keyHash = hasher.sha256Hex(plaintext);
        ApiKey saved = apiKeyRepository.insert(name.trim(), keyHash);
        return new CreatedApiKey(saved, plaintext);
    }

    /** 全部 API Key（不含明文，只含摘要）。 */
    public List<ApiKey> listApiKeys() {
        return apiKeyRepository.findAll();
    }

    /**
     * 吊销 API Key（软删，回填 {@code revoked_at}）。
     *
     * @throws IllegalArgumentException 主键为空
     * @throws IllegalStateException    主键不存在
     */
    public ApiKey revokeApiKey(UUID id) {
        if (id == null) {
            throw new IllegalArgumentException("API Key 主键不能为空");
        }
        return apiKeyRepository.revoke(id);
    }

    /**
     * 按明文 key 校验：先算 SHA-256 摘要再按摘要查，命中且未吊销即通过。
     *
     * <p>本段只做查询，不做 HTTP 鉴权拦截器（留给接入层）。
     */
    public Optional<ApiKey> authenticate(String plaintextKey) {
        if (plaintextKey == null || plaintextKey.isBlank()) {
            return Optional.empty();
        }
        return apiKeyRepository.findByKeyHash(hasher.sha256Hex(plaintextKey))
                .filter(key -> !key.isRevoked());
    }

    /**
     * 新建 Webhook 订阅：校验事件类型 → 随机生成 secret → 存 SHA-256 摘要 → 明文一次性返回。
     *
     * @throws IllegalArgumentException 事件类型非法或目标地址为空
     */
    @org.springframework.transaction.annotation.Transactional
    public CreatedSubscription createSubscription(String eventType, String targetUrl) {
        String normalized = eventType == null ? null : eventType.trim().toLowerCase();
        if (normalized == null || !EVENT_TYPES.contains(normalized)) {
            throw new IllegalArgumentException("事件类型不在允许集合内: " + eventType);
        }
        if (targetUrl == null || targetUrl.isBlank()) {
            throw new IllegalArgumentException("回调目标地址不能为空");
        }
        transport.validateTarget(targetUrl.trim());
        String plaintextSecret = hasher.randomSecret();
        String encrypted = transport.encrypt(plaintextSecret);
        String secretHash = hasher.sha256Hex(plaintextSecret);
        WebhookSubscription saved = subscriptionRepository.insert(
                normalized, targetUrl.trim(), secretHash);
        jdbc.update("UPDATE webhook_subscriptions SET encrypted_secret=? WHERE id=?", encrypted, saved.id());
        return new CreatedSubscription(saved, plaintextSecret);
    }

    /** 全部订阅（不含明文 secret，只含摘要）。 */
    public List<WebhookSubscription> listSubscriptions() {
        return subscriptionRepository.findAll();
    }

    /** 投递使用调用方提供的幂等键。 */
    public WebhookDelivery deliver(UUID subscriptionId, String payload, String idempotencyKey) {
        return transport.deliver(subscriptionId, payload, idempotencyKey, deliveryRepository, subscriptionRepository);
    }

    /** 投递记录列表（按 {@code ?subscriptionId=}）按 {@code created_at} 降序。 */
    public List<WebhookDelivery> listDeliveries(UUID subscriptionId) {
        if (subscriptionId == null) {
            throw new IllegalArgumentException("订阅主键不能为空");
        }
        return deliveryRepository.findBySubscriptionId(subscriptionId);
    }
}



