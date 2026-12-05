package com.pastors.script;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 剧本（表 {@code scripts}）。
 *
 * @param id        剧本主键
 * @param novelId   来源小说
 * @param title     剧本标题
 * @param version   剧本版本
 * @param createdAt 创建时间
 */
public record Script(
        UUID id,
        UUID novelId,
        String title,
        int version,
        OffsetDateTime createdAt) {
}
