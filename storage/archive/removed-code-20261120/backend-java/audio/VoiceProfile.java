package com.pastors.audio;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 角色音色档案记录（表 {@code voice_profiles}）。
 *
 * <p>一行 = 某角色的一套配音音色：音色键（{@code voice_key}，对应 TTS 侧的音色标识）与厂商无关参数表。
 * {@code params} 为 JSONB 文本（无外部 JSON 依赖时按字符串存取）。
 *
 * @param id          记录主键
 * @param characterId 所属角色主键（外键 {@code characters.id}）
 * @param voiceKey    音色键
 * @param params      音色参数表（JSON 文本）；无参数时为 {@code null}
 * @param createdAt   创建时间
 */
public record VoiceProfile(
        UUID id,
        UUID characterId,
        String voiceKey,
        String params,
        OffsetDateTime createdAt) {
}
