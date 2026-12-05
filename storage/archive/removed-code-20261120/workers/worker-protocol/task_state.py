"""任务状态机契约。

- 来源: 规范 §8.1
"""

from __future__ import annotations

from enum import Enum
from typing import Dict, FrozenSet


class State(str, Enum):
    """任务状态集合（11 个成员，逐字取规范 §8.1）。"""

    CREATED = "CREATED"
    VALIDATING = "VALIDATING"
    QUEUED = "QUEUED"
    PROVISIONING = "PROVISIONING"
    RUNNING = "RUNNING"
    UPLOADING = "UPLOADING"
    RETRY_WAIT = "RETRY_WAIT"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


TERMINAL_STATES: FrozenSet[State] = frozenset(
    {
        State.SUCCEEDED,
        State.FAILED,
        State.CANCELLED,
    }
)

# 键 = 源状态，值 = 允许的后继状态集合（逐字取规范 §8.1 转移表）。
# 约束：终态不可直接改写；重新执行产生新 attempt 或新任务。
TRANSITIONS: Dict[State, FrozenSet[State]] = {
    State.CREATED: frozenset({State.VALIDATING, State.FAILED}),
    State.VALIDATING: frozenset({State.QUEUED, State.FAILED}),
    State.QUEUED: frozenset(
        {State.PROVISIONING, State.RUNNING, State.CANCELLED, State.FAILED}
    ),
    State.PROVISIONING: frozenset(
        {State.RUNNING, State.RETRY_WAIT, State.FAILED, State.CANCELLED}
    ),
    State.RUNNING: frozenset(
        {State.UPLOADING, State.RETRY_WAIT, State.CANCEL_REQUESTED, State.FAILED}
    ),
    State.UPLOADING: frozenset({State.SUCCEEDED, State.RETRY_WAIT, State.FAILED}),
    State.RETRY_WAIT: frozenset({State.QUEUED, State.FAILED, State.CANCELLED}),
    State.CANCEL_REQUESTED: frozenset(
        {State.CANCELLED, State.SUCCEEDED, State.FAILED}
    ),
    State.SUCCEEDED: frozenset(),
    State.FAILED: frozenset(),
    State.CANCELLED: frozenset(),
}


def can_transition(src: State, dst: State) -> bool:
    """判断一次状态转移是否合法。

    - 终态源一律 False；
    - dst 不在 TRANSITIONS[src] 时 False；
    - 否则 True。
    """

    src_state = State(src)
    dst_state = State(dst)
    if src_state in TERMINAL_STATES:
        return False
    return dst_state in TRANSITIONS[src_state]
