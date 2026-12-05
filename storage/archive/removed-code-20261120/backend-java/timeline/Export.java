package com.pastors.timeline;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 成片导出记录（表 {@code exports}）。
 *
 * <p>一行 = 一次导出请求：先以 {@code status = PENDING} 落库，再由
 * {@link MockFfmpegRenderer} 产出 {@code ffmpegParams}（JSON 文本）与 {@code outputRef}，
 * 最后回填 {@code status = COMPLETED}。
 *
 * @param id           记录主键
 * @param timelineId   所属时间线主键（外键 {@code timelines.id}）
 * @param format       目标封装格式（如 {@code mp4}）
 * @param outputRef    产物引用（Mock 阶段为固定值）
 * @param ffmpegParams 编码参数（JSON 文本，库内为 JSONB；未导出完成时为 null）
 * @param status       导出状态（{@code PENDING} / {@code COMPLETED}）
 * @param createdAt    创建时间
 */
public record Export(
        UUID id,
        UUID timelineId,
        String format,
        String outputRef,
        String ffmpegParams,
        String status,
        OffsetDateTime createdAt) {
}
