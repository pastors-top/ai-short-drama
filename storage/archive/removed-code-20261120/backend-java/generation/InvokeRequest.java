package com.pastors.generation;

import java.util.Map;

/**
 * 同步调用入参（M1 冻结 DTO）。
 *
 * @param modelKey   模型键（对应 {@link ModelInfo#objectKey()}）
 * @param prompt     提示词 / 输入正文
 * @param parameters 厂商无关参数表，不可为空 Map
 */
public record InvokeRequest(
        String modelKey,
        String prompt,
        Map<String, String> parameters) {
}
