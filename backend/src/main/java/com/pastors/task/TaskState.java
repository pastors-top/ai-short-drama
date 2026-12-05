package com.pastors.task;

import java.util.Collections;
import java.util.EnumMap;
import java.util.EnumSet;
import java.util.Map;
import java.util.Set;

/**
 * 任务状态机契约（M1 冻结）。
 *
 * <p>11 个状态与允许转移逐字对应 {@code workers/worker-protocol/task_state.py}
 * （来源：规范 §8.1）。约束：终态不可直接改写；重新执行产生新 attempt 或新任务。
 */
public enum TaskState {

    CREATED,
    VALIDATING,
    QUEUED,
    PROVISIONING,
    RUNNING,
    UPLOADING,
    RETRY_WAIT,
    CANCEL_REQUESTED,
    SUCCEEDED,
    FAILED,
    CANCELLED;

    private static final Set<TaskState> TERMINAL_STATES =
            Collections.unmodifiableSet(EnumSet.of(SUCCEEDED, FAILED, CANCELLED));

    /** 键 = 源状态，值 = 允许的后继状态集合（与 task_state.py 的 TRANSITIONS 逐字一致）。 */
    private static final Map<TaskState, Set<TaskState>> TRANSITIONS = buildTransitions();

    private static Map<TaskState, Set<TaskState>> buildTransitions() {
        Map<TaskState, Set<TaskState>> map = new EnumMap<>(TaskState.class);
        map.put(CREATED, EnumSet.of(VALIDATING, FAILED));
        map.put(VALIDATING, EnumSet.of(QUEUED, FAILED));
        map.put(QUEUED, EnumSet.of(PROVISIONING, RUNNING, CANCELLED, FAILED));
        map.put(PROVISIONING, EnumSet.of(RUNNING, RETRY_WAIT, FAILED, CANCELLED));
        map.put(RUNNING, EnumSet.of(UPLOADING, RETRY_WAIT, CANCEL_REQUESTED, FAILED));
        map.put(UPLOADING, EnumSet.of(SUCCEEDED, RETRY_WAIT, FAILED));
        map.put(RETRY_WAIT, EnumSet.of(QUEUED, FAILED, CANCELLED));
        map.put(CANCEL_REQUESTED, EnumSet.of(CANCELLED, SUCCEEDED, FAILED));
        map.put(SUCCEEDED, EnumSet.noneOf(TaskState.class));
        map.put(FAILED, EnumSet.noneOf(TaskState.class));
        map.put(CANCELLED, EnumSet.noneOf(TaskState.class));

        Map<TaskState, Set<TaskState>> frozen = new EnumMap<>(TaskState.class);
        map.forEach((src, dsts) -> frozen.put(src, Collections.unmodifiableSet(dsts)));
        return Collections.unmodifiableMap(frozen);
    }

    /** 终态集合：{@code SUCCEEDED, FAILED, CANCELLED}。 */
    public static Set<TaskState> terminalStates() {
        return TERMINAL_STATES;
    }

    /** 某状态的允许后继集合；终态返回空集。 */
    public static Set<TaskState> successors(TaskState src) {
        Set<TaskState> dsts = TRANSITIONS.get(src);
        return dsts == null ? Collections.emptySet() : dsts;
    }

    /** 该状态是否终态。 */
    public boolean isTerminal() {
        return TERMINAL_STATES.contains(this);
    }

    /**
     * 判断一次状态转移是否合法（与 {@code task_state.py: can_transition} 同义）。
     *
     * <p>终态源一律 {@code false}；dst 不在后继集合时 {@code false}；否则 {@code true}。
     */
    public static boolean canTransition(TaskState src, TaskState dst) {
        if (src == null || dst == null) {
            return false;
        }
        if (TERMINAL_STATES.contains(src)) {
            return false;
        }
        return successors(src).contains(dst);
    }
}
