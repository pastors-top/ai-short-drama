package com.pastors.video;

import java.time.OffsetDateTime;
import java.util.UUID;

import com.pastors.generation.TaskState;

/**
 * 视频生成任务记录（表 {@code video_generations}）。
 *
 * <p>一行 = 一次视频生成任务的完整取证：提示词、时长、分辨率、参数表、状态机当前状态、
 * 所用模型键、产物引用、显存峰值与计费。{@code parameters} 为 JSONB 文本（无外部 JSON 依赖时按字符串存取）。
 *
 * <p>{@code taskState} 复用 M1 冻结契约 {@link TaskState}（11 状态状态机）；库内以 {@code TEXT} 存枚举名，
 * 读回时由 {@link TaskState#valueOf(String)} 还原。
 *
 * @param id          记录主键
 * @param prompt      提示词
 * @param durationMs  目标时长（毫秒）
 * @param resolution  分辨率（如 {@code 1920x1080}）
 * @param parameters  厂商无关参数表（JSON 文本）
 * @param taskState   任务状态机当前状态
 * @param modelKey    所用模型键
 * @param assetRef    产物引用；未完成时为 {@code null}
 * @param vramPeakMb  显存峰值（MB）；未完成时为 {@code null}
 * @param costCents   计费（分）；未结算时为 {@code null}
 * @param createdAt   创建时间
 * @param startedAt   进入执行的时间；未开始为 {@code null}
 * @param finishedAt  到达终态的时间；未结束为 {@code null}
 */
public record VideoGeneration(
        UUID id,
        String prompt,
        long durationMs,
        String resolution,
        String parameters,
        TaskState taskState,
        String modelKey,
        String assetRef,
        Integer vramPeakMb,
        Integer costCents,
        OffsetDateTime createdAt,
        OffsetDateTime startedAt,
        OffsetDateTime finishedAt) {
}
