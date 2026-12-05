package com.pastors.generation;

/**
 * 异步任务提交结果（M1 冻结 DTO）。
 *
 * @param providerTaskId 提供方任务 ID，用于后续 {@link ModelApiAdapter#query(String)} / {@link ModelApiAdapter#cancel(String)}
 */
public record SubmitResponse(
        String providerTaskId) {
}
