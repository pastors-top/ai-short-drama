package com.pastors.script;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 场次（表 {@code scenes}）。
 *
 * @param id          场次主键
 * @param episodeId   所属分集
 * @param sceneNumber 场号（从 1 起，同一分集内升序）
 * @param title       场次标题
 * @param content     场次正文
 * @param version     场次版本
 * @param createdAt   创建时间
 */
public record Scene(
        UUID id,
        UUID episodeId,
        int sceneNumber,
        String title,
        String content,
        int version,
        OffsetDateTime createdAt) {
}
