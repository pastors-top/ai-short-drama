package com.pastors.generation;

import java.util.Map;

/**
 * 模型能力描述（M1 冻结 DTO）。
 *
 * @param modality         能力模态，取值 {@code LLM} / {@code IMAGE} / {@code VIDEO} / {@code TTS} / {@code ASR}
 * @param maxContextTokens 最大上下文 token 数；不适用时由提供方约定缺省值
 * @param extra            厂商扩展键值，不可为空 Map
 */
public record Capabilities(
        String modality,
        int maxContextTokens,
        Map<String, String> extra) {
}
