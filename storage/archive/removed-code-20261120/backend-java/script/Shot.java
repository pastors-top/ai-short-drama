package com.pastors.script;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 镜头卡（表 {@code shots}）：景别 / 机位 / 动作 / 时长。
 *
 * @param id         镜头主键
 * @param sceneId    所属场次
 * @param shotNumber 镜号（从 1 起，同一场次内升序）
 * @param shotType   景别（如 特写 / 中景 / 全景）
 * @param camera     机位
 * @param action     动作描述
 * @param durationMs 时长（毫秒）
 * @param createdAt  创建时间
 */
public record Shot(
        UUID id,
        UUID sceneId,
        int shotNumber,
        String shotType,
        String camera,
        String action,
        int durationMs,
        OffsetDateTime createdAt) {
}
