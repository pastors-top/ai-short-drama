package com.pastors.timeline;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 时间线片段记录（表 {@code timeline_clips}）。
 *
 * <p>一行 = 某轨道上的一段素材：{@code assetRef} 指向已有产物（M4 素材 / M5 视频 / M6 音频等），
 * {@code startMs}~{@code endMs} 为该片段在成片时间轴上的区间（毫秒），{@code orderIndex} 为轨道内顺序。
 *
 * @param id         记录主键
 * @param trackId    所属轨道主键（外键 {@code timeline_tracks.id}）
 * @param assetRef   素材引用（产物标识，非外键）
 * @param startMs    起始时间（毫秒）
 * @param endMs      结束时间（毫秒）
 * @param orderIndex 轨道内顺序（升序展示）
 * @param createdAt  创建时间
 */
public record TimelineClip(
        UUID id,
        UUID trackId,
        String assetRef,
        int startMs,
        int endMs,
        int orderIndex,
        OffsetDateTime createdAt) {
}
