package com.pastors.integration;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * API Key 记录（表 {@code api_keys}）。
 *
 * <p><b>明文 key 不入库</b>：本记录只持 {@code keyHash}（明文 key 的 SHA-256 摘要，
 * 小写十六进制）。明文 key 仅在 {@code IntegrationService#createApiKey} 返回值中出现一次，
 * 之后任何读写路径都拿不到明文。
 *
 * @param id        记录主键
 * @param name      key 的用途名称
 * @param keyHash   明文 key 的 SHA-256 摘要（小写十六进制）
 * @param createdAt 创建时间
 * @param revokedAt 吊销时间；未吊销为 {@code null}
 */
public record ApiKey(
        UUID id,
        String name,
        String keyHash,
        OffsetDateTime createdAt,
        OffsetDateTime revokedAt) {

    /** 是否已吊销。 */
    public boolean isRevoked() {
        return revokedAt != null;
    }
}
