package com.pastors.script;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 分镜（表 {@code storyboards}）。
 *
 * @param id        分镜主键
 * @param shotId    所属镜头卡
 * @param imageRef  图片引用（可为 {@code null}，本段不接真实出图）
 * @param prompt    提示词
 * @param version   提示词版本
 * @param createdAt 创建时间
 */
public record Storyboard(
        UUID id,
        UUID shotId,
        String imageRef,
        String prompt,
        int version,
        OffsetDateTime createdAt) {
}
