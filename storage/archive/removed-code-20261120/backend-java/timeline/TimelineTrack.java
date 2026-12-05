package com.pastors.timeline;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 时间线轨道记录（表 {@code timeline_tracks}）。
 *
 * <p>一行 = 某时间线下的一条轨道，{@code trackType} 取值 {@code VIDEO} / {@code AUDIO} / {@code SUBTITLE}，
 * {@code orderIndex} 为时间线内展示顺序（升序）。
 *
 * @param id         记录主键
 * @param timelineId 所属时间线主键（外键 {@code timelines.id}）
 * @param trackType  轨道类型（{@code VIDEO} / {@code AUDIO} / {@code SUBTITLE}）
 * @param orderIndex 时间线内顺序（升序展示）
 * @param createdAt  创建时间
 */
public record TimelineTrack(
        UUID id,
        UUID timelineId,
        String trackType,
        int orderIndex,
        OffsetDateTime createdAt) {
}
