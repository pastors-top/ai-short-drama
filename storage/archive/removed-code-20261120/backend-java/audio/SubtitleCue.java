package com.pastors.audio;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 字幕段落记录（表 {@code subtitle_cues}）。
 *
 * <p>一行 = 某场景内一条带时间戳与说话人的字幕：{@code startMs}~{@code endMs} 为时间区间（毫秒），
 * {@code text} 为字幕正文，{@code speakerCharacterId} 指向说话角色，{@code orderIndex} 为场景内顺序。
 *
 * @param id                 记录主键
 * @param sceneId            所属场景主键（外键 {@code scenes.id}）
 * @param startMs            起始时间（毫秒）
 * @param endMs              结束时间（毫秒）
 * @param text               字幕正文
 * @param speakerCharacterId 说话角色主键（外键 {@code characters.id}）
 * @param orderIndex         场景内顺序（升序展示）
 * @param createdAt          创建时间
 */
public record SubtitleCue(
        UUID id,
        UUID sceneId,
        int startMs,
        int endMs,
        String text,
        UUID speakerCharacterId,
        int orderIndex,
        OffsetDateTime createdAt) {
}
