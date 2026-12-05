package com.pastors.generation;

import java.util.Map;

/**
 * 同步调用结果（M1 冻结 DTO）。
 *
 * @param content  输出正文
 * @param metadata 附加元数据（用量、模型版本等），不可为空 Map
 */
public record InvokeResponse(
        String content,
        Map<String, String> metadata) {
}
