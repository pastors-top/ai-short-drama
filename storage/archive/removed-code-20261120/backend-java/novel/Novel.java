package com.pastors.novel;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 小说（表 {@code novels}）。
 *
 * @param id        小说主键
 * @param name      小说名
 * @param createdAt 创建时间
 * @param updatedAt 最近更新时间
 */
public record Novel(
        UUID id,
        UUID projectId,
        String name,
        OffsetDateTime createdAt,
        OffsetDateTime updatedAt) {
}
