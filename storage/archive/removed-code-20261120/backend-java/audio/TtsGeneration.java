package com.pastors.audio;

import java.time.OffsetDateTime;
import java.util.UUID;

import com.pastors.generation.TaskState;

/**
 * 配音合成任务记录（表 {@code tts_generations}）。
 *
 * <p>一行 = 一次 TTS 合成任务：所用音色档案、待合成文本、产物引用与状态机当前状态。
 *
 * <p>{@code taskState} 复用 M1 冻结契约 {@link TaskState}（11 状态状态机）；库内以 {@code TEXT} 存枚举名，
 * 读回时由 {@link TaskState#valueOf(String)} 还原。
 *
 * @param id             记录主键
 * @param voiceProfileId 所用音色档案主键（外键 {@code voice_profiles.id}）
 * @param text           待合成文本
 * @param audioRef       音频产物引用；未完成时为 {@code null}
 * @param taskState      任务状态机当前状态
 * @param createdAt      创建时间
 */
public record TtsGeneration(
        UUID id,
        UUID voiceProfileId,
        String text,
        String audioRef,
        TaskState taskState,
        OffsetDateTime createdAt) {
}
