package com.pastors.novel;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 人物关系（表 {@code character_relationships}）。
 *
 * @param id               关系主键
 * @param novelId          所属小说
 * @param characterAId     关系方 A（{@code characters.id}）
 * @param characterBId     关系方 B（{@code characters.id}）
 * @param relationshipType 关系类型，如「师徒」「宿敌」
 * @param createdAt        创建时间
 */
public record CharacterRelationship(
        UUID id,
        UUID novelId,
        UUID characterAId,
        UUID characterBId,
        String relationshipType,
        OffsetDateTime createdAt) {
}
