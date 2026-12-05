package com.pastors.script;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 对白（表 {@code dialogues}）。
 *
 * @param id          对白主键
 * @param sceneId     所属场次
 * @param characterId 说话人物（引用 {@code characters.id}）
 * @param line        台词内容
 * @param orderIndex  场内顺序号（从 0 起，升序）
 * @param createdAt   创建时间
 */
public record Dialogue(
        UUID id,
        UUID sceneId,
        UUID characterId,
        String line,
        int orderIndex,
        OffsetDateTime createdAt) {
}
