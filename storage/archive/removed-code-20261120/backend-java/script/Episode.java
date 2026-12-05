package com.pastors.script;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 分集（表 {@code episodes}）。
 *
 * @param id            分集主键
 * @param scriptId      所属剧本
 * @param episodeNumber 集号（从 1 起，同一剧本内升序）
 * @param title         分集标题
 * @param version       分集版本
 * @param createdAt     创建时间
 */
public record Episode(
        UUID id,
        UUID scriptId,
        int episodeNumber,
        String title,
        int version,
        OffsetDateTime createdAt) {
}
