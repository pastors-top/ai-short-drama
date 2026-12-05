package com.pastors.generation;

/**
 * 异步任务状态快照（M1 冻结 DTO）。
 *
 * @param state           当前状态，取值见 {@link TaskState}
 * @param progressPercent 进度百分比 {@code 0..100}
 * @param error           失败原因；非失败态为 {@code null}
 */
public record TaskStatus(
        TaskState state,
        int progressPercent,
        String error) {
}
