package com.pastors.asset;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 图片生成记录（表 {@code image_generations}）。
 *
 * <p>一行 = 一次生成请求的完整取证：提示词、负向提示词、种子、分辨率、参数表、
 * 显存峰值、所用模型键。{@code parameters} 为 JSONB 文本（无外部 JSON 依赖时按字符串存取）。
 *
 * @param id             记录主键
 * @param assetId        所属视觉资产
 * @param prompt         提示词
 * @param negativePrompt 负向提示词
 * @param seed           随机种子
 * @param width          宽（像素）
 * @param height         高（像素）
 * @param parameters     厂商无关参数表（JSON 文本）
 * @param vramPeakMb     显存峰值（MB）
 * @param modelKey       所用模型键
 * @param createdAt      创建时间
 */
public record ImageGeneration(
        UUID id,
        UUID assetId,
        String prompt,
        String negativePrompt,
        long seed,
        int width,
        int height,
        String parameters,
        Integer vramPeakMb,
        String modelKey,
        OffsetDateTime createdAt) {
}
