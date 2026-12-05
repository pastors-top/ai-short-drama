package com.pastors.generation;

/**
 * 模型登记信息（M1 冻结 DTO）。
 *
 * @param objectKey    对象存储键（模型产物定位键）
 * @param version      版本标识
 * @param sha256       产物 SHA-256（小写十六进制）
 * @param modality     能力模态，取值 {@code LLM} / {@code IMAGE} / {@code VIDEO} / {@code TTS} / {@code ASR}
 * @param capabilities 能力明细
 */
public record ModelInfo(
        String objectKey,
        String version,
        String sha256,
        String modality,
        Capabilities capabilities) {
}
