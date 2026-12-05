package com.pastors.novel;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 设定集（表 {@code story_bibles}）。与章节同样按版本追加：
 * 每次写入插入新行，{@code version} 递增。
 *
 * @param id        版本行主键
 * @param novelId   所属小说
 * @param content   设定内容（PostgreSQL JSONB 的原文）
 * @param version   版本号，从 1 开始递增
 * @param createdAt 该版本创建时间
 */
public record StoryBible(
        UUID id,
        UUID novelId,
        com.fasterxml.jackson.databind.JsonNode content,
        int version,
        OffsetDateTime createdAt) {
}
