package com.pastors.novel;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 人物（表 {@code characters}）。
 *
 * @param id          人物主键
 * @param novelId     所属小说
 * @param name        人物名
 * @param description 人物描述，可为 {@code null}
 * @param createdAt   创建时间
 */
public record Character(
        UUID id,
        UUID novelId,
        String name,
        String description,
        OffsetDateTime createdAt) {
}
